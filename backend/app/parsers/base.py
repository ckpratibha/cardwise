import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, date
from typing import Optional, List, Dict, Any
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
