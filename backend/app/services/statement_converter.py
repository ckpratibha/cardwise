"""
CardWise — Free Public PDF Bank Statement to Excel Converter Engine.

Supports both:
  1. Bank Account Statements (Current & Savings accounts — Opening/Closing/Running balances,
     Value Dates, Reference Numbers, Salary credits, Transfers, Cash withdrawals, Fees/VAT,
     Arabic & English descriptions, Dec->Jan year-end boundaries, repeated headers/pages).
  2. Credit Card Statements (Reusing CardWise's verified 11 UAE bank PDF parsers plus
     Wio Bank & ADIB signatures, adding Posting Date, Foreign Currency & Exchange Rate,
     EMI progress, 11-bucket Transaction Types, Reference Numbers, Source Page, and
     credit-card balance reconciliation).

Security & Privacy guarantees:
  - Strictly in-memory parsing; never writes guest PDFs or passwords to disk.
  - Validates %PDF- magic bytes, file size limits, page limits, and malformed documents.
  - Detects encrypted PDFs and scanned/image-only PDFs without bypassing encryption or
    sending documents to external services.
  - Guest-safe categorisation uses ONLY shared system rules (never accesses any user's
    saved CategoryRule rows or personal data).
  - Never fabricates balancing transactions to force reconciliation.
"""

from __future__ import annotations

import hashlib
import io
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

import pdfplumber
import pypdf

from ..categorization.engine import (
    BALANCE_TRANSFER_REGEX,
    INSTALLMENT_REGEX,
    NON_INSTALLMENT_TRANSFER_REGEX,
    SORTED_DEFAULT_RULES,
    clean_description,
    keyword_matches_description,
    normalize_display_merchant,
)
from ..config import CONVERTER_MAX_FILE_BYTES, CONVERTER_MAX_PAGES
from ..parsers.base import (
    ParsedTransaction,
    parse_flexible_date,
)
from ..parsers.pdf_parser import (
    InvalidPasswordError,
    PDFStatementParser,
    PasswordRequiredError,
    decode_cid_text,
    detect_uae_bank,
)
from ..services.financial_aggregation import (
    CASHBACK_CREDIT_RE,
    CREDIT_SHIELD_RE as INSURANCE_RE,
    EMI_CONVERSION_CREDIT_RE,
    INTEREST_CHARGE_RE as INTEREST_RE,
    REPAYMENT_RE,
    REVERSAL_CREDIT_RE as REVERSAL_OR_WAIVER_RE,
    VAT_ON_FEE_RE as VAT_RE,
    classify_charge_detail,
)

ISLAMIC_PROFIT_RE = re.compile(
    r"\b(murabaha\s+(?:profit|finance|charge)|islamic\s+profit|profit\s+charge|tawarruq\s+profit|wakala\s+profit)\b",
    re.IGNORECASE,
)

TWO_DP = Decimal("0.01")
ZERO = Decimal("0.00")


def D(val: Any) -> Decimal:
    if val is None or val == "":
        return ZERO
    if isinstance(val, Decimal):
        return val
    try:
        return Decimal(str(val).strip().replace(",", ""))
    except (InvalidOperation, ValueError):
        return ZERO


def q2(val: Decimal) -> Decimal:
    return val.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def money_float(val: Optional[Decimal]) -> Optional[float]:
    if val is None:
        return None
    return float(q2(val))


# ---------------------------------------------------------------------------
# Typed Customer-Friendly Exceptions (never expose raw stack traces)
# ---------------------------------------------------------------------------

class ConverterError(Exception):
    def __init__(self, code: str, user_message: str, status_code: int = 400):
        super().__init__(user_message)
        self.code = code
        self.user_message = user_message
        self.status_code = status_code


class ConverterPasswordRequired(ConverterError):
    def __init__(self):
        super().__init__(
            code="password_required",
            user_message="Your statement is password protected. Enter the PDF password provided by your bank.",
            status_code=401,
        )


class ConverterInvalidPassword(ConverterError):
    def __init__(self):
        super().__init__(
            code="invalid_password",
            user_message="That password did not unlock your statement. Please try again.",
            status_code=401,
        )


class ConverterScannedPDFError(ConverterError):
    def __init__(self):
        super().__init__(
            code="scanned_pdf",
            user_message="This appears to be a scanned statement. Please upload the original PDF downloaded from your bank.",
            status_code=422,
        )


# ---------------------------------------------------------------------------
# Supported Bank & Document Format Matrix (honest & verified)
# ---------------------------------------------------------------------------

SUPPORTED_BANKS_MATRIX: List[Dict[str, Any]] = [
    {
        "id": "enbd",
        "name": "Emirates NBD",
        "short_name": "Emirates NBD",
        "credit_card": "tested",
        "bank_account": "tested",
        "notes": "Credit cards (incl. Liv.) and Current/Savings account PDFs",
    },
    {
        "id": "adcb",
        "name": "ADCB",
        "short_name": "ADCB",
        "credit_card": "tested",
        "bank_account": "tested",
        "notes": "Touchpoints, Essential & Cashback credit cards and Current/Savings accounts",
    },
    {
        "id": "fab",
        "name": "FAB (First Abu Dhabi Bank)",
        "short_name": "FAB",
        "credit_card": "tested",
        "bank_account": "tested",
        "notes": "FAB credit cards and Current/Savings account PDFs",
    },
    {
        "id": "mashreq",
        "name": "Mashreq",
        "short_name": "Mashreq",
        "credit_card": "tested",
        "bank_account": "tested",
        "notes": "Mashreq & Mashreq Neo credit cards and bank account statements",
    },
    {
        "id": "hsbc",
        "name": "HSBC UAE",
        "short_name": "HSBC UAE",
        "credit_card": "tested",
        "bank_account": "tested",
        "notes": "Live+ & Cashback cards (incl. CID fonts) and HSBC UAE bank accounts",
    },
    {
        "id": "dib",
        "name": "Dubai Islamic Bank",
        "short_name": "DIB",
        "credit_card": "tested",
        "bank_account": "tested",
        "notes": "Al Islami covered cards and DIB Current/Savings accounts",
    },
    {
        "id": "ei",
        "name": "Emirates Islamic",
        "short_name": "Emirates Islamic",
        "credit_card": "tested",
        "bank_account": "tested",
        "notes": "RTA, Switch & Skywards cards and Emirates Islamic bank accounts",
    },
    {
        "id": "rakbank",
        "name": "RAKBANK",
        "short_name": "RAKBANK",
        "credit_card": "tested",
        "bank_account": "tested",
        "notes": "RAKBANK credit cards and Current/Savings account statements",
    },
    {
        "id": "cbd",
        "name": "Commercial Bank of Dubai",
        "short_name": "CBD",
        "credit_card": "tested",
        "bank_account": "tested",
        "notes": "CBD credit cards and bank account PDFs",
    },
    {
        "id": "ajman",
        "name": "Ajman Bank",
        "short_name": "Ajman Bank",
        "credit_card": "tested",
        "bank_account": "generic_fallback",
        "notes": "ULTRACASH credit cards (verified) & tabular bank accounts (generic fallback)",
    },
    {
        "id": "scb",
        "name": "Standard Chartered UAE",
        "short_name": "Standard Chartered",
        "credit_card": "tested",
        "bank_account": "generic_fallback",
        "notes": "SimplyCash credit cards (verified) & tabular bank accounts (generic fallback)",
    },
    {
        "id": "wio",
        "name": "Wio Bank",
        "short_name": "Wio Bank",
        "credit_card": "generic_fallback",
        "bank_account": "tested",
        "notes": "Wio Personal & Business account PDFs (tested) & Credit statements (generic fallback)",
    },
    {
        "id": "adib",
        "name": "ADIB (Abu Dhabi Islamic Bank)",
        "short_name": "ADIB",
        "credit_card": "tested",
        "bank_account": "tested",
        "notes": "ADIB Covered Cards and Current/Savings account PDFs",
    },
]

BANK_DROPDOWN_OPTIONS: List[str] = [b["name"] for b in SUPPORTED_BANKS_MATRIX] + [
    "Other UAE Bank",
    "International Bank",
]

# Normalize canonical bank labels from detect_uae_bank
_CANONICAL_BANK_MAP = {
    "FAB": "FAB (First Abu Dhabi Bank)",
    "Standard Chartered": "Standard Chartered UAE",
    "ADIB": "ADIB (Abu Dhabi Islamic Bank)",
}


def canonical_bank_name(raw_name: Optional[str]) -> Optional[str]:
    if not raw_name:
        return None
    return _CANONICAL_BANK_MAP.get(raw_name, raw_name)


# ---------------------------------------------------------------------------
# Data Structures
# ---------------------------------------------------------------------------

@dataclass
class ConvertedTransaction:
    transaction_date: date
    value_date: Optional[date] = None        # Bank account value date
    posting_date: Optional[date] = None      # Credit card posting date
    original_description: str = ""
    clean_merchant: str = ""
    reference_number: str = ""
    transaction_type: str = "Purchase"       # Human-readable classification
    direction: str = "debit"                 # 'debit' | 'credit'
    debit: Optional[Decimal] = None          # Positive magnitude when debit
    credit: Optional[Decimal] = None         # Positive magnitude when credit
    running_balance: Optional[Decimal] = None
    currency: str = "AED"
    original_foreign_amount: Optional[Decimal] = None
    original_currency: str = ""
    exchange_rate: Optional[Decimal] = None
    suggested_category: str = ""
    emi_info: str = ""
    bank: str = ""
    masked_identifier: str = ""
    source_page: int = 1
    review_flag: str = ""                    # Non-empty if row should appear in Review Required
    raw_bucket: str = "purchase"             # Internal bucket for summaries

    def to_preview_dict(self, statement_type: str) -> Dict[str, Any]:
        base = {
            "transaction_date": self.transaction_date.isoformat(),
            "original_description": self.original_description,
            "clean_merchant": self.clean_merchant,
            "reference_number": self.reference_number,
            "direction": self.direction,
            "debit": money_float(self.debit),
            "credit": money_float(self.credit),
            "currency": self.currency,
            "suggested_category": self.suggested_category,
            "bank": self.bank,
            "source_page": self.source_page,
            "review_flag": self.review_flag,
        }
        if statement_type == "bank_account":
            base["value_date"] = self.value_date.isoformat() if self.value_date else None
            base["running_balance"] = money_float(self.running_balance)
            base["masked_account"] = self.masked_identifier
        else:
            base["posting_date"] = self.posting_date.isoformat() if self.posting_date else None
            base["transaction_type"] = self.transaction_type
            base["original_foreign_amount"] = money_float(self.original_foreign_amount)
            base["original_currency"] = self.original_currency
            base["emi_info"] = self.emi_info
            base["masked_card"] = self.masked_identifier
        return base


@dataclass
class ConversionResult:
    bank_name: str
    bank_confidence: str                     # 'high' | 'uncertain'
    statement_type: str                      # 'bank_account' | 'credit_card'
    statement_type_confidence: str           # 'high' | 'uncertain'
    currency: str
    statement_start_date: Optional[date]
    statement_end_date: Optional[date]
    statement_issue_date: Optional[date]
    payment_due_date: Optional[date]
    masked_identifier: str
    table_structure: str
    total_pages: int
    pages_processed: int
    duplicate_pages_skipped: int
    include_categories: bool
    # Extracted statement summary figures (from document header/summary box)
    extracted_opening_balance: Optional[Decimal] = None
    extracted_closing_balance: Optional[Decimal] = None
    extracted_total_debits: Optional[Decimal] = None
    extracted_total_credits: Optional[Decimal] = None
    extracted_min_due: Optional[Decimal] = None
    extracted_total_due: Optional[Decimal] = None
    # Calculated figures (from extracted transactions)
    calculated_total_debits: Decimal = ZERO
    calculated_total_credits: Decimal = ZERO
    # Reconciliation
    reconciliation_status: str = "unable_to_verify"  # verified | review_recommended | unable_to_verify | incomplete
    reconciliation_label: str = "Unable to verify statement totals."
    reconciliation_notes: List[str] = field(default_factory=list)
    reconciliation_variance: Optional[Decimal] = None
    # Rows & review items
    transactions: List[ConvertedTransaction] = field(default_factory=list)
    review_items: List[Dict[str, Any]] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    is_sample: bool = False


# ---------------------------------------------------------------------------
# Guest-Safe Categorisation (ONLY shared system rules, ZERO user DB access!)
# ---------------------------------------------------------------------------

_CARDWISE_TO_CONVERTER_CAT = {
    "groceries": "Groceries",
    "food & dining": "Food and Dining",
    "fuel": "Fuel",
    "shopping & retail": "Shopping",
    "travel & lodging": "Travel",
    "insurance": "Insurance",
    "education": "Education",
    "school fees": "Education",
    "health & medical": "Healthcare",
    "bills & utilities": "Utilities",
    "rent & housing": "Rent",
    "telecommunications": "Telecommunications",
    "subscriptions & tech": "Subscriptions",
    "transportation & gas": "Transportation",
    "salik & parking": "Transportation",
    "vehicle maintenance": "Transportation",
    "government services": "Government Services",
    "remittances": "Transfers",
    "financial & fees": "Bank Fees",
    "payment & refund": "Card Repayments",
    "installments": "Instalments",
    "buy now pay later": "Shopping",
    "business expenses": "Uncategorised",
    "personal care & fitness": "Shopping",
    "entertainment": "Subscriptions",
    "other": "Uncategorised",
}

_SALARY_RE = re.compile(
    r"\b(salary|payroll|wps\s+salary|monthly\s+salary|remuneration|staff\s+salary|wages|sal\s+credit|راتب)\b",
    re.IGNORECASE,
)
_TRANSFER_RE = re.compile(
    r"\b(transfer|trf|ibft|swift|wire|telex|neft|rtgs|aani|ipp\s+transfer|inward\s+ipp|outward\s+ipp|"
    r"standing\s+order|remittance|al\s+ansari|lulu\s+exchange|uae\s+exchange|wall\s+street\s+exchange|"
    r"wise\.com|internal\s+transfer|account\s+transfer|fund\s+transfer|حوالة|تحويل)\b",
    re.IGNORECASE,
)
_RENT_RE = re.compile(
    r"\b(rent|ejari|landlord|tenancy|cheque\s+no|chq\s+no|emaar\s+properties|aldar|nakheel|damac|dubai\s+properties|إيجار)\b",
    re.IGNORECASE,
)
_TELECOM_RE = re.compile(
    r"\b(etisalat|e&|du\s+telecom|du\s+bill|du\s+prepaid|du\s+postpaid|virgin\s+mobile|اتصالات)\b",
    re.IGNORECASE,
)
_UTILITY_RE = re.compile(
    r"\b(dewa|sewa|fewa|addc|aadc|taqa|empower|emico?ol|tabreed|lootah\s+bc\s+gas|electricity|water\s+bill|كهرباء)\b",
    re.IGNORECASE,
)
_GOV_RE = re.compile(
    r"\b(gdrfa|icp|mohre|khda|tasheel|amer\s+center|dubai\s+police|abu\s+dhabi\s+police|municipality|"
    r"rta\s+fine|traffic\s+fine|emirates\s+id|ministry|vfs\s+global|دبي\s+الذكية|شرطة)\b",
    re.IGNORECASE,
)
_ATM_CASH_RE = re.compile(
    r"\b(atm\s+(?:cash|withdrawal|wdl)|cash\s+withdrawal|cash\s+deposit|cdm\s+deposit|سحب\s+نقدي)\b",
    re.IGNORECASE,
)
_CARD_BILL_PAYMENT_BANK_RE = re.compile(
    r"\b(credit\s+card\s+payment|card\s+bill\s+payment|cc\s+payment|visa\s+payment|mastercard\s+payment)\b",
    re.IGNORECASE,
)
_BANK_FEE_RE = re.compile(
    r"\b(bank\s+fee|service\s+fee|service\s+charge|monthly\s+fee|annual\s+(?:membership\s+)?fee|"
    r"late\s+(?:payment\s+)?fee|over\s*limit\s+fee|processing\s+fee|cash\s+advance\s+fee|"
    r"foreign\s+transaction\s+fee|fx\s+fee|dcc\s+fee|markup\s+fee|cheque\s+return|fall\s+below\s+fee|"
    r"sms\s+alert\s+fee|swift\s+charge|remittance\s+fee|vat\s+on|value\s+added\s+tax|رسوم)\b",
    re.IGNORECASE,
)
_REFUND_RE = re.compile(
    r"\b(refund|reversal|reversed|chargeback|dispute\s+credit|return\s+credit|استرداد)\b",
    re.IGNORECASE,
)
_EMI_PROGRESS_RE = re.compile(
    r"(?:\((\d{1,2})\s*/\s*(\d{1,2})\)|\b(\d{1,2})(?:st|nd|rd|th)?\s+of\s+(\d{1,2})\s+(?:installments?|instalments?)\b)",
    re.IGNORECASE,
)
_FX_INLINE_RE = re.compile(
    r"\b(USD|EUR|GBP|SAR|QAR|KWD|BHD|OMR|INR|CHF|AUD|CAD|SGD|JPY|TRY|EGP|PKR|PHP)\s+([0-9][0-9,]*\.\d{2})\b",
    re.IGNORECASE,
)
_EXCH_RATE_RE = re.compile(
    r"(?:exch(?:ange)?\s*rate|rate)\s*[:=]?\s*(\d+\.\d{2,6})",
    re.IGNORECASE,
)
_REF_TOKEN_RE = re.compile(
    r"\b((?:00S0-[A-Z0-9-]{6,}|(?:FT|TRN|TXN|REF|CHQ|SR|CIP|INV|PAY|POS)[A-Z0-9/-]{4,24}|T\d{8,14}|[0-9]{10,18}))\b",
    re.IGNORECASE,
)


def extract_emi_info(desc: str) -> str:
    if not desc:
        return ""
    m = _EMI_PROGRESS_RE.search(desc)
    if m:
        cur = m.group(1) or m.group(3)
        tot = m.group(2) or m.group(4)
        return f"Instalment {int(cur)} of {int(tot)}"
    if not NON_INSTALLMENT_TRANSFER_REGEX.search(desc) and INSTALLMENT_REGEX.search(desc):
        if BALANCE_TRANSFER_REGEX.search(desc):
            return "Balance Transfer"
        return "Instalment Plan"
    return ""


def classify_credit_card_tx_type(desc: str, direction: str, bank_name: Optional[str] = None) -> Tuple[str, str]:
    """
    Return (human_readable_transaction_type, internal_bucket) covering all 11 credit card types:
      Purchase, Card Repayment, Merchant Refund, Instalment Principal,
      Interest & Financing Charge, Insurance, Bank Fee, VAT, Cashback, Reversal, Other Credit.
    """
    d = desc or ""
    dir_low = (direction or "debit").lower()

    if dir_low == "credit":
        if EMI_CONVERSION_CREDIT_RE.search(d):
            return "Reversal", "reversal"
        if CASHBACK_CREDIT_RE.search(d):
            return "Cashback", "cashback_credit"
        if REVERSAL_OR_WAIVER_RE.search(d) and any(
            k in d.upper() for k in ("FEE", "INTEREST", "SHIELD", "FINANCE", "VAT", "CHARGE", "ANNUAL", "LATE")
        ):
            return "Reversal", "reversal"
        if _REFUND_RE.search(d):
            return "Merchant Refund", "merchant_refund"
        if REPAYMENT_RE.search(d) or re.match(r"^[A-Z]\d{8,12}$", d.strip()):
            return "Card Repayment", "card_repayment"
        # Remaining credit on a credit card: merchant refund if looks like a merchant, else Other Credit
        if any(w in d.upper() for w in ("ADJUSTMENT", "CREDIT NOTE", "BONUS", "PROFIT", "DEPOSIT", "TRANSFER")):
            return "Other Credit", "other_credit"
        return "Merchant Refund", "merchant_refund"

    # Debit direction — check charge taxonomy first (VAT, Insurance, Interest/Islamic profit, Bank Fees)
    if VAT_RE.search(d):
        return "VAT", "vat"
    if INSURANCE_RE.search(d):
        return "Insurance", "insurance"
    if INTEREST_RE.search(d) or ISLAMIC_PROFIT_RE.search(d):
        return "Interest & Financing Charge", "interest"
    if _BANK_FEE_RE.search(d):
        return "Bank Fee", "bank_fee"
    cd = classify_charge_detail(d, "debit", bank_name=bank_name)
    if cd and cd.is_charge:
        if cd.subtype in ("conventional_interest", "islamic_financing_profit"):
            return "Interest & Financing Charge", "interest"
        if cd.subtype == "credit_shield_takaful":
            return "Insurance", "insurance"
        if cd.subtype == "vat_and_taxes":
            return "VAT", "vat"
        return "Bank Fee", "bank_fee"

    if not NON_INSTALLMENT_TRANSFER_REGEX.search(d) and INSTALLMENT_REGEX.search(d):
        return "Instalment Principal", "emi_principal"

    return "Purchase", "purchase"


def categorize_guest_transaction(
    description: str,
    direction: str,
    statement_type: str,
    tx_type_label: str = "",
    include_categories: bool = True,
) -> str:
    """
    Guest-safe automatic expense categorisation using ONLY shared system rules.
    Never touches any customer's CategoryRule rows or database state.
    """
    if not include_categories:
        return ""
    d = clean_description(description or "")
    if not d:
        return "Uncategorised"

    dir_low = (direction or "debit").lower()

    # 1. Explicit financial transaction types take precedence over keyword matching
    if statement_type == "credit_card":
        if tx_type_label == "Card Repayment":
            return "Card Repayments"
        if tx_type_label == "Merchant Refund":
            return "Refunds"
        if tx_type_label == "Cashback":
            return "Refunds"
        if tx_type_label == "Reversal":
            return "Refunds"
        if tx_type_label == "Interest & Financing Charge":
            return "Interest"
        if tx_type_label == "Insurance":
            return "Insurance"
        if tx_type_label in ("Bank Fee", "VAT"):
            return "Bank Fees"
        if tx_type_label == "Instalment Principal":
            return "Instalments"

    # 2. Bank account specific directional rules
    if statement_type == "bank_account":
        if dir_low == "credit":
            if _SALARY_RE.search(d):
                return "Salary"
            if _REFUND_RE.search(d):
                return "Refunds"
            if _TRANSFER_RE.search(d):
                return "Transfers"
            if INTEREST_RE.search(d) or ISLAMIC_PROFIT_RE.search(d):
                return "Interest"
            return "Transfers"
        else:
            if _CARD_BILL_PAYMENT_BANK_RE.search(d):
                return "Card Repayments"
            if VAT_RE.search(d) or _BANK_FEE_RE.search(d):
                return "Bank Fees"
            if INTEREST_RE.search(d) or ISLAMIC_PROFIT_RE.search(d):
                return "Interest"
            if INSURANCE_RE.search(d):
                return "Insurance"
            if _RENT_RE.search(d):
                return "Rent"
            if _TRANSFER_RE.search(d):
                return "Transfers"
            if _ATM_CASH_RE.search(d):
                return "Transfers"

    # 3. High-precision UAE domain patterns
    if _TELECOM_RE.search(d):
        return "Telecommunications"
    if _UTILITY_RE.search(d):
        return "Utilities"
    if _GOV_RE.search(d):
        return "Government Services"
    if _RENT_RE.search(d):
        return "Rent"

    # 4. Shared token-aware CardWise default merchant rules (specificity ordered, zero substring bugs!)
    for kw, target_cat in SORTED_DEFAULT_RULES:
        t_low = target_cat.lower()
        if t_low == "payment & refund" and dir_low != "credit":
            continue
        if keyword_matches_description(kw, d):
            mapped = _CARDWISE_TO_CONVERTER_CAT.get(t_low)
            if mapped:
                return mapped

    return "Uncategorised"


# ---------------------------------------------------------------------------
# Document Metadata Detection Helpers
# ---------------------------------------------------------------------------

def _detect_statement_type(full_text: str) -> Tuple[str, str]:
    up = (full_text or "").upper()
    cc_signals = [
        ("CREDIT CARD STATEMENT", 5),
        ("COVERED CARD STATEMENT", 5),
        ("CREDIT LIMIT", 4),
        ("MINIMUM PAYMENT DUE", 4),
        ("MINIMUM AMOUNT DUE", 4),
        ("TOTAL PAYMENT DUE", 3),
        ("TOTAL AMOUNT DUE", 3),
        ("AVAILABLE CREDIT LIMIT", 4),
        ("CASH ADVANCE LIMIT", 4),
        ("CARD NUMBER", 2),
        ("PRIMARY CARD", 3),
        ("NEW BALANCE OUTSTANDING", 4),
        ("PREVIOUS BALANCE OUTSTANDING", 4),
        ("PAYMENT DUE DATE", 3),
        ("TOUCHPOINTS", 2),
        ("SIMPLYCASH", 3),
        ("ULTRACASH", 3),
    ]
    acct_signals = [
        ("CURRENT ACCOUNT", 5),
        ("SAVINGS ACCOUNT", 5),
        ("ACCOUNT STATEMENT", 4),
        ("STATEMENT OF ACCOUNT", 4),
        ("IBAN", 4),
        ("OPENING BALANCE", 4),
        ("CLOSING BALANCE", 4),
        ("RUNNING BALANCE", 4),
        ("BALANCE BROUGHT FORWARD", 4),
        ("BALANCE CARRIED FORWARD", 4),
        ("VALUE DATE", 3),
        ("LEDGER BALANCE", 4),
        ("AVAILABLE BALANCE", 3),
        ("SALARY", 2),
        ("CHEQUE", 2),
        ("WITHDRAWAL", 2),
        ("DEPOSIT", 2),
        ("ACCOUNT NUMBER", 3),
    ]
    cc_score = sum(w for marker, w in cc_signals if marker in up)
    acct_score = sum(w for marker, w in acct_signals if marker in up)

    if cc_score == 0 and acct_score == 0:
        return "bank_account", "uncertain"
    if cc_score > acct_score:
        conf = "high" if (cc_score >= 4 and cc_score - acct_score >= 2) else "uncertain"
        return "credit_card", conf
    if acct_score > cc_score:
        conf = "high" if (acct_score >= 4 and acct_score - cc_score >= 2) else "uncertain"
        return "bank_account", conf
    return "credit_card", "uncertain"


def _detect_currency(full_text: str, bank_name: Optional[str]) -> str:
    up = (full_text or "").upper()
    m = re.search(
        r"(?:ACCOUNT\s+CURRENCY|STATEMENT\s+CURRENCY|CURRENCY)\s*[:\-]?\s*(AED|USD|EUR|GBP|SAR|QAR|KWD|BHD|OMR|INR)\b",
        up,
    )
    if m:
        return m.group(1)
    counts = {
        cur: len(re.findall(rf"\b{cur}\b", up))
        for cur in ("AED", "USD", "EUR", "GBP", "SAR")
    }
    best_cur, best_cnt = max(counts.items(), key=lambda kv: kv[1])
    if best_cnt >= 2:
        return best_cur
    if bank_name or "AE" in up or "DUBAI" in up or "ABU DHABI" in up:
        return "AED"
    return best_cur if best_cnt > 0 else "AED"


def _extract_masked_identifier(full_text: str, statement_type: str) -> str:
    text = full_text or ""
    if statement_type == "credit_card":
        # Masked card formats: XXXX XXXX XXXX 6800, 4183 **** **** 4392, ending 4392
        m = re.search(r"(?:[X*•]{4}[\s\-]?){2,3}(\d{4})\b", text, re.IGNORECASE)
        if m:
            return f"•••• {m.group(1)}"
        m = re.search(r"\b\d{4}[\s\-]?(?:[X*•]{4}[\s\-]?){2}(\d{4})\b", text, re.IGNORECASE)
        if m:
            return f"•••• {m.group(1)}"
        m = re.search(r"(?:card\s*(?:no\.?|number|#)|ending\s+in)\s*[:\-]?\s*[A-Z0-9*\-\s]{0,20}(\d{4})\b", text, re.IGNORECASE)
        if m:
            return f"•••• {m.group(1)}"
        m = re.search(r"\b\d{4}[\s\-]\d{4}[\s\-]\d{4}[\s\-](\d{4})\b", text)
        if m:
            return f"•••• {m.group(1)}"
        return ""

    # Bank account: IBAN (AE + 21 digits) or account number -> ALWAYS masked to last 4 digits!
    m = re.search(r"\b(AE\d{2}[\s\-]?[0-9A-Z\s\-]{10,24}(\d{4}))\b", text, re.IGNORECASE)
    if m:
        return f"AE•• •••• •••• {m.group(2)}"
    m = re.search(r"(?:account\s*(?:no\.?|number|#)|a/c\s*(?:no\.?|#))\s*[:\-]?\s*[A-Z0-9*\-\s]{2,22}(\d{4})\b", text, re.IGNORECASE)
    if m:
        return f"•••• {m.group(1)}"
    return ""


_DATE_TOKEN_STR = (
    r"(?:\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}"
    r"|\d{4}[/\-.]\d{1,2}[/\-.]\d{1,2}"
    r"|\d{1,2}[\s\-]+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[\s,\-]+\d{2,4})"
)


def _extract_statement_dates(full_text: str) -> Dict[str, Optional[date]]:
    res: Dict[str, Optional[date]] = {
        "start_date": None,
        "end_date": None,
        "issue_date": None,
        "due_date": None,
    }
    text = full_text or ""

    # Period: "Statement Period: 01/11/2026 to 30/11/2026" or "From 20 Dec 2025 to 19 Jan 2026"
    m = re.search(
        rf"(?:statement\s+period|period|from)\s*[:\-]?\s*({_DATE_TOKEN_STR})\s*(?:to|\-|–|—|until)\s*({_DATE_TOKEN_STR})",
        text,
        re.IGNORECASE,
    )
    if m:
        res["start_date"] = parse_flexible_date(m.group(1))
        res["end_date"] = parse_flexible_date(m.group(2))

    # Issue / Statement date
    m = re.search(
        rf"(?:statement\s+(?:issue\s+)?date|issue\s+date|date\s+of\s+statement)\s*[:\-]?\s*({_DATE_TOKEN_STR})",
        text,
        re.IGNORECASE,
    )
    if m:
        res["issue_date"] = parse_flexible_date(m.group(1))

    # Payment Due Date
    m = re.search(
        rf"(?:payment\s+due\s+date|due\s+date)\s*[:\-]?\s*({_DATE_TOKEN_STR})",
        text,
        re.IGNORECASE,
    )
    if m:
        res["due_date"] = parse_flexible_date(m.group(1))

    return res


def _parse_signed_amount_token(token: str) -> Tuple[Optional[Decimal], Optional[str]]:
    """
    Parse an amount token supporting:
      - 1,234.56 / 1234.56
      - 1,234.56 CR / 1,234.56CR / 1,234.56 DR / 1,234.56DR
      - (1,234.56) -> negative/debit marker
      - 1,234.56- or 1,234.56 - or -1,234.56
      - +1,234.56
    Returns (positive_Decimal_magnitude, explicit_sign_hint: 'debit'|'credit'|'neg'|'pos'|None)
    """
    if not token:
        return None, None
    s = str(token).strip()
    if not s or s in ("-", "--", "N/A", "NIL"):
        return None, None

    # Strip leading currency symbols/codes
    s = re.sub(r"^(?:AED|USD|EUR|GBP|SAR|QAR|KWD|BHD|OMR|INR|DHS?|د\.إ)\s*", "", s, flags=re.IGNORECASE).strip()

    hint: Optional[str] = None
    if re.search(r"\bCR\b|CR$", s, re.IGNORECASE):
        hint = "credit"
        s = re.sub(r"\s*CR$", "", s, flags=re.IGNORECASE).strip()
    elif re.search(r"\bDR\b|DR$", s, re.IGNORECASE):
        hint = "debit"
        s = re.sub(r"\s*DR$", "", s, flags=re.IGNORECASE).strip()

    if s.startswith("(") and s.endswith(")"):
        hint = hint or "neg"
        s = s[1:-1].strip()
    elif s.endswith("-"):
        hint = hint or "neg"
        s = s[:-1].strip()
    elif s.startswith("-"):
        hint = hint or "neg"
        s = s[1:].strip()
    elif s.startswith("+"):
        hint = hint or "pos"
        s = s[1:].strip()

    # Must look like a numeric amount with optional thousands separators and 2 decimals (or integer for whole-number balances)
    if not re.match(r"^\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?$|^\d+(?:\.\d{1,2})?$", s):
        return None, None

    val = D(s)
    return q2(abs(val)), hint


def _extract_labeled_balance(full_text: str, patterns: List[str]) -> Optional[Decimal]:
    for pat in patterns:
        m = re.search(
            rf"(?:{pat})\s*[:\-]?\s*(?:AED|USD|EUR|GBP|SAR)?\s*(\(?[\-+]?\d[\d,]*\.\d{{2}}\)?(?:\s*(?:CR|DR|-))?)",
            full_text,
            re.IGNORECASE,
        )
        if m:
            amt, hint = _parse_signed_amount_token(m.group(1))
            if amt is not None:
                if hint in ("neg", "debit") and "balance" in pat.lower() and "opening" in pat.lower():
                    return -amt
                if hint == "neg":
                    return -amt
                return amt
    return None


def _resolve_yearless_date(
    raw_token: str,
    start_date: Optional[date],
    end_date: Optional[date],
    issue_date: Optional[date],
) -> Optional[date]:
    """
    Parse date tokens including yearless dates like '28 DEC' or '03/01' with accurate
    December -> January year-boundary inference from the statement period.
    """
    s = (raw_token or "").strip()
    if not s:
        return None

    # Check if already has a 2-digit or 4-digit year
    has_year = bool(
        re.search(r"\d{4}", s)
        or re.search(r"\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2}$", s)
        or re.search(r"\d{1,2}[\s\-]+[A-Za-z]{3,9}[\s\-]+\d{2}$", s)
    )
    if has_year:
        return parse_flexible_date(s)

    ref_end = end_date or issue_date or date.today()
    ref_start = start_date
    # Try parsing with ref_end.year first
    cand = parse_flexible_date(f"{s} {ref_end.year}")
    if not cand:
        # Try DD/MM
        m = re.match(r"^(\d{1,2})[/\-.](\d{1,2})$", s)
        if m:
            try:
                cand = date(ref_end.year, int(m.group(2)), int(m.group(1)))
            except ValueError:
                return None
    if not cand:
        return None

    # Year-boundary rule: if statement spans Dec->Jan (e.g., Dec 2025 to Jan 2026) and month is Oct/Nov/Dec
    if ref_start and ref_end and ref_start.year < ref_end.year:
        if cand.month >= ref_start.month:
            try:
                return date(ref_start.year, cand.month, cand.day)
            except ValueError:
                return cand
        return cand
    if cand > ref_end and (cand - ref_end).days > 45:
        try:
            return date(cand.year - 1, cand.month, cand.day)
        except ValueError:
            return cand
    return cand


# ---------------------------------------------------------------------------
# Bank Account Statement Extraction (Current & Savings Accounts)
# ---------------------------------------------------------------------------

_ACCT_SKIP_LINE_RE = re.compile(
    r"\b(opening\s+balance|closing\s+balance|balance\s+brought\s+forward|balance\s+carried\s+forward|"
    r"brought\s+forward|carried\s+forward|b/f\s+balance|c/f\s+balance|balance\s+b/f|balance\s+c/f|"
    r"total\s+debits?|total\s+credits?|total\s+withdrawals?|total\s+deposits?|"
    r"transaction\s+date|value\s+date|description|particulars|running\s+balance|"
    r"account\s+summary|statement\s+summary|statement\s+of\s+account|statement\s+period|"
    r"current\s+account\s+statement|savings\s+account\s+statement|credit\s+card\s+statement|"
    r"covered\s+card\s+statement|account\s+holder|cardholder\s*:|statement\s+issue\s+date|"
    r"bank\s+pjsc|bank\s+p\.j\.s\.c|islamic\s+bank\s+pjsc|central\s+bank\s+of\s+the\s+uae|"
    r"page\s+\d+\s+of\s+\d+|page\s+\d+\b|continued\s+(?:on|from)\s+(?:next|previous)\s+page|"
    r"iban|account\s+number|account\s+currency|branch\s+name|p\.o\.?\s*box|"
    r"for\s+enquiries|please\s+notify|terms\s+and\s+conditions|this\s+is\s+a\s+computer\s+generated|"
    r"end\s+of\s+statement|credit\s+limit|available\s+balance|ledger\s+balance)\b",
    re.IGNORECASE,
)

_PAGE_NUM_ONLY_RE = re.compile(r"^(?:page\s*)?\d+\s*(?:of|/)\s*\d+$|^-\s*\d+\s*-$", re.IGNORECASE)
_TABLE_COL_HEADER_RE = re.compile(
    r"\bdate\b.*\b(description|particulars|narration|details|debit|credit|amount|balance)\b",
    re.IGNORECASE,
)


def _normalize_chrome_line(ln: str) -> str:
    s = re.sub(r"\bpage\s+\d+\s*(?:of\s*\d+)?\b", "page #", (ln or "").strip().lower())
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _detect_repeated_page_chrome(pages_data: List[Dict[str, Any]]) -> set:
    """
    Identify repeated page headers and footers across multi-page statements
    (lines appearing near the top or bottom of >= 2 distinct pages).
    """
    if len(pages_data) < 2:
        return set()
    counts: Dict[str, int] = defaultdict(int)
    for pdata in pages_data:
        lines = [ln.strip() for ln in (pdata.get("text") or "").splitlines() if ln.strip()]
        if not lines:
            continue
        edge_lines = set()
        for ln in lines[:6] + lines[-5:]:
            # Never treat a real dated transaction row as repeated chrome
            if _LEADING_DATE_RE.match(ln) and _AMOUNT_TOKEN_RE.search(ln):
                continue
            norm = _normalize_chrome_line(ln)
            if len(norm) >= 4:
                edge_lines.add(norm)
        for norm in edge_lines:
            counts[norm] += 1
    return {norm for norm, cnt in counts.items() if cnt >= 2}


def _is_non_continuation_chrome(ln: str, repeated_chrome: set) -> bool:
    s = (ln or "").strip()
    if not s:
        return True
    if _PAGE_NUM_ONLY_RE.match(s):
        return True
    if _ACCT_SKIP_LINE_RE.search(s):
        return True
    if _TABLE_COL_HEADER_RE.search(s):
        return True
    if _normalize_chrome_line(s) in repeated_chrome:
        return True
    if re.match(r"^(?:page\s+\d+|continued|subtotal|sub-total|carried\s+forward|brought\s+forward|\*+|-+|_+)$", s, re.IGNORECASE):
        return True
    return False

_LEADING_DATE_RE = re.compile(
    r"^(\d{1,2}[/\-.]\d{1,2}(?:[/\-.]\d{2,4})?|\d{4}[/\-.]\d{1,2}[/\-.]\d{1,2}|"
    r"\d{1,2}[\s\-]+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*(?:[\s\-]+\d{2,4})?)\b",
    re.IGNORECASE,
)

_AMOUNT_TOKEN_RE = re.compile(
    r"(?:\(\s*\d{1,3}(?:,\d{3})*\.\d{2}\s*\)|[\-+]?\d{1,3}(?:,\d{3})*\.\d{2}(?:\s*(?:CR|DR|-))?|\d{4,}\.\d{2}(?:\s*(?:CR|DR|-))?)",
    re.IGNORECASE,
)


def _extract_bank_account_from_tables(
    pages_data: List[Dict[str, Any]],
    start_date: Optional[date],
    end_date: Optional[date],
    issue_date: Optional[date],
    opening_balance: Optional[Decimal],
    bank_name: str,
    masked_account: str,
    currency: str,
    include_categories: bool,
) -> Tuple[List[ConvertedTransaction], str, List[Dict[str, Any]]]:
    """
    Extract bank account rows from bordered PDF tables when clear Debit/Credit/Balance columns exist.
    """
    txs: List[ConvertedTransaction] = []
    review_items: List[Dict[str, Any]] = []
    prev_bal = opening_balance
    table_structure = ""

    for pdata in pages_data:
        page_num = pdata["page_num"]
        for table in pdata.get("tables") or []:
            if not table or len(table) < 2:
                continue
            # Locate header row
            header_idx = None
            col_map: Dict[str, Optional[int]] = {
                "date": None,
                "value_date": None,
                "desc": None,
                "ref": None,
                "debit": None,
                "credit": None,
                "amount": None,
                "balance": None,
            }
            for r_idx, row in enumerate(table[:5]):
                cells = [decode_cid_text(str(c or "")).strip().lower() for c in row]
                joined = " ".join(cells)
                if not any(k in joined for k in ("date", "description", "particulars", "narration", "details")):
                    continue
                for c_idx, cell in enumerate(cells):
                    if not cell:
                        continue
                    if "value" in cell and "date" in cell and col_map["value_date"] is None:
                        col_map["value_date"] = c_idx
                    elif ("date" in cell) and col_map["date"] is None:
                        col_map["date"] = c_idx
                    elif any(k in cell for k in ("description", "particulars", "narration", "details", "transaction")) and "date" not in cell and col_map["desc"] is None:
                        col_map["desc"] = c_idx
                    elif any(k in cell for k in ("ref", "cheque", "chq")) and col_map["ref"] is None:
                        col_map["ref"] = c_idx
                    elif any(k in cell for k in ("debit", "withdrawal", "dr", "paid out", "outflow")) and col_map["debit"] is None:
                        col_map["debit"] = c_idx
                    elif any(k in cell for k in ("credit", "deposit", "cr", "paid in", "inflow")) and col_map["credit"] is None:
                        col_map["credit"] = c_idx
                    elif "balance" in cell and col_map["balance"] is None:
                        col_map["balance"] = c_idx
                    elif "amount" in cell and col_map["amount"] is None:
                        col_map["amount"] = c_idx
                if col_map["date"] is not None and (
                    col_map["debit"] is not None
                    or col_map["credit"] is not None
                    or col_map["amount"] is not None
                ):
                    header_idx = r_idx
                    break

            if header_idx is None:
                continue

            if col_map["debit"] is not None and col_map["credit"] is not None:
                table_structure = "separate_debit_credit_balance" if col_map["balance"] is not None else "separate_debit_credit"
            else:
                table_structure = "combined_amount_balance"

            for row in table[header_idx + 1 :]:
                cells = [decode_cid_text(str(c or "")).strip() for c in row]
                if not any(cells):
                    continue
                row_joined = " ".join(cells)
                if _ACCT_SKIP_LINE_RE.search(row_joined):
                    # Capture opening balance if table starts with Opening Balance row
                    if "opening balance" in row_joined.lower() or "brought forward" in row_joined.lower():
                        if col_map["balance"] is not None and col_map["balance"] < len(cells):
                            b_amt, b_hint = _parse_signed_amount_token(cells[col_map["balance"]])
                            if b_amt is not None and prev_bal is None:
                                prev_bal = -b_amt if b_hint == "neg" else b_amt
                    continue

                raw_date = cells[col_map["date"]] if col_map["date"] < len(cells) else ""
                tx_date = _resolve_yearless_date(raw_date, start_date, end_date, issue_date)
                if not tx_date:
                    # Continuation line of previous transaction description
                    if txs and col_map["desc"] is not None and col_map["desc"] < len(cells) and cells[col_map["desc"]]:
                        extra = clean_description(cells[col_map["desc"]])
                        if extra and not _ACCT_SKIP_LINE_RE.search(extra):
                            txs[-1].original_description = clean_description(f"{txs[-1].original_description} {extra}")
                            txs[-1].clean_merchant = normalize_display_merchant(txs[-1].original_description)
                    continue

                val_date = None
                if col_map["value_date"] is not None and col_map["value_date"] < len(cells):
                    val_date = _resolve_yearless_date(cells[col_map["value_date"]], start_date, end_date, issue_date)

                desc = clean_description(cells[col_map["desc"]]) if col_map["desc"] is not None and col_map["desc"] < len(cells) else ""
                ref_num = clean_description(cells[col_map["ref"]]) if col_map["ref"] is not None and col_map["ref"] < len(cells) else ""
                if not ref_num and desc:
                    rm = _REF_TOKEN_RE.search(desc)
                    if rm:
                        ref_num = rm.group(1)

                debit_val: Optional[Decimal] = None
                credit_val: Optional[Decimal] = None
                run_bal: Optional[Decimal] = None

                if col_map["balance"] is not None and col_map["balance"] < len(cells):
                    b_amt, b_hint = _parse_signed_amount_token(cells[col_map["balance"]])
                    if b_amt is not None:
                        run_bal = -b_amt if b_hint == "neg" else b_amt

                if col_map["debit"] is not None and col_map["debit"] < len(cells):
                    d_amt, _ = _parse_signed_amount_token(cells[col_map["debit"]])
                    if d_amt is not None and d_amt > ZERO:
                        debit_val = d_amt
                if col_map["credit"] is not None and col_map["credit"] < len(cells):
                    c_amt, _ = _parse_signed_amount_token(cells[col_map["credit"]])
                    if c_amt is not None and c_amt > ZERO:
                        credit_val = c_amt

                if debit_val is None and credit_val is None and col_map["amount"] is not None and col_map["amount"] < len(cells):
                    a_amt, a_hint = _parse_signed_amount_token(cells[col_map["amount"]])
                    if a_amt is not None and a_amt > ZERO:
                        if a_hint in ("credit", "pos"):
                            credit_val = a_amt
                        elif a_hint in ("debit", "neg"):
                            debit_val = a_amt
                        elif prev_bal is not None and run_bal is not None:
                            delta = q2(run_bal - prev_bal)
                            if abs(delta - a_amt) <= Decimal("0.02"):
                                credit_val = a_amt
                            elif abs(delta + a_amt) <= Decimal("0.02"):
                                debit_val = a_amt
                            else:
                                debit_val = a_amt
                        else:
                            debit_val = a_amt

                if debit_val is None and credit_val is None:
                    continue

                review_flag = ""
                if debit_val is not None and credit_val is not None:
                    # Never include both debit and credit on one ordinary row
                    review_flag = "Both debit and credit values appeared on this row — verify direction."
                    if prev_bal is not None and run_bal is not None:
                        delta = q2(run_bal - prev_bal)
                        if delta < ZERO:
                            credit_val = None
                        else:
                            debit_val = None
                    else:
                        credit_val = None

                direction = "credit" if credit_val is not None else "debit"
                if prev_bal is not None and run_bal is not None:
                    expected_bal = q2(prev_bal + (credit_val or ZERO) - (debit_val or ZERO))
                    if abs(expected_bal - run_bal) > Decimal("0.02"):
                        review_flag = (
                            f"Running balance mismatch (expected {currency} {expected_bal:,.2f}, "
                            f"statement shows {currency} {run_bal:,.2f})."
                        )
                        review_items.append({
                            "source_page": page_num,
                            "transaction_date": tx_date.isoformat(),
                            "description": desc,
                            "reason": review_flag,
                            "suggested_action": "Verify debit/credit direction and check for missing adjacent rows.",
                        })

                if run_bal is not None:
                    prev_bal = run_bal

                cat = categorize_guest_transaction(desc, direction, "bank_account", include_categories=include_categories)
                txs.append(
                    ConvertedTransaction(
                        transaction_date=tx_date,
                        value_date=val_date,
                        original_description=desc,
                        clean_merchant=normalize_display_merchant(desc),
                        reference_number=ref_num,
                        transaction_type="Credit" if direction == "credit" else "Debit",
                        direction=direction,
                        debit=debit_val,
                        credit=credit_val,
                        running_balance=run_bal,
                        currency=currency,
                        suggested_category=cat,
                        bank=bank_name,
                        masked_identifier=masked_account,
                        source_page=page_num,
                        review_flag=review_flag,
                        raw_bucket="credit" if direction == "credit" else "debit",
                    )
                )

    return txs, table_structure or "text_ledger", review_items


def _extract_bank_account_from_text(
    pages_data: List[Dict[str, Any]],
    start_date: Optional[date],
    end_date: Optional[date],
    issue_date: Optional[date],
    opening_balance: Optional[Decimal],
    bank_name: str,
    masked_account: str,
    currency: str,
    include_categories: bool,
) -> Tuple[List[ConvertedTransaction], str, List[Dict[str, Any]]]:
    """
    Smart text-line parser for unbordered / zebra-striped UAE bank account PDFs.
    Supports:
      - Transaction Date + optional Value Date
      - Multi-line wrapped descriptions (English & Arabic)
      - Trailing Debit / Credit + Running Balance OR combined DR/CR/signed/parenthesized amount + Running Balance
      - Decimal running-balance continuity inference & validation
    """
    txs: List[ConvertedTransaction] = []
    review_items: List[Dict[str, Any]] = []
    prev_bal = opening_balance
    seen_running_bal = False
    seen_dr_cr = False
    repeated_chrome = _detect_repeated_page_chrome(pages_data)

    for p_idx, pdata in enumerate(pages_data):
        page_num = pdata["page_num"]
        lines = [ln.strip() for ln in (pdata.get("text") or "").splitlines() if ln.strip()]
        # Detect if this page (especially page 2+) has a repeated table header near the top
        header_line_idx = -1
        for i_ln, cand_ln in enumerate(lines[:12]):
            if _TABLE_COL_HEADER_RE.search(cand_ln):
                header_line_idx = i_ln
                break

        for i_ln, ln in enumerate(lines):
            if re.search(r"end\s+of\s+statement", ln, re.IGNORECASE):
                break
            # Check opening balance / brought-forward / carried-forward lines inside ledger
            if re.search(r"\b(opening\s+balance|balance\s+brought\s+forward|brought\s+forward)\b", ln, re.IGNORECASE):
                amts = list(_AMOUNT_TOKEN_RE.finditer(ln))
                if amts and prev_bal is None:
                    b_val, b_hint = _parse_signed_amount_token(amts[-1].group(0))
                    if b_val is not None:
                        prev_bal = -b_val if b_hint == "neg" else b_val
                continue
            if re.search(r"\b(balance\s+carried\s+forward|carried\s+forward|c/f\s+balance|balance\s+c/f)\b", ln, re.IGNORECASE):
                continue
            if _is_non_continuation_chrome(ln, repeated_chrome):
                continue

            dm = _LEADING_DATE_RE.match(ln)
            if not dm:
                # Never append page-top banner lines (above repeated column header on page 2+) to the previous page's transaction!
                if p_idx > 0 and header_line_idx >= 0 and i_ln < header_line_idx:
                    continue
                # Continuation line for previous transaction description (multi-line wrapped merchant/narrative, incl. genuine cross-page continuation)
                if txs and not _AMOUNT_TOKEN_RE.search(ln) and len(ln) >= 2:
                    txs[-1].original_description = clean_description(f"{txs[-1].original_description} {ln}")
                    txs[-1].clean_merchant = normalize_display_merchant(txs[-1].original_description)
                    if not txs[-1].reference_number:
                        rm = _REF_TOKEN_RE.search(ln)
                        if rm:
                            txs[-1].reference_number = rm.group(1)
                    # Re-evaluate suggested category with full wrapped description
                    txs[-1].suggested_category = categorize_guest_transaction(
                        txs[-1].original_description,
                        txs[-1].direction,
                        "bank_account",
                        include_categories=include_categories,
                    )
                continue

            tx_date = _resolve_yearless_date(dm.group(1), start_date, end_date, issue_date)
            if not tx_date:
                continue

            rest = ln[dm.end() :].strip()
            # Optional second date = Value Date
            val_date: Optional[date] = None
            dm2 = _LEADING_DATE_RE.match(rest)
            if dm2:
                cand_v = _resolve_yearless_date(dm2.group(1), start_date, end_date, issue_date)
                if cand_v:
                    val_date = cand_v
                    rest = rest[dm2.end() :].strip()

            amt_matches = list(_AMOUNT_TOKEN_RE.finditer(rest))
            if not amt_matches:
                # Guard: dated line with non-empty text but no parseable amount — flag if looks like broken transaction
                if len(rest) >= 8 and re.search(r"\d", rest) and not _is_non_continuation_chrome(rest, repeated_chrome):
                    review_items.append({
                        "source_page": page_num,
                        "transaction_date": tx_date.isoformat(),
                        "description": rest[:120],
                        "reason": "Dated line could not be parsed cleanly because no standard decimal amount was detected.",
                        "suggested_action": "Check the original PDF page to confirm whether a transaction amount was split or omitted.",
                    })
                continue

            # Isolate trailing numeric columns from the description
            # Typically: [description] [amount] [running_balance] OR [description] [amount (DR/CR)]
            parsed_amts: List[Tuple[Decimal, Optional[str], int, int]] = []
            for m in amt_matches:
                v, h = _parse_signed_amount_token(m.group(0))
                if v is not None:
                    parsed_amts.append((v, h, m.start(), m.end()))
            if not parsed_amts:
                continue

            # Take up to last 2 trailing numbers (amount + running_balance), unless 3 numbers where 2nd is 0.00
            if len(parsed_amts) >= 2:
                # Check if last 2 numbers are contiguous at the end of the line
                tail = parsed_amts[-2:]
                desc_cut = tail[0][2]
                # If there are 3 trailing numbers like `0.00  18,500.00  43,500.00` (debit, credit, balance)
                if len(parsed_amts) >= 3:
                    t3 = parsed_amts[-3:]
                    between_0_1 = rest[t3[0][3] : t3[1][2]].strip()
                    between_1_2 = rest[t3[1][3] : t3[2][2]].strip()
                    if not between_0_1 and not between_1_2 and (t3[0][0] == ZERO or t3[1][0] == ZERO):
                        desc_cut = t3[0][2]
                        d_amt = t3[0][0] if t3[0][0] > ZERO else None
                        c_amt = t3[1][0] if t3[1][0] > ZERO else None
                        run_bal = -t3[2][0] if t3[2][1] == "neg" else t3[2][0]
                        seen_running_bal = True
                        amt_val = d_amt or c_amt
                        amt_hint = "debit" if d_amt else "credit"
                        parsed_pair = (amt_val, amt_hint, run_bal)
                    else:
                        parsed_pair = None
                else:
                    parsed_pair = None

                if parsed_pair is None:
                    between = rest[tail[0][3] : tail[1][2]].strip()
                    # Strip currency code between amount and balance if present
                    between_clean = re.sub(r"\b(?:AED|USD|EUR|GBP|SAR|CR|DR)\b", "", between, flags=re.IGNORECASE).strip()
                    if not between_clean:
                        amt_val, amt_hint = tail[0][0], tail[0][1]
                        run_bal = -tail[1][0] if tail[1][1] == "neg" else tail[1][0]
                        seen_running_bal = True
                        parsed_pair = (amt_val, amt_hint, run_bal)
                    else:
                        desc_cut = parsed_amts[-1][2]
                        parsed_pair = (parsed_amts[-1][0], parsed_amts[-1][1], None)
            else:
                desc_cut = parsed_amts[-1][2]
                parsed_pair = (parsed_amts[-1][0], parsed_amts[-1][1], None)

            amt_val, amt_hint, run_bal = parsed_pair
            if amt_val is None or amt_val <= ZERO:
                continue

            desc_raw = clean_description(rest[:desc_cut])
            # Strip trailing standalone currency code from description
            desc_raw = re.sub(r"\s+(?:AED|USD|EUR|GBP|SAR)$", "", desc_raw, flags=re.IGNORECASE).strip()
            if not desc_raw:
                continue

            # Extract reference number if present at start or inside description
            ref_num = ""
            rm = _REF_TOKEN_RE.search(desc_raw)
            if rm:
                ref_num = rm.group(1)

            # Determine exact Debit vs Credit direction
            direction = "debit"
            review_flag = ""
            if amt_hint in ("credit", "pos"):
                direction = "credit"
                if amt_hint == "credit":
                    seen_dr_cr = True
            elif amt_hint in ("debit", "neg"):
                direction = "debit"
                if amt_hint == "debit":
                    seen_dr_cr = True
            elif prev_bal is not None and run_bal is not None:
                delta = q2(run_bal - prev_bal)
                if abs(delta - amt_val) <= Decimal("0.02"):
                    direction = "credit"
                elif abs(delta + amt_val) <= Decimal("0.02"):
                    direction = "debit"
                else:
                    # Fallback to directional keywords + flag for review!
                    if _SALARY_RE.search(desc_raw) or _REFUND_RE.search(desc_raw) or re.search(r"\b(inward|deposit|credit|received)\b", desc_raw, re.IGNORECASE):
                        direction = "credit"
                    else:
                        direction = "debit"
                    review_flag = (
                        f"Direction inferred with running balance variance "
                        f"(prev {prev_bal:,.2f}, curr {run_bal:,.2f}, amount {amt_val:,.2f})."
                    )
            else:
                if _SALARY_RE.search(desc_raw) or _REFUND_RE.search(desc_raw) or re.search(r"\b(inward|cash\s+deposit|credit\s+transfer)\b", desc_raw, re.IGNORECASE):
                    direction = "credit"
                else:
                    direction = "debit"

            debit_val = amt_val if direction == "debit" else None
            credit_val = amt_val if direction == "credit" else None

            # Running balance continuity verification
            if prev_bal is not None and run_bal is not None and not review_flag:
                expected_bal = q2(prev_bal + (credit_val or ZERO) - (debit_val or ZERO))
                if abs(expected_bal - run_bal) > Decimal("0.02"):
                    review_flag = (
                        f"Running balance mismatch (expected {currency} {expected_bal:,.2f}, "
                        f"statement shows {currency} {run_bal:,.2f})."
                    )

            if review_flag:
                review_items.append({
                    "source_page": page_num,
                    "transaction_date": tx_date.isoformat(),
                    "description": desc_raw,
                    "reason": review_flag,
                    "suggested_action": "Verify debit/credit direction and check surrounding rows.",
                })

            if run_bal is not None:
                prev_bal = run_bal

            cat = categorize_guest_transaction(desc_raw, direction, "bank_account", include_categories=include_categories)
            txs.append(
                ConvertedTransaction(
                    transaction_date=tx_date,
                    value_date=val_date,
                    original_description=desc_raw,
                    clean_merchant=normalize_display_merchant(desc_raw),
                    reference_number=ref_num,
                    transaction_type="Credit" if direction == "credit" else "Debit",
                    direction=direction,
                    debit=debit_val,
                    credit=credit_val,
                    running_balance=run_bal,
                    currency=currency,
                    suggested_category=cat,
                    bank=bank_name,
                    masked_identifier=masked_account,
                    source_page=page_num,
                    review_flag=review_flag,
                    raw_bucket="credit" if direction == "credit" else "debit",
                )
            )

    if seen_dr_cr:
        struct = "combined_dr_cr_balance" if seen_running_bal else "combined_dr_cr"
    elif seen_running_bal:
        struct = "separate_debit_credit_balance"
    else:
        struct = "text_ledger"

    return txs, struct, review_items


# ---------------------------------------------------------------------------
# Credit Card Statement Extraction (Reusing Verified PDFStatementParser)
# ---------------------------------------------------------------------------

def _enrich_credit_card_rows(
    parsed_txs: List[ParsedTransaction],
    pages_data: List[Dict[str, Any]],
    start_date: Optional[date],
    end_date: Optional[date],
    issue_date: Optional[date],
    bank_name: str,
    masked_card: str,
    currency: str,
    include_categories: bool,
) -> List[ConvertedTransaction]:
    """
    Enrich parsed credit card rows with source_page, posting_date, foreign currency,
    exchange rate, reference number, EMI progress, 11-bucket Transaction Type, and
    guest-safe suggested category.
    """
    # Build per-page line index for accurate source_page, posting_date & FX extraction
    page_lines: List[Tuple[int, str]] = []
    for pdata in pages_data:
        for ln in (pdata.get("text") or "").splitlines():
            s = ln.strip()
            if s:
                page_lines.append((pdata["page_num"], s))

    out: List[ConvertedTransaction] = []
    search_cursor = 0

    for pt in parsed_txs:
        orig_desc = clean_description(pt.raw_description or pt.cleaned_description or "")
        clean_desc = clean_description(pt.cleaned_description or pt.raw_description or "")
        amt = q2(D(abs(pt.amount)))
        if amt <= ZERO:
            continue
        direction = "credit" if (pt.transaction_type or "debit").lower() == "credit" else "debit"

        # Match source page, optional posting date, and optional foreign currency / exchange rate
        src_page = 1
        posting_date: Optional[date] = None
        fx_amt: Optional[Decimal] = None
        fx_cur = ""
        exch_rate: Optional[Decimal] = None
        amt_str_plain = f"{amt:.2f}"
        amt_str_comma = f"{amt:,.2f}"
        key_token = (clean_desc.split()[0] if clean_desc.split() else "").upper()

        matched_line_idx: Optional[int] = None
        for idx in range(search_cursor, len(page_lines)):
            pnum, pln = page_lines[idx]
            if (amt_str_comma in pln or amt_str_plain in pln) and (not key_token or key_token[:5] in pln.upper()):
                src_page = pnum
                matched_line_idx = idx
                search_cursor = idx
                break
        if matched_line_idx is None:
            for idx, (pnum, pln) in enumerate(page_lines):
                if (amt_str_comma in pln or amt_str_plain in pln) and (not key_token or key_token[:4] in pln.upper()):
                    src_page = pnum
                    matched_line_idx = idx
                    break

        if matched_line_idx is not None:
            _, matched_ln = page_lines[matched_line_idx]
            # Check for dual date (Tx Date + Posting Date)
            dm1 = _LEADING_DATE_RE.match(matched_ln)
            if dm1:
                after1 = matched_ln[dm1.end() :].strip()
                dm2 = _LEADING_DATE_RE.match(after1)
                if dm2:
                    p_cand = _resolve_yearless_date(dm2.group(1), start_date, end_date, issue_date)
                    if p_cand:
                        posting_date = p_cand

            # Check inline FX or next 2 lines for FX/exchange rate
            fx_blob = matched_ln
            for look_ahead in (1, 2):
                if matched_line_idx + look_ahead < len(page_lines):
                    nxt_p, nxt_ln = page_lines[matched_line_idx + look_ahead]
                    if nxt_p == src_page and not _LEADING_DATE_RE.match(nxt_ln):
                        fx_blob += " " + nxt_ln
            fx_m = _FX_INLINE_RE.search(fx_blob)
            if fx_m and fx_m.group(1).upper() != currency.upper():
                fx_cur = fx_m.group(1).upper()
                fx_amt = q2(D(fx_m.group(2)))
            er_m = _EXCH_RATE_RE.search(fx_blob)
            if er_m:
                exch_rate = D(er_m.group(1))

        # Also check inline FX inside raw_description itself
        if not fx_cur:
            fx_m2 = _FX_INLINE_RE.search(orig_desc)
            if fx_m2 and fx_m2.group(1).upper() != currency.upper():
                fx_cur = fx_m2.group(1).upper()
                fx_amt = q2(D(fx_m2.group(2)))

        # Reference number
        ref_num = ""
        rm = _REF_TOKEN_RE.search(orig_desc)
        if rm:
            ref_num = rm.group(1)

        tx_type_label, raw_bucket = classify_credit_card_tx_type(clean_desc, direction, bank_name=bank_name)
        emi_info = extract_emi_info(clean_desc) if raw_bucket == "emi_principal" or INSTALLMENT_REGEX.search(clean_desc) else ""
        s_cat = categorize_guest_transaction(
            clean_desc,
            direction,
            "credit_card",
            tx_type_label=tx_type_label,
            include_categories=include_categories,
        )

        out.append(
            ConvertedTransaction(
                transaction_date=pt.parsed_date,
                posting_date=posting_date,
                original_description=orig_desc,
                clean_merchant=normalize_display_merchant(clean_desc),
                reference_number=ref_num,
                transaction_type=tx_type_label,
                direction=direction,
                debit=amt if direction == "debit" else None,
                credit=amt if direction == "credit" else None,
                running_balance=None,  # Never invent running account balances for credit cards
                currency=currency,
                original_foreign_amount=fx_amt,
                original_currency=fx_cur,
                exchange_rate=exch_rate,
                suggested_category=s_cat,
                emi_info=emi_info,
                bank=bank_name,
                masked_identifier=masked_card,
                source_page=src_page,
                review_flag="",
                raw_bucket=raw_bucket,
            )
        )

    return out


# ---------------------------------------------------------------------------
# Reconciliation Engine (Decimal-Safe, Never Fabricates Balancing Rows)
# ---------------------------------------------------------------------------

def _run_reconciliation(result: ConversionResult) -> None:
    tot_dr = sum((t.debit or ZERO for t in result.transactions), ZERO)
    tot_cr = sum((t.credit or ZERO for t in result.transactions), ZERO)
    result.calculated_total_debits = q2(tot_dr)
    result.calculated_total_credits = q2(tot_cr)

    notes: List[str] = []
    if not result.transactions:
        result.reconciliation_status = "incomplete"
        result.reconciliation_label = "Conversion incomplete."
        notes.append("No posted transactions could be extracted from this PDF.")
        result.reconciliation_notes = notes
        return

    has_row_flags = bool(result.review_items) or any(t.review_flag for t in result.transactions)

    if result.statement_type == "bank_account":
        ob = result.extracted_opening_balance
        cb = result.extracted_closing_balance
        if ob is not None and cb is not None:
            computed_cb = q2(ob + result.calculated_total_credits - result.calculated_total_debits)
            variance = q2(computed_cb - cb)
            result.reconciliation_variance = variance
            if abs(variance) <= Decimal("0.01") and not has_row_flags:
                result.reconciliation_status = "verified"
                result.reconciliation_label = "Verified against statement totals."
                notes.append(
                    f"Opening ({result.currency} {ob:,.2f}) + Credits ({result.currency} {result.calculated_total_credits:,.2f}) "
                    f"- Debits ({result.currency} {result.calculated_total_debits:,.2f}) = Closing ({result.currency} {cb:,.2f})."
                )
            elif abs(variance) <= Decimal("0.01") and has_row_flags:
                result.reconciliation_status = "review_recommended"
                result.reconciliation_label = "Converted - review recommended."
                notes.append("Overall closing balance matches, but one or more rows were flagged for review.")
            else:
                result.reconciliation_status = "review_recommended"
                result.reconciliation_label = "Converted - review recommended."
                notes.append(
                    f"Calculated closing balance ({result.currency} {computed_cb:,.2f}) differs from statement "
                    f"closing balance ({result.currency} {cb:,.2f}) by {result.currency} {abs(variance):,.2f}."
                )
                result.review_items.append({
                    "source_page": 1,
                    "transaction_date": (result.statement_end_date or result.transactions[-1].transaction_date).isoformat(),
                    "description": "Statement Balance Reconciliation",
                    "reason": notes[-1],
                    "suggested_action": "Check whether a transaction row or balance line was skipped or split across pages.",
                })
        else:
            if has_row_flags:
                result.reconciliation_status = "review_recommended"
                result.reconciliation_label = "Converted - review recommended."
                notes.append("Opening or closing balance was not found, and one or more rows need review.")
            else:
                result.reconciliation_status = "unable_to_verify"
                result.reconciliation_label = "Unable to verify statement totals."
                notes.append("Transactions were extracted, but opening/closing balances were not detected on the statement to cross-check.")
    else:
        # Credit card accounting: Previous Balance + Posted Debits - Posted Credits = Closing Balance
        pb = result.extracted_opening_balance
        cb = result.extracted_closing_balance
        if pb is not None and cb is not None:
            computed_cb = q2(pb + result.calculated_total_debits - result.calculated_total_credits)
            variance = q2(computed_cb - cb)
            result.reconciliation_variance = variance
            if abs(variance) <= Decimal("0.01") and not has_row_flags:
                result.reconciliation_status = "verified"
                result.reconciliation_label = "Verified against statement totals."
                notes.append(
                    f"Previous Balance ({result.currency} {pb:,.2f}) + Posted Debits ({result.currency} {result.calculated_total_debits:,.2f}) "
                    f"- Posted Credits ({result.currency} {result.calculated_total_credits:,.2f}) = Closing Balance ({result.currency} {cb:,.2f})."
                )
            else:
                result.reconciliation_status = "review_recommended"
                result.reconciliation_label = "Converted - review recommended."
                notes.append(
                    f"Calculated closing balance ({result.currency} {computed_cb:,.2f}) differs from statement "
                    f"closing balance ({result.currency} {cb:,.2f}) by {result.currency} {abs(variance):,.2f}. "
                    "Some credit card statements include unbilled instalment balances or summary adjustments."
                )
                result.review_items.append({
                    "source_page": 1,
                    "transaction_date": (result.statement_end_date or result.transactions[-1].transaction_date).isoformat(),
                    "description": "Credit Card Balance Reconciliation",
                    "reason": notes[-1],
                    "suggested_action": "Compare posted debits and credits against Page 1 Statement Summary.",
                })
        elif cb is not None and result.extracted_total_debits is not None:
            # Verify extracted debits vs statement summary purchases/debits when previous balance isn't present
            variance = q2(result.calculated_total_debits - result.extracted_total_debits)
            result.reconciliation_variance = variance
            if abs(variance) <= Decimal("0.01"):
                result.reconciliation_status = "verified"
                result.reconciliation_label = "Verified against statement totals."
                notes.append("Extracted debits match the statement summary total.")
            else:
                result.reconciliation_status = "review_recommended"
                result.reconciliation_label = "Converted - review recommended."
                notes.append(
                    f"Extracted debits ({result.currency} {result.calculated_total_debits:,.2f}) differ from summary "
                    f"({result.currency} {result.extracted_total_debits:,.2f}) by {result.currency} {abs(variance):,.2f}."
                )
        else:
            if has_row_flags:
                result.reconciliation_status = "review_recommended"
                result.reconciliation_label = "Converted - review recommended."
                notes.append("Some transactions were flagged for review and summary totals could not be reconciled.")
            else:
                result.reconciliation_status = "unable_to_verify"
                result.reconciliation_label = "Unable to verify statement totals."
                notes.append("Transactions were extracted, but both previous and closing statement balances were not detected to reconcile.")

    if result.duplicate_pages_skipped > 0:
        notes.append(
            f"Detected and skipped {result.duplicate_pages_skipped} duplicate page(s) in the uploaded PDF."
        )

    result.reconciliation_notes = notes


# ---------------------------------------------------------------------------
# Main Public Conversion Entry Point
# ---------------------------------------------------------------------------

def convert_pdf_statement(
    file_bytes: bytes,
    password: Optional[str] = None,
    bank_override: Optional[str] = None,
    statement_type_override: Optional[str] = None,
    include_categories: bool = True,
    is_sample: bool = False,
) -> ConversionResult:
    """
    Validate, detect, parse, categorise (guest-safe), and reconcile a PDF statement.
    Operates strictly in memory; never touches disk or customer database records.
    """
    if not file_bytes or len(file_bytes) < 16:
        raise ConverterError("invalid_document", "Please select a bank or credit card statement PDF.", 400)

    if len(file_bytes) > CONVERTER_MAX_FILE_BYTES:
        mb = CONVERTER_MAX_FILE_BYTES // (1024 * 1024)
        raise ConverterError(
            "file_too_large",
            f"This PDF is larger than the {mb} MB limit. Please upload a single statement PDF.",
            413,
        )

    # Validate real PDF magic header
    if b"%PDF-" not in file_bytes[:1024]:
        raise ConverterError("invalid_document", "Please select a bank or credit card statement PDF.", 400)

    # Step 1: Check encryption & page count safely via pypdf
    try:
        reader = pypdf.PdfReader(io.BytesIO(file_bytes))
    except Exception:
        raise ConverterError(
            "malformed_pdf",
            "This PDF file appears damaged or unreadable. Please download a fresh copy from your bank.",
            400,
        )

    if reader.is_encrypted:
        if not password:
            raise ConverterPasswordRequired()
        try:
            ok = reader.decrypt(password)
        except Exception:
            ok = 0
        if not ok:
            raise ConverterInvalidPassword()

    try:
        num_pages = len(reader.pages)
    except Exception:
        raise ConverterError(
            "malformed_pdf",
            "We couldn't read the pages inside this PDF. Please try a fresh download from your bank.",
            400,
        )

    if num_pages <= 0:
        raise ConverterError("invalid_document", "This PDF has no pages. Please select a valid statement PDF.", 400)
    if num_pages > CONVERTER_MAX_PAGES:
        raise ConverterError(
            "too_many_pages",
            f"This PDF has {num_pages} pages, which exceeds the {CONVERTER_MAX_PAGES}-page limit for free online conversion.",
            413,
        )

    # Step 2: Open with pdfplumber and extract selectable text + tables per page
    pages_data: List[Dict[str, Any]] = []
    seen_page_hashes: set = set()
    duplicate_pages_skipped = 0
    total_text_chars = 0

    try:
        pdf_ctx = pdfplumber.open(io.BytesIO(file_bytes), password=password or None)
    except Exception as e:
        em = str(e).lower()
        if "password" in em or "encrypt" in em:
            raise ConverterInvalidPassword() if password else ConverterPasswordRequired()
        raise ConverterError(
            "malformed_pdf",
            "We couldn't open this PDF statement. Please download the original PDF from your bank.",
            400,
        )

    with pdf_ctx as pdf:
        for p_idx, page in enumerate(pdf.pages, start=1):
            raw_text = decode_cid_text(page.extract_text() or "")
            non_ws = len(re.sub(r"\s+", "", raw_text))
            total_text_chars += non_ws

            # Detect completely identical duplicate pages (ignoring page number lines)
            norm_page_for_hash = re.sub(r"page\s+\d+\s*(?:of\s*\d+)?", "", raw_text.lower())
            norm_page_for_hash = re.sub(r"\s+", " ", norm_page_for_hash).strip()
            p_hash = hashlib.sha256(norm_page_for_hash.encode("utf-8")).hexdigest() if len(norm_page_for_hash) > 80 else None
            if p_hash and p_hash in seen_page_hashes:
                duplicate_pages_skipped += 1
                continue
            if p_hash:
                seen_page_hashes.add(p_hash)

            try:
                raw_tables = page.extract_tables() or []
            except Exception:
                raw_tables = []

            pages_data.append({
                "page_num": p_idx,
                "text": raw_text,
                "tables": raw_tables,
            })

    # Step 3: Detect Scanned / Image-only PDFs cleanly
    if total_text_chars < 40:
        raise ConverterScannedPDFError()

    full_text = "\n".join(p["text"] for p in pages_data)

    # Step 4: Automatic document detection
    detected_bank_raw = detect_uae_bank(full_text)
    if bank_override and bank_override.strip():
        bank_name = bank_override.strip()
        bank_confidence = "high"
    elif detected_bank_raw:
        bank_name = canonical_bank_name(detected_bank_raw) or detected_bank_raw
        bank_confidence = "high"
    else:
        bank_name = "Unrecognised Bank"
        bank_confidence = "uncertain"

    auto_stmt_type, stmt_type_conf = _detect_statement_type(full_text)
    if statement_type_override in ("bank_account", "credit_card"):
        statement_type = statement_type_override
        stmt_type_conf = "high"
    else:
        statement_type = auto_stmt_type

    currency = _detect_currency(full_text, detected_bank_raw)
    masked_id = _extract_masked_identifier(full_text, statement_type)
    dates_info = _extract_statement_dates(full_text)
    start_date = dates_info["start_date"]
    end_date = dates_info["end_date"]
    issue_date = dates_info["issue_date"]
    due_date = dates_info["due_date"]

    # Step 5: Branch cleanly between Bank Account parser and Credit Card parser
    review_items: List[Dict[str, Any]] = []
    warnings: List[str] = []
    if duplicate_pages_skipped > 0:
        warnings.append(f"Skipped {duplicate_pages_skipped} duplicate page(s) so transactions were not counted twice.")

    extracted_opening: Optional[Decimal] = None
    extracted_closing: Optional[Decimal] = None
    extracted_tot_dr: Optional[Decimal] = None
    extracted_tot_cr: Optional[Decimal] = None
    extracted_min_due: Optional[Decimal] = None
    extracted_total_due: Optional[Decimal] = None
    table_structure = "text_ledger"

    if statement_type == "bank_account":
        extracted_opening = _extract_labeled_balance(
            full_text,
            [r"opening\s+balance", r"balance\s+brought\s+forward", r"beginning\s+balance", r"previous\s+balance"],
        )
        extracted_closing = _extract_labeled_balance(
            full_text,
            [r"closing\s+balance", r"balance\s+carried\s+forward", r"ending\s+balance", r"ledger\s+balance"],
        )
        extracted_tot_dr = _extract_labeled_balance(full_text, [r"total\s+debits?", r"total\s+withdrawals?"])
        extracted_tot_cr = _extract_labeled_balance(full_text, [r"total\s+credits?", r"total\s+deposits?"])

        # Try structured table parser first, then text-line parser, choosing the richer accurate result
        tbl_txs, tbl_struct, tbl_rev = _extract_bank_account_from_tables(
            pages_data, start_date, end_date, issue_date, extracted_opening,
            bank_name, masked_id, currency, include_categories,
        )
        txt_txs, txt_struct, txt_rev = _extract_bank_account_from_text(
            pages_data, start_date, end_date, issue_date, extracted_opening,
            bank_name, masked_id, currency, include_categories,
        )
        if len(tbl_txs) >= len(txt_txs) and len(tbl_txs) > 0:
            converted_txs, table_structure, review_items = tbl_txs, tbl_struct, tbl_rev
        else:
            converted_txs, table_structure, review_items = txt_txs, txt_struct, txt_rev

    else:
        # Credit Card statement — reuse verified PDFStatementParser
        try:
            raw_cc_txs, cc_meta = PDFStatementParser(card_id=0, password=password).parse(file_bytes)
        except PasswordRequiredError:
            raise ConverterPasswordRequired()
        except InvalidPasswordError:
            raise ConverterInvalidPassword()
        except Exception:
            raw_cc_txs, cc_meta = [], {}

        summ = cc_meta.get("statement_summary") or {}
        if summ.get("payment_due_date") and not due_date:
            due_date = summ["payment_due_date"]
        if summ.get("current_balance") is not None:
            extracted_closing = q2(D(summ["current_balance"]))
        if summ.get("min_due") is not None:
            extracted_min_due = q2(D(summ["min_due"]))
        if summ.get("total_due") is not None:
            extracted_total_due = q2(D(summ["total_due"]))

        extracted_opening = _extract_labeled_balance(
            full_text,
            [r"previous\s+balance\s+outstanding", r"previous\s+(?:statement\s+)?balance", r"opening\s+balance"],
        )
        if extracted_closing is None:
            extracted_closing = _extract_labeled_balance(
                full_text,
                [r"new\s+balance\s+outstanding", r"closing\s+(?:statement\s+)?balance", r"new\s+balance", r"total\s+outstanding"],
            )

        converted_txs = _enrich_credit_card_rows(
            raw_cc_txs,
            pages_data,
            start_date,
            end_date,
            issue_date,
            bank_name,
            masked_id,
            currency,
            include_categories,
        )
        table_structure = cc_meta.get("method_used") or "credit_card_ledger"

        # If duplicate pages existed in a credit card PDF, deduplicate exact duplicate pages gracefully
        if duplicate_pages_skipped > 0 and len(converted_txs) > 0:
            # Filter out any transactions originating from skipped duplicate pages by matching against active pages_data
            active_page_nums = {p["page_num"] for p in pages_data}
            # PDFStatementParser scanned all pages, so if a page was an exact duplicate, remove duplicate consecutive blocks
            seen_per_page: Dict[Tuple[int, date, str, Decimal, str], int] = defaultdict(int)
            deduped_cc: List[ConvertedTransaction] = []
            # Count occurrences on first copy vs total
            for t in converted_txs:
                if t.source_page not in active_page_nums:
                    continue
                deduped_cc.append(t)
            if deduped_cc:
                converted_txs = deduped_cc

    # Infer period start/end from transactions if not explicitly printed on Page 1
    if converted_txs:
        tx_dates = [t.transaction_date for t in converted_txs]
        if start_date is None:
            start_date = min(tx_dates)
        if end_date is None:
            end_date = max(tx_dates)

    if not converted_txs:
        raise ConverterError(
            "unsupported_pdf",
            (
                "We couldn't extract transactions from this PDF layout. Please upload the original "
                "text-based PDF downloaded from your bank (not a screenshot or scanned copy), or "
                "export a CSV/Excel file from your online banking and upload it to our Free Statement Analyser."
            ),
            422,
        )

    result = ConversionResult(
        bank_name=bank_name,
        bank_confidence=bank_confidence,
        statement_type=statement_type,
        statement_type_confidence=stmt_type_conf,
        currency=currency,
        statement_start_date=start_date,
        statement_end_date=end_date,
        statement_issue_date=issue_date,
        payment_due_date=due_date,
        masked_identifier=masked_id,
        table_structure=table_structure,
        total_pages=num_pages,
        pages_processed=len(pages_data),
        duplicate_pages_skipped=duplicate_pages_skipped,
        include_categories=include_categories,
        extracted_opening_balance=extracted_opening,
        extracted_closing_balance=extracted_closing,
        extracted_total_debits=extracted_tot_dr,
        extracted_total_credits=extracted_tot_cr,
        extracted_min_due=extracted_min_due,
        extracted_total_due=extracted_total_due,
        transactions=converted_txs,
        review_items=review_items,
        warnings=warnings,
        is_sample=is_sample,
    )

    _run_reconciliation(result)
    return result
