"""
CardWise Phase 2 — Savings & Insights Financial Calculation Engine.

Design guarantees:
  1. Exact Decimal arithmetic (`Decimal` quantized to `0.01`, `ROUND_HALF_UP`)
     for every currency aggregation, delta, and savings estimate.
  2. Overlapping statement deduplication: identical rows imported across
     different `statement_id`s are excluded from spend totals and flagged.
  3. Accurate handling of credit card repayments (excluded from purchasing spend),
     merchant refunds/reversals (netted against purchases/merchants/categories),
     and bank fee/interest waivers (netted against fees/interest).
  4. Prevents double-counting both original financed purchases and EMI repayments.
  5. Strict separation of Net Purchasing Spend, EMI Principal Repayments,
     Interest Charges, Bank Fees, and Card Repayments.
  6. Distinguishes complete vs. incomplete months and defaults to comparable
     full-month periods plus exact same-day MTD pace comparison.
  7. Never fabricates savings; strictly prevents double-counting overlapping
     savings recommendations via exclusive transaction ID attribution.
  8. Attaches underlying transaction lists to every single insight.
"""

import calendar
import json
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from statistics import median
from typing import Any, Dict, List, Optional, Set, Tuple
try:
    from zoneinfo import ZoneInfo
    UAE_TZ = ZoneInfo("Asia/Dubai")
except Exception:
    UAE_TZ = timezone(timedelta(hours=4))

from sqlalchemy.orm import Session

from ..parsers.base import is_offsetting_contra_pair
from ..categorization.engine import (
    INSTALLMENT_REGEX,
    NON_INSTALLMENT_TRANSFER_REGEX,
    extract_merchant_pattern,
)
from ..models import (
    Category,
    CreditCard,
    InsightAlertDismissal,
    StatementImport,
    SubscriptionOverride,
    Transaction,
    TransactionClassification,
    UserCategoryBudget,
    UserSavingsPlan,
    UserSavingsTarget,
)

def uae_today() -> date:
    return datetime.now(UAE_TZ).date()
FINANCE_CHARGE_RE = re.compile(
    r"\b(interest|finance\s+charges?|profit\s+charges?|murabaha\s+(?:finance|profit)|takaful|credit\s+shield|"
    r"annual\s+(?:membership\s+)?fee|monthly\s+service\s+fee|late\s+(?:payment\s+)?fee|over\s*limit\s+fee|"
    r"processing\s+fee|cash\s+advance\s+fee|foreign\s+transaction\s+fee|overdraft\s+fee|"
    r"bank\s+fee|service\s+charge|installment\s+fee|penalty|vat\s+on)\b",
    re.IGNORECASE,
)

TWO_DP = Decimal("0.01")
ZERO = Decimal("0.00")

# --- Classification Regexes (reusing existing FINANCE_CHARGE_RE & INSTALLMENT_REGEX) ---

REPAYMENT_RE = re.compile(
    r"\b(payment\s+received|autopay|auto\s+pay|thank\s+you|online\s+payment|bill\s+payment|"
    r"card\s+payment|mobile\s+payment|cheque\s+payment|cash\s+deposit|inward\s+ipp|"
    r"direct\s+debit\s+payment|credit\s+card\s+payment|pymt|payment\s*-\s*thank|transfer\s+from)\b",
    re.IGNORECASE,
)

REFUND_OVERRIDE_RE = re.compile(
    r"\b(refund|reversal|reversed|return|cashback|dispute|chargeback|waiver|rebate|adjustment)\b",
    re.IGNORECASE,
)

EMI_CONVERSION_CREDIT_RE = re.compile(
    r"\b(epp\s+conversion|installment\s+conversion|instalment\s+conversion|emi\s+conversion|"
    r"smart\s+pay\s+credit|flexipay\s+credit|easy\s+payment\s+credit|ppp\s+conversion|"
    r"cip\s+conversion|converted\s+to\s+(?:emi|epp|installment|instalment))\b",
    re.IGNORECASE,
)

INTEREST_CHARGE_RE = re.compile(
    r"\b(interest|finance\s+charges?|profit\s+charges?|murabaha\s+(?:finance|profit)|revolving\s+charges?)\b",
    re.IGNORECASE,
)

CREDIT_SHIELD_RE = re.compile(
    r"\b(credit\s+shield|takaful|shield\s+plus|payment\s+protection|card\s+protection\s+insurance)\b",
    re.IGNORECASE,
)

LATE_FEE_RE = re.compile(
    r"\b(late\s+(?:payment\s+)?fee|over\s*limit\s+fee|overlimit|penalty|returned\s+cheque\s+fee)\b",
    re.IGNORECASE,
)

FX_FEE_RE = re.compile(
    r"\b(foreign\s+(?:currency|transaction)\s+fee|fx\s+fee|dcc\s+(?:fee|markup|trnx)|"
    r"stnd\s+proc\.\s*fee\s+for\s+dcc|cross\s+border\s+fee|international\s+fee)\b",
    re.IGNORECASE,
)

ANNUAL_FEE_RE = re.compile(
    r"\b(annual\s+(?:membership\s+)?fee|membership\s+fee|yearly\s+fee)\b",
    re.IGNORECASE,
)

ANNUAL_SERVICE_FEE_RE = re.compile(
    r"\b(annual\s+(?:membership\s+)?fee|monthly\s+service\s+fee|membership\s+fee|"
    r"card\s+replacement\s+fee|cash\s+advance\s+fee|processing\s+fee|installment\s+fee|"
    r"bank\s+fee|service\s+charge|statement\s+fee)\b",
    re.IGNORECASE,
)

CASHBACK_CREDIT_RE = re.compile(
    r"\b(cash\s*back|cashback\s+credit|reward\s+redemption|touchpoints\s+redemption|points\s+redemption)\b",
    re.IGNORECASE,
)

VAT_ON_FEE_RE = re.compile(r"\b(vat\s+on|value\s+added\s+tax|5%\s*vat|vat\s+charge)\b", re.IGNORECASE)

DISCRETIONARY_CATEGORIES = {
    "Food & Dining",
    "Shopping & Retail",
    "Entertainment & Leisure",
    "Personal Care & Fitness",
    "Travel & Lodging",
    "Subscriptions & Tech",
}

ESSENTIAL_CATEGORIES = {
    "Bills & Utilities",
    "School Fees",
    "Health & Medical",
    "Groceries",
    "Fuel",
    "Transportation & Gas",
    "Financial & Fees",
    "Installments",
}

ONE_TIME_CLASSIFICATION_LABELS = {
    "regular": "Regular expense",
    "one_time": "One-time purchase",
    "annual_insurance": "Annual insurance",
    "medical": "Medical",
    "education": "Education",
    "travel": "Travel",
    "business": "Business",
    "reimbursable": "Reimbursable",
}

EDUCATION_HINT_RE = re.compile(r"\b(school|tuition|university|college|academy|nursery|gems\s+education|taaleem)\b", re.IGNORECASE)
MEDICAL_HINT_RE = re.compile(r"\b(hospital|clinic|medical|dental|mediclinic|aster|cleveland|nmc|pharmacy|doctor)\b", re.IGNORECASE)
INSURANCE_HINT_RE = re.compile(r"\b(insurance|takaful|sukoon|oman\s+insurance|axa|gig\s+gulf|bupa|daman|allianz|policybazaar)\b", re.IGNORECASE)
TRAVEL_HINT_RE = re.compile(r"\b(emirates\s+air|etihad|flydubai|air\s+arabia|qatar\s+air|airline|booking\.com|expedia|airbnb|marriott|hilton|hotel|resort)\b", re.IGNORECASE)

INSTALLMENT_PROGRESS_RE = re.compile(
    r"(?:\(|\b)(\d{1,2})(?:st|nd|rd|th)?\s*(?:/|of)\s*(\d{1,2})(?:\)|\b)",
    re.IGNORECASE,
)
INSTALLMENT_TENURE_RE = re.compile(r"\b(\d{1,2})\s*M(?:\s*@\s*(\d+(?:\.\d+)?%))?", re.IGNORECASE)

# High-frequency everyday categories excluded from auto subscription detection unless explicitly confirmed
NON_SUBSCRIPTION_CATEGORIES = {
    "groceries",
    "fuel",
    "transportation & gas",
    "food & dining",
    "dining",
    "travel & lodging",
    "shopping",
    "shopping & retail",
    "payment & refund",
    "financial & fees",
    "installments",
}

SUBSCRIPTION_MERCHANT_HINTS = re.compile(
    r"\b(netflix|spotify|apple\.com|icloud|amazon\s+prime|prime\s+video|youtube|google\s+one|"
    r"disney|osn|shahid|starzplay|anghami|etisalat|e&|du\s+telecom|du\s+home|virgin\s+mobile|"
    r"fitness\s+first|gymnation|fitness|chatgpt|openai|claude|anthropic|microsoft\s*365|adobe|"
    r"dropbox|notion|linkedin|canva|audible|kindle|careem\s+plus|talabat\s+pro|deliveroo\s+plus|"
    r"smashi|bein|tod\s+tv|playstation|xbox|nintendo|nordvpn|expressvpn|1password|icloud\+)\b",
    re.IGNORECASE,
)


def D(val: Any) -> Decimal:
    """Convert numeric input to exact Decimal quantized to 2 decimal places."""
    if val is None:
        return ZERO
    if isinstance(val, Decimal):
        return val.quantize(TWO_DP, rounding=ROUND_HALF_UP)
    return Decimal(str(val)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def q2(val: Decimal) -> Decimal:
    return val.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def money_float(val: Decimal) -> float:
    return float(q2(val))


def pct_change(current: Decimal, previous: Decimal) -> Optional[float]:
    if previous <= ZERO:
        return None if current > ZERO else 0.0
    delta = ((current - previous) / previous) * Decimal("100")
    return float(delta.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def parse_month_key(mk: str) -> Tuple[int, int]:
    y, m = mk.split("-")
    return int(y), int(m)


def add_months(y: int, m: int, delta: int) -> Tuple[int, int]:
    total = (y * 12 + (m - 1)) + delta
    ny, nm0 = divmod(total, 12)
    return ny, nm0 + 1


def format_month_label(mk: str) -> str:
    y, m = parse_month_key(mk)
    return date(y, m, 1).strftime("%b %Y")


def normalize_merchant_key(description: str) -> str:
    """Deterministic, location-agnostic uppercase merchant key reusing CategorizationEngine logic."""
    raw = re.sub(
        r"\b(refund|reversal|reversed|return|chargeback|dispute|credit\s+adjustment)\b",
        " ",
        description or "",
        flags=re.IGNORECASE,
    )
    pat = extract_merchant_pattern(raw)
    cleaned = re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9\s&+.]", " ", pat.upper())).strip()
    return cleaned[:80] if cleaned else "UNKNOWN MERCHANT"


def normalize_plan_key(description: str) -> str:
    """Normalize an EMI description so installment (3/12) and (4/12) group into one plan."""
    text = (description or "").upper()
    text = INSTALLMENT_PROGRESS_RE.sub("", text)
    text = re.sub(r"\b(PENDING\s+INSTALLMENTS?\s*[-:]?\s*\d+)\b", "", text)
    text = re.sub(r"\b\d{2}[/-]\d{2}[/-]\d{2,4}\b", "", text)
    text = re.sub(r"\b(CIP|EPP|EMI|PPP)\s+\d{5,}\b", r"\1", text)
    text = re.sub(r"[^A-Z0-9\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:80] or "INSTALLMENT PLAN"


def extract_emi_progress(description: str) -> Optional[Dict[str, Any]]:
    text = description or ""
    m = INSTALLMENT_PROGRESS_RE.search(text)
    if m:
        cur = int(m.group(1))
        tot = int(m.group(2))
        if 0 < cur <= tot <= 60 and tot > 1:
            return {"current": cur, "total": tot, "label": f"{cur}/{tot}"}
    tm = INSTALLMENT_TENURE_RE.search(text)
    if tm and is_emi_description(text):
        months = int(tm.group(1))
        if 2 <= months <= 60:
            rate = f" @ {tm.group(2)}" if tm.group(2) else ""
            return {"current": None, "total": months, "label": f"{months}M{rate}"}
    return None


def is_emi_description(description: str) -> bool:
    if not description:
        return False
    if NON_INSTALLMENT_TRANSFER_REGEX.search(description):
        return False
    return bool(INSTALLMENT_REGEX.search(description))


def classify_fee_subtype(description: str) -> str:
    """Classify a finance charge / bank fee into an exact reporting bucket."""
    text = description or ""
    if VAT_ON_FEE_RE.search(text):
        return "vat_on_fees"
    if CREDIT_SHIELD_RE.search(text):
        return "credit_shield"
    if LATE_FEE_RE.search(text):
        return "late_penalty_fee"
    if FX_FEE_RE.search(text):
        return "fx_dcc_fee"
    if INTEREST_CHARGE_RE.search(text):
        return "interest_finance"
    if ANNUAL_FEE_RE.search(text):
        return "annual_fee"
    if ANNUAL_SERVICE_FEE_RE.search(text):
        return "service_fee"
    return "other_fee"


FEE_SUBTYPE_LABELS = {
    "interest_finance": "Interest",
    "annual_fee": "Annual fees",
    "service_fee": "Service fees",
    "late_penalty_fee": "Late & overlimit fees",
    "credit_shield": "Insurance (Credit Shield / Takaful)",
    "vat_on_fees": "VAT",
    "fx_dcc_fee": "Foreign currency charges",
    "other_fee": "Other charges",
    "annual_service_fee": "Service fees",
}


def suggest_irregular_classification(description: str, category_name: str, amount: Decimal) -> Optional[str]:
    """Suggest a non-binding classification for potentially irregular large payments without changing user data."""
    desc = description or ""
    cat_low = (category_name or "").lower()
    if EDUCATION_HINT_RE.search(desc) or "school" in cat_low or "education" in cat_low:
        return "education"
    if MEDICAL_HINT_RE.search(desc) or "health" in cat_low or "medical" in cat_low:
        return "medical"
    if INSURANCE_HINT_RE.search(desc):
        return "annual_insurance"
    if TRAVEL_HINT_RE.search(desc) or "travel" in cat_low:
        return "travel"
    if amount >= Decimal("1000.00"):
        return "one_time"
    return None


@dataclass
class ClassifiedTx:
    id: int
    card_id: int
    card_name: str
    card_bank: str
    card_last4: str
    date: date
    month: str
    description: str
    merchant_key: str
    amount: Decimal
    transaction_type: str  # debit | credit
    category_id: Optional[int]
    category_name: str
    category_color: str
    statement_id: Optional[int]
    bucket: str  # purchase | emi_principal | interest | fee | repayment | merchant_refund | cashback_credit | fee_reversal | emi_conversion_credit | financed_original_purchase | overlap_duplicate
    fee_subtype: Optional[str] = None
    emi_progress: Optional[Dict[str, Any]] = None
    user_classification: Optional[str] = None
    exclude_from_recurring: bool = False
    suggested_classification: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "card_id": self.card_id,
            "card_name": self.card_name,
            "card_bank": self.card_bank,
            "card_last4": self.card_last4,
            "date": self.date.isoformat(),
            "description": self.description,
            "merchant_key": self.merchant_key,
            "amount": money_float(self.amount),
            "transaction_type": self.transaction_type,
            "category_name": self.category_name,
            "category_color": self.category_color,
            "statement_id": self.statement_id,
            "bucket": self.bucket,
            "fee_subtype": self.fee_subtype,
            "user_classification": self.user_classification,
            "exclude_from_recurring": self.exclude_from_recurring,
            "suggested_classification": self.suggested_classification,
        }


def _classify_initial_bucket(tx: Transaction, cat_name: str) -> Tuple[str, Optional[str], Optional[Dict[str, Any]]]:
    desc = tx.description or ""
    cat_low = (cat_name or "").lower()
    tx_type = (tx.transaction_type or "debit").lower()

    if tx_type == "credit":
        if EMI_CONVERSION_CREDIT_RE.search(desc):
            return "emi_conversion_credit", None, None
        if CASHBACK_CREDIT_RE.search(desc):
            return "cashback_credit", None, None
        if REPAYMENT_RE.search(desc) and not REFUND_OVERRIDE_RE.search(desc):
            return "repayment", None, None
        if FINANCE_CHARGE_RE.search(desc) or (
            REFUND_OVERRIDE_RE.search(desc)
            and any(k in desc.upper() for k in ("FEE", "INTEREST", "SHIELD", "FINANCE", "VAT"))
        ):
            return "fee_reversal", classify_fee_subtype(desc), None
        return "merchant_refund", None, None

    # Debit classification
    # 1. Explicit bank fees / interest / VAT (NEVER match "School Fees" as a bank fee!)
    is_fee_cat = (
        ("financial" in cat_low)
        or (cat_low in {"fees", "bank fees", "finance charges", "financial & fees", "interest & fees"})
    ) and ("school" not in cat_low)
    is_fee_desc = bool(FINANCE_CHARGE_RE.search(desc)) or bool(FX_FEE_RE.search(desc))
    if is_fee_cat or is_fee_desc:
        # Careful: "INSTALLMENT PROCESSING FEE" or "VAT ON INSTALLMENT" belongs in fees, NOT principal!
        subtype = classify_fee_subtype(desc)
        if subtype == "interest_finance":
            return "interest", subtype, None
        return "fee", subtype, None

    # 2. EMI / Installment principal
    if is_emi_description(desc) or cat_low == "installments":
        return "emi_principal", None, extract_emi_progress(desc)

    # 3. Regular purchasing spend
    return "purchase", None, None


class SavingsInsightsEngine:
    """Computes all 12 Phase 2 Savings & Insights sections for a single authenticated user."""

    def __init__(
        self,
        db: Session,
        user_id: int,
        card_id: Optional[int] = None,
        as_of_date: Optional[date] = None,
    ):
        self.db = db
        self.user_id = user_id
        self.card_id = card_id
        self.as_of_date = as_of_date or uae_today()

        # Load tenant-scoped cards, categories, budgets, imports, overrides, target, classifications, dismissals, plan
        card_q = db.query(CreditCard).filter(CreditCard.user_id == user_id)
        if card_id:
            card_q = card_q.filter(CreditCard.id == card_id)
        self.cards: Dict[int, CreditCard] = {c.id: c for c in card_q.all()}

        cats = db.query(Category).all()
        self.categories: Dict[int, Category] = {c.id: c for c in cats}

        self.user_budgets: Dict[str, Decimal] = {}
        self.user_budget_cat_ids: Dict[str, int] = {}
        for b in db.query(UserCategoryBudget).filter(UserCategoryBudget.user_id == user_id).all():
            cat = self.categories.get(b.category_id)
            if cat and b.monthly_budget and b.monthly_budget > 0:
                self.user_budgets[cat.name] = D(b.monthly_budget)
                self.user_budget_cat_ids[cat.name] = cat.id

        stmt_q = db.query(StatementImport).filter(StatementImport.user_id == user_id)
        if card_id:
            stmt_q = stmt_q.filter(StatementImport.card_id == card_id)
        self.statement_imports: List[StatementImport] = stmt_q.all()

        self.sub_overrides: Dict[str, SubscriptionOverride] = {
            o.merchant_key: o
            for o in db.query(SubscriptionOverride)
            .filter(SubscriptionOverride.user_id == user_id)
            .all()
        }

        self.tx_classifications: Dict[int, TransactionClassification] = {
            tc.transaction_id: tc
            for tc in db.query(TransactionClassification)
            .filter(TransactionClassification.user_id == user_id)
            .all()
        }

        self.dismissed_alerts: Dict[str, InsightAlertDismissal] = {
            d.alert_key: d
            for d in db.query(InsightAlertDismissal)
            .filter(InsightAlertDismissal.user_id == user_id)
            .all()
        }

        self.savings_target: Optional[UserSavingsTarget] = (
            db.query(UserSavingsTarget)
            .filter(UserSavingsTarget.user_id == user_id)
            .first()
        )

        self.savings_plan_row: Optional[UserSavingsPlan] = (
            db.query(UserSavingsPlan)
            .filter(UserSavingsPlan.user_id == user_id)
            .first()
        )

        # Load tenant-scoped transactions
        tx_q = db.query(Transaction).filter(Transaction.user_id == user_id)
        if card_id:
            tx_q = tx_q.filter(Transaction.card_id == card_id)
        raw_txs = tx_q.order_by(Transaction.date.asc(), Transaction.id.asc()).all()

        self.all_txs: List[ClassifiedTx] = []
        self.overlap_duplicates: List[Dict[str, Any]] = []
        self.financed_excluded_txs: List[ClassifiedTx] = []
        self._prepare_transactions(raw_txs)

    def _prepare_transactions(self, raw_txs: List[Transaction]) -> None:
        classified: List[ClassifiedTx] = []
        for tx in raw_txs:
            card = self.cards.get(tx.card_id)
            cat = self.categories.get(tx.category_id) if tx.category_id else None
            cat_name = cat.name if cat else "Other"
            cat_color = (cat.color if cat and cat.color else "#64748b")
            bucket, fee_subtype, emi_prog = _classify_initial_bucket(tx, cat_name)
            tc = self.tx_classifications.get(tx.id)
            amt_dec = D(abs(tx.amount or 0))
            sug_cls = (
                suggest_irregular_classification(tx.description or "", cat_name, amt_dec)
                if bucket == "purchase"
                else None
            )
            classified.append(
                ClassifiedTx(
                    id=tx.id,
                    card_id=tx.card_id,
                    card_name=card.name if card else "Card",
                    card_bank=card.bank if card else "",
                    card_last4=card.last4 if card else "0000",
                    date=tx.date,
                    month=month_key(tx.date),
                    description=tx.description or "",
                    merchant_key=normalize_merchant_key(tx.description or ""),
                    amount=amt_dec,
                    transaction_type=(tx.transaction_type or "debit").lower(),
                    category_id=tx.category_id,
                    category_name=cat_name,
                    category_color=cat_color,
                    statement_id=tx.statement_id,
                    bucket=bucket,
                    fee_subtype=fee_subtype,
                    emi_progress=emi_prog,
                    user_classification=tc.classification if tc else None,
                    exclude_from_recurring=bool(tc.exclude_from_recurring) if tc else False,
                    suggested_classification=sug_cls,
                )
            )

        # Pass 1: Overlapping statement import deduplication
        # Same (card_id, date, transaction_type, amount, merchant_key) across DIFFERENT statement_ids
        seen_by_sig: Dict[Tuple, ClassifiedTx] = {}
        active: List[ClassifiedTx] = []
        for item in classified:
            sig = (item.card_id, item.date, item.transaction_type, item.amount, item.merchant_key)
            prior = seen_by_sig.get(sig)
            if (
                prior is not None
                and item.statement_id is not None
                and prior.statement_id is not None
                and item.statement_id != prior.statement_id
            ):
                item.bucket = "overlap_duplicate"
                self.overlap_duplicates.append(
                    {
                        "group_key": f"overlap_{item.card_id}_{item.date.isoformat()}_{item.amount}_{item.merchant_key}",
                        "reason": "overlapping_statement_import",
                        "confidence": "high",
                        "excluded_from_totals": True,
                        "merchant": item.merchant_key,
                        "amount": money_float(item.amount),
                        "explanation": (
                            f"Identical charge from {item.merchant_key} (AED {item.amount}) appeared in "
                            f"multiple imported statements (#{prior.statement_id} and #{item.statement_id}). "
                            "Automatically excluded from spending totals to avoid double-counting."
                        ),
                        "transactions": [prior.to_dict(), item.to_dict()],
                    }
                )
                continue
            if prior is None:
                seen_by_sig[sig] = item
            active.append(item)

        # Pass 1.5: Exclude consecutive same-card, same-date, equal-amount opposite-direction contra pairs
        # (e.g., Ajman Bank 'SPECIAL DEPOSIT ACCOUNT PROFIT AND BONUS Cr' + 'MURABAHA FINANCE PAYMENT DUE Dr')
        by_card_active: Dict[int, List[ClassifiedTx]] = defaultdict(list)
        for item in active:
            by_card_active[item.card_id].append(item)
        contra_ids: Set[int] = set()
        for clist in by_card_active.values():
            i_c = 0
            while i_c + 1 < len(clist):
                a_tx = clist[i_c]
                b_tx = clist[i_c + 1]
                if is_offsetting_contra_pair(
                    a_tx.date,
                    a_tx.transaction_type,
                    float(a_tx.amount),
                    a_tx.description,
                    b_tx.date,
                    b_tx.transaction_type,
                    float(b_tx.amount),
                    b_tx.description,
                ):
                    contra_ids.add(a_tx.id)
                    contra_ids.add(b_tx.id)
                    i_c += 2
                    continue
                i_c += 1
        if contra_ids:
            active = [item for item in active if item.id not in contra_ids]

        # Pass 2: Prevent counting BOTH original financed purchase AND EMI repayments
        # 2a. Explicit EMI conversion credits paired with same-card/same-amount purchase within 30 days
        emi_credits = [t for t in active if t.bucket == "emi_conversion_credit"]
        paired_purchase_ids: Set[int] = set()
        for cr in emi_credits:
            for p in active:
                if (
                    p.bucket == "purchase"
                    and p.id not in paired_purchase_ids
                    and p.card_id == cr.card_id
                    and p.amount == cr.amount
                    and abs((cr.date - p.date).days) <= 35
                ):
                    p.bucket = "financed_original_purchase"
                    paired_purchase_ids.add(p.id)
                    self.financed_excluded_txs.append(p)
                    break

        # 2b. Implicit financed purchase matching EMI plan total principal (monthly * total_n) within 45 days before EMI #1
        emi_txs = [t for t in active if t.bucket == "emi_principal"]
        plan_first: Dict[Tuple[int, str], ClassifiedTx] = {}
        for e in emi_txs:
            pk = (e.card_id, normalize_plan_key(e.description))
            if pk not in plan_first or e.date < plan_first[pk].date:
                plan_first[pk] = e

        for (cid, plan_k), first_emi in plan_first.items():
            prog = first_emi.emi_progress
            if not prog or not prog.get("total"):
                continue
            expected_principal = q2(first_emi.amount * Decimal(str(prog["total"])))
            if expected_principal < Decimal("300.00"):
                continue
            # Estimate start date of installment #1
            cur_idx = prog.get("current") or 1
            est_start = first_emi.date - timedelta(days=30 * (cur_idx - 1))
            plan_tokens = {w for w in plan_k.split() if len(w) >= 4 and w not in {"PLAN", "EASY", "PAYMENT", "INSTALLMENT", "SMART", "PERSONAL", "LOAN", "CREDIT", "CARD"}}
            for p in active:
                if p.bucket != "purchase" or p.card_id != cid:
                    continue
                if abs((est_start - p.date).days) > 45:
                    continue
                tolerance = expected_principal * Decimal("0.02")
                if abs(p.amount - expected_principal) <= tolerance:
                    p_tokens = {w for w in p.merchant_key.split() if len(w) >= 4}
                    # Match if exact principal or overlapping merchant keyword
                    if p.amount == expected_principal or (plan_tokens & p_tokens):
                        p.bucket = "financed_original_purchase"
                        self.financed_excluded_txs.append(p)
                        break

        self.all_txs = active

    # --- Month Completeness & Aggregation ---

    def _compute_monthly_ledger(self) -> Dict[str, Dict[str, Any]]:
        """Aggregate exact Decimal metrics per YYYY-MM calendar month."""
        by_month: Dict[str, List[ClassifiedTx]] = defaultdict(list)
        for tx in self.all_txs:
            by_month[tx.month].append(tx)

        if not by_month:
            return {}

        sorted_months = sorted(by_month.keys())
        latest_month = sorted_months[-1]
        today_mk = month_key(self.as_of_date)

        # Statement coverage max date per month
        stmt_end_by_month: Dict[str, date] = {}
        for imp in self.statement_imports:
            if imp.date_range_end:
                mk = month_key(imp.date_range_end)
                if mk not in stmt_end_by_month or imp.date_range_end > stmt_end_by_month[mk]:
                    stmt_end_by_month[mk] = imp.date_range_end

        ledger: Dict[str, Dict[str, Any]] = {}
        for mk in sorted_months:
            y, m = parse_month_key(mk)
            last_day = calendar.monthrange(y, m)[1]
            txs = by_month[mk]
            max_tx_date = max(t.date for t in txs)
            min_tx_date = min(t.date for t in txs)

            # Determine completeness
            is_current_ongoing = (mk == today_mk) and (self.as_of_date.day < last_day)
            is_future_partial = mk > today_mk
            stmt_end = stmt_end_by_month.get(mk)
            effective_end_day = max(max_tx_date.day, stmt_end.day if stmt_end else 0)

            if is_current_ongoing or is_future_partial:
                is_complete = False
                completeness_reason = f"In progress (day 1–{min(self.as_of_date.day, last_day)} of {last_day})"
                days_covered = min(self.as_of_date.day, last_day)
            elif mk == latest_month and effective_end_day < 25:
                is_complete = False
                completeness_reason = f"Partial statement coverage (latest activity {max_tx_date.isoformat()})"
                days_covered = effective_end_day
            else:
                is_complete = True
                completeness_reason = "Complete calendar month"
                days_covered = last_day

            gross_purchases = ZERO
            merchant_refunds = ZERO
            cashback_credits = ZERO
            emi_repayments = ZERO
            gross_interest = ZERO
            gross_fees = ZERO
            insurance_charges = ZERO
            vat_charges = ZERO
            interest_reversals = ZERO
            fee_reversals = ZERO
            card_repayments = ZERO
            purchase_txs: List[ClassifiedTx] = []
            refund_txs: List[ClassifiedTx] = []
            cashback_txs: List[ClassifiedTx] = []
            emi_txs: List[ClassifiedTx] = []
            fee_interest_txs: List[ClassifiedTx] = []
            repayment_txs: List[ClassifiedTx] = []
            card_ids_present: Set[int] = set()

            for t in txs:
                card_ids_present.add(t.card_id)
                if t.bucket == "purchase":
                    gross_purchases += t.amount
                    purchase_txs.append(t)
                elif t.bucket == "merchant_refund":
                    merchant_refunds += t.amount
                    refund_txs.append(t)
                elif t.bucket == "cashback_credit":
                    cashback_credits += t.amount
                    cashback_txs.append(t)
                elif t.bucket == "emi_principal":
                    emi_repayments += t.amount
                    emi_txs.append(t)
                elif t.bucket == "interest":
                    gross_interest += t.amount
                    fee_interest_txs.append(t)
                elif t.bucket == "fee":
                    gross_fees += t.amount
                    if t.fee_subtype == "credit_shield":
                        insurance_charges += t.amount
                    elif t.fee_subtype == "vat_on_fees":
                        vat_charges += t.amount
                    fee_interest_txs.append(t)
                elif t.bucket == "fee_reversal":
                    if t.fee_subtype == "interest_finance":
                        interest_reversals += t.amount
                    else:
                        fee_reversals += t.amount
                    fee_interest_txs.append(t)
                elif t.bucket == "repayment":
                    card_repayments += t.amount
                    repayment_txs.append(t)

            net_purchases = max(ZERO, q2(gross_purchases - merchant_refunds))
            net_interest = max(ZERO, q2(gross_interest - interest_reversals))
            net_fees = max(ZERO, q2(gross_fees - fee_reversals))
            interest_and_fees = q2(net_interest + net_fees)
            total_outflow = q2(net_purchases + emi_repayments + interest_and_fees)
            total_reversals = q2(interest_reversals + fee_reversals)

            missing_card_ids = sorted(cid for cid in self.cards.keys() if cid not in card_ids_present)
            missing_card_names = [
                f"{self.cards[cid].bank} {self.cards[cid].name} (*{self.cards[cid].last4})".strip()
                for cid in missing_card_ids
            ]

            ledger[mk] = {
                "month": mk,
                "label": format_month_label(mk),
                "is_complete": is_complete,
                "completeness_reason": completeness_reason,
                "days_covered": days_covered,
                "days_in_month": last_day,
                "min_date": min_tx_date.isoformat(),
                "max_date": max_tx_date.isoformat(),
                "reporting_date_range": f"{min_tx_date.strftime('%d %b')} – {max_tx_date.strftime('%d %b %Y')}",
                "card_ids_present": card_ids_present,
                "cards_count": len(card_ids_present),
                "total_user_cards_count": len(self.cards),
                "missing_card_ids": missing_card_ids,
                "missing_card_names": missing_card_names,
                "gross_purchases": q2(gross_purchases),
                "merchant_refunds": q2(merchant_refunds),
                "cashback_credits": q2(cashback_credits),
                "net_purchases": net_purchases,
                "emi_repayments": q2(emi_repayments),
                "interest": net_interest,
                "bank_fees": net_fees,
                "insurance_charges": q2(insurance_charges),
                "vat_charges": q2(vat_charges),
                "reversals": total_reversals,
                "interest_and_fees": interest_and_fees,
                "total_outflow": total_outflow,
                "total_net_card_charges": total_outflow,
                "card_repayments": q2(card_repayments),
                "transaction_count": len(purchase_txs) + len(refund_txs) + len(emi_txs) + len(fee_interest_txs),
                "_txs": txs,
                "_purchase_and_refund_txs": purchase_txs + refund_txs,
                "_cashback_txs": cashback_txs,
                "_emi_txs": emi_txs,
                "_fee_interest_txs": fee_interest_txs,
                "_repayment_txs": repayment_txs,
            }
        return ledger

    def _serialize_month_row(self, row: Dict[str, Any], include_txs: bool = False) -> Dict[str, Any]:
        out = {
            "month": row["month"],
            "label": row["label"],
            "is_complete": row["is_complete"],
            "completeness_reason": row["completeness_reason"],
            "days_covered": row["days_covered"],
            "days_in_month": row["days_in_month"],
            "min_date": row["min_date"],
            "max_date": row["max_date"],
            "reporting_date_range": row["reporting_date_range"],
            "cards_count": row["cards_count"],
            "total_user_cards_count": row["total_user_cards_count"],
            "missing_card_names": row["missing_card_names"],
            "gross_purchases": money_float(row["gross_purchases"]),
            "merchant_refunds": money_float(row["merchant_refunds"]),
            "cashback_credits": money_float(row["cashback_credits"]),
            "net_purchases": money_float(row["net_purchases"]),
            "emi_repayments": money_float(row["emi_repayments"]),
            "interest": money_float(row["interest"]),
            "bank_fees": money_float(row["bank_fees"]),
            "insurance_charges": money_float(row["insurance_charges"]),
            "vat_charges": money_float(row["vat_charges"]),
            "reversals": money_float(row["reversals"]),
            "interest_and_fees": money_float(row["interest_and_fees"]),
            "total_outflow": money_float(row["total_outflow"]),
            "total_net_card_charges": money_float(row["total_net_card_charges"]),
            "card_repayments": money_float(row["card_repayments"]),
            "transaction_count": row["transaction_count"],
        }
        if include_txs:
            out["transactions"] = [t.to_dict() for t in row["_txs"]]
        return out

    def _select_comparable_months(
        self,
        ledger: Dict[str, Dict[str, Any]],
        requested_month: Optional[str] = None,
    ) -> Tuple[Optional[str], Optional[str], Optional[str], bool, str]:
        """
        Choose comparable (current_mk, previous_mk, incomplete_current_mk, is_comparable, note).
        Defaults to the latest 2 COMPLETE months so an incomplete month is never unfairly
        compared against a full 30-day month.
        """
        if not ledger:
            return None, None, None, False, "No statement transactions available yet."

        sorted_months = sorted(ledger.keys())
        latest_mk = sorted_months[-1]
        incomplete_mk = latest_mk if not ledger[latest_mk]["is_complete"] else None

        if requested_month and requested_month in ledger:
            cur_mk = requested_month
            y, m = parse_month_key(cur_mk)
            py, pm = add_months(y, m, -1)
            prev_candidate = f"{py:04d}-{pm:02d}"
            prev_mk = prev_candidate if prev_candidate in ledger else None
            if prev_mk:
                both_complete = ledger[cur_mk]["is_complete"] and ledger[prev_mk]["is_complete"]
                note = (
                    f"Comparing {format_month_label(cur_mk)} vs {format_month_label(prev_mk)}."
                    if both_complete
                    else f"Warning: {format_month_label(cur_mk)} is incomplete ({ledger[cur_mk]['completeness_reason']}); compare cautiously against {format_month_label(prev_mk)}."
                )
                return cur_mk, prev_mk, incomplete_mk, both_complete, note
            return cur_mk, None, incomplete_mk, False, f"Showing {format_month_label(cur_mk)} (no prior month imported for comparison)."

        complete_months = [mk for mk in sorted_months if ledger[mk]["is_complete"]]
        if len(complete_months) >= 2:
            cur_mk = complete_months[-1]
            prev_mk = complete_months[-2]
            note = f"Comparing latest two complete months: {format_month_label(cur_mk)} vs {format_month_label(prev_mk)}."
            if incomplete_mk:
                note += f" {format_month_label(incomplete_mk)} is still in progress and shown separately as MTD pace."
            return cur_mk, prev_mk, incomplete_mk, True, note

        if len(complete_months) == 1:
            cur_mk = complete_months[0]
            return (
                cur_mk,
                None,
                incomplete_mk,
                False,
                f"Only one complete month ({format_month_label(cur_mk)}) available so far.",
            )

        # Only incomplete month(s) exist
        cur_mk = sorted_months[-1]
        prev_mk = sorted_months[-2] if len(sorted_months) >= 2 else None
        return (
            cur_mk,
            prev_mk,
            incomplete_mk,
            False,
            f"{format_month_label(cur_mk)} is incomplete ({ledger[cur_mk]['completeness_reason']}). Upload another full month for apples-to-apples comparison.",
        )

    def _compute_mtd_pace(self, ledger: Dict[str, Dict[str, Any]], incomplete_mk: Optional[str]) -> Optional[Dict[str, Any]]:
        """Compare Day 1..N of an incomplete month against exact same Day 1..N of prior month."""
        if not incomplete_mk or incomplete_mk not in ledger:
            return None
        cur = ledger[incomplete_mk]
        day_cutoff = cur["days_covered"]
        y, m = parse_month_key(incomplete_mk)
        py, pm = add_months(y, m, -1)
        prev_mk = f"{py:04d}-{pm:02d}"
        if prev_mk not in ledger:
            return None

        prev_txs = [t for t in ledger[prev_mk]["_txs"] if t.date.day <= day_cutoff]
        prev_gross = sum((t.amount for t in prev_txs if t.bucket == "purchase"), ZERO)
        prev_ref = sum((t.amount for t in prev_txs if t.bucket == "merchant_refund"), ZERO)
        prev_net = max(ZERO, q2(prev_gross - prev_ref))

        cur_net = cur["net_purchases"]
        delta = q2(cur_net - prev_net)
        return {
            "current_month": incomplete_mk,
            "current_label": cur["label"],
            "previous_month": prev_mk,
            "previous_label": format_month_label(prev_mk),
            "day_cutoff": day_cutoff,
            "window_label": f"Day 1–{day_cutoff} comparison",
            "current_net_purchases": money_float(cur_net),
            "previous_same_period_net_purchases": money_float(prev_net),
            "delta_aed": money_float(delta),
            "delta_pct": pct_change(cur_net, prev_net),
            "is_complete": False,
        }

    # --- Section 2: Category-Level Spending Changes ---

    def _compute_category_changes(
        self,
        ledger: Dict[str, Dict[str, Any]],
        cur_mk: Optional[str],
        prev_mk: Optional[str],
    ) -> List[Dict[str, Any]]:
        if not cur_mk or cur_mk not in ledger:
            return []

        def _agg_cats(mk: Optional[str]) -> Tuple[Dict[str, Decimal], Dict[str, str], Dict[str, List[ClassifiedTx]]]:
            totals: Dict[str, Decimal] = defaultdict(lambda: ZERO)
            colors: Dict[str, str] = {}
            tx_map: Dict[str, List[ClassifiedTx]] = defaultdict(list)
            if not mk or mk not in ledger:
                return totals, colors, tx_map
            for t in ledger[mk]["_purchase_and_refund_txs"]:
                colors[t.category_name] = t.category_color
                tx_map[t.category_name].append(t)
                if t.bucket == "purchase":
                    totals[t.category_name] = q2(totals[t.category_name] + t.amount)
                elif t.bucket == "merchant_refund":
                    totals[t.category_name] = q2(totals[t.category_name] - t.amount)
            # Floor net category spend at 0.00 if refund exceeded spend in that month
            for k in list(totals.keys()):
                if totals[k] < ZERO:
                    totals[k] = ZERO
            return totals, colors, tx_map

        cur_tot, cur_col, cur_txs = _agg_cats(cur_mk)
        prev_tot, prev_col, prev_txs = _agg_cats(prev_mk)

        all_cats = set(cur_tot.keys()) | set(prev_tot.keys())
        rows = []
        for cat in all_cats:
            c_amt = cur_tot.get(cat, ZERO)
            p_amt = prev_tot.get(cat, ZERO)
            delta = q2(c_amt - p_amt)
            dpct = pct_change(c_amt, p_amt)
            if p_amt == ZERO and c_amt > ZERO:
                direction = "new"
            elif delta > Decimal("1.00"):
                direction = "up"
            elif delta < Decimal("-1.00"):
                direction = "down"
            else:
                direction = "flat"

            rows.append(
                {
                    "category_name": cat,
                    "color": cur_col.get(cat) or prev_col.get(cat) or "#6366f1",
                    "current_amount": money_float(c_amt),
                    "previous_amount": money_float(p_amt),
                    "delta_amount": money_float(delta),
                    "delta_pct": dpct,
                    "direction": direction,
                    "monthly_budget": money_float(self.user_budgets[cat]) if cat in self.user_budgets else None,
                    "transaction_count": len(cur_txs.get(cat, [])),
                    "transactions": [t.to_dict() for t in cur_txs.get(cat, [])],
                    "previous_transactions": [t.to_dict() for t in prev_txs.get(cat, [])],
                }
            )

        rows.sort(key=lambda r: (abs(r["delta_amount"]), r["current_amount"]), reverse=True)
        return rows

    # --- Section 3: Top 10 Merchants ---

    def _compute_top_merchants(
        self,
        ledger: Dict[str, Dict[str, Any]],
        months_window: int,
    ) -> List[Dict[str, Any]]:
        sorted_months = sorted(ledger.keys())
        window_months = set(sorted_months[-months_window:]) if sorted_months else set()

        by_merchant: Dict[str, Dict[str, Any]] = {}
        for tx in self.all_txs:
            if tx.month not in window_months:
                continue
            if tx.bucket not in {"purchase", "merchant_refund"}:
                continue
            mk = tx.merchant_key
            entry = by_merchant.setdefault(
                mk,
                {
                    "merchant": mk,
                    "display_name": tx.description,
                    "gross": ZERO,
                    "refunds": ZERO,
                    "txs": [],
                    "categories": defaultdict(int),
                },
            )
            entry["txs"].append(tx)
            entry["categories"][tx.category_name] += 1
            if tx.bucket == "purchase":
                entry["gross"] = q2(entry["gross"] + tx.amount)
            else:
                entry["refunds"] = q2(entry["refunds"] + tx.amount)

        ranked = []
        total_net_all = ZERO
        for entry in by_merchant.values():
            net = max(ZERO, q2(entry["gross"] - entry["refunds"]))
            if net <= ZERO:
                continue
            total_net_all = q2(total_net_all + net)
            top_cat = max(entry["categories"].items(), key=lambda kv: kv[1])[0]
            purchase_cnt = sum(1 for t in entry["txs"] if t.bucket == "purchase")
            avg_ticket = q2(net / Decimal(str(max(1, purchase_cnt))))
            ranked.append(
                {
                    "merchant": entry["merchant"],
                    "category": top_cat,
                    "gross_spend": money_float(entry["gross"]),
                    "refunds": money_float(entry["refunds"]),
                    "net_spend": money_float(net),
                    "_net_dec": net,
                    "transaction_count": len(entry["txs"]),
                    "avg_ticket": money_float(avg_ticket),
                    "last_date": max(t.date for t in entry["txs"]).isoformat(),
                    "transactions": [t.to_dict() for t in sorted(entry["txs"], key=lambda x: x.date, reverse=True)],
                }
            )

        ranked.sort(key=lambda x: x["_net_dec"], reverse=True)
        top10 = ranked[:10]
        for item in top10:
            share = (item["_net_dec"] / total_net_all * Decimal("100")) if total_net_all > ZERO else ZERO
            item["share_pct"] = float(share.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
            del item["_net_dec"]
        return top10

    # --- Section 4: Spending Trends (3, 6, 12 Months) with Statement Coverage Metadata ---

    def _compute_trends(self, ledger: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        sorted_months = sorted(ledger.keys())
        all_rows = [self._serialize_month_row(ledger[mk], include_txs=False) for mk in sorted_months]

        def _coverage_meta(rows: List[Dict[str, Any]], requested: int) -> Dict[str, Any]:
            avail = len(rows)
            complete_rows = [r for r in rows if r["is_complete"]]
            incomplete_labels = [r["label"] for r in rows if not r["is_complete"]]
            date_span = f"{rows[0]['label']} – {rows[-1]['label']}" if avail >= 2 else (rows[0]["label"] if avail == 1 else None)
            label = (
                f"{avail} {'month' if avail == 1 else 'months'} of data available within the selected {requested}-month period."
                if avail < requested
                else f"Full {requested}-month history available ({date_span})."
            )
            avg_complete = (
                money_float(
                    q2(sum((D(r["net_purchases"]) for r in complete_rows), ZERO) / Decimal(str(len(complete_rows))))
                )
                if complete_rows
                else None
            )
            return {
                "requested_months": requested,
                "available_months": avail,
                "complete_months": len(complete_rows),
                "incomplete_months": incomplete_labels,
                "date_span": date_span,
                "coverage_label": label,
                "complete_monthly_average_purchases_aed": avg_complete,
            }

        r3, r6, r12 = all_rows[-3:], all_rows[-6:], all_rows[-12:]
        return {
            "3m": r3,
            "6m": r6,
            "12m": r12,
            "coverage": {
                "3m": _coverage_meta(r3, 3),
                "6m": _coverage_meta(r6, 6),
                "12m": _coverage_meta(r12, 12),
            },
        }

    # --- Sections 5 & 6: Recurring Subscriptions & Price Increase Detection ---

    def _compute_subscriptions(self) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """
        Detect monthly, quarterly, and annual recurring subscriptions with confidence levels,
        apply user confirm/dismiss/correction overrides, and flag price increases.
        """
        purchases_by_merchant: Dict[str, List[ClassifiedTx]] = defaultdict(list)
        for tx in self.all_txs:
            if tx.bucket == "purchase":
                purchases_by_merchant[tx.merchant_key].append(tx)

        detected: List[Dict[str, Any]] = []
        price_increases: List[Dict[str, Any]] = []

        for mkey, txs in purchases_by_merchant.items():
            txs_sorted = sorted(txs, key=lambda x: x.date)
            override = self.sub_overrides.get(mkey)
            is_hinted = bool(SUBSCRIPTION_MERCHANT_HINTS.search(mkey) or SUBSCRIPTION_MERCHANT_HINTS.search(txs_sorted[-1].description))
            cat_low = (txs_sorted[-1].category_name or "").lower()

            # Allow user-confirmed subscriptions even with 1 charge; otherwise need >= 2 charges
            if len(txs_sorted) < 2:
                if override and override.status == "confirmed":
                    cadence = override.cadence or "monthly"
                    latest = txs_sorted[-1]
                    amt = D(override.expected_amount) if override.expected_amount else latest.amount
                    m_equiv = self._monthly_equivalent(amt, cadence)
                    detected.append(
                        {
                            "merchant_key": mkey,
                            "display_name": override.display_name or latest.description,
                            "status": "confirmed",
                            "cadence": cadence,
                            "confidence": "high",
                            "confidence_score": 100,
                            "confidence_reason": "Manually confirmed by you.",
                            "current_amount": money_float(amt),
                            "monthly_equivalent_aed": money_float(m_equiv),
                            "annualized_aed": money_float(q2(m_equiv * Decimal("12"))),
                            "last_charge_date": latest.date.isoformat(),
                            "next_expected_date": self._next_expected_date(latest.date, cadence).isoformat(),
                            "charge_count": len(txs_sorted),
                            "card_name": f"{latest.card_bank} {latest.card_name} (*{latest.card_last4})".strip(),
                            "category_name": override.category_name or latest.category_name,
                            "notes": override.notes,
                            "transactions": [t.to_dict() for t in reversed(txs_sorted)],
                        }
                    )
                continue

            # Exclude high-frequency retail/grocery merchants unless hinted or confirmed
            if not is_hinted and not (override and override.status == "confirmed"):
                if cat_low in NON_SUBSCRIPTION_CATEGORIES:
                    continue

            # Compute day intervals between consecutive charges (ignore same-day duplicates <= 3 days)
            deduped_timeline: List[ClassifiedTx] = []
            for t in txs_sorted:
                if deduped_timeline and (t.date - deduped_timeline[-1].date).days <= 3 and t.amount == deduped_timeline[-1].amount:
                    continue
                deduped_timeline.append(t)

            if len(deduped_timeline) < 2:
                continue

            intervals = [
                (deduped_timeline[i].date - deduped_timeline[i - 1].date).days
                for i in range(1, len(deduped_timeline))
            ]
            med_interval = median(intervals)

            cadence: Optional[str] = None
            target_days = 30
            if 24 <= med_interval <= 37:
                cadence = "monthly"
                target_days = 30
            elif 80 <= med_interval <= 105:
                cadence = "quarterly"
                target_days = 91
            elif 345 <= med_interval <= 385:
                cadence = "annual"
                target_days = 365

            if override and override.cadence in {"monthly", "quarterly", "annual"}:
                cadence = override.cadence
                target_days = {"monthly": 30, "quarterly": 91, "annual": 365}[cadence]

            if not cadence:
                continue

            # Evaluate amount stability & interval regularity
            amounts = [t.amount for t in deduped_timeline]
            med_amt = Decimal(str(median([float(a) for a in amounts]))).quantize(TWO_DP, rounding=ROUND_HALF_UP)
            max_amt_dev = max((abs(a - med_amt) / med_amt for a in amounts if med_amt > ZERO), default=Decimal("0"))
            max_day_dev = max((abs(iv - target_days) for iv in intervals), default=0)

            # Reject erratic amounts unless hinted or user-confirmed
            if max_amt_dev > Decimal("0.35") and not is_hinted and not (override and override.status == "confirmed"):
                continue

            # Confidence score (0..100)
            score = 45
            if len(deduped_timeline) >= 3:
                score += 20
            elif len(deduped_timeline) == 2:
                score += 10
            if max_amt_dev <= Decimal("0.02"):
                score += 20
            elif max_amt_dev <= Decimal("0.15"):
                score += 12
            if max_day_dev <= 4:
                score += 15
            elif max_day_dev <= 9:
                score += 8
            if is_hinted:
                score += 10
            score = min(100, score)

            if override and override.status == "confirmed":
                confidence = "high"
                score = max(score, 95)
            elif score >= 80:
                confidence = "high"
            elif score >= 60:
                confidence = "medium"
            else:
                confidence = "low"

            latest = deduped_timeline[-1]
            eff_amt = D(override.expected_amount) if (override and override.expected_amount) else latest.amount
            m_equiv = self._monthly_equivalent(eff_amt, cadence)
            status = override.status if override else "detected"

            reason_parts = [
                f"{len(deduped_timeline)} {cadence} charges",
                f"median {int(round(med_interval))} days apart",
                f"±{float((max_amt_dev * Decimal('100')).quantize(Decimal('0.1')))}% amount variance",
            ]
            if override and override.status == "confirmed":
                reason_parts.append("confirmed by user")

            # Enforce history reliability per recurrence frequency:
            # 2 months can suggest monthly recurrence, but cannot establish annual recurrence without >=12 months or confirmation
            history_span_days = (deduped_timeline[-1].date - deduped_timeline[0].date).days
            if cadence == "annual" and history_span_days < 340 and not (override and override.status == "confirmed"):
                continue

            reliability_note = (
                "Confirmed by you."
                if (override and override.status == "confirmed")
                else (
                    "Based on 2 statements — confirm if this is an ongoing monthly subscription."
                    if cadence == "monthly" and len(deduped_timeline) == 2
                    else f"Detected across {len(deduped_timeline)} {cadence} billing cycles."
                )
            )

            sub_record = {
                "merchant_key": mkey,
                "display_name": (override.display_name if override and override.display_name else latest.description),
                "status": status,  # detected | confirmed | dismissed
                "cadence": cadence,
                "confidence": confidence,
                "confidence_score": score,
                "confidence_reason": ", ".join(reason_parts),
                "reliability_note": reliability_note,
                "current_amount": money_float(eff_amt),
                "monthly_equivalent_aed": money_float(m_equiv),
                "annualized_aed": money_float(q2(m_equiv * Decimal("12"))),
                "last_charge_date": latest.date.isoformat(),
                "next_expected_date": self._next_expected_date(latest.date, cadence).isoformat(),
                "charge_count": len(deduped_timeline),
                "card_name": f"{latest.card_bank} {latest.card_name} (*{latest.card_last4})".strip(),
                "category_name": (override.category_name if override and override.category_name else latest.category_name),
                "notes": override.notes if override else None,
                "transactions": [t.to_dict() for t in reversed(deduped_timeline)],
            }
            detected.append(sub_record)

            # Section 6: Subscription Price Increase Detection (skip dismissed)
            if status != "dismissed" and len(deduped_timeline) >= 2:
                prev_tx = deduped_timeline[-2]
                # Baseline: median of earlier charges (or previous charge if 2 charges total)
                prior_amts = [t.amount for t in deduped_timeline[:-1]]
                baseline_amt = D(median([float(a) for a in prior_amts]))
                increase_amt = q2(latest.amount - baseline_amt)
                inc_pct = pct_change(latest.amount, baseline_amt)
                if increase_amt >= Decimal("2.00") and inc_pct is not None and inc_pct >= 3.0:
                    monthly_extra = self._monthly_equivalent(increase_amt, cadence)
                    price_increases.append(
                        {
                            "merchant_key": mkey,
                            "display_name": sub_record["display_name"],
                            "cadence": cadence,
                            "previous_amount": money_float(baseline_amt),
                            "current_amount": money_float(latest.amount),
                            "increase_amount": money_float(increase_amt),
                            "increase_pct": inc_pct,
                            "monthly_extra_aed": money_float(monthly_extra),
                            "annualized_extra_aed": money_float(q2(monthly_extra * Decimal("12"))),
                            "effective_date": latest.date.isoformat(),
                            "previous_date": prev_tx.date.isoformat(),
                            "transactions": [latest.to_dict(), prev_tx.to_dict()],
                        }
                    )

        detected.sort(key=lambda s: (s["status"] == "dismissed", -s["monthly_equivalent_aed"]))
        price_increases.sort(key=lambda p: p["annualized_extra_aed"], reverse=True)
        return detected, price_increases

    def _monthly_equivalent(self, amount: Decimal, cadence: str) -> Decimal:
        if cadence == "quarterly":
            return q2(amount / Decimal("3"))
        if cadence == "annual":
            return q2(amount / Decimal("12"))
        return q2(amount)

    def _next_expected_date(self, last_date: date, cadence: str) -> date:
        if cadence == "quarterly":
            ny, nm = add_months(last_date.year, last_date.month, 3)
        elif cadence == "annual":
            ny, nm = last_date.year + 1, last_date.month
        else:
            ny, nm = add_months(last_date.year, last_date.month, 1)
        max_day = calendar.monthrange(ny, nm)[1]
        return date(ny, nm, min(last_date.day, max_day))

    # --- Section 7: Unusual Spending Detection ---

    def _compute_unusual_spending(
        self,
        ledger: Dict[str, Dict[str, Any]],
        cur_mk: Optional[str],
    ) -> List[Dict[str, Any]]:
        alerts: List[Dict[str, Any]] = []
        if not cur_mk or cur_mk not in ledger:
            return alerts

        # 7a. Unusually large single transactions in the active comparable month
        hist_by_cat: Dict[str, List[Decimal]] = defaultdict(list)
        hist_by_merchant: Dict[str, List[Decimal]] = defaultdict(list)
        for tx in self.all_txs:
            if tx.bucket != "purchase" or tx.month == cur_mk:
                continue
            hist_by_cat[tx.category_name].append(tx.amount)
            hist_by_merchant[tx.merchant_key].append(tx.amount)

        seen_tx_ids: Set[int] = set()
        for tx in ledger[cur_mk]["_purchase_and_refund_txs"]:
            if tx.bucket != "purchase" or tx.amount < Decimal("250.00"):
                continue

            # Check merchant baseline first (>= 2 prior visits)
            m_hist = hist_by_merchant.get(tx.merchant_key, [])
            if len(m_hist) >= 2:
                m_med = D(median([float(a) for a in m_hist]))
                if m_med > ZERO and tx.amount >= q2(m_med * Decimal("2.5")):
                    ratio = float((tx.amount / m_med).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
                    alerts.append(
                        {
                            "id": f"unusual_merchant_tx_{tx.id}",
                            "kind": "unusual_transaction",
                            "severity": "high" if ratio >= 3.5 else "medium",
                            "title": f"Unusually high charge at {tx.merchant_key}",
                            "amount": money_float(tx.amount),
                            "baseline_amount": money_float(m_med),
                            "multiplier": ratio,
                            "category_name": tx.category_name,
                            "date": tx.date.isoformat(),
                            "explanation": (
                                f"AED {tx.amount} is {ratio}× your typical median spend (AED {m_med}) "
                                f"across {len(m_hist)} prior visits to {tx.merchant_key}."
                            ),
                            "transactions": [tx.to_dict()],
                        }
                    )
                    seen_tx_ids.add(tx.id)
                    continue

            # Check category baseline (>= 3 prior transactions)
            c_hist = hist_by_cat.get(tx.category_name, [])
            if len(c_hist) >= 3:
                vals = [float(a) for a in c_hist]
                c_med = D(median(vals))
                mean_v = sum(vals) / len(vals)
                variance = sum((v - mean_v) ** 2 for v in vals) / len(vals)
                std_v = math.sqrt(variance)
                threshold = max(float(c_med) * 2.5, mean_v + 2.0 * std_v)
                if float(tx.amount) >= threshold and tx.id not in seen_tx_ids:
                    ratio = float((tx.amount / c_med).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)) if c_med > ZERO else 0.0
                    alerts.append(
                        {
                            "id": f"unusual_cat_tx_{tx.id}",
                            "kind": "unusual_transaction",
                            "severity": "high" if ratio >= 3.5 else "medium",
                            "title": f"Outlier transaction in {tx.category_name}",
                            "amount": money_float(tx.amount),
                            "baseline_amount": money_float(c_med),
                            "multiplier": ratio,
                            "category_name": tx.category_name,
                            "date": tx.date.isoformat(),
                            "explanation": (
                                f"{tx.description} (AED {tx.amount}) is significantly above your typical "
                                f"{tx.category_name} transaction median (AED {c_med})."
                            ),
                            "transactions": [tx.to_dict()],
                        }
                    )
                    seen_tx_ids.add(tx.id)

        # 7b. Category monthly spike vs trailing complete months (prior 2..6 complete months)
        prior_complete_mks = [
            mk for mk in sorted(ledger.keys()) if mk < cur_mk and ledger[mk]["is_complete"]
        ][-6:]
        if len(prior_complete_mks) >= 2:
            cat_monthly: Dict[str, List[Decimal]] = defaultdict(list)
            for mk in prior_complete_mks:
                cat_sums: Dict[str, Decimal] = defaultdict(lambda: ZERO)
                for t in ledger[mk]["_purchase_and_refund_txs"]:
                    if t.bucket == "purchase":
                        cat_sums[t.category_name] = q2(cat_sums[t.category_name] + t.amount)
                    else:
                        cat_sums[t.category_name] = q2(cat_sums[t.category_name] - t.amount)
                for c_name, val in cat_sums.items():
                    cat_monthly[c_name].append(max(ZERO, val))

            cur_cat_sums: Dict[str, Decimal] = defaultdict(lambda: ZERO)
            cur_cat_txs: Dict[str, List[ClassifiedTx]] = defaultdict(list)
            for t in ledger[cur_mk]["_purchase_and_refund_txs"]:
                cur_cat_txs[t.category_name].append(t)
                if t.bucket == "purchase":
                    cur_cat_sums[t.category_name] = q2(cur_cat_sums[t.category_name] + t.amount)
                else:
                    cur_cat_sums[t.category_name] = q2(cur_cat_sums[t.category_name] - t.amount)

            for c_name, cur_val in cur_cat_sums.items():
                cur_net = max(ZERO, cur_val)
                hist_vals = cat_monthly.get(c_name, [])
                if not hist_vals:
                    continue
                avg_hist = q2(sum(hist_vals, ZERO) / Decimal(str(len(prior_complete_mks))))
                delta = q2(cur_net - avg_hist)
                dpct = pct_change(cur_net, avg_hist)
                if avg_hist > ZERO and delta >= Decimal("200.00") and dpct is not None and dpct >= 40.0:
                    alerts.append(
                        {
                            "id": f"unusual_cat_spike_{cur_mk}_{c_name}",
                            "kind": "category_spike",
                            "severity": "high" if dpct >= 75.0 else "medium",
                            "title": f"{c_name} spend jumped +{dpct}% in {format_month_label(cur_mk)}",
                            "amount": money_float(cur_net),
                            "baseline_amount": money_float(avg_hist),
                            "multiplier": float((cur_net / avg_hist).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)),
                            "category_name": c_name,
                            "date": cur_mk,
                            "explanation": (
                                f"Spent AED {cur_net} in {format_month_label(cur_mk)} vs trailing "
                                f"{len(prior_complete_mks)}-month average of AED {avg_hist} (+AED {delta})."
                            ),
                            "transactions": [t.to_dict() for t in cur_cat_txs[c_name]],
                        }
                    )

        alerts.sort(key=lambda a: (a["severity"] != "high", -a["amount"]))
        return alerts

    # --- Section 8: Possible Duplicate Transactions ---

    def _compute_possible_duplicates(self) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = list(self.overlap_duplicates)

        # Group non-EMI, non-repayment debits by (card_id, merchant_key, amount)
        groups: Dict[Tuple[int, str, Decimal], List[ClassifiedTx]] = defaultdict(list)
        for tx in self.all_txs:
            if tx.bucket in {"purchase", "fee", "interest"}:
                groups[(tx.card_id, tx.merchant_key, tx.amount)].append(tx)

        for (cid, mkey, amt), items in groups.items():
            if len(items) < 2:
                continue
            items.sort(key=lambda x: (x.date, x.id))
            used_ids: Set[int] = set()
            for i in range(len(items)):
                if items[i].id in used_ids:
                    continue
                cluster = [items[i]]
                for j in range(i + 1, len(items)):
                    if items[j].id in used_ids:
                        continue
                    day_diff = abs((items[j].date - items[i].date).days)
                    if day_diff == 0 or (day_diff <= 2 and amt >= Decimal("25.00")):
                        cluster.append(items[j])
                if len(cluster) >= 2:
                    for c in cluster:
                        used_ids.add(c.id)
                    same_day = all(c.date == cluster[0].date for c in cluster)
                    results.append(
                        {
                            "group_key": f"dup_{cid}_{cluster[0].date.isoformat()}_{amt}_{mkey}",
                            "reason": "same_day_duplicate" if same_day else "near_date_duplicate",
                            "confidence": "high" if same_day else "medium",
                            "excluded_from_totals": False,
                            "merchant": mkey,
                            "amount": money_float(amt),
                            "duplicate_extra_amount": money_float(q2(amt * Decimal(str(len(cluster) - 1)))),
                            "explanation": (
                                f"{len(cluster)} identical charges of AED {amt} at {mkey} on {cluster[0].date.isoformat()}."
                                if same_day
                                else f"{len(cluster)} identical charges of AED {amt} at {mkey} within 2 days ({cluster[0].date.isoformat()} – {cluster[-1].date.isoformat()})."
                            ),
                            "transactions": [c.to_dict() for c in cluster],
                        }
                    )

        results.sort(key=lambda d: (d["confidence"] != "high", -d["amount"]))
        return results

    # --- Section 9: Bank Fee and Interest Breakdown ---

    def _compute_bank_fees_breakdown(self, ledger: Dict[str, Dict[str, Any]], months_window: int) -> Dict[str, Any]:
        sorted_months = sorted(ledger.keys())
        window_months = set(sorted_months[-months_window:]) if sorted_months else set()

        by_type: Dict[str, Dict[str, Any]] = {}
        by_card: Dict[int, Dict[str, Any]] = {}
        gross_total = ZERO
        waivers_total = ZERO
        all_fee_txs: List[ClassifiedTx] = []

        for tx in self.all_txs:
            if tx.month not in window_months:
                continue
            if tx.bucket not in {"interest", "fee", "fee_reversal"}:
                continue
            all_fee_txs.append(tx)
            st = tx.fee_subtype or ("interest_finance" if tx.bucket == "interest" else "annual_service_fee")
            t_entry = by_type.setdefault(
                st,
                {
                    "subtype": st,
                    "label": FEE_SUBTYPE_LABELS.get(st, "Bank Fee"),
                    "gross": ZERO,
                    "waivers": ZERO,
                    "txs": [],
                },
            )
            t_entry["txs"].append(tx)

            c_entry = by_card.setdefault(
                tx.card_id,
                {
                    "card_id": tx.card_id,
                    "card_name": f"{tx.card_bank} {tx.card_name} (*{tx.card_last4})".strip(),
                    "gross": ZERO,
                    "waivers": ZERO,
                    "count": 0,
                },
            )
            c_entry["count"] += 1

            if tx.bucket == "fee_reversal":
                waivers_total = q2(waivers_total + tx.amount)
                t_entry["waivers"] = q2(t_entry["waivers"] + tx.amount)
                c_entry["waivers"] = q2(c_entry["waivers"] + tx.amount)
            else:
                gross_total = q2(gross_total + tx.amount)
                t_entry["gross"] = q2(t_entry["gross"] + tx.amount)
                c_entry["gross"] = q2(c_entry["gross"] + tx.amount)

        net_total = max(ZERO, q2(gross_total - waivers_total))
        active_month_count = max(1, len(window_months))
        monthly_avg = q2(net_total / Decimal(str(active_month_count)))

        breakdown_list = []
        for entry in by_type.values():
            net_st = max(ZERO, q2(entry["gross"] - entry["waivers"]))
            share = (net_st / net_total * Decimal("100")) if net_total > ZERO else ZERO
            breakdown_list.append(
                {
                    "subtype": entry["subtype"],
                    "label": entry["label"],
                    "gross_amount": money_float(entry["gross"]),
                    "waivers_amount": money_float(entry["waivers"]),
                    "net_amount": money_float(net_st),
                    "share_pct": float(share.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)),
                    "count": len(entry["txs"]),
                    "transactions": [t.to_dict() for t in sorted(entry["txs"], key=lambda x: x.date, reverse=True)],
                }
            )
        breakdown_list.sort(key=lambda x: x["net_amount"], reverse=True)

        cards_list = []
        for c in by_card.values():
            net_c = max(ZERO, q2(c["gross"] - c["waivers"]))
            cards_list.append(
                {
                    "card_id": c["card_id"],
                    "card_name": c["card_name"],
                    "net_amount": money_float(net_c),
                    "count": c["count"],
                }
            )
        cards_list.sort(key=lambda x: x["net_amount"], reverse=True)

        return {
            "months_analyzed": len(window_months),
            "gross_charges": money_float(gross_total),
            "waivers_and_reversals": money_float(waivers_total),
            "net_charges": money_float(net_total),
            "monthly_average": money_float(monthly_avg),
            "by_type": breakdown_list,
            "by_card": cards_list,
            "transactions": [t.to_dict() for t in sorted(all_fee_txs, key=lambda x: x.date, reverse=True)],
        }

    # --- Section 11: EMI Completion Timeline ---

    def _compute_emi_timeline(self) -> Dict[str, Any]:
        emi_txs = [t for t in self.all_txs if t.bucket == "emi_principal"]
        if not emi_txs:
            return {
                "active_plans_count": 0,
                "total_monthly_emi_aed": 0.0,
                "current_scheduled_monthly_emi_aed": 0.0,
                "next_month_scheduled_emi_aed": 0.0,
                "total_remaining_principal_aed": 0.0,
                "debt_free_month": None,
                "debt_free_label": None,
                "framing_note": "Completed instalments reduce your future monthly commitments; they are tracked separately from savings.",
                "plans": [],
                "monthly_schedule": [],
            }

        grouped: Dict[Tuple[int, str], List[ClassifiedTx]] = defaultdict(list)
        for t in emi_txs:
            grouped[(t.card_id, normalize_plan_key(t.description))].append(t)

        plans: List[Dict[str, Any]] = []
        # Map YYYY-MM -> Decimal total EMI obligation across plans with known remaining schedule
        schedule_obligations: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        completions_by_month: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

        for (cid, pkey), txs in grouped.items():
            txs.sort(key=lambda x: (x.date, x.id))
            latest = txs[-1]
            # Pick highest observed current installment number
            best_prog = None
            for t in reversed(txs):
                if t.emi_progress and t.emi_progress.get("total"):
                    best_prog = t.emi_progress
                    break

            monthly_amt = latest.amount
            current_n = best_prog.get("current") if best_prog else None
            total_n = best_prog.get("total") if best_prog else None

            if current_n is not None and total_n is not None:
                remaining_n = max(0, total_n - current_n)
                remaining_principal = q2(monthly_amt * Decimal(str(remaining_n)))
                ey, em = add_months(latest.date.year, latest.date.month, remaining_n)
                completion_mk = f"{ey:04d}-{em:02d}"
                completion_label = format_month_label(completion_mk)
                progress_pct = round((current_n / total_n) * 100, 1)
                is_completed = remaining_n == 0
                # Populate future monthly schedule starting from next month after latest charge
                for step in range(1, remaining_n + 1):
                    sy, sm = add_months(latest.date.year, latest.date.month, step)
                    smk = f"{sy:04d}-{sm:02d}"
                    schedule_obligations[smk] = q2(schedule_obligations[smk] + monthly_amt)
                if remaining_n > 0:
                    completions_by_month[completion_mk].append(
                        {
                            "plan_title": latest.description,
                            "monthly_freed_aed": money_float(monthly_amt),
                        }
                    )
            else:
                remaining_n = None
                remaining_principal = None
                completion_mk = None
                completion_label = "Tenure not stated on statement"
                progress_pct = None
                is_completed = False

            plans.append(
                {
                    "plan_key": f"{cid}_{pkey}",
                    "title": latest.description,
                    "card_id": cid,
                    "card_name": f"{latest.card_bank} {latest.card_name} (*{latest.card_last4})".strip(),
                    "monthly_amount": money_float(monthly_amt),
                    "current_installment": current_n,
                    "total_installments": total_n,
                    "remaining_installments": remaining_n,
                    "progress_pct": progress_pct,
                    "remaining_principal_aed": money_float(remaining_principal) if remaining_principal is not None else None,
                    "last_billed_date": latest.date.isoformat(),
                    "estimated_completion_month": completion_mk,
                    "estimated_completion_label": completion_label,
                    "is_completed": is_completed,
                    "transactions": [t.to_dict() for t in reversed(txs)],
                }
            )

        active_plans = [p for p in plans if not p["is_completed"]]
        total_monthly = sum((D(p["monthly_amount"]) for p in active_plans), ZERO)
        total_remaining = sum(
            (D(p["remaining_principal_aed"]) for p in active_plans if p["remaining_principal_aed"] is not None),
            ZERO,
        )

        # Build clean forward timeline (up to 24 months) — framed strictly as commitment reductions, NEVER "savings"
        monthly_schedule = []
        if schedule_obligations:
            all_sched_mks = sorted(schedule_obligations.keys())
            start_mk = all_sched_mks[0]
            end_mk = all_sched_mks[-1]
            cy, cm = parse_month_key(start_mk)
            ey, em = parse_month_key(end_mk)
            while (cy, cm) <= (ey, em) and len(monthly_schedule) < 24:
                mk = f"{cy:04d}-{cm:02d}"
                monthly_schedule.append(
                    {
                        "month": mk,
                        "label": format_month_label(mk),
                        "total_emi_aed": money_float(schedule_obligations.get(mk, ZERO)),
                        "completing_plans": completions_by_month.get(mk, []),
                    }
                )
                cy, cm = add_months(cy, cm, 1)

        known_end_months = [p["estimated_completion_month"] for p in active_plans if p["estimated_completion_month"]]
        debt_free_mk = max(known_end_months) if known_end_months else None
        next_month_emi = monthly_schedule[0]["total_emi_aed"] if monthly_schedule else 0.0

        active_plans.sort(key=lambda p: (p["remaining_installments"] is None, p["remaining_installments"] or 999))
        return {
            "active_plans_count": len(active_plans),
            "total_monthly_emi_aed": money_float(total_monthly),
            "current_scheduled_monthly_emi_aed": money_float(total_monthly),
            "next_month_scheduled_emi_aed": next_month_emi,
            "total_remaining_principal_aed": money_float(total_remaining),
            "debt_free_month": debt_free_mk,
            "debt_free_label": format_month_label(debt_free_mk) if debt_free_mk else None,
            "framing_note": "Completed instalments reduce your future monthly commitments; they are tracked separately from savings.",
            "plans": active_plans,
            "monthly_schedule": monthly_schedule,
        }

    # --- Section 10: Defensible, Non-Overlapping Savings Opportunities ---

    def _compute_savings_opportunities(
        self,
        ledger: Dict[str, Dict[str, Any]],
        cur_mk: Optional[str],
        months_window: int,
        price_increases: List[Dict[str, Any]],
        duplicates: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        Separate financial insights into defensible, non-overlapping buckets:
          A. Potentially avoidable bank charges (interest, late fees, FX/DCC; Credit Shield review kept separate)
          B. User-adjustable discretionary spending (5%, 10%, 15%, 20% or custom — excluding essentials & one-time items)
          C. Budget overspending alerts (NOT automatically counted as recurring achievable savings!)
          D. One-time / irregular expenses (excluded from recurring forecasts when marked)
          E. One-time recoverable duplicate charges (NEVER annualised!)
        Each underlying transaction ID can be claimed by AT MOST ONE recommendation.
        """
        sorted_months = sorted(ledger.keys())
        window_months = set(sorted_months[-months_window:]) if sorted_months else set()
        # Use complete months as denominator where available so incomplete months don't skew recurring averages
        complete_in_window = [mk for mk in sorted_months if mk in window_months and ledger[mk]["is_complete"]]
        basis_months = complete_in_window if complete_in_window else [mk for mk in sorted_months if mk in window_months]
        num_months = Decimal(str(max(1, len(basis_months))))

        claimed_tx_ids: Set[int] = set()
        opportunities: List[Dict[str, Any]] = []
        avoidable_bank_charges: List[Dict[str, Any]] = []
        reviewable_insurance: List[Dict[str, Any]] = []

        def unclaimed_in_window(predicate) -> List[ClassifiedTx]:
            return [
                t
                for t in self.all_txs
                if t.month in window_months and t.id not in claimed_tx_ids and predicate(t)
            ]

        # A1. Potentially Avoidable Interest & Late/Overlimit Fees (+ reversals netted)
        int_late_debits = unclaimed_in_window(
            lambda t: t.bucket == "interest" or (t.bucket == "fee" and t.fee_subtype == "late_penalty_fee")
        )
        int_late_waivers = unclaimed_in_window(
            lambda t: t.bucket == "fee_reversal" and t.fee_subtype in {"interest_finance", "late_penalty_fee"}
        )
        net_int_late = max(
            ZERO,
            q2(sum((t.amount for t in int_late_debits), ZERO) - sum((t.amount for t in int_late_waivers), ZERO)),
        )
        if net_int_late >= Decimal("5.00"):
            monthly_est = q2(net_int_late / num_months)
            annual_est = q2(monthly_est * Decimal("12"))
            used_txs = int_late_debits + int_late_waivers
            claimed_tx_ids.update(t.id for t in used_txs)
            item = {
                "id": "sav_interest_late_fees",
                "bucket_type": "avoidable_bank_charge",
                "title": "Avoid future interest and late payment fees",
                "category": "Interest & Late Fees",
                "kind": "recurring_monthly",
                "included_in_potential_total": True,
                "past_charges_aed": money_float(net_int_late),
                "estimated_monthly_savings_aed": money_float(monthly_est),
                "estimated_annual_savings_aed": money_float(annual_est),
                "one_time_savings_aed": 0.0,
                "explanation": (
                    f"Past statements show AED {net_int_late:,.2f} in net interest and late fees across "
                    f"{len(window_months)} month(s). Past charges cannot be undone, but paying in full each cycle can avoid similar future costs."
                ),
                "calculation": f"AED {net_int_late:,.2f} net past interest & late fees ÷ {int(num_months)} representative month(s) = AED {monthly_est:,.2f}/month avoidable future cost.",
                "assumptions": [
                    "Past interest charges are already billed; savings apply only to future cycles if you pay the full Total Payment Due on time.",
                    "Already deducts any interest or late fee reversals credited on your statements.",
                ],
                "suggested_action": "Turn on 7-day payment reminders and pay the full Total Payment Due before each due date.",
                "transactions": [t.to_dict() for t in sorted(used_txs, key=lambda x: x.date, reverse=True)],
            }
            opportunities.append(item)
            avoidable_bank_charges.append(item)

        # A2. Optional Credit Shield / Takaful Insurance (Reviewable — NOT automatically assumed 100% eliminable!)
        shield_debits = unclaimed_in_window(lambda t: t.bucket == "fee" and t.fee_subtype == "credit_shield")
        shield_waivers = unclaimed_in_window(lambda t: t.bucket == "fee_reversal" and t.fee_subtype == "credit_shield")
        net_shield = max(
            ZERO,
            q2(sum((t.amount for t in shield_debits), ZERO) - sum((t.amount for t in shield_waivers), ZERO)),
        )
        if net_shield >= Decimal("5.00"):
            monthly_est = q2(net_shield / num_months)
            annual_est = q2(monthly_est * Decimal("12"))
            used_txs = shield_debits + shield_waivers
            claimed_tx_ids.update(t.id for t in used_txs)
            item = {
                "id": "sav_credit_shield",
                "bucket_type": "reviewable_insurance",
                "title": "Review Credit Shield / Takaful card insurance",
                "category": "Card Insurance",
                "kind": "review_optional",
                "included_in_potential_total": False,
                "past_charges_aed": money_float(net_shield),
                "estimated_monthly_savings_aed": money_float(monthly_est),
                "estimated_annual_savings_aed": money_float(annual_est),
                "one_time_savings_aed": 0.0,
                "explanation": (
                    f"You paid AED {net_shield:,.2f} in Credit Shield / Takaful insurance across {len(window_months)} month(s). "
                    "Whether to cancel depends on your personal coverage needs and policy terms."
                ),
                "calculation": f"AED {net_shield:,.2f} net insurance charges ÷ {int(num_months)} month(s) = AED {monthly_est:,.2f}/month if you decide to opt out.",
                "assumptions": [
                    "Not added to automatic savings because cancelling insurance depends on your coverage needs and issuer policy terms.",
                    "You can add this to your personal Savings Plan if you choose to opt out.",
                ],
                "suggested_action": "Check your policy terms and existing insurance cover before deciding whether to keep or cancel.",
                "transactions": [t.to_dict() for t in sorted(used_txs, key=lambda x: x.date, reverse=True)],
            }
            opportunities.append(item)
            reviewable_insurance.append(item)

        # A3. Foreign Currency / DCC Processing Fees
        fx_debits = unclaimed_in_window(lambda t: t.bucket == "fee" and t.fee_subtype == "fx_dcc_fee")
        net_fx = q2(sum((t.amount for t in fx_debits), ZERO))
        if net_fx >= Decimal("10.00"):
            monthly_est = q2(net_fx / num_months)
            annual_est = q2(monthly_est * Decimal("12"))
            claimed_tx_ids.update(t.id for t in fx_debits)
            item = {
                "id": "sav_fx_dcc",
                "bucket_type": "avoidable_bank_charge",
                "title": "Avoid foreign currency conversion fees",
                "category": "Foreign Currency Charges",
                "kind": "recurring_monthly",
                "included_in_potential_total": True,
                "past_charges_aed": money_float(net_fx),
                "estimated_monthly_savings_aed": money_float(monthly_est),
                "estimated_annual_savings_aed": money_float(annual_est),
                "one_time_savings_aed": 0.0,
                "explanation": (
                    f"You paid AED {net_fx:,.2f} in foreign currency and Dynamic Currency Conversion (DCC) fees across {len(fx_debits)} charge(s)."
                ),
                "calculation": f"AED {net_fx:,.2f} foreign currency fees ÷ {int(num_months)} month(s) = AED {monthly_est:,.2f}/month potential future reduction.",
                "assumptions": [
                    "Applies to future international spending if you pay in local currency and use a lower-fee card.",
                ],
                "suggested_action": "Pay in local currency when abroad and avoid dynamic AED conversion at terminals.",
                "transactions": [t.to_dict() for t in sorted(fx_debits, key=lambda x: x.date, reverse=True)],
            }
            opportunities.append(item)
            avoidable_bank_charges.append(item)

        # A4. Subscription Price Increases (only incremental increase, excluding already-claimed txs)
        eligible_incs = []
        inc_tx_dicts = []
        inc_monthly_sum = ZERO
        for p in price_increases:
            latest_id = p["transactions"][0]["id"] if p.get("transactions") else None
            if latest_id and latest_id in claimed_tx_ids:
                continue
            eligible_incs.append(p)
            inc_monthly_sum = q2(inc_monthly_sum + D(p["monthly_extra_aed"]))
            for td in p.get("transactions", []):
                inc_tx_dicts.append(td)
                claimed_tx_ids.add(td["id"])

        if eligible_incs and inc_monthly_sum >= Decimal("2.00"):
            annual_est = q2(inc_monthly_sum * Decimal("12"))
            names = ", ".join(p["display_name"][:28] for p in eligible_incs[:3])
            item = {
                "id": "sav_sub_price_increases",
                "bucket_type": "subscription_increase",
                "title": f"Review {len(eligible_incs)} subscription price increase(s)",
                "category": "Recurring Subscriptions",
                "kind": "recurring_monthly",
                "included_in_potential_total": True,
                "past_charges_aed": money_float(inc_monthly_sum),
                "estimated_monthly_savings_aed": money_float(inc_monthly_sum),
                "estimated_annual_savings_aed": money_float(annual_est),
                "one_time_savings_aed": 0.0,
                "explanation": (
                    f"{names} increased by AED {inc_monthly_sum:,.2f}/month compared to your earlier statements."
                ),
                "calculation": f"Incremental monthly price increases = AED {inc_monthly_sum:,.2f}/month (only the increase is counted, not the full plan cost).",
                "assumptions": [
                    "Counts only the price increase — never the entire subscription cost.",
                    "Assumes switching to a lower tier, annual bundle, or cancelling if unused.",
                ],
                "suggested_action": "Review the flagged subscriptions and downgrade or cancel any plan you no longer use.",
                "transactions": inc_tx_dicts,
            }
            opportunities.append(item)
            avoidable_bank_charges.append(item)

        # E. Potential Duplicate Charges (strictly ONE-TIME recoverable — NEVER annualised!)
        dup_candidates = [
            d
            for d in duplicates
            if not d.get("excluded_from_totals")
            and d.get("confidence") == "high"
            and d.get("group_key") not in self.dismissed_alerts
        ]
        dup_recoverable = ZERO
        dup_txs = []
        for d in dup_candidates:
            tx_list = d.get("transactions", [])
            if any(t["id"] in claimed_tx_ids for t in tx_list):
                continue
            extra = D(d.get("duplicate_extra_amount") or d.get("amount") or 0)
            if extra > ZERO:
                dup_recoverable = q2(dup_recoverable + extra)
                dup_txs.extend(tx_list)
                for t in tx_list:
                    claimed_tx_ids.add(t["id"])

        if dup_recoverable >= Decimal("5.00"):
            opportunities.append(
                {
                    "id": "sav_possible_duplicates",
                    "bucket_type": "one_time_recoverable",
                    "title": "Check possible duplicate charge(s)",
                    "category": "Possible Duplicate Recovery",
                    "kind": "one_time_recoverable",
                    "included_in_potential_total": False,
                    "estimated_monthly_savings_aed": 0.0,
                    "estimated_annual_savings_aed": 0.0,
                    "one_time_savings_aed": money_float(dup_recoverable),
                    "explanation": (
                        f"{len(dup_candidates)} identical same-day charge(s) totaling AED {dup_recoverable:,.2f} may be duplicates."
                    ),
                    "calculation": f"Extra identical same-day charge(s) = AED {dup_recoverable:,.2f} one-time potential recovery (never multiplied by 12).",
                    "assumptions": [
                        "One-time recovery only — never included in recurring monthly or annual savings.",
                        "Applies only if the repeat charge was unintentional and refunded by the merchant or bank.",
                    ],
                    "suggested_action": "Confirm whether both charges were intentional; dispute unintended duplicates with your bank.",
                    "transactions": dup_txs,
                }
            )

        # B. User-Adjustable Discretionary Spending (5%, 10%, 15%, 20% or custom)
        # Strictly excludes essential categories AND excludes transactions marked exclude_from_recurring=True AND claimed tx IDs!
        excluded_cats_plan: Set[str] = set()
        if self.savings_plan_row and self.savings_plan_row.excluded_categories_json:
            try:
                excluded_cats_plan = set(json.loads(self.savings_plan_row.excluded_categories_json))
            except Exception:
                excluded_cats_plan = set()

        discretionary_cards: List[Dict[str, Any]] = []
        if cur_mk and cur_mk in ledger:
            disc_txs_by_cat: Dict[str, List[ClassifiedTx]] = defaultdict(list)
            for t in ledger[cur_mk]["_purchase_and_refund_txs"]:
                if t.category_name not in DISCRETIONARY_CATEGORIES:
                    continue
                if t.exclude_from_recurring:
                    continue
                if t.id in claimed_tx_ids:
                    continue
                disc_txs_by_cat[t.category_name].append(t)

            for cat_name, cat_txs in disc_txs_by_cat.items():
                gross_c = sum((t.amount for t in cat_txs if t.bucket == "purchase"), ZERO)
                ref_c = sum((t.amount for t in cat_txs if t.bucket == "merchant_refund"), ZERO)
                net_c = max(ZERO, q2(gross_c - ref_c))
                if net_c < Decimal("100.00"):
                    continue
                # Representative baseline: if multiple complete months exist, also compute trailing complete average (excluding one-time)
                rep_vals = []
                for mk in complete_in_window[-3:]:
                    m_txs = [
                        t
                        for t in ledger[mk]["_purchase_and_refund_txs"]
                        if t.category_name == cat_name and not t.exclude_from_recurring and t.id not in claimed_tx_ids
                    ]
                    if m_txs:
                        mg = sum((t.amount for t in m_txs if t.bucket == "purchase"), ZERO)
                        mr = sum((t.amount for t in m_txs if t.bucket == "merchant_refund"), ZERO)
                        rep_vals.append(max(ZERO, q2(mg - mr)))
                avg_rep = q2(sum(rep_vals, ZERO) / Decimal(str(len(rep_vals)))) if rep_vals else net_c
                friendly = cat_name.replace("Food & Dining", "dining").replace("Shopping & Retail", "shopping").replace("Entertainment & Leisure", "entertainment").lower()
                discretionary_cards.append(
                    {
                        "id": f"disc_{cat_name.lower().replace(' ', '_').replace('&', 'and')}",
                        "category_name": cat_name,
                        "title": f"Reduce {friendly} expenses",
                        "is_excluded_by_user": cat_name in excluded_cats_plan,
                        "current_month_spend_aed": money_float(net_c),
                        "current_month_label": format_month_label(cur_mk),
                        "representative_monthly_spend_aed": money_float(avg_rep),
                        "default_reduction_pct": 15,
                        "preset_options": [
                            {"pct": pct, "monthly_saving_aed": money_float(q2(net_c * Decimal(str(pct)) / Decimal("100")))}
                            for pct in (5, 10, 15, 20)
                        ],
                        "explanation": f"You spent AED {net_c:,.2f} on {friendly} in {format_month_label(cur_mk)}.",
                        "calculation": f"15% reduction on AED {net_c:,.2f} = AED {q2(net_c * Decimal('15') / Decimal('100')):,.2f}/month potential saving (adjustable to 5%, 10%, 15%, 20%, or custom).",
                        "assumptions": [
                            "Based on regular purchases in this category after refunds; excludes any transactions you marked as one-time or non-recurring.",
                            "Not automatically counted as savings until you choose a reduction percentage and add it to your Savings Plan.",
                        ],
                        "transactions": [t.to_dict() for t in sorted(cat_txs, key=lambda x: x.amount, reverse=True)],
                    }
                )
            discretionary_cards.sort(key=lambda x: x["current_month_spend_aed"], reverse=True)

        # C. Budget Overspending Alerts (SEPARATE — NEVER automatically treated as recurring savings!)
        budget_overruns: List[Dict[str, Any]] = []
        if cur_mk and cur_mk in ledger and self.user_budgets:
            for cat_name, budget_amt in sorted(self.user_budgets.items()):
                cat_txs = [
                    t
                    for t in ledger[cur_mk]["_purchase_and_refund_txs"]
                    if t.category_name == cat_name
                ]
                if not cat_txs:
                    continue
                cat_gross = sum((t.amount for t in cat_txs if t.bucket == "purchase"), ZERO)
                cat_ref = sum((t.amount for t in cat_txs if t.bucket == "merchant_refund"), ZERO)
                cat_net = max(ZERO, q2(cat_gross - cat_ref))
                overrun = q2(cat_net - budget_amt)
                if overrun >= Decimal("1.00"):
                    # Also show spend excluding any transactions marked one-time
                    reg_txs = [t for t in cat_txs if not t.exclude_from_recurring]
                    reg_gross = sum((t.amount for t in reg_txs if t.bucket == "purchase"), ZERO)
                    reg_ref = sum((t.amount for t in reg_txs if t.bucket == "merchant_refund"), ZERO)
                    reg_net = max(ZERO, q2(reg_gross - reg_ref))
                    is_essential = cat_name in ESSENTIAL_CATEGORIES
                    budget_overruns.append(
                        {
                            "id": f"budget_alert_{cat_name.lower().replace(' ', '_').replace('&', 'and')}",
                            "category_id": self.user_budget_cat_ids.get(cat_name),
                            "category_name": cat_name,
                            "month_label": format_month_label(cur_mk),
                            "actual_spend_aed": money_float(cat_net),
                            "regular_spend_excluding_one_time_aed": money_float(reg_net),
                            "budget_aed": money_float(budget_amt),
                            "over_budget_aed": money_float(overrun),
                            "is_essential": is_essential,
                            "explanation": (
                                f"You spent AED {cat_net:,.2f} on {cat_name} in {format_month_label(cur_mk)}, "
                                f"which is AED {overrun:,.2f} over your AED {budget_amt:,.2f} budget."
                                + (
                                    " Because this is an essential category, the overrun is shown as a budget alert — not counted as automatic savings."
                                    if is_essential
                                    else " Shown as a budget alert — not automatically counted as recurring savings."
                                )
                            ),
                            "transactions": [t.to_dict() for t in sorted(cat_txs, key=lambda x: x.amount, reverse=True)],
                        }
                    )
            budget_overruns.sort(key=lambda x: x["over_budget_aed"], reverse=True)

        # D. One-Time & Irregular Expense Candidates (current window, >= AED 500 or user-classified)
        one_time_expenses: List[Dict[str, Any]] = []
        for t in self.all_txs:
            if t.month not in window_months or t.bucket != "purchase":
                continue
            if t.user_classification or (t.suggested_classification and t.amount >= Decimal("500.00")):
                one_time_expenses.append(
                    {
                        "tx_id": t.id,
                        "date": t.date.isoformat(),
                        "description": t.description,
                        "category_name": t.category_name,
                        "amount_aed": money_float(t.amount),
                        "card_label": f"{t.card_bank} {t.card_name} (*{t.card_last4})".strip(),
                        "user_classification": t.user_classification,
                        "user_classification_label": ONE_TIME_CLASSIFICATION_LABELS.get(t.user_classification or "", None),
                        "suggested_classification": t.suggested_classification,
                        "suggested_classification_label": ONE_TIME_CLASSIFICATION_LABELS.get(t.suggested_classification or "", None),
                        "exclude_from_recurring": t.exclude_from_recurring,
                    }
                )
        one_time_expenses.sort(key=lambda x: (not x["exclude_from_recurring"], -x["amount_aed"]))

        # Strictly defensible potential recurring monthly savings: ONLY avoidable bank charges + subscription price increases
        # (NEVER full budget overruns, NEVER essential bills, NEVER one-time charges, NEVER unreviewed insurance!)
        total_monthly_recurring = q2(
            sum(
                (D(o["estimated_monthly_savings_aed"]) for o in opportunities if o.get("included_in_potential_total")),
                ZERO,
            )
        )
        total_annual_recurring = q2(total_monthly_recurring * Decimal("12"))
        total_one_time = q2(
            sum((D(o["one_time_savings_aed"]) for o in opportunities if o["kind"] == "one_time_recoverable"), ZERO)
        )

        return {
            "estimated_monthly_recurring_savings_aed": money_float(total_monthly_recurring),
            "estimated_annual_recurring_savings_aed": money_float(total_annual_recurring),
            "one_time_recoverable_savings_aed": money_float(total_one_time),
            "has_defensible_potential_savings": total_monthly_recurring > ZERO or total_one_time > ZERO,
            "double_count_protection": "Active — each transaction is counted at most once, budget overruns are separated from savings, and one-time items are never annualised.",
            "recommendations": opportunities,
            "avoidable_bank_charges": avoidable_bank_charges,
            "reviewable_insurance": reviewable_insurance,
            "discretionary_spending": discretionary_cards,
            "budget_overruns": budget_overruns,
            "one_time_expenses": one_time_expenses[:30],
        }

    # --- Interactive Savings Plan (Strictly Separated from Potential & Measured Reductions) ---

    def _compute_savings_plan(
        self,
        savings_opportunities: Dict[str, Any],
        savings_target: Dict[str, Any],
    ) -> Dict[str, Any]:
        selected_items: List[Dict[str, Any]] = []
        excluded_categories: List[str] = []
        monthly_target = ZERO
        notes = None
        has_saved_plan = False

        if self.savings_plan_row:
            has_saved_plan = True
            monthly_target = D(self.savings_plan_row.monthly_target_aed)
            notes = self.savings_plan_row.notes
            try:
                selected_items = json.loads(self.savings_plan_row.selected_items_json or "[]")
            except Exception:
                selected_items = []
            try:
                excluded_categories = json.loads(self.savings_plan_row.excluded_categories_json or "[]")
            except Exception:
                excluded_categories = []
        elif self.savings_target:
            monthly_target = D(self.savings_target.monthly_target_aed)
            notes = self.savings_target.notes

        # Deduplicate by id and separate recurring planned monthly savings vs one-time items
        seen_ids: Set[str] = set()
        clean_items = []
        planned_monthly = ZERO
        planned_one_time = ZERO
        for it in selected_items:
            iid = str(it.get("id") or "")
            if not iid or iid in seen_ids:
                continue
            seen_ids.add(iid)
            amt = max(ZERO, D(it.get("planned_monthly_aed", 0)))
            is_ot = bool(it.get("is_one_time", False))
            if is_ot:
                planned_one_time = q2(planned_one_time + amt)
            else:
                planned_monthly = q2(planned_monthly + amt)
            clean_items.append(it)

        remaining_target = max(ZERO, q2(monthly_target - planned_monthly))
        progress_pct = (
            float(min(Decimal("100"), (planned_monthly / monthly_target) * Decimal("100")).quantize(Decimal("0.1")))
            if monthly_target > ZERO
            else 0.0
        )
        estimated_annual_benefit = q2(planned_monthly * Decimal("12"))

        return {
            "has_saved_plan": has_saved_plan,
            "monthly_target_aed": money_float(monthly_target),
            "planned_monthly_savings_aed": money_float(planned_monthly),
            "planned_one_time_savings_aed": money_float(planned_one_time),
            "remaining_target_aed": money_float(remaining_target),
            "progress_pct": progress_pct,
            "estimated_annual_benefit_aed": money_float(estimated_annual_benefit),
            "selected_items": clean_items,
            "excluded_categories": excluded_categories,
            "notes": notes,
            # Strict three-way distinction: Potential vs Planned vs Measured
            "distinction": {
                "potential_monthly_aed": savings_opportunities["estimated_monthly_recurring_savings_aed"],
                "planned_monthly_aed": money_float(planned_monthly),
                "measured_cumulative_aed": savings_target["cumulative_saved_aed"],
                "measured_months_tracked": savings_target["months_tracked"],
            },
        }

    # --- Unified Alerts Tab (with Persistent Dismissals & Plain-English Messaging) ---

    def _compute_unified_alerts(
        self,
        ledger: Dict[str, Dict[str, Any]],
        cur_mk: Optional[str],
        subscriptions: List[Dict[str, Any]],
        price_increases: List[Dict[str, Any]],
        unusual_spending: List[Dict[str, Any]],
        possible_duplicates: List[Dict[str, Any]],
        bank_fees_breakdown: Dict[str, Any],
    ) -> Dict[str, Any]:
        active_alerts: List[Dict[str, Any]] = []
        dismissed_items: List[Dict[str, Any]] = []

        def _push(alert: Dict[str, Any]):
            d_rec = self.dismissed_alerts.get(alert["alert_key"])
            if d_rec:
                dismissed_items.append({**alert, "resolution": d_rec.resolution})
            else:
                active_alerts.append(alert)

        # 1. Possible duplicate transactions
        for dup in possible_duplicates:
            if dup.get("excluded_from_totals"):
                continue
            txs = dup.get("transactions") or []
            dates = [t.get("date") for t in txs if t.get("date")]
            same_day = dup.get("reason") == "same_day_duplicate"
            amt = float(dup.get("amount") or 0)
            merch = dup.get("merchant") or "Merchant"
            _push(
                {
                    "alert_key": dup["group_key"],
                    "alert_type": "duplicate",
                    "severity": "high" if same_day else "medium",
                    "title": f"Possible duplicate {merch.title()} payment",
                    "summary": (
                        f"Two payments of AED {amt:,.2f} appeared on {dates[0]}."
                        if same_day and dates
                        else f"Two payments of AED {amt:,.2f} appeared within two days ({' and '.join(dates[:2])})."
                    ),
                    "amount_aed": amt,
                    "dates": dates[:4],
                    "transactions": txs,
                }
            )

        # 2. Higher-than-usual spending (NEVER calls anything fraudulent!)
        for u in unusual_spending:
            txs = u.get("transactions") or []
            # Skip single tx alerts if user already classified the tx as one-time/expected
            if u.get("kind") == "unusual_transaction" and len(txs) == 1 and txs[0].get("user_classification"):
                continue
            _push(
                {
                    "alert_key": u["id"],
                    "alert_type": "unusual",
                    "severity": u.get("severity", "medium"),
                    "title": u["title"].replace("Outlier transaction", "Higher than usual spend").replace("Unusually high charge", "Higher than usual payment"),
                    "summary": u["explanation"],
                    "amount_aed": u["amount"],
                    "dates": [u["date"]],
                    "tx_id": txs[0]["id"] if len(txs) == 1 else None,
                    "transactions": txs,
                }
            )

        # 3. Subscription price increases
        for inc in price_increases:
            key = f"sub_inc_{inc['merchant_key']}_{inc['effective_date']}"
            _push(
                {
                    "alert_key": key,
                    "alert_type": "subscription_increase",
                    "severity": "medium",
                    "title": f"{inc['display_name']} increased in price",
                    "summary": (
                        f"Went up from AED {inc['previous_amount']:,.2f} to AED {inc['current_amount']:,.2f} "
                        f"(+AED {inc['increase_amount']:,.2f} per billing cycle)."
                    ),
                    "amount_aed": inc["increase_amount"],
                    "dates": [inc["previous_date"], inc["effective_date"]],
                    "transactions": inc.get("transactions", []),
                }
            )

        # 4. Unexpected bank charges in selected period (interest, late fees, FX fees, insurance)
        if cur_mk and cur_mk in ledger:
            cur_fee_txs = [
                t
                for t in ledger[cur_mk]["_fee_interest_txs"]
                if t.bucket in {"interest", "fee"} and t.amount >= Decimal("5.00")
            ]
            for ft in cur_fee_txs:
                label = FEE_SUBTYPE_LABELS.get(ft.fee_subtype or "", "Bank charge")
                _push(
                    {
                        "alert_key": f"unexpected_charge_{ft.id}",
                        "alert_type": "unexpected_charge",
                        "severity": "high" if ft.bucket == "interest" or ft.fee_subtype == "late_penalty_fee" else "medium",
                        "title": f"Bank charge: {label}",
                        "summary": f"{ft.description} of AED {ft.amount:,.2f} on {ft.card_bank} (*{ft.card_last4}) on {ft.date.isoformat()}.",
                        "amount_aed": money_float(ft.amount),
                        "dates": [ft.date.isoformat()],
                        "transactions": [ft.to_dict()],
                    }
                )

        # 5. Missing statement alerts for cards without data in the active reporting month
        if cur_mk and cur_mk in ledger and not self.card_id:
            for cid in ledger[cur_mk]["missing_card_ids"]:
                card_obj = self.cards.get(cid)
                if not card_obj:
                    continue
                cname = f"{card_obj.bank} {card_obj.name} (*{card_obj.last4})".strip()
                _push(
                    {
                        "alert_key": f"missing_stmt_{cur_mk}_{cid}",
                        "alert_type": "missing_statement",
                        "severity": "low",
                        "title": f"Missing {format_month_label(cur_mk)} statement for {cname}",
                        "summary": f"No transactions were imported for {cname} in {format_month_label(cur_mk)}. Missing statements are not treated as zero spending.",
                        "amount_aed": 0.0,
                        "dates": [cur_mk],
                        "transactions": [],
                    }
                )

        return {
            "active_count": len(active_alerts),
            "dismissed_count": len(dismissed_items),
            "items": active_alerts,
            "dismissed": dismissed_items,
            "subscription_detection_note": (
                "Two months of statements can suggest monthly subscriptions, while quarterly and annual subscriptions "
                "require longer history or your manual confirmation."
            ),
        }

    # --- Section 12: Savings Target Tracking Across Future Statement Uploads ---

    def _compute_savings_target_progress(
        self,
        ledger: Dict[str, Dict[str, Any]],
        cur_mk: Optional[str],
    ) -> Dict[str, Any]:
        # Compute suggested baseline from latest complete months (up to 3), excluding user-marked one-time expenses
        complete_mks = [mk for mk in sorted(ledger.keys()) if ledger[mk]["is_complete"]]
        recent_complete = complete_mks[-3:]
        if recent_complete:
            monthly_regular_totals = []
            for mk in recent_complete:
                reg_p = sum(
                    (t.amount for t in ledger[mk]["_purchase_and_refund_txs"] if t.bucket == "purchase" and not t.exclude_from_recurring),
                    ZERO,
                )
                reg_r = sum(
                    (t.amount for t in ledger[mk]["_purchase_and_refund_txs"] if t.bucket == "merchant_refund" and not t.exclude_from_recurring),
                    ZERO,
                )
                monthly_regular_totals.append(max(ZERO, q2(reg_p - reg_r)) + ledger[mk]["interest_and_fees"])
            suggested_baseline = q2(sum(monthly_regular_totals, ZERO) / Decimal(str(len(recent_complete))))
        elif cur_mk and cur_mk in ledger:
            suggested_baseline = q2(ledger[cur_mk]["net_purchases"] + ledger[cur_mk]["interest_and_fees"])
        else:
            suggested_baseline = ZERO

        if not self.savings_target:
            return {
                "has_target": False,
                "suggested_baseline_monthly_spend_aed": money_float(suggested_baseline),
                "target": None,
                "tracking_history": [],
                "cumulative_saved_aed": 0.0,
                "months_met_target": 0,
                "months_tracked": 0,
            }

        tgt = self.savings_target
        monthly_goal = D(tgt.monthly_target_aed)
        baseline = D(tgt.baseline_monthly_spend_aed)
        start_mk = tgt.start_month

        history = []
        cumulative_saved = ZERO
        months_met = 0
        for mk in sorted(ledger.keys()):
            if mk < start_mk:
                continue
            row = ledger[mk]
            actual_spend = q2(row["net_purchases"] + row["interest_and_fees"])
            # For incomplete months, prorate baseline to exact days_covered so progress isn't falsely inflated!
            if row["is_complete"]:
                comparable_baseline = baseline
                comparable_goal = monthly_goal
            else:
                frac = Decimal(str(row["days_covered"])) / Decimal(str(max(1, row["days_in_month"])))
                comparable_baseline = q2(baseline * frac)
                comparable_goal = q2(monthly_goal * frac)

            saved = q2(comparable_baseline - actual_spend)
            if row["is_complete"]:
                cumulative_saved = q2(cumulative_saved + saved)
            met = saved >= comparable_goal and comparable_goal > ZERO
            if met and row["is_complete"]:
                months_met += 1
            progress_pct = (
                float(max(Decimal("0"), min(Decimal("200"), (saved / comparable_goal) * Decimal("100"))).quantize(Decimal("0.1")))
                if comparable_goal > ZERO
                else 0.0
            )
            history.append(
                {
                    "month": mk,
                    "label": row["label"],
                    "is_complete": row["is_complete"],
                    "days_covered": row["days_covered"],
                    "days_in_month": row["days_in_month"],
                    "baseline_spend_aed": money_float(comparable_baseline),
                    "actual_spend_aed": money_float(actual_spend),
                    "saved_aed": money_float(saved),
                    "target_aed": money_float(comparable_goal),
                    "progress_pct": progress_pct,
                    "met_target": met,
                }
            )

        complete_tracked = [h for h in history if h["is_complete"]]
        return {
            "has_target": True,
            "suggested_baseline_monthly_spend_aed": money_float(suggested_baseline),
            "target": {
                "monthly_target_aed": money_float(monthly_goal),
                "baseline_monthly_spend_aed": money_float(baseline),
                "start_month": start_mk,
                "notes": tgt.notes,
                "updated_at": tgt.updated_at.isoformat() if tgt.updated_at else None,
            },
            "tracking_history": history,
            "cumulative_saved_aed": money_float(cumulative_saved),
            "months_met_target": months_met,
            "months_tracked": len(complete_tracked),
        }

    # --- Master Entrypoint ---

    def build_report(
        self,
        months_window: int = 6,
        requested_month: Optional[str] = None,
    ) -> Dict[str, Any]:
        window = months_window if months_window in (3, 6, 12) else 6
        ledger = self._compute_monthly_ledger()
        cur_mk, prev_mk, incomplete_mk, is_comparable, comparison_note = self._select_comparable_months(
            ledger, requested_month=requested_month
        )

        # 1. Monthly Spending Comparison + Statement Coverage Parity & Like-for-Like Comparison
        cur_row = ledger.get(cur_mk) if cur_mk else None
        prev_row = ledger.get(prev_mk) if prev_mk else None
        mtd_pace = self._compute_mtd_pace(ledger, incomplete_mk)

        coverage_comparable = is_comparable
        coverage_warning = None
        like_for_like = None

        if cur_row and prev_row:
            np_delta = q2(cur_row["net_purchases"] - prev_row["net_purchases"])
            np_pct = pct_change(cur_row["net_purchases"], prev_row["net_purchases"])
            out_delta = q2(cur_row["total_outflow"] - prev_row["total_outflow"])
            out_pct = pct_change(cur_row["total_outflow"], prev_row["total_outflow"])

            cur_cids = cur_row["card_ids_present"]
            prev_cids = prev_row["card_ids_present"]
            common_cids = cur_cids & prev_cids
            added_cids = cur_cids - prev_cids
            missing_cur_cids = prev_cids - cur_cids

            if cur_cids != prev_cids:
                coverage_comparable = False
                is_comparable = False
                coverage_warning = (
                    f"{cur_row['label']} includes {len(cur_cids)} {'card' if len(cur_cids) == 1 else 'cards'} "
                    f"while {prev_row['label']} only has statements from {len(prev_cids)} "
                    f"{'card' if len(prev_cids) == 1 else 'cards'}. Total figures are not directly comparable — "
                    "missing statements are never treated as zero spending."
                )
                if common_cids:
                    cur_lfl_g = sum((t.amount for t in cur_row["_purchase_and_refund_txs"] if t.bucket == "purchase" and t.card_id in common_cids), ZERO)
                    cur_lfl_r = sum((t.amount for t in cur_row["_purchase_and_refund_txs"] if t.bucket == "merchant_refund" and t.card_id in common_cids), ZERO)
                    cur_lfl_net = max(ZERO, q2(cur_lfl_g - cur_lfl_r))

                    prev_lfl_g = sum((t.amount for t in prev_row["_purchase_and_refund_txs"] if t.bucket == "purchase" and t.card_id in common_cids), ZERO)
                    prev_lfl_r = sum((t.amount for t in prev_row["_purchase_and_refund_txs"] if t.bucket == "merchant_refund" and t.card_id in common_cids), ZERO)
                    prev_lfl_net = max(ZERO, q2(prev_lfl_g - prev_lfl_r))

                    lfl_delta = q2(cur_lfl_net - prev_lfl_net)
                    like_for_like = {
                        "common_cards_count": len(common_cids),
                        "common_card_names": [
                            f"{self.cards[c].bank} {self.cards[c].name} (*{self.cards[c].last4})".strip()
                            for c in sorted(common_cids)
                            if c in self.cards
                        ],
                        "newly_added_cards_in_current": [
                            f"{self.cards[c].bank} {self.cards[c].name} (*{self.cards[c].last4})".strip()
                            for c in sorted(added_cids)
                            if c in self.cards
                        ],
                        "missing_cards_in_current": [
                            f"{self.cards[c].bank} {self.cards[c].name} (*{self.cards[c].last4})".strip()
                            for c in sorted(missing_cur_cids)
                            if c in self.cards
                        ],
                        "current_net_purchases_aed": money_float(cur_lfl_net),
                        "previous_net_purchases_aed": money_float(prev_lfl_net),
                        "delta_aed": money_float(lfl_delta),
                        "delta_pct": pct_change(cur_lfl_net, prev_lfl_net),
                    }
        else:
            np_delta, np_pct, out_delta, out_pct = ZERO, None, ZERO, None

        # Plain-English personalised summary sentence for Overview Tab
        if not cur_row:
            personalised_summary = "Import your UAE credit card statements to see your spending, bank charges, and personalised savings plan."
        elif coverage_warning and like_for_like:
            dir_word = "rose" if like_for_like["delta_aed"] > 0 else "dropped"
            pct_txt = f" ({abs(like_for_like['delta_pct']):.1f}%)" if like_for_like["delta_pct"] is not None else ""
            personalised_summary = (
                f"On the {like_for_like['common_cards_count']} card(s) with statements in both months, "
                f"purchases after refunds {dir_word} by AED {abs(like_for_like['delta_aed']):,.2f}{pct_txt} "
                f"from {prev_row['label']} to {cur_row['label']}."
            )
        elif prev_row and is_comparable and np_pct is not None:
            dir_word = "increased" if np_delta > 0 else ("decreased" if np_delta < 0 else "stayed steady")
            personalised_summary = (
                f"In {cur_row['label']}, your purchases after refunds {dir_word} by "
                f"AED {abs(money_float(np_delta)):,.2f} ({abs(np_pct):.1f}%) compared with {prev_row['label']}."
            )
        else:
            personalised_summary = (
                f"In {cur_row['label']} ({cur_row['reporting_date_range']}), you spent "
                f"AED {money_float(cur_row['net_purchases']):,.2f} on purchases after refunds across "
                f"{cur_row['cards_count']} {'card' if cur_row['cards_count'] == 1 else 'cards'}."
            )

        monthly_comparison = {
            "is_comparable": is_comparable,
            "coverage_comparable": coverage_comparable,
            "coverage_warning": coverage_warning,
            "comparison_note": comparison_note,
            "personalised_summary": personalised_summary,
            "like_for_like": like_for_like,
            "current_month": self._serialize_month_row(cur_row, include_txs=True) if cur_row else None,
            "previous_month": self._serialize_month_row(prev_row, include_txs=True) if prev_row else None,
            "net_purchases_delta_aed": money_float(np_delta),
            "net_purchases_delta_pct": np_pct,
            "total_outflow_delta_aed": money_float(out_delta),
            "total_outflow_delta_pct": out_pct,
            "mtd_pace": mtd_pace,
        }

        # 2. Category-Level Spending Changes
        category_changes = self._compute_category_changes(ledger, cur_mk, prev_mk)

        # 3. Top 10 Merchants
        top_merchants = self._compute_top_merchants(ledger, window)

        # 4. Spending Trends (3, 6, 12 months) with coverage metadata
        spending_trends = self._compute_trends(ledger)

        # 5 & 6. Recurring Subscriptions & Price Increases
        subscriptions, price_increases = self._compute_subscriptions()
        active_subs = [s for s in subscriptions if s["status"] != "dismissed"]
        total_sub_monthly = q2(sum((D(s["monthly_equivalent_aed"]) for s in active_subs), ZERO))

        # 7. Unusual Spending
        unusual_spending = self._compute_unusual_spending(ledger, cur_mk)

        # 8. Possible Duplicates
        possible_duplicates = self._compute_possible_duplicates()

        # 9. Bank Fee & Interest Breakdown (with actual reporting period dates!)
        bank_fees_breakdown = self._compute_bank_fees_breakdown(ledger, window)
        sorted_mks = sorted(ledger.keys())
        win_mks = sorted_mks[-window:] if sorted_mks else []
        bank_fees_breakdown["reporting_period_label"] = (
            f"{ledger[win_mks[0]]['label']} – {ledger[win_mks[-1]]['label']}"
            if len(win_mks) >= 2
            else (ledger[win_mks[0]]["label"] if win_mks else "No statements")
        )

        # 10. Defensible Personalised Savings Opportunities
        savings_opportunities = self._compute_savings_opportunities(
            ledger=ledger,
            cur_mk=cur_mk,
            months_window=window,
            price_increases=price_increases,
            duplicates=possible_duplicates,
        )

        # 11. EMI Completion Timeline (reconciled with selected month!)
        emi_timeline = self._compute_emi_timeline()
        recorded_emi_in_month = money_float(cur_row["emi_repayments"]) if cur_row else 0.0
        emi_timeline["emi_principal_recorded_in_month_aed"] = recorded_emi_in_month
        emi_timeline["selected_month_label"] = cur_row["label"] if cur_row else None
        if abs(recorded_emi_in_month - emi_timeline["current_scheduled_monthly_emi_aed"]) >= 0.05 and emi_timeline["active_plans_count"] > 0:
            emi_timeline["reconciliation_note"] = (
                f"{cur_row['label'] if cur_row else 'Selected month'} statements show AED {recorded_emi_in_month:,.2f} "
                f"in instalment principal paid, while {emi_timeline['active_plans_count']} active instalment plan(s) "
                f"across your statements total AED {emi_timeline['current_scheduled_monthly_emi_aed']:,.2f}/month."
            )
        else:
            emi_timeline["reconciliation_note"] = None

        # 12. Savings Target (Measured) + Interactive Savings Plan (Planned) + Unified Alerts
        savings_target = self._compute_savings_target_progress(ledger, cur_mk)
        savings_plan = self._compute_savings_plan(savings_opportunities, savings_target)
        alerts = self._compute_unified_alerts(
            ledger=ledger,
            cur_mk=cur_mk,
            subscriptions=subscriptions,
            price_increases=price_increases,
            unusual_spending=unusual_spending,
            possible_duplicates=possible_duplicates,
            bank_fees_breakdown=bank_fees_breakdown,
        )

        monthly_summary = {
            "reporting_month": cur_mk,
            "reporting_label": format_month_label(cur_mk) if cur_mk else None,
            "reporting_date_range": cur_row["reporting_date_range"] if cur_row else None,
            "is_complete": cur_row["is_complete"] if cur_row else False,
            "completeness_reason": cur_row["completeness_reason"] if cur_row else "No statements uploaded yet",
            "cards_covered_count": cur_row["cards_count"] if cur_row else 0,
            "total_cards_count": len(self.cards),
            "available_months": [
                {
                    "month": mk,
                    "label": ledger[mk]["label"],
                    "is_complete": ledger[mk]["is_complete"],
                    "cards_count": ledger[mk]["cards_count"],
                }
                for mk in sorted(ledger.keys(), reverse=True)
            ],
            "gross_purchases_aed": money_float(cur_row["gross_purchases"]) if cur_row else 0.0,
            "net_purchases_aed": money_float(cur_row["net_purchases"]) if cur_row else 0.0,
            "emi_repayments_aed": recorded_emi_in_month,
            "interest_aed": money_float(cur_row["interest"]) if cur_row else 0.0,
            "bank_fees_aed": money_float(cur_row["bank_fees"]) if cur_row else 0.0,
            "interest_and_fees_aed": money_float(cur_row["interest_and_fees"]) if cur_row else 0.0,
            "merchant_refunds_aed": money_float(cur_row["merchant_refunds"]) if cur_row else 0.0,
            "cashback_credits_aed": money_float(cur_row["cashback_credits"]) if cur_row else 0.0,
            "reversals_aed": money_float(cur_row["reversals"]) if cur_row else 0.0,
            "total_outflow_aed": money_float(cur_row["total_outflow"]) if cur_row else 0.0,
            "total_net_card_charges_aed": money_float(cur_row["total_net_card_charges"]) if cur_row else 0.0,
            "card_repayments_excluded_aed": money_float(cur_row["card_repayments"]) if cur_row else 0.0,
            "active_subscriptions_monthly_aed": money_float(total_sub_monthly),
            "estimated_monthly_savings_aed": savings_opportunities["estimated_monthly_recurring_savings_aed"],
            "planned_monthly_savings_aed": savings_plan["planned_monthly_savings_aed"],
            "one_time_recoverable_aed": savings_opportunities["one_time_recoverable_savings_aed"],
            "active_emi_monthly_aed": emi_timeline["total_monthly_emi_aed"],
            "personalised_summary": personalised_summary,
        }

        return {
            "currency": "AED",
            "timezone": "Asia/Dubai",
            "window_months": window,
            "as_of_date": self.as_of_date.isoformat(),
            "accounting_metadata": {
                "decimal_precision": "2dp ROUND_HALF_UP",
                "deduplicated_overlapping_statement_rows": len(self.overlap_duplicates),
                "financed_original_purchases_excluded_count": len(self.financed_excluded_txs),
                "financed_original_purchases_excluded_aed": money_float(
                    q2(sum((t.amount for t in self.financed_excluded_txs), ZERO))
                ),
                "repayments_excluded_from_spend": True,
                "assumptions": [
                    "Credit card repayments are excluded from purchases and shown separately.",
                    "Merchant refunds reduce purchases; fee and interest reversals reduce bank charges.",
                    "Original purchases converted into instalment plans are excluded from regular purchases to prevent double counting.",
                    "Budget overruns and essential expenses are never automatically counted as recurring savings.",
                    "Potential savings, planned savings, and measured spending reductions are tracked separately.",
                ],
            },
            "monthly_summary": monthly_summary,
            "monthly_comparison": monthly_comparison,
            "category_changes": category_changes,
            "top_merchants": top_merchants,
            "spending_trends": spending_trends,
            "subscriptions": {
                "active_count": len(active_subs),
                "dismissed_count": len(subscriptions) - len(active_subs),
                "total_monthly_equivalent_aed": money_float(total_sub_monthly),
                "total_annualized_aed": money_float(q2(total_sub_monthly * Decimal("12"))),
                "items": subscriptions,
            },
            "subscription_price_increases": price_increases,
            "unusual_spending": unusual_spending,
            "possible_duplicates": possible_duplicates,
            "bank_fees_breakdown": bank_fees_breakdown,
            "savings_opportunities": savings_opportunities,
            "savings_plan": savings_plan,
            "alerts": alerts,
            "emi_timeline": emi_timeline,
            "savings_target": savings_target,
        }
