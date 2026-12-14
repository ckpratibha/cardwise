import re
from typing import Tuple, Optional
from sqlalchemy import or_
from sqlalchemy.orm import Session
from ..models import Category, CategoryRule
from .default_rules import DEFAULT_RULES

INSTALLMENT_REGEX = re.compile(
    r'\b(installments?|instalments?|emi|epp|flexipay)\b|easy\s+payment\s+plan|personal\s+payment\s+plan|credit\s+card\s+loan|balance\s+transfer|smart\s+pay|smart\s+cash|quick\s+cash|cash\s+on\s+call|cash\s+loan|cbd\s+easy\s+pay|salam\s+finance|0%\s*ipp|\bipp\s*\(\d{1,2}\s*/\s*\d{1,2}\)|loan\s+on\s+(?:card|phone)|\b(?:qc|bt|loc)\s+\d{1,2}\s*m\b|\b\d{1,2}\s*m\s*@\s*\d+(?:\.\d+)?%',
    re.IGNORECASE,
)
NON_INSTALLMENT_TRANSFER_REGEX = re.compile(r'\b(inward|outward)\s+ipp\b', re.IGNORECASE)

def clean_description(raw_desc: str) -> str:
    """Clean and normalize merchant description for robust rule matching."""
    if not raw_desc:
        return ""
    # Replace multiple spaces, remove typical noise prefixes/suffixes like * # digits at end
    cleaned = re.sub(r'[\r\n\t]+', ' ', raw_desc)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    return cleaned

TRAILING_LOCATION_OR_NOISE_RE = re.compile(
    r"(?:[\s,\-\/]+(?:"
    r"ARE|AE|UAE|USA|US|GBR|UK|IND|SGP|IRL|NLD|LUX|SAU|QAT|OMN|BHR|KWT|"
    r"ABU\s+DHABI|ABUDHABI|RAS\s+AL\s+KHAIMAH|UMM\s+AL\s+QUWAIN|AL\s+AIN|ALAIN|"
    r"DUBAI|SHARJAH|AJMAN|FUJAIRAH|AUH|DXB|SHJ|RAK|FJR|"
    r"L\.?\s*L\.?\s*C\.?|FZCO|FZE|FZ|EST|BR|BRANCH"
    r"))+$",
    flags=re.IGNORECASE,
)


def extract_merchant_pattern(description: str) -> str:
    """
    Extract a clean, branch/city-agnostic merchant keyword for auto-learned rules.
    Example: 'AARAAMAM DUBAI ARE' -> 'AARAAMAM'
             'CARREFOUR HYPERMARKET ABU DHABI AE' -> 'CARREFOUR HYPERMARKET'
    """
    cleaned = clean_description(description or "")
    # Remove common bank / gateway prefixes
    cleaned = re.sub(
        r"^(POS DEBIT|CHECKCARD|PURCHASE|DEBIT CARD|CCA\*|SQ\s*\*|PAYPAL\s*\*|WWW\.)\s*",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    # Remove trailing store/branch numbers or reference suffixes
    cleaned = re.sub(r"#\d+.*$", "", cleaned).strip()
    cleaned = re.sub(r"\*\w+.*$", "", cleaned).strip()
    cleaned = re.sub(r"[\s,\-]+$", "", cleaned).strip()

    # Strip trailing UAE/global city, country, and LLC tokens (only if >= 4 alnum chars remain)
    candidate = cleaned
    for _ in range(4):
        stripped = TRAILING_LOCATION_OR_NOISE_RE.sub("", candidate).strip(" ,-/")
        if not stripped or stripped == candidate:
            break
        if len(re.sub(r"[^A-Za-z0-9]", "", stripped)) >= 4:
            candidate = stripped
        else:
            break

    pattern = candidate[:40].strip().upper()
    if not pattern or len(pattern) < 3:
        pattern = (description or "")[:30].strip().upper()
    return pattern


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

    def categorize(self, description: str, transaction_type: str = "debit") -> Tuple[Optional[int], str, float, str, Optional[str]]:
        """
        Categorize a transaction based on description and type.
        Returns:
            (category_id, category_name, confidence, source, matched_rule_pattern)
        """
        if not description:
            return None, "Other", 0.0, "unassigned", None

        desc_upper = description.upper()

        # Handle payments/credits first if explicitly payment
        if transaction_type == "credit" and any(k in desc_upper for k in ["PAYMENT", "AUTOPAY", "THANK YOU", "PYMT", "REFUND", "RETURN"]):
            payment_cat = self.categories_by_name.get("payment & refund")
            if payment_cat:
                return payment_cat.id, payment_cat.name, 0.99, "payment_rule", "PAYMENT/REFUND"

        # 1. Check custom user rules
        for rule in self.user_rules:
            pattern = rule.pattern.upper()
            matched = False

            if rule.match_type == "contains":
                matched = pattern in desc_upper
            elif rule.match_type == "starts_with":
                matched = desc_upper.startswith(pattern)
            elif rule.match_type == "exact":
                matched = desc_upper == pattern
            elif rule.match_type == "regex":
                try:
                    matched = bool(re.search(rule.pattern, description, re.IGNORECASE))
                except re.error:
                    matched = False

            if matched:
                cat = self.categories_by_id.get(rule.category_id)
                cat_name = cat.name if cat else "Other"
                return rule.category_id, cat_name, 0.95, "custom_rule", rule.pattern

        # 1b. Check installment / EMI / Quick Cash / EPP patterns
        if not NON_INSTALLMENT_TRANSFER_REGEX.search(description) and INSTALLMENT_REGEX.search(description):
            inst_cat = self.categories_by_name.get("installments")
            if inst_cat:
                return inst_cat.id, inst_cat.name, 0.95, "default_rule", "INSTALLMENTS/EMI"

        # 2. Check default built-in merchant rules
        for keyword, target_category_name in DEFAULT_RULES:
            if keyword in desc_upper:
                cat = self.categories_by_name.get(target_category_name.lower())
                if cat:
                    return cat.id, cat.name, 0.85, "default_rule", keyword

        # 3. Fallback to "Other"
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

        # Update existing rule for this merchant pattern (avoids duplicate conflicting rules)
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
            priority=20,  # Higher than default
            is_active=True
        )
        self.db.add(new_rule)
        self.db.commit()
        self.db.refresh(new_rule)
        return new_rule
