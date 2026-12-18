import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, date
from typing import Optional, List, Dict, Any, Tuple
from dateutil import parser as dateutil_parser

@dataclass
class ParsedTransaction:
    raw_date: str
    parsed_date: date
    raw_description: str
    cleaned_description: str
    amount: float
    transaction_type: str # debit or credit
    hash_fingerprint: str
    original_row: Optional[Dict[str, Any]] = None

def parse_flexible_date(date_str: str, dayfirst: bool = True) -> Optional[date]:
    """Parse date from various bank formats (DD/MM/YYYY, DD/MM/YY, DD/MM, MM/DD/YYYY, YYYY-MM-DD, DD-Mon-YYYY, etc.)"""
    if not date_str:
        return None

    cleaned = str(date_str).strip()
    if not cleaned:
        return None

    # Guard: Do not mistake list indices, bullet prefixes ("1-", "2)"), standalone numbers, or decimals for dates
    if re.match(r'^\d{1,3}[-.)]?$', cleaned) or re.match(r'^\d+\.\d+$', cleaned):
        return None

    # Must contain date separators (/ or - or space) or have month name
    has_separator = any(c in cleaned for c in ['/', '-', ' '])
    has_month_name = any(m in cleaned.upper() for m in ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'])
    if not has_separator and not has_month_name:
        return None

    # Handle short DD/MM or DD-MM without year (e.g. Mashreq "28/10", "05/11", "12/11")
    short_dm = re.match(r'^(\d{1,2})[/-](\d{1,2})$', cleaned)
    if short_dm:
        a, b = int(short_dm.group(1)), int(short_dm.group(2))
        yr = date.today().year
        if dayfirst:
            if 1 <= a <= 31 and 1 <= b <= 12:
                try:
                    return date(yr, b, a)
                except ValueError:
                    pass
            if 1 <= a <= 12 and 1 <= b <= 31:
                try:
                    return date(yr, a, b)
                except ValueError:
                    pass
        else:
            if 1 <= a <= 12 and 1 <= b <= 31:
                try:
                    return date(yr, a, b)
                except ValueError:
                    pass
            if 1 <= a <= 31 and 1 <= b <= 12:
                try:
                    return date(yr, b, a)
                except ValueError:
                    pass
        return None

    # Try common explicit formats first (day-first prioritized for UAE/international statements)
    if dayfirst:
        common_formats = [
            "%Y-%m-%d", "%Y/%m/%d",
            "%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y",
            "%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y", "%m-%d-%y",
            "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d-%b-%y",
            "%b %d, %Y", "%B %d, %Y",
        ]
    else:
        common_formats = [
            "%Y-%m-%d", "%Y/%m/%d",
            "%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y", "%m-%d-%y",
            "%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y",
            "%b %d, %Y", "%B %d, %Y",
            "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d-%b-%y",
        ]

    for fmt in common_formats:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue

    # Fallback to dateutil parser
    try:
        dt = dateutil_parser.parse(cleaned, fuzzy=False, dayfirst=dayfirst)
        return dt.date()
    except Exception:
        # If fuzzy parsing is attempted, ensure year/month/day are reasonable
        try:
            dt = dateutil_parser.parse(cleaned, fuzzy=True, dayfirst=dayfirst)
            # Extra guard against single numbers being parsed into current day
            if cleaned.isdigit() or len(cleaned) <= 3:
                return None
            return dt.date()
        except Exception:
            return None

def parse_currency_amount(amount_str: Any) -> float:
    """Parse numerical amount from string with currency symbols, commas, parentheses (negative)"""
    if isinstance(amount_str, (int, float)):
        return float(amount_str)

    if not amount_str:
        return 0.0

    s = str(amount_str).strip()
    # Check for parentheses or trailing minus indicating negative: (123.45) or 123.45- -> -123.45
    is_negative = False
    if s.startswith('(') and s.endswith(')'):
        is_negative = True
        s = s[1:-1].strip()
    if s.endswith('-'):
        is_negative = True
        s = s[:-1].strip()

    # Remove currency symbols, commas, spaces
    s = re.sub(r'[^\d.-]', '', s)
    if not s or s == '-' or s == '.':
        return 0.0

    try:
        val = float(s)
        if is_negative:
            val = -abs(val)
        return val
    except ValueError:
        return 0.0

def compute_transaction_fingerprint(card_id: int, tx_date: date, amount: float, description: str) -> str:
    """
    Generate unique composite hash for deduplication.
    Identical card + date + amount + normalized description produces the exact same hash.
    """
    clean_desc = re.sub(r'[^a-zA-Z0-9]', '', description.lower())[:30]
    payload = f"{card_id}|{tx_date.isoformat()}|{round(abs(amount), 2)}|{clean_desc}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# Guards so consecutive equal-amount contra filtering never removes EMI conversions or real card bill repayments
_CONTRA_EMI_CONVERSION_RE = re.compile(
    r"\b(epp\s+conversion|emi\s+conversion|installment\s+conversion|instalment\s+conversion|"
    r"flexipay\s+conversion|easy\s+payment\s+conversion|converted\s+to\s+(?:emi|epp|installment|instalment))\b",
    re.IGNORECASE,
)
_CONTRA_BILL_REPAYMENT_RE = re.compile(
    r"\b(card\s+payment\s+received|payment\s+received|online\s+payment|autopay|auto\s+pay|"
    r"payment\s*[-–]\s*thank\s*you|bill\s+payment|direct\s+debit\s+payment)\b",
    re.IGNORECASE,
)
_CONTRA_FEE_WAIVER_RE = re.compile(
    r"\b(fee\s+(?:reversal|waiver|refund)|reversal\s+waiver|annual\s+fee\s+waiv|waived\s+fee|waiver)\b",
    re.IGNORECASE,
)


def is_offsetting_contra_pair(
    date_a: Optional[date],
    type_a: str,
    amt_a: float,
    desc_a: str,
    date_b: Optional[date],
    type_b: str,
    amt_b: float,
    desc_b: str,
) -> bool:
    """
    Identify zero-net back-to-back offsetting Credit + Debit contra entries on the exact same date
    with the exact same positive amount (e.g., Ajman Bank 'SPECIAL DEPOSIT ACCOUNT PROFIT AND BONUS 428.05 Cr'
    immediately followed by 'MURABAHA FINANCE PAYMENT DUE 428.05 Dr', or same-day voided authorizations).

    Explicitly preserves:
      - EMI / EPP conversion credits (handled separately to prevent financed lump-sum double-counting)
      - Legitimate card bill repayments that happen to match a same-day purchase amount
      - Explicit bank fee reversals / waivers (tracked separately in fee-waiver audit trails)
    """
    if date_a is None or date_b is None or date_a != date_b:
        return False
    ta = (type_a or "").strip().lower()
    tb = (type_b or "").strip().lower()
    if ta not in ("debit", "credit") or tb not in ("debit", "credit") or ta == tb:
        return False
    a_val = round(abs(float(amt_a or 0.0)), 2)
    b_val = round(abs(float(amt_b or 0.0)), 2)
    if a_val <= 0.0 or abs(a_val - b_val) >= 0.005:
        return False

    da = desc_a or ""
    db = desc_b or ""
    if _CONTRA_EMI_CONVERSION_RE.search(da) or _CONTRA_EMI_CONVERSION_RE.search(db):
        return False
    if _CONTRA_BILL_REPAYMENT_RE.search(da) or _CONTRA_BILL_REPAYMENT_RE.search(db):
        return False
    if _CONTRA_FEE_WAIVER_RE.search(da) or _CONTRA_FEE_WAIVER_RE.search(db):
        return False
    return True


def filter_offsetting_contra_pairs(rows: List[ParsedTransaction]) -> Tuple[List[ParsedTransaction], int]:
    """
    Remove consecutive same-date, equal-amount opposite-direction (Credit+Debit or Debit+Credit)
    zero-net contra pairs during statement parsing. Returns (filtered_rows, excluded_pairs_count).
    """
    filtered: List[ParsedTransaction] = []
    excluded_pairs = 0
    i = 0
    n = len(rows)
    while i < n:
        if i + 1 < n and is_offsetting_contra_pair(
            rows[i].parsed_date,
            rows[i].transaction_type,
            rows[i].amount,
            rows[i].cleaned_description,
            rows[i + 1].parsed_date,
            rows[i + 1].transaction_type,
            rows[i + 1].amount,
            rows[i + 1].cleaned_description,
        ):
            excluded_pairs += 1
            i += 2
            continue
        filtered.append(rows[i])
        i += 1
    return filtered, excluded_pairs
