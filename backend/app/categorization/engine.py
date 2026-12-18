import re
from typing import Tuple, Optional, Dict, Any
from sqlalchemy import or_
from sqlalchemy.orm import Session
from ..models import Category, CategoryRule
from .default_rules import DEFAULT_RULES

INSTALLMENT_REGEX = re.compile(
    r'\b(installments?|instalments?|emi|epp|flexipay)\b|easy\s+payment\s+plan|personal\s+payment\s+plan|credit\s+card\s+loan|balance\s+transfer|\bbt\s+(?:from|to)\b|smart\s+pay|smart\s+cash|quick\s+cash|cash\s+on\s+call|cash\s+loan|cbd\s+easy\s+pay|salam\s+finance|0%\s*ipp|\bipp\s*\(\d{1,2}\s*/\s*\d{1,2}\)|loan\s+on\s+(?:card|phone)|\b(?:qc|bt|loc)\s+\d{1,2}\s*m\b|\b\d{1,2}\s*m\s*@\s*\d+(?:\.\d+)?%',
    re.IGNORECASE,
)
BALANCE_TRANSFER_REGEX = re.compile(
    r'\b(balance\s+transfer|bt\s+from\b|bt\s+to\b|bt\s+\d{1,2}\s*m\b|card\s+balance\s+transfer|internal\s+transfer)\b',
    re.IGNORECASE,
)
NON_INSTALLMENT_TRANSFER_REGEX = re.compile(r'\b(inward|outward)\s+ipp\b', re.IGNORECASE)

# Payment gateway / processor prefixes (stripped for display & merchant extraction so gateway names
# never collapse unrelated merchants together, e.g. RAZ*Spardha vs RAZ*Zomato stay completely distinct!)
GATEWAY_PREFIX_RE = re.compile(
    r"^(?:POS\s+DEBIT|CHECKCARD|PURCHASE|DEBIT\s+CARD|CARD\s+PURCHASE|"
    r"RAZ\*|RAZORPAY\*|PAYU\*|PAYFORT\*|TELR\*|NETWORK\*|TAP\*|STRIPE\*|"
    r"CCA\*|SQ\s*\*|PAYPAL\s*\*|AP\s*\*|APPLE\s+PAY\s+|WWW\.)\s*",
    flags=re.IGNORECASE,
)

# Trailing UAE/global cities, states, countries, and corporate suffixes stripped for readable display
TRAILING_LOCATION_OR_NOISE_RE = re.compile(
    r"(?:[\s,\-\/]+(?:"
    r"ARE|AE|UAE|USA|US|GBR|UK|IND|IN|SGP|IRL|NLD|LUX|SAU|QAT|OMN|BHR|KWT|"
    r"MH|KA|DL|TN|GJ|WB|NY|CA|TX|FL|WA|IL|"
    r"ABU\s+DHABI|ABUDHABI|RAS\s+AL\s+KHAIMAH|UMM\s+AL\s+QUWAIN|AL\s+AIN|ALAIN|"
    r"DUBAI|SHARJAH|AJMAN|FUJAIRAH|AUH|DXB|SHJ|RAK|FJR|PUNE|MUMBAI|BENGALURU|BANGALORE|DELHI|"
    r"P\.?\s*J\.?\s*S\.?\s*C\.?|L\.?\s*L\.?\s*C\.?|PVT\.?\s*LTD\.?|PRI\.?|LTD\.?|FZCO|FZE|FZ|EST|BR|BRANCH"
    r"))+$",
    flags=re.IGNORECASE,
)

PRESERVED_ACRONYMS = {
    "UAE", "DEWA", "FEWA", "SEWA", "ADDC", "AADC", "RTA",
    "ENOC", "EPPCO", "ADNOC", "ADCB", "FAB", "ENBD", "HSBC", "DIB", "CBD",
    "GDRFA", "ICP", "MOHRE", "KHDA", "VFS", "NMC", "AGMC", "EMI", "EPP",
    "VAT", "DCC", "FX", "DXB", "AUH", "SHJ", "RAK", "VIP", "KFC", "H&M",
    "ATM", "POS", "AED", "USD", "EUR", "GBP", "GEMS", "DNIRC", "RSA", "AXA",
    "GIG", "LIVA", "QIC", "TAQA", "BT", "QC", "LOC", "IPP", "BNPL", "AWS",
}

# Precompile safe whole-word / token-boundary matchers for default rules
_WORD_CHAR_CLASS = r"A-Za-z0-9\u0600-\u06FF"


def clean_description(raw_desc: str) -> str:
    """Clean and normalize whitespace in raw bank transaction description."""
    if not raw_desc:
        return ""
    cleaned = re.sub(r'[\r\n\t]+', ' ', raw_desc)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    return cleaned


def _normalize_for_matching(text: str) -> str:
    """
    Normalize text for token-aware matching:
      - Preserves English + Arabic letters & digits
      - Turns punctuation like `*`, `/`, `-`, `,`, `.`, `_` into spaces so
        `RAZ*Spardha` becomes `RAZ SPARDHA` and `GOOGLE*ONE` becomes `GOOGLE ONE`
      - Prevents `SPA` from ever matching inside `SPARDHA` or `CAR` inside `CARREFOUR`
    """
    s = clean_description(text or "").upper()
    s = re.sub(r"[^A-Z0-9\u0600-\u06FF+&%]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def keyword_matches_description(keyword: str, raw_description: str) -> bool:
    """
    Token-aware, whole-word matcher supporting both English and Arabic.
    Guarantees:
      - 'SPA' NEVER matches 'SPARDHA' or 'SPACE' or 'SPAIN'
      - 'CAR' NEVER matches 'CARREFOUR' or 'CARD' or 'CAREEM'
      - 'GOOGLE*ONE' / 'GOOGLE ONE' matches 'GOOGLE GOOGLE*ONE' cleanly
      - Arabic phrases like 'كارفور' or 'مطعم' match cleanly on Arabic word boundaries
    """
    kw_raw = (keyword or "").strip()
    if not kw_raw or not raw_description:
        return False

    norm_desc = _normalize_for_matching(raw_description)
    norm_kw = _normalize_for_matching(kw_raw)
    if not norm_kw or not norm_desc:
        return False

    # Build strict token-boundary regex around the normalized keyword phrase
    escaped = re.escape(norm_kw)
    # Allow flexible single-space separation between tokens
    escaped = escaped.replace(r"\ ", r"\s+")
    pattern = rf"(?<![{_WORD_CHAR_CLASS}]){escaped}(?![{_WORD_CHAR_CLASS}])"
    if re.search(pattern, norm_desc, re.IGNORECASE):
        return True

    # Also allow exact match on raw uppercase when keyword intentionally has symbols (e.g. 'APPLE.COM/BILL', 'E&', 'H-E-B')
    if any(ch in kw_raw for ch in (".", "/", "&", "+", "%", "*")):
        raw_up = clean_description(raw_description).upper()
        kw_up = kw_raw.upper().strip()
        sym_pat = rf"(?<![{_WORD_CHAR_CLASS}]){re.escape(kw_up)}(?![{_WORD_CHAR_CLASS}])"
        if re.search(sym_pat, raw_up, re.IGNORECASE):
            return True

    return False


# Sort DEFAULT_RULES by specificity descending (more words, then longer string) so specific
# multi-word merchants like 'AMAZON GROCERY' or 'AMAZON WEB SERVICES' ALWAYS win over 'AMAZON'.
def _rule_specificity_key(item: Tuple[str, str]) -> Tuple[int, int]:
    kw = _normalize_for_matching(item[0])
    word_count = len(kw.split()) if kw else 0
    return (word_count, len(kw))


SORTED_DEFAULT_RULES = sorted(DEFAULT_RULES, key=_rule_specificity_key, reverse=True)

# Keywords that represent generic single-word category hints (lower tier than verified brand merchants)
GENERIC_CATEGORY_KEYWORDS = {
    "SPA", "GYM", "SALON", "BARBER", "BEAUTY", "MASSAGE",
    "PHARMACY", "PHARM", "CHEMIST", "DOCTOR", "DENTAL", "DENTIST", "HOSPITAL", "CLINIC",
    "RESTAURANT", "RESTAU", "CAFETERIA", "CAFE", "COFFEE", "BAKERY", "SWEETS", "PIZZA",
    "BURGER", "CHICKEN", "BISTRO", "DINER", "GRILL", "KITCHEN", "EATERY", "SUSHI",
    "SUPERMARKET", "GROCERY", "HOTEL", "MOTEL", "RESORT", "HOSTEL",
    "PARKING", "TOLL", "TRANSIT", "METRO", "TRAIN", "GARAGE",
    "SCHOOL", "TUITION", "NURSERY", "ACADEMY", "UNIVERSITY", "COLLEGE",
    "INSURANCE", "ELECTRIC", "TENANCY",
    "مطعم", "مقهى", "صيدلية", "مستشفى", "عيادة", "تأمين", "وقود", "مدرسة", "مواقف",
    "سوبرماركت", "بقالة",
}


def extract_installment_meta(description: str) -> Optional[Dict[str, Any]]:
    """Extract structured current/total/pending instalment counts from a UAE bank EMI string."""
    raw = clean_description(description or "")
    if not raw or NON_INSTALLMENT_TRANSFER_REGEX.search(raw) or not INSTALLMENT_REGEX.search(raw):
        return None

    cur_num = None
    tot_num = None
    m_paren = re.search(r"\((\d{1,2})\s*/\s*(\d{1,2})\)", raw)
    if m_paren:
        cur_num, tot_num = int(m_paren.group(1)), int(m_paren.group(2))
    else:
        m_ord = re.search(r"\b(\d{1,2})(?:ST|ND|RD|TH)?\s+OF\s+(\d{1,2})\b", raw, re.IGNORECASE)
        if m_ord:
            cur_num, tot_num = int(m_ord.group(1)), int(m_ord.group(2))

    remaining = None
    m_pend = re.search(r"(\d{1,2})\s+pending", raw, re.IGNORECASE)
    if m_pend:
        remaining = int(m_pend.group(1))
    elif cur_num is not None and tot_num is not None and tot_num >= cur_num:
        remaining = tot_num - cur_num

    # Determine clean human-readable plan label
    up = raw.upper()
    if "CREDIT CARD LOAN" in up or "LOAN ON CARD" in up or "LOAN ON PHONE" in up or "CASH LOAN" in up:
        plan_label = "Credit Card Loan"
    elif "BALANCE TRANSFER" in up or re.search(r"\bBT\b", up):
        plan_label = "Balance Transfer"
    elif "QUICK CASH" in up or "SMART CASH" in up or "CASH ON CALL" in up:
        plan_label = "Quick Cash"
    elif "PERSONAL PAYMENT PLAN" in up or "EASY PAYMENT PLAN" in up or re.search(r"\bEPP\b", up):
        # Try extracting merchant name between PLAN and (X/Y)
        m_merch = re.search(r"(?:PERSONAL|EASY)\s+PAYMENT\s+PLAN\s+([A-Za-z0-9 &'\-]+?)(?:\s*\(|\s*-|\s*$)", raw, re.IGNORECASE)
        merch_part = m_merch.group(1).strip() if m_merch else ""
        if merch_part and len(merch_part) >= 3 and merch_part.upper() not in {"BOOKED", "EPP", "INSTALLMENT"}:
            plan_label = f"{merch_part.title()} Instalment"
        else:
            plan_label = "Easy Payment Plan"
    elif re.search(r"\bCIP\b", up) or "INSTALLMENT" in up or "INSTALMENT" in up:
        plan_label = "Purchase Instalment"
    else:
        plan_label = "Instalment Plan"

    readable = f"{plan_label} - {cur_num} of {tot_num}" if (cur_num and tot_num) else plan_label
    return {
        "plan_label": plan_label,
        "readable_title": readable,
        "current_instalment": cur_num,
        "total_instalments": tot_num,
        "remaining_instalments": remaining,
    }


def extract_merchant_pattern(description: str) -> str:
    """
    Extract a clean, branch/city-agnostic merchant keyword for auto-learned rules & grouping.
    Never collapses distinct merchants behind a shared gateway prefix (RAZ*, PAYPAL*, SQ*, CCA*).
    Examples:
      'AARAAMAM DUBAI ARE' -> 'AARAAMAM'
      'CARREFOUR HYPERMARKET ABU DHABI AE' -> 'CARREFOUR HYPERMARKET'
      'RAZ*Spardha Learnings Pri, Pune MH, IN' -> 'SPARDHA LEARNINGS'
      'GOOGLE GOOGLE*ONE' -> 'GOOGLE ONE'
    """
    cleaned = clean_description(description or "")
    # Strip leading gateway prefixes cleanly while keeping the real merchant after '*'
    for _ in range(2):
        next_c = GATEWAY_PREFIX_RE.sub("", cleaned).strip()
        if next_c == cleaned or not next_c:
            break
        cleaned = next_c

    # Preserve well-known product tags like GOOGLE*ONE -> GOOGLE ONE, UBER*TRIP -> UBER TRIP
    cleaned = re.sub(r"\b(GOOGLE)\s+\1\s*\*", r"\1 ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(GOOGLE|APPLE|UBER|MICROSOFT|AMAZON|META)\s*\*\s*", r"\1 ", cleaned, flags=re.IGNORECASE)

    # Remove trailing store/branch numbers or reference suffixes
    cleaned = re.sub(r"#\d+.*$", "", cleaned).strip()
    cleaned = re.sub(r"\*\w+.*$", "", cleaned).strip()
    cleaned = re.sub(r"[\s,\-]+$", "", cleaned).strip()

    # Strip trailing city, country, and LLC/PJSC/Pri tokens (only if >= 4 chars remain)
    candidate = cleaned
    for _ in range(5):
        stripped = TRAILING_LOCATION_OR_NOISE_RE.sub("", candidate).strip(" ,-/")
        if not stripped or stripped == candidate:
            break
        if len(re.sub(r"[^A-Za-z0-9\u0600-\u06FF]", "", stripped)) >= 4:
            candidate = stripped
        else:
            break

    candidate = re.sub(r"\s+\d{3,}$", "", candidate).strip(" ,-/")
    pattern = candidate[:48].strip().upper()
    if not pattern or len(pattern) < 3:
        pattern = (description or "")[:36].strip().upper()
    return pattern


def normalize_display_merchant(description: str) -> str:
    """
    Produce a clean, human-readable merchant name (or simplified EMI title) for UI display
    while preserving the exact original bank statement description untouched in `original_description`.
    Examples:
      'ORIENT INSURANCE PJSC, DUBAI, AE' -> 'Orient Insurance'
      'AMAZON GROCERY DUBAI ARE' -> 'Amazon Grocery'
      'RAZ*Spardha Learnings Pri, Pune MH, IN' -> 'Spardha Learnings'
      'GOOGLE GOOGLE*ONE' -> 'Google One'
      'CREDIT CARD LOAN (04/06) (2 pending)' -> 'Credit Card Loan - 4 of 6'
    """
    raw = clean_description(description or "")
    if not raw:
        return "Unknown Merchant"

    # Simplify complicated bank EMI/instalment text cleanly
    inst_meta = extract_installment_meta(raw)
    if inst_meta:
        return inst_meta["readable_title"]

    cleaned = raw
    for _ in range(2):
        next_c = GATEWAY_PREFIX_RE.sub("", cleaned).strip()
        if next_c == cleaned or not next_c:
            break
        cleaned = next_c

    # Normalize duplicated brand*subproduct tags (e.g. GOOGLE GOOGLE*ONE -> Google One)
    cleaned = re.sub(r"\b(GOOGLE)\s+\1\s*\*", r"\1 ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(GOOGLE|APPLE|UBER|MICROSOFT|AMAZON|META)\s*\*\s*", r"\1 ", cleaned, flags=re.IGNORECASE)

    # Remove trailing store/terminal IDs & punctuation noise
    cleaned = re.sub(r"#\d+.*$", "", cleaned).strip()
    cleaned = re.sub(r"\*\w+.*$", "", cleaned).strip()
    for _ in range(5):
        stripped = TRAILING_LOCATION_OR_NOISE_RE.sub("", cleaned).strip(" ,-/")
        if not stripped or stripped == cleaned:
            break
        if len(re.sub(r"[^A-Za-z0-9\u0600-\u06FF]", "", stripped)) >= 3:
            cleaned = stripped
        else:
            break
    cleaned = re.sub(r"\s+\d{3,}$", "", cleaned).strip(" ,-/")
    if len(cleaned) < 3:
        cleaned = raw

    # Preserve Arabic descriptions cleanly without mangling title-case
    if re.search(r"[\u0600-\u06FF]", cleaned):
        return cleaned

    words = cleaned.split()
    formatted = []
    for w in words:
        upper_w = w.upper().strip(".,()")
        if upper_w in PRESERVED_ACRONYMS:
            formatted.append(w.upper())
        elif w.isupper() or w.islower():
            formatted.append(w.capitalize())
        else:
            formatted.append(w)
    return " ".join(formatted)


class CategorizationEngine:
    def __init__(self, db: Session, user_id: Optional[int] = None):
        self.db = db
        self.user_id = user_id
        # Cache visible categories (shared system categories + this user's custom categories)
        cat_q = db.query(Category)
        if user_id is not None:
            cat_q = cat_q.filter(or_(Category.user_id.is_(None), Category.user_id == user_id))
        else:
            cat_q = cat_q.filter(Category.user_id.is_(None))
        all_cats = cat_q.all()
        self.categories_by_name = {c.name.lower(): c for c in all_cats}
        self.categories_by_id = {c.id: c for c in all_cats}
        # Load active custom rules strictly for this user ordered by priority descending
        rule_q = db.query(CategoryRule).filter(CategoryRule.is_active == True)
        if user_id is not None:
            rule_q = rule_q.filter(CategoryRule.user_id == user_id)
        else:
            rule_q = rule_q.filter(False)
        self.user_rules = rule_q.order_by(CategoryRule.priority.desc()).all()

    def _match_single_pattern(self, pattern: str, match_type: str, description: str) -> bool:
        desc_upper = clean_description(description).upper()
        pat = (pattern or "").strip().upper()
        if not pat:
            return False
        if match_type == "exact":
            return _normalize_for_matching(description) == _normalize_for_matching(pat) or desc_upper == pat
        if match_type == "starts_with":
            return desc_upper.startswith(pat) or _normalize_for_matching(description).startswith(_normalize_for_matching(pat))
        if match_type == "regex":
            try:
                return bool(re.search(pattern, description, re.IGNORECASE))
            except re.error:
                return False
        if keyword_matches_description(pat, description):
            return True
        norm_p = _normalize_for_matching(pat)
        if len(norm_p) >= 6 and norm_p in _normalize_for_matching(description):
            return True
        return False

    def _match_user_rule(self, rule: CategoryRule, description: str) -> bool:
        mtype = rule.match_type or "contains"
        if self._match_single_pattern(rule.pattern, mtype, description):
            return True
        raw_aliases = getattr(rule, "aliases_json", None)
        if raw_aliases:
            import json
            try:
                aliases = json.loads(raw_aliases)
                if isinstance(aliases, list):
                    for alias in aliases:
                        if alias and self._match_single_pattern(str(alias), "contains", description):
                            return True
            except Exception:
                pass
        return False

    def categorize(self, description: str, transaction_type: str = "debit") -> Tuple[Optional[int], str, float, str, Optional[str]]:
        """
        Categorize a transaction using strict 7-tier precedence and token-aware matching:
          1. Credit payments / refunds (independent financial protection)
          2. Customer-defined merchant rules (user_rules ordered by priority desc)
          3. Installment / EMI & Financial / Bank Charge protection (never misclassified by merchant keywords)
          4. Verified merchant-specific & multi-word rules (highest specificity first)
          5. Whole-word category keywords (strict token boundaries — never partial substrings)
          6. Unassigned / Other (low confidence -> surfaced in Needs Review)

        Returns:
            (category_id, category_name, confidence, source, matched_rule_pattern)
        """
        if not description:
            return None, "Other", 0.0, "unassigned", None

        tx_type_low = (transaction_type or "debit").strip().lower()

        # Tier 0: Financial type protection for credit repayments & explicit refund/reversal credits
        if tx_type_low == "credit":
            for kw in ("PAYMENT", "AUTOPAY", "THANK YOU", "PYMT", "REFUND", "RETURN", "CASHBACK", "REVERSAL", "INWARD IPP"):
                if keyword_matches_description(kw, description):
                    payment_cat = self.categories_by_name.get("payment & refund")
                    if payment_cat:
                        return payment_cat.id, payment_cat.name, 0.99, "payment_rule", "PAYMENT/REFUND"

        # Tier 1: Customer-defined merchant rules (ordered by priority descending)
        for rule in self.user_rules:
            if self._match_user_rule(rule, description):
                cat = self.categories_by_id.get(rule.category_id)
                cat_name = cat.name if cat else "Other"
                return rule.category_id, cat_name, 0.96, "custom_rule", rule.pattern

        # Tier 2: Installment / EMI / Quick Cash / EPP patterns (protected from ordinary merchant rules)
        if not NON_INSTALLMENT_TRANSFER_REGEX.search(description) and INSTALLMENT_REGEX.search(description):
            inst_cat = self.categories_by_name.get("installments")
            if inst_cat:
                return inst_cat.id, inst_cat.name, 0.95, "default_rule", "INSTALLMENTS/EMI"

        # Tier 3: Financial & Bank Charges protection on debits (Murabaha, interest, Credit Shield, VAT, bank fees)
        if tx_type_low == "debit":
            for keyword, target_category_name in SORTED_DEFAULT_RULES:
                if target_category_name.lower() != "financial & fees":
                    continue
                if keyword_matches_description(keyword, description):
                    cat = self.categories_by_name.get("financial & fees")
                    if cat:
                        return cat.id, cat.name, 0.92, "default_rule", keyword

        # Tier 4: Verified merchant-specific & multi-word patterns (specificity-ordered, token-aware!)
        for keyword, target_category_name in SORTED_DEFAULT_RULES:
            t_low = target_category_name.lower()
            if t_low == "payment & refund" and tx_type_low != "credit":
                continue
            if t_low == "financial & fees":
                continue
            norm_kw = _normalize_for_matching(keyword)
            if norm_kw in GENERIC_CATEGORY_KEYWORDS:
                continue  # Evaluated in Tier 5 so specific merchants always win first
            if keyword_matches_description(keyword, description):
                cat = self.categories_by_name.get(t_low)
                if cat:
                    conf = 0.92 if len(norm_kw.split()) >= 2 else 0.88
                    return cat.id, cat.name, conf, "verified_merchant", keyword

        # Tier 5: Whole-word category keywords (strict token boundary — SPA never matches SPARDHA!)
        for keyword, target_category_name in SORTED_DEFAULT_RULES:
            t_low = target_category_name.lower()
            if t_low == "payment & refund" and tx_type_low != "credit":
                continue
            if t_low == "financial & fees":
                continue
            norm_kw = _normalize_for_matching(keyword)
            if norm_kw not in GENERIC_CATEGORY_KEYWORDS:
                continue
            if keyword_matches_description(keyword, description):
                cat = self.categories_by_name.get(t_low)
                if cat:
                    return cat.id, cat.name, 0.78, "keyword_rule", keyword

        # Tier 6: Unassigned / Other (low confidence -> surfaced in Needs Review)
        other_cat = self.categories_by_name.get("other")
        other_id = other_cat.id if other_cat else None
        return other_id, "Other", 0.1, "unassigned", None

    def auto_learn(self, description: str, category_id: int, match_type: str = "contains") -> Optional[CategoryRule]:
        """
        Auto-learn a clean, location-agnostic merchant rule when a user categorizes a transaction.
        Example: 'AARAAMAM DUBAI ARE' -> pattern 'AARAAMAM'.
        """
        pattern = extract_merchant_pattern(description)
        if not pattern or self.user_id is None:
            return None

        existing = self.db.query(CategoryRule).filter(
            CategoryRule.user_id == self.user_id,
            CategoryRule.pattern == pattern,
        ).first()

        if existing:
            if existing.category_id != category_id or not existing.is_active:
                existing.category_id = category_id
                existing.is_active = True
                self.db.commit()
                self.db.refresh(existing)
            return existing

        new_rule = CategoryRule(
            user_id=self.user_id,
            pattern=pattern,
            match_type=match_type,
            category_id=category_id,
            priority=20,
            is_active=True
        )
        self.db.add(new_rule)
        self.db.commit()
        self.db.refresh(new_rule)
        return new_rule
