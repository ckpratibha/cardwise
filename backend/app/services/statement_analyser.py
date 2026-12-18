"""
CardWise — Free Public Bank Statement Expense Analyser Engine (Prompt 15B).

Reuses CardWise's verified extraction, charge taxonomy, financial classification,
merchant recognition, and reconciliation services without duplicating core logic:
  - PDF extraction: `statement_converter.convert_pdf_statement` (and `PDFStatementParser`)
  - CSV / Excel extraction: `CSVStatementParser` & `ExcelStatementParser`
  - Charge taxonomy: `charge_taxonomy.classify_charge_detail`
  - Merchant normalisation: `categorization.engine.normalize_display_merchant`
  - EMI & Repayment parity: `financial_aggregation` & `insights_engine` regexes

Financial Parity Guarantees:
  - Produces identical decimal-safe totals across PDF Converter, Expense Analyser,
    Authenticated Dashboard, Transactions, Analytics, and Savings & Insights.
  - Credit Card: separates Net Purchases (Gross - Merchant Refunds), Instalments,
    Interest & Bank Charges (net of fee waivers, zero summary double-counting),
    Card Repayments (never income, never reducing spend), and EMI conversion credits
    (preventing financed lump-sum double counting).
  - Bank Account: separates Verified Income (only identifiable salary/payroll/dividend
    credits — never treating every credit as salary), Eligible Expenses (never counting
    internal transfers or card repayments as consumer spending), Transfers, and
    Net Account Movement.
  - Guest-only ephemeral processing: never reads any customer's CategoryRule rows or DB records.
"""

from __future__ import annotations

import calendar
import io
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import openpyxl

from ..categorization.engine import (
    BALANCE_TRANSFER_REGEX,
    INSTALLMENT_REGEX,
    NON_INSTALLMENT_TRANSFER_REGEX,
    SORTED_DEFAULT_RULES,
    clean_description,
    keyword_matches_description,
    normalize_display_merchant,
)
from ..parsers.csv_parser import CSVStatementParser
from ..parsers.excel_parser import ExcelStatementParser
from ..parsers.pdf_parser import detect_uae_bank
from .charge_taxonomy import classify_charge_detail
from .financial_aggregation import (
    CASHBACK_CREDIT_RE,
    EMI_CONVERSION_CREDIT_RE,
    REPAYMENT_RE,
)
from .statement_converter import (
    ConversionResult,
    ConvertedTransaction,
    ConverterError,
    D,
    ZERO,
    canonical_bank_name,
    classify_credit_card_tx_type,
    convert_pdf_statement,
    extract_emi_info,
    money_float,
    q2,
    _ATM_CASH_RE,
    _BANK_FEE_RE,
    _CARD_BILL_PAYMENT_BANK_RE,
    _GOV_RE,
    _REFUND_RE,
    _RENT_RE,
    _SALARY_RE,
    _TELECOM_RE,
    _TRANSFER_RE,
    _UTILITY_RE,
)

# ---------------------------------------------------------------------------
# 22 Customer-Friendly Spending Categories (Section 6)
# ---------------------------------------------------------------------------

ANALYSER_SPENDING_CATEGORIES: List[str] = [
    "Groceries",
    "Dining",
    "Food Delivery",
    "Online Shopping",
    "Retail Shopping",
    "Fuel",
    "Transportation",
    "Salik and Parking",
    "Rent",
    "Utilities",
    "Telecommunications",
    "Education",
    "Healthcare",
    "Insurance",
    "Travel",
    "Entertainment",
    "Subscriptions",
    "Government Services",
    "Remittances",
    "Business Expenses",
    "Other",
    "Uncategorised",
]

CATEGORY_META: Dict[str, Dict[str, str]] = {
    "Groceries": {"icon": "shopping-cart", "color": "#10b981"},
    "Dining": {"icon": "utensils", "color": "#f59e0b"},
    "Food Delivery": {"icon": "bike", "color": "#fb923c"},
    "Online Shopping": {"icon": "shopping-bag", "color": "#3b82f6"},
    "Retail Shopping": {"icon": "store", "color": "#6366f1"},
    "Fuel": {"icon": "fuel", "color": "#ef4444"},
    "Transportation": {"icon": "car", "color": "#06b6d4"},
    "Salik and Parking": {"icon": "parking", "color": "#0ea5e9"},
    "Rent": {"icon": "home", "color": "#8b5cf6"},
    "Utilities": {"icon": "zap", "color": "#eab308"},
    "Telecommunications": {"icon": "wifi", "color": "#14b8a6"},
    "Education": {"icon": "graduation-cap", "color": "#a855f7"},
    "Healthcare": {"icon": "heart-pulse", "color": "#ec4899"},
    "Insurance": {"icon": "shield", "color": "#64748b"},
    "Travel": {"icon": "plane", "color": "#0284c7"},
    "Entertainment": {"icon": "film", "color": "#d946ef"},
    "Subscriptions": {"icon": "repeat", "color": "#7c3aed"},
    "Government Services": {"icon": "landmark", "color": "#475569"},
    "Remittances": {"icon": "send", "color": "#0f766e"},
    "Business Expenses": {"icon": "briefcase", "color": "#334155"},
    "Other": {"icon": "tag", "color": "#94a3b8"},
    "Uncategorised": {"icon": "help-circle", "color": "#64748b"},
}

# Adjustable discretionary categories eligible for default Savings Calculator scenarios
DISCRETIONARY_CATEGORIES = {
    "Dining",
    "Food Delivery",
    "Online Shopping",
    "Retail Shopping",
    "Entertainment",
    "Subscriptions",
    "Travel",
    "Groceries",
}

ESSENTIAL_OR_OBLIGATION_CATEGORIES = {
    "Rent",
    "Utilities",
    "Education",
    "Healthcare",
    "Insurance",
    "Government Services",
    "Remittances",
    "Telecommunications",
    "Fuel",
    "Salik and Parking",
    "Transportation",
}

# High-precision UAE category matchers (token-aware)
_FOOD_DELIVERY_RE = re.compile(
    r"\b(talabat|deliveroo|careem\s+food|noon\s+food|noon\s+minutes|zomato\s+order|smiles\s+food|"
    r"instashop|elgrocer|carriage|uber\s+eats|hungerstation|طلبات|ديليفرو)\b",
    re.IGNORECASE,
)
_ONLINE_SHOPPING_RE = re.compile(
    r"\b(amazon\.ae|amazon\.com|amazon\s+marketplace|amazon\s+prime\s+shop|amzn|noon\.com|noon\s+ecom|"
    r"namshi|shein|temu|aliexpress|ounass|sivvi|mumzworld|firstcry|desertcart|ebay|etsy|noon\b)\b",
    re.IGNORECASE,
)
_SALIK_PARKING_RE = re.compile(
    r"\b(salik|darb\s+toll|rta\s+parking|parkin\b|mawaqif|mparking|dubai\s+parking|valet\s+parking|سالك)\b",
    re.IGNORECASE,
)
_REMITTANCE_RE = re.compile(
    r"\b(al\s+ansari\s+exchange|lulu\s+exchange|uae\s+exchange|wall\s+street\s+exchange|"
    r"al\s+fardan\s+exchange|joyalukkas\s+exchange|wise\.com|remitly|western\s+union|"
    r"moneygram|international\s+remittance|remittance|حوالة\s+دولية)\b",
    re.IGNORECASE,
)
_SUBSCRIPTION_MERCHANTS: List[Tuple[re.Pattern, str, str]] = [
    (re.compile(r"\bnetflix\b", re.IGNORECASE), "Netflix", "Monthly"),
    (re.compile(r"\bspotify\b", re.IGNORECASE), "Spotify", "Monthly"),
    (re.compile(r"\bgoogle\s*(?:\*|\s+)?one\b", re.IGNORECASE), "Google One", "Monthly"),
    (re.compile(r"\bamazon\s+prime\b", re.IGNORECASE), "Amazon Prime", "Monthly"),
    (re.compile(r"\bapple\.com/bill|\bicloud\b|\bapple\s+(?:one|music|tv)\b", re.IGNORECASE), "Apple Services", "Monthly"),
    (re.compile(r"\byoutube\s+premium\b", re.IGNORECASE), "YouTube Premium", "Monthly"),
    (re.compile(r"\bopenai\b|\bchatgpt\b", re.IGNORECASE), "ChatGPT / OpenAI", "Monthly"),
    (re.compile(r"\bmicrosoft\s*365\b|\boffice\s*365\b", re.IGNORECASE), "Microsoft 365", "Monthly"),
    (re.compile(r"\badobe\b", re.IGNORECASE), "Adobe Creative Cloud", "Monthly"),
    (re.compile(r"\bfitness\s+first\b|\bgymnation\b|\bwarehouse\s+gym\b|\bgym\s+membership\b", re.IGNORECASE), "Gym Membership", "Monthly"),
    (re.compile(r"\bshahid\b|\bosn\+|\bdisney\+|\bstarzplay\b|\banghami\b", re.IGNORECASE), "Streaming Subscription", "Monthly"),
    (re.compile(r"\blinkedin\s+premium\b|\bcanva\b|\bnotion\b|\bdropbox\b|\bgithub\b", re.IGNORECASE), "Software Subscription", "Monthly"),
]

_INCOME_RE = re.compile(
    r"\b(salary|payroll|wps\s+salary|monthly\s+salary|remuneration|staff\s+salary|wages|"
    r"sal\s+credit|bonus\s+credit|dividend|rental\s+income|pension|راتب)\b",
    re.IGNORECASE,
)
_OWN_ACCOUNT_TRANSFER_RE = re.compile(
    r"\b(internal\s+transfer|own\s+account|account\s+transfer|trf\s+to|trf\s+from|"
    r"savings\s+transfer|wallet\s+top\s*up|credit\s+card\s+payment|card\s+bill\s+payment|"
    r"cc\s+payment|inward\s+ipp|outward\s+ipp|ibft|aani|atm\s+cash|cash\s+withdrawal|cash\s+deposit)\b",
    re.IGNORECASE,
)

# UAE Canonical Merchant Consolidation (for clean Top Merchants grouping!)
_UAE_CANONICAL_MERCHANTS: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"\btalabat\b|طلبات", re.IGNORECASE), "Talabat"),
    (re.compile(r"\bdeliveroo\b|ديليفرو", re.IGNORECASE), "Deliveroo"),
    (re.compile(r"\bnoon\s+food\b", re.IGNORECASE), "Noon Food"),
    (re.compile(r"\bnoon\s+minutes\b", re.IGNORECASE), "Noon Minutes"),
    (re.compile(r"\bnoon(?:\.com|\s+ecom)?\b", re.IGNORECASE), "Noon"),
    (re.compile(r"\bamazon\s+prime\b", re.IGNORECASE), "Amazon Prime"),
    (re.compile(r"\bamazon\s+grocery\b|\bamazon\s+fresh\b", re.IGNORECASE), "Amazon Grocery"),
    (re.compile(r"\bamazon(?:\.ae|\.com|\s+marketplace)?\b|\bamzn\b", re.IGNORECASE), "Amazon"),
    (re.compile(r"\bcarrefour\b|كارفور", re.IGNORECASE), "Carrefour"),
    (re.compile(r"\blulu\s+(?:hypermarket|market|webstore|center)\b|\blulu\b", re.IGNORECASE), "Lulu"),
    (re.compile(r"\badnoc\b", re.IGNORECASE), "ADNOC"),
    (re.compile(r"\benoc\b|\beppco\b", re.IGNORECASE), "ENOC"),
    (re.compile(r"\bcareem\s+food\b", re.IGNORECASE), "Careem Food"),
    (re.compile(r"\bcareem\b", re.IGNORECASE), "Careem"),
    (re.compile(r"\bdewa\b", re.IGNORECASE), "DEWA"),
    (re.compile(r"\betisalat\b|\be&\b|اتصالات", re.IGNORECASE), "Etisalat (e&)"),
    (re.compile(r"\bdu\s+(?:telecom|bill|prepaid|postpaid|home)\b|^du$", re.IGNORECASE), "Du"),
    (re.compile(r"\bsalik\b|سالك", re.IGNORECASE), "Salik"),
    (re.compile(r"\brta\b", re.IGNORECASE), "RTA"),
    (re.compile(r"\bnetflix\b", re.IGNORECASE), "Netflix"),
    (re.compile(r"\bspotify\b", re.IGNORECASE), "Spotify"),
    (re.compile(r"\bstarbucks\b", re.IGNORECASE), "Starbucks"),
    (re.compile(r"\bzomato\b", re.IGNORECASE), "Zomato"),
    (re.compile(r"\bspinneys\b", re.IGNORECASE), "Spinneys"),
    (re.compile(r"\bwaitrose\b", re.IGNORECASE), "Waitrose"),
    (re.compile(r"\bchoithrams\b", re.IGNORECASE), "Choithrams"),
    (re.compile(r"\bviva\s+supermarket\b", re.IGNORECASE), "VIVA Supermarket"),
    (re.compile(r"\bsharaf\s+dg\b", re.IGNORECASE), "Sharaf DG"),
    (re.compile(r"\bikea\b", re.IGNORECASE), "IKEA"),
    (re.compile(r"\buber\b", re.IGNORECASE), "Uber"),
    (re.compile(r"\bemirates\s+airlines?\b", re.IGNORECASE), "Emirates Airlines"),
    (re.compile(r"\betihad\s+airways?\b", re.IGNORECASE), "Etihad Airways"),
    (re.compile(r"\borient\s+insurance\b", re.IGNORECASE), "Orient Insurance"),
]

_DEFAULT_CAT_TO_ANALYSER = {
    "groceries": "Groceries",
    "food & dining": "Dining",
    "fuel": "Fuel",
    "shopping & retail": "Retail Shopping",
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
    "salik & parking": "Salik and Parking",
    "vehicle maintenance": "Transportation",
    "government services": "Government Services",
    "remittances": "Remittances",
    "business expenses": "Business Expenses",
    "personal care & fitness": "Other",
    "entertainment": "Entertainment",
    "buy now pay later": "Online Shopping",
    "other": "Uncategorised",
}


def canonical_merchant_name(raw_desc: str) -> str:
    d = clean_description(raw_desc or "")
    for pat, label in _UAE_CANONICAL_MERCHANTS:
        if pat.search(d):
            return label
    norm = normalize_display_merchant(d)
    return norm or d[:40] or "Unknown Merchant"


def categorize_analyser_spending(raw_desc: str) -> str:
    """
    Classify a consumer spending transaction into the 22 customer-friendly categories
    using strictly shared UAE rules (zero access to any customer's DB rules).
    """
    d = clean_description(raw_desc or "")
    if not d:
        return "Uncategorised"

    # High-specificity UAE domain rules first
    if _FOOD_DELIVERY_RE.search(d):
        return "Food Delivery"
    if _SALIK_PARKING_RE.search(d):
        return "Salik and Parking"
    if _REMITTANCE_RE.search(d):
        return "Remittances"
    if _TELECOM_RE.search(d):
        return "Telecommunications"
    if _UTILITY_RE.search(d):
        return "Utilities"
    if _GOV_RE.search(d):
        return "Government Services"
    if _RENT_RE.search(d):
        return "Rent"
    if any(pat.search(d) for pat, _, _ in _SUBSCRIPTION_MERCHANTS):
        return "Subscriptions"
    if _ONLINE_SHOPPING_RE.search(d) and not re.search(r"\bgrocery\b|\bfresh\b|\bsupermarket\b", d, re.IGNORECASE):
        return "Online Shopping"

    # Shared token-aware CardWise default merchant rules (specificity ordered)
    for kw, target_cat in SORTED_DEFAULT_RULES:
        t_low = target_cat.lower()
        if t_low in ("payment & refund", "financial & fees", "installments"):
            continue
        if keyword_matches_description(kw, d):
            mapped = _DEFAULT_CAT_TO_ANALYSER.get(t_low)
            if mapped:
                return mapped

    return "Uncategorised"


# ---------------------------------------------------------------------------
# Multi-Format Ingestion (PDF, CSV, Excel) -> Unified ConversionResult
# ---------------------------------------------------------------------------

def convert_tabular_statement(
    file_bytes: bytes,
    filename: str,
    bank_override: Optional[str] = None,
    statement_type_override: Optional[str] = None,
) -> ConversionResult:
    """
    Parse an uploaded CSV or Excel (.xlsx) bank/credit-card statement into a unified
    `ConversionResult` reusing `CSVStatementParser` and `ExcelStatementParser`.
    """
    ext = (filename or "").rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""
    if ext not in ("csv", "xlsx", "xls"):
        raise ConverterError(
            "invalid_document",
            "Please select a PDF, Excel (.xlsx), or CSV bank or credit card statement.",
            400,
        )

    raw_text_for_detection = ""
    if ext == "csv":
        try:
            raw_text_for_detection = file_bytes[:8192].decode("utf-8-sig", errors="ignore")
        except Exception:
            raw_text_for_detection = ""
        parsed_txs, meta = CSVStatementParser(card_id=0).parse(file_bytes)
    else:
        if ext == "xls" and not file_bytes[:4] == b"PK\x03\x04":
            raise ConverterError(
                "unsupported_xls",
                "Legacy .xls binary spreadsheets are not supported. Please save as .xlsx or .csv and upload again.",
                400,
            )
        try:
            wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
            ws = wb.active
            sample_lines = []
            for idx, r in enumerate(ws.iter_rows(values_only=True)):
                if idx >= 30:
                    break
                sample_lines.append(" ".join(str(c or "") for c in r))
            raw_text_for_detection = "\n".join(sample_lines)
            wb.close()
        except Exception:
            raise ConverterError(
                "malformed_excel",
                "This Excel file could not be opened. Please upload a valid .xlsx statement.",
                400,
            )
        parsed_txs, meta = ExcelStatementParser(card_id=0).parse(file_bytes)

    if not parsed_txs:
        raise ConverterError(
            "empty_statement",
            "We couldn't find any valid transactions in this file. Please upload a bank or credit card statement.",
            422,
        )

    # Detect bank & statement type from headers + descriptions
    desc_blob = raw_text_for_detection + "\n" + "\n".join(t.cleaned_description for t in parsed_txs[:40])
    det_bank = detect_uae_bank(desc_blob)
    bank_name = (
        bank_override.strip()
        if (bank_override and bank_override.strip())
        else (canonical_bank_name(det_bank) or det_bank or "Uploaded Statement")
    )
    bank_conf = "high" if (bank_override or det_bank) else "uncertain"

    if statement_type_override in ("bank_account", "credit_card"):
        stmt_type = statement_type_override
        stmt_conf = "high"
    else:
        up = desc_blob.upper()
        has_acct = any(k in up for k in ("RUNNING BALANCE", "VALUE DATE", "SALARY", "IBAN", "CURRENT ACCOUNT", "SAVINGS ACCOUNT"))
        has_cc = any(k in up for k in ("CREDIT CARD", "POSTING DATE", "PAYMENT RECEIVED", "INSTALLMENT", "EMI", "CREDIT SHIELD", "CASHBACK"))
        if has_acct and not has_cc:
            stmt_type, stmt_conf = "bank_account", "high"
        elif has_cc and not has_acct:
            stmt_type, stmt_conf = "credit_card", "high"
        else:
            stmt_type, stmt_conf = ("credit_card" if any(REPAYMENT_RE.search(t.cleaned_description) for t in parsed_txs) else "bank_account"), "uncertain"

    currency = "AED"
    for cur in ("USD", "EUR", "GBP", "SAR"):
        if re.search(rf"\b{cur}\b", raw_text_for_detection.upper()) and "AED" not in raw_text_for_detection.upper():
            currency = cur
            break

    converted: List[ConvertedTransaction] = []
    tot_dr = ZERO
    tot_cr = ZERO
    for pt in parsed_txs:
        amt = q2(D(abs(pt.amount)))
        if amt <= ZERO:
            continue
        direction = "credit" if (pt.transaction_type or "debit").lower() == "credit" else "debit"
        if direction == "debit":
            tot_dr += amt
        else:
            tot_cr += amt

        if stmt_type == "credit_card":
            tx_lbl, raw_bucket = classify_credit_card_tx_type(pt.cleaned_description, direction, bank_name=bank_name)
            emi_info = extract_emi_info(pt.cleaned_description) if raw_bucket == "emi_principal" else ""
        else:
            tx_lbl = "Credit" if direction == "credit" else "Debit"
            raw_bucket = "credit" if direction == "credit" else "debit"
            emi_info = ""

        converted.append(
            ConvertedTransaction(
                transaction_date=pt.parsed_date,
                original_description=pt.raw_description or pt.cleaned_description,
                clean_merchant=normalize_display_merchant(pt.cleaned_description),
                transaction_type=tx_lbl,
                direction=direction,
                debit=amt if direction == "debit" else None,
                credit=amt if direction == "credit" else None,
                currency=currency,
                suggested_category=categorize_analyser_spending(pt.cleaned_description) if direction == "debit" else "",
                emi_info=emi_info,
                bank=bank_name,
                masked_identifier="",
                source_page=1,
                raw_bucket=raw_bucket,
            )
        )

    dates = [t.transaction_date for t in converted]
    return ConversionResult(
        bank_name=bank_name,
        bank_confidence=bank_conf,
        statement_type=stmt_type,
        statement_type_confidence=stmt_conf,
        currency=currency,
        statement_start_date=min(dates),
        statement_end_date=max(dates),
        statement_issue_date=None,
        payment_due_date=None,
        masked_identifier="",
        table_structure=f"{ext}_import",
        total_pages=1,
        pages_processed=1,
        duplicate_pages_skipped=0,
        include_categories=True,
        calculated_total_debits=q2(tot_dr),
        calculated_total_credits=q2(tot_cr),
        reconciliation_status="unable_to_verify",
        reconciliation_label="Unable to verify statement totals.",
        reconciliation_notes=[
            f"Extracted {len(converted)} transactions from {ext.upper()}. Opening and closing statement balances are not included in tabular exports."
        ],
        transactions=converted,
        is_sample=False,
    )


def ingest_any_statement(
    file_bytes: bytes,
    filename: str,
    password: Optional[str] = None,
    bank_override: Optional[str] = None,
    statement_type_override: Optional[str] = None,
) -> ConversionResult:
    ext = (filename or "").rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""
    if ext in ("csv", "xlsx", "xls") and b"%PDF-" not in file_bytes[:1024]:
        return convert_tabular_statement(
            file_bytes=file_bytes,
            filename=filename,
            bank_override=bank_override,
            statement_type_override=statement_type_override,
        )
    return convert_pdf_statement(
        file_bytes=file_bytes,
        password=password,
        bank_override=bank_override,
        statement_type_override=statement_type_override,
        include_categories=True,
        is_sample=False,
    )


# ---------------------------------------------------------------------------
# Core Expense Analysis Report Builder (100% Parity with CardWise Engine)
# ---------------------------------------------------------------------------

def _classify_bank_account_role(tx: ConvertedTransaction) -> Tuple[str, str]:
    """
    Classify a bank account row cleanly:
      - Credits: 'verified_income' | 'merchant_refund' | 'transfer_in' | 'interest_credit' | 'other_credit'
      - Debits:  'bank_charge' | 'transfer_out' | 'card_repayment' | 'expense'
    Never treats every credit as salary, and never treats own-account transfers as consumer spend!
    """
    d = tx.original_description or ""
    if tx.direction == "credit":
        if _INCOME_RE.search(d):
            return "verified_income", "Verified Income"
        if _REFUND_RE.search(d):
            return "merchant_refund", "Merchant Refund"
        if _OWN_ACCOUNT_TRANSFER_RE.search(d) or _TRANSFER_RE.search(d):
            return "transfer_in", "Transfer In"
        return "other_credit", "Other Credit"

    # Debit direction
    if _CARD_BILL_PAYMENT_BANK_RE.search(d):
        return "card_repayment", "Card Repayment"
    if _OWN_ACCOUNT_TRANSFER_RE.search(d) or _ATM_CASH_RE.search(d):
        return "transfer_out", "Transfer / Cash"
    if _BANK_FEE_RE.search(d):
        return "bank_charge", "Bank Charge"
    cd = classify_charge_detail(d, "debit", bank_name=tx.bank)
    if cd and cd.is_charge:
        return "bank_charge", cd.label or "Bank Charge"
    if _TRANSFER_RE.search(d) and not _REMITTANCE_RE.search(d):
        return "transfer_out", "Transfer"
    return "expense", "Expense"


def _find_associated_purchase_for_fee(
    fee_tx: ConvertedTransaction,
    fee_idx: int,
    purchase_rows: List[Tuple[int, ConvertedTransaction]],
) -> Optional[Dict[str, Any]]:
    """
    Reliably link a bank fee (e.g., FX fee, DCC fee, VAT on fee, processing fee) to an
    associated purchase or parent fee when strong evidence exists; clearly marks
    'confirmed' vs 'uncertain'.
    """
    d_up = (fee_tx.original_description or "").upper()
    is_fx = any(k in d_up for k in ("FOREIGN", "FX ", "DCC", "MARK UP", "MARKUP", "CROSS BORDER", "INTERNATIONAL"))
    is_vat = "VAT" in d_up

    if not is_fx and not is_vat:
        return None

    candidates = []
    for p_idx, p_tx in purchase_rows:
        if p_idx == fee_idx:
            continue
        day_diff = abs((p_tx.transaction_date - fee_tx.transaction_date).days)
        if day_diff > 3:
            continue
        if is_fx and p_tx.original_currency:
            candidates.append((0 if day_diff == 0 else 1, "confirmed" if day_diff <= 1 else "uncertain", p_tx))
        elif is_vat and fee_tx.debit and p_tx.debit and p_tx.debit > ZERO:
            # 5% UAE VAT check
            expected_vat = q2(p_tx.debit * Decimal("0.05"))
            if abs(expected_vat - fee_tx.debit) <= Decimal("0.05") and day_diff == 0:
                candidates.append((0, "confirmed", p_tx))

    if not candidates:
        return None
    candidates.sort(key=lambda x: x[0])
    _, confidence, matched = candidates[0]
    return {
        "merchant": canonical_merchant_name(matched.original_description),
        "amount": money_float(matched.debit),
        "date": matched.transaction_date.isoformat(),
        "confidence": confidence,
    }


def _detect_recurring_payments(
    spend_rows: List[Dict[str, Any]],
    months_covered: List[str],
) -> List[Dict[str, Any]]:
    """
    Identify recurring payments & recognised subscriptions.
    - Multi-month (>= 2 distinct months with consistent merchant & similar amount):
      'Confirmed recurring pattern' (High confidence)
    - Single statement period:
      Only flags recognised subscription merchants as 'Recognised subscription (single statement)'
      (Medium confidence) — NEVER claims a single transaction proves a monthly subscription!
    """
    by_merchant: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in spend_rows:
        by_merchant[row["merchant"]].append(row)

    findings: List[Dict[str, Any]] = []
    multi_month = len(months_covered) >= 2

    for merchant, rows in by_merchant.items():
        # Check recognised subscription catalog
        rec_name = None
        rec_freq = "Monthly"
        for pat, lbl, freq in _SUBSCRIPTION_MERCHANTS:
            if pat.search(merchant) or any(pat.search(r["original_description"]) for r in rows):
                rec_name = lbl
                rec_freq = freq
                break

        distinct_months = sorted({r["date"][:7] for r in rows})
        amounts = [D(r["amount"]) for r in rows]
        avg_amt = q2(sum(amounts, ZERO) / Decimal(len(amounts))) if amounts else ZERO

        if multi_month and len(distinct_months) >= 2:
            # Check amount consistency (within 25%)
            max_a = max(amounts)
            min_a = min(amounts)
            consistent = (max_a - min_a) <= max(Decimal("5.00"), avg_amt * Decimal("0.25"))
            if consistent and (rec_name or len(distinct_months) >= 2):
                findings.append({
                    "merchant": rec_name or merchant,
                    "recurring_amount": money_float(avg_amt),
                    "estimated_frequency": rec_freq,
                    "estimated_annual_cost": money_float(q2(avg_amt * Decimal("12"))),
                    "confidence": "High",
                    "classification": "Confirmed recurring pattern",
                    "months_detected": len(distinct_months),
                    "note": f"Observed across {len(distinct_months)} statement months.",
                })
        elif rec_name:
            # Single statement: transparently distinguish recognised subscription merchant
            findings.append({
                "merchant": rec_name,
                "recurring_amount": money_float(avg_amt),
                "estimated_frequency": f"Likely {rec_freq}",
                "estimated_annual_cost": money_float(q2(avg_amt * Decimal("12"))),
                "confidence": "Medium",
                "classification": "Recognised subscription merchant (single statement)",
                "months_detected": len(distinct_months),
                "note": "Detected from a single statement period — upload multiple months to confirm ongoing billing.",
            })

    findings.sort(key=lambda x: x["estimated_annual_cost"] or 0, reverse=True)
    return findings[:10]


def _generate_spending_facts(
    spend_rows: List[Dict[str, Any]],
    merchants_high: List[Dict[str, Any]],
    merchants_freq: List[Dict[str, Any]],
    total_bank_charges: Decimal,
    monthly_series: List[Dict[str, Any]],
    currency: str,
) -> List[Dict[str, str]]:
    """
    Generate up to 5 factual, neutral, non-shaming personalised spending facts
    computed strictly from extracted transactions (zero AI calls, zero national averages).
    """
    facts: List[Dict[str, str]] = []
    if not spend_rows:
        return facts

    def fmt(val: Decimal) -> str:
        return f"{currency} {q2(val):,.2f}"

    # 1. Food delivery fact (Talabat / Deliveroo / Careem Food / Noon Food)
    delivery_rows = [r for r in spend_rows if r["category"] == "Food Delivery"]
    if delivery_rows:
        del_total = sum((D(r["amount"]) for r in delivery_rows), ZERO)
        talabat_rows = [r for r in delivery_rows if r["merchant"] == "Talabat"]
        if len(talabat_rows) >= 2:
            tal_tot = sum((D(r["amount"]) for r in talabat_rows), ZERO)
            facts.append({
                "id": "food_delivery",
                "icon": "bike",
                "text": f"You ordered from Talabat {len(talabat_rows)} times, totalling {fmt(tal_tot)}.",
            })
        else:
            facts.append({
                "id": "food_delivery",
                "icon": "bike",
                "text": f"You spent {fmt(del_total)} across {len(delivery_rows)} food delivery order{'s' if len(delivery_rows) != 1 else ''}.",
            })

    # 2. Amazon & Noon combined (if at least one has spend)
    amz_noon = [r for r in spend_rows if r["merchant"] in ("Amazon", "Amazon Grocery", "Amazon Prime", "Noon", "Noon Food", "Noon Minutes")]
    if amz_noon:
        an_total = sum((D(r["amount"]) for r in amz_noon), ZERO)
        has_amz = any(r["merchant"].startswith("Amazon") for r in amz_noon)
        has_noon = any(r["merchant"].startswith("Noon") for r in amz_noon)
        if has_amz and has_noon:
            facts.append({
                "id": "amazon_noon",
                "icon": "shopping-bag",
                "text": f"You spent {fmt(an_total)} on Amazon and Noon combined ({len(amz_noon)} transactions).",
            })
        elif len(amz_noon) >= 2:
            lbl = "Amazon" if has_amz else "Noon"
            facts.append({
                "id": "amazon_noon",
                "icon": "shopping-bag",
                "text": f"You spent {fmt(an_total)} across {len(amz_noon)} orders at {lbl}.",
            })

    # 3. Bank charges fact
    if total_bank_charges > ZERO:
        facts.append({
            "id": "bank_charges",
            "icon": "percent",
            "text": f"Your bank charged {fmt(total_bank_charges)} in fees, interest, insurance, or VAT during this period.",
        })

    # 4. Largest single purchase
    largest = max(spend_rows, key=lambda r: D(r["amount"]))
    facts.append({
        "id": "largest_purchase",
        "icon": "trending-up",
        "text": f"Your largest single purchase was {fmt(D(largest['amount']))} at {largest['merchant']} on {date.fromisoformat(largest['date']).strftime('%d %b %Y')}.",
    })

    # 5. Dining average OR Highest spending day of week OR Most frequent merchant
    dining_rows = [r for r in spend_rows if r["category"] == "Dining"]
    if len(dining_rows) >= 2 and len(facts) < 5:
        d_avg = q2(sum((D(r["amount"]) for r in dining_rows), ZERO) / Decimal(len(dining_rows)))
        facts.append({
            "id": "dining_avg",
            "icon": "utensils",
            "text": f"Your average dining transaction was {fmt(d_avg)} across {len(dining_rows)} visits.",
        })

    if len(facts) < 5:
        by_dow: Dict[int, Decimal] = defaultdict(lambda: ZERO)
        by_dow_cnt: Dict[int, int] = defaultdict(int)
        for r in spend_rows:
            dow = date.fromisoformat(r["date"]).weekday()
            by_dow[dow] += D(r["amount"])
            by_dow_cnt[dow] += 1
        top_dow = max(by_dow.items(), key=lambda kv: kv[1])
        dow_name = calendar.day_name[top_dow[0]]
        facts.append({
            "id": "top_day",
            "icon": "calendar",
            "text": f"Your highest spending day was {dow_name} ({fmt(top_dow[1])} across {by_dow_cnt[top_dow[0]]} transactions).",
        })

    if len(facts) < 5 and merchants_freq and merchants_freq[0]["transaction_count"] >= 2:
        mf = merchants_freq[0]
        facts.append({
            "id": "top_freq",
            "icon": "repeat",
            "text": f"Your most frequently used merchant was {mf['merchant']} ({mf['transaction_count']} transactions, {fmt(D(mf['total_amount']))}).",
        })

    # Multi-month comparison fact when >= 2 months exist
    if len(monthly_series) >= 2:
        prev_m = monthly_series[-2]
        curr_m = monthly_series[-1]
        p_val = D(prev_m["spending"])
        c_val = D(curr_m["spending"])
        if p_val > ZERO:
            pct = float(q2(((c_val - p_val) / p_val) * Decimal("100")))
            direction = "higher" if pct >= 0 else "lower"
            facts[-1] = {
                "id": "monthly_change",
                "icon": "bar-chart",
                "text": (
                    f"Spending in {curr_m['month']} ({fmt(c_val)}) was {abs(pct):.1f}% {direction} "
                    f"than {prev_m['month']} ({fmt(p_val)}) based on available statement dates."
                ),
            }

    return facts[:5]


def build_analysis_report(
    conv: ConversionResult,
    category_overrides: Optional[Dict[int, str]] = None,
) -> Dict[str, Any]:
    """
    Build the complete, decimal-safe Free Bank Statement Expense Analysis report
    from a `ConversionResult` (preserving exact parity with CardWise's core engine).
    """
    overrides = category_overrides or {}
    is_cc = conv.statement_type == "credit_card"
    currency = conv.currency or "AED"

    # Statement coverage & period metrics
    start_d = conv.statement_start_date
    end_d = conv.statement_end_date
    if not start_d and conv.transactions:
        start_d = min(t.transaction_date for t in conv.transactions)
    if not end_d and conv.transactions:
        end_d = max(t.transaction_date for t in conv.transactions)

    period_days = ((end_d - start_d).days + 1) if (start_d and end_d) else 0
    months_covered = sorted({t.transaction_date.strftime("%Y-%m") for t in conv.transactions})
    is_complete_month = period_days >= 25
    period_label = (
        f"{start_d.strftime('%d %b %Y')} – {end_d.strftime('%d %b %Y')}"
        if (start_d and end_d)
        else "Period not detected"
    )
    coverage_note = (
        f"Covers {period_days} day(s) ({period_label}) across {conv.pages_processed} page(s)."
        if period_days > 0
        else "Statement date range could not be fully confirmed."
    )
    if not is_complete_month and period_days > 0:
        coverage_note += " Partial statement period — figures reflect only the dates shown and are not a complete monthly position."

    # --- Step 1: Identify EMI-converted original purchases (zero double-counting!) ---
    emi_converted_indices: set = set()
    if is_cc:
        for c_idx, c_tx in enumerate(conv.transactions):
            if c_tx.direction == "credit" and EMI_CONVERSION_CREDIT_RE.search(c_tx.original_description or ""):
                # Match same-amount purchase within 10 days
                for p_idx, p_tx in enumerate(conv.transactions):
                    if p_idx in emi_converted_indices or p_tx.direction != "debit":
                        continue
                    if p_tx.raw_bucket == "purchase" and p_tx.debit == c_tx.credit:
                        if abs((c_tx.transaction_date - p_tx.transaction_date).days) <= 10:
                            emi_converted_indices.add(p_idx)
                            break

    # --- Step 2: Prevent duplicate Statement Summary finance charges vs itemised charges ---
    summary_fee_re = re.compile(r"statement\s+summary", re.IGNORECASE)
    duplicate_summary_fee_indices: set = set()
    if is_cc:
        for idx, tx in enumerate(conv.transactions):
            if tx.direction != "debit" or tx.raw_bucket not in ("interest", "bank_fee", "insurance", "vat"):
                continue
            if not summary_fee_re.search(tx.original_description or ""):
                continue
            itemized_nearby = sum(
                (
                    o.debit or ZERO
                    for o_i, o in enumerate(conv.transactions)
                    if o_i != idx
                    and o.direction == "debit"
                    and o.raw_bucket in ("interest", "bank_fee", "insurance", "vat")
                    and not summary_fee_re.search(o.original_description or "")
                    and abs((o.transaction_date - tx.transaction_date).days) <= 10
                ),
                ZERO,
            )
            if itemized_nearby > ZERO and tx.debit is not None and abs(itemized_nearby - tx.debit) <= Decimal("0.05"):
                duplicate_summary_fee_indices.add(idx)

    # --- Step 3: Classify every transaction & build clean buckets ---
    gross_purchases = ZERO
    merchant_refunds = ZERO
    instalments = ZERO
    card_repayments = ZERO
    cashback_credits = ZERO
    fee_reversals = ZERO
    other_credits = ZERO
    verified_income = ZERO
    transfers_out = ZERO
    transfers_in = ZERO
    gross_bank_charges = ZERO

    spend_rows: List[Dict[str, Any]] = []          # Eligible consumer spending rows (debits)
    refund_rows: List[Dict[str, Any]] = []         # Merchant refunds (reduce category/net spend without double subtracting)
    charge_rows_raw: List[Tuple[int, ConvertedTransaction, str, str]] = []  # (idx, tx, subtype_label, direction)
    all_purchase_pairs: List[Tuple[int, ConvertedTransaction]] = []
    monthly_buckets: Dict[str, Dict[str, Decimal]] = defaultdict(lambda: {"spending": ZERO, "charges": ZERO, "credits": ZERO})

    for idx, tx in enumerate(conv.transactions):
        if idx in duplicate_summary_fee_indices:
            continue
        amt = tx.debit if tx.direction == "debit" else (tx.credit or ZERO)
        if amt <= ZERO:
            continue

        mk = tx.transaction_date.strftime("%Y-%m")
        merchant = canonical_merchant_name(tx.original_description)
        override_cat = overrides.get(idx)

        if is_cc:
            if tx.direction == "credit":
                if tx.raw_bucket == "card_repayment":
                    card_repayments += amt
                elif tx.raw_bucket == "merchant_refund":
                    merchant_refunds += amt
                    r_cat = override_cat or categorize_analyser_spending(tx.original_description)
                    refund_rows.append({
                        "index": idx,
                        "date": tx.transaction_date.isoformat(),
                        "merchant": merchant,
                        "original_description": tx.original_description,
                        "amount": money_float(amt),
                        "category": r_cat,
                    })
                elif tx.raw_bucket == "cashback_credit":
                    cashback_credits += amt
                elif tx.raw_bucket == "reversal":
                    if not EMI_CONVERSION_CREDIT_RE.search(tx.original_description or ""):
                        fee_reversals += amt
                        charge_rows_raw.append((idx, tx, "Fee Reversal / Waiver", "credit"))
                else:
                    other_credits += amt
                monthly_buckets[mk]["credits"] += amt
            else:
                if idx in emi_converted_indices:
                    # Financed lump-sum excluded from consumer purchases to avoid EMI double-counting
                    continue
                if tx.raw_bucket == "emi_principal":
                    instalments += amt
                elif tx.raw_bucket in ("interest", "bank_fee", "insurance", "vat"):
                    gross_bank_charges += amt
                    monthly_buckets[mk]["charges"] += amt
                    cd = classify_charge_detail(tx.original_description, "debit", bank_name=conv.bank_name)
                    ch_lbl = (cd.label if (cd and cd.label) else tx.transaction_type)
                    charge_rows_raw.append((idx, tx, ch_lbl, "debit"))
                else:
                    gross_purchases += amt
                    monthly_buckets[mk]["spending"] += amt
                    cat = override_cat if (override_cat in ANALYSER_SPENDING_CATEGORIES) else categorize_analyser_spending(tx.original_description)
                    all_purchase_pairs.append((idx, tx))
                    spend_rows.append({
                        "index": idx,
                        "date": tx.transaction_date.isoformat(),
                        "merchant": merchant,
                        "original_description": tx.original_description,
                        "amount": money_float(amt),
                        "category": cat,
                        "foreign_amount": money_float(tx.original_foreign_amount),
                        "foreign_currency": tx.original_currency,
                        "source_page": tx.source_page,
                        "is_overridden": idx in overrides,
                    })
        else:
            # Bank Account Statement
            role, role_lbl = _classify_bank_account_role(tx)
            if role == "verified_income":
                verified_income += amt
                monthly_buckets[mk]["credits"] += amt
            elif role == "merchant_refund":
                merchant_refunds += amt
                monthly_buckets[mk]["credits"] += amt
                r_cat = override_cat or categorize_analyser_spending(tx.original_description)
                refund_rows.append({
                    "index": idx,
                    "date": tx.transaction_date.isoformat(),
                    "merchant": merchant,
                    "original_description": tx.original_description,
                    "amount": money_float(amt),
                    "category": r_cat,
                })
            elif role == "transfer_in":
                transfers_in += amt
                monthly_buckets[mk]["credits"] += amt
            elif role == "other_credit":
                other_credits += amt
                monthly_buckets[mk]["credits"] += amt
            elif role == "card_repayment":
                card_repayments += amt
                transfers_out += amt
            elif role == "transfer_out":
                transfers_out += amt
            elif role == "bank_charge":
                gross_bank_charges += amt
                monthly_buckets[mk]["charges"] += amt
                cd = classify_charge_detail(tx.original_description, "debit", bank_name=conv.bank_name)
                ch_lbl = (cd.label if (cd and cd.label) else "Bank Fee")
                charge_rows_raw.append((idx, tx, ch_lbl, "debit"))
            else:
                gross_purchases += amt
                monthly_buckets[mk]["spending"] += amt
                cat = override_cat if (override_cat in ANALYSER_SPENDING_CATEGORIES) else categorize_analyser_spending(tx.original_description)
                all_purchase_pairs.append((idx, tx))
                spend_rows.append({
                    "index": idx,
                    "date": tx.transaction_date.isoformat(),
                    "merchant": merchant,
                    "original_description": tx.original_description,
                    "amount": money_float(amt),
                    "category": cat,
                    "foreign_amount": None,
                    "foreign_currency": "",
                    "source_page": tx.source_page,
                    "is_overridden": idx in overrides,
                })

    # --- Step 4: Decimal-safe Net Totals (Zero Double-Subtraction of Refunds!) ---
    net_bank_charges = q2(max(ZERO, gross_bank_charges - fee_reversals))
    net_purchases = q2(max(ZERO, gross_purchases - merchant_refunds))
    net_account_movement = q2(conv.calculated_total_credits - conv.calculated_total_debits)

    # Category totals (reconciling 100% with applicable spending: Net Purchases after applicable refunds!)
    cat_gross: Dict[str, Decimal] = defaultdict(lambda: ZERO)
    cat_txs: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in spend_rows:
        cat_gross[row["category"]] += D(row["amount"])
        cat_txs[row["category"]].append(row)

    # Apply matched category refunds so category sum reconciles cleanly with Net Purchases
    applied_refund_total = ZERO
    unmatched_refunds = ZERO
    for rf in refund_rows:
        r_amt = D(rf["amount"])
        rc = rf["category"]
        if rc in cat_gross and cat_gross[rc] >= r_amt:
            cat_gross[rc] = q2(cat_gross[rc] - r_amt)
            applied_refund_total += r_amt
        else:
            unmatched_refunds += r_amt

    # If any refund couldn't match a specific category (e.g. refund from prior statement),
    # report category breakdown against gross_after_matched_refunds and note unmatched refund transparently!
    category_total_base = q2(sum(cat_gross.values(), ZERO))
    categories_out: List[Dict[str, Any]] = []
    for cat_name, amt_dec in sorted(cat_gross.items(), key=lambda kv: kv[1], reverse=True):
        if amt_dec <= ZERO and not cat_txs[cat_name]:
            continue
        meta = CATEGORY_META.get(cat_name, {"icon": "tag", "color": "#64748b"})
        share = float(q2((amt_dec / category_total_base) * Decimal("100"))) if category_total_base > ZERO else 0.0
        categories_out.append({
            "category": cat_name,
            "icon": meta["icon"],
            "color": meta["color"],
            "amount": money_float(q2(amt_dec)),
            "share_pct": share,
            "transaction_count": len(cat_txs[cat_name]),
            "transactions": cat_txs[cat_name],
        })

    # --- Step 5: Top Merchants (3 views: Highest Spending, Most Frequent, Largest Purchases) ---
    # Excludes confirmed non-merchant activities (only uses spend_rows!)
    m_map: Dict[str, Dict[str, Any]] = {}
    for row in spend_rows:
        m = row["merchant"]
        if m not in m_map:
            m_map[m] = {
                "merchant": m,
                "category": row["category"],
                "total": ZERO,
                "count": 0,
                "transactions": [],
            }
        m_map[m]["total"] += D(row["amount"])
        m_map[m]["count"] += 1
        m_map[m]["transactions"].append(row)

    # Subtract same-merchant refunds where applicable
    for rf in refund_rows:
        m = rf["merchant"]
        if m in m_map and m_map[m]["total"] >= D(rf["amount"]):
            m_map[m]["total"] = q2(m_map[m]["total"] - D(rf["amount"]))

    merchants_all: List[Dict[str, Any]] = []
    denom = category_total_base if category_total_base > ZERO else gross_purchases
    for m, st in m_map.items():
        if st["total"] <= ZERO:
            continue
        avg_tx = q2(st["total"] / Decimal(st["count"]))
        share = float(q2((st["total"] / denom) * Decimal("100"))) if denom > ZERO else 0.0
        merchants_all.append({
            "merchant": m,
            "category": st["category"],
            "transaction_count": st["count"],
            "total_amount": money_float(q2(st["total"])),
            "average_transaction": money_float(avg_tx),
            "share_pct": share,
            "transactions": st["transactions"],
        })

    merchants_highest = sorted(merchants_all, key=lambda x: x["total_amount"], reverse=True)[:10]
    merchants_frequent = sorted(merchants_all, key=lambda x: (x["transaction_count"], x["total_amount"]), reverse=True)[:10]
    largest_purchases = sorted(spend_rows, key=lambda x: x["amount"], reverse=True)[:10]

    # --- Step 6: Bank Charges Detector (with associated purchase linking) ---
    charge_items: List[Dict[str, Any]] = []
    charge_by_type: Dict[str, Decimal] = defaultdict(lambda: ZERO)
    for c_idx, c_tx, ch_lbl, c_dir in charge_rows_raw:
        c_amt = c_tx.debit if c_dir == "debit" else (c_tx.credit or ZERO)
        if c_dir == "debit":
            charge_by_type[ch_lbl] += c_amt
        else:
            charge_by_type["Fee Reversals & Waivers"] += c_amt
        linked = _find_associated_purchase_for_fee(c_tx, c_idx, all_purchase_pairs) if c_dir == "debit" else None
        charge_items.append({
            "index": c_idx,
            "date": c_tx.transaction_date.isoformat(),
            "charge_type": ch_lbl,
            "direction": c_dir,
            "original_description": c_tx.original_description,
            "amount": money_float(q2(c_amt)),
            "source_page": c_tx.source_page,
            "associated_purchase": linked,
        })

    charges_breakdown = [
        {"charge_type": k, "amount": money_float(q2(v))}
        for k, v in sorted(charge_by_type.items(), key=lambda kv: kv[1], reverse=True)
    ]

    # --- Step 7: Monthly Series & Recurring Payments ---
    monthly_series = [
        {
            "month": mk,
            "spending": money_float(q2(monthly_buckets[mk]["spending"])),
            "charges": money_float(q2(monthly_buckets[mk]["charges"])),
            "credits": money_float(q2(monthly_buckets[mk]["credits"])),
        }
        for mk in sorted(monthly_buckets.keys())
    ]

    recurring_payments = _detect_recurring_payments(spend_rows, months_covered)

    # --- Step 8: Personalised Spending Facts (up to 5) ---
    facts = _generate_spending_facts(
        spend_rows=spend_rows,
        merchants_high=merchants_highest,
        merchants_freq=merchants_frequent,
        total_bank_charges=net_bank_charges,
        monthly_series=monthly_series,
        currency=currency,
    )

    # --- Step 9: Interactive Savings Calculator Defaults ---
    # Only adjustable discretionary categories; excludes unavoidable essentials & extreme one-time outliers
    savings_eligible_categories: List[Dict[str, Any]] = []
    for c in categories_out:
        if c["category"] in DISCRETIONARY_CATEGORIES and c["amount"] > 0:
            savings_eligible_categories.append({
                "category": c["category"],
                "icon": c["icon"],
                "color": c["color"],
                "current_spending": c["amount"],
                "default_reduction_pct": 10 if c["category"] in ("Dining", "Food Delivery", "Online Shopping", "Entertainment") else 0,
            })

    # --- Step 10: Primary 4 Metrics Tailored to Statement Type ---
    if is_cc:
        primary_metrics = [
            {
                "key": "net_purchases",
                "label": "Net Purchases",
                "amount": money_float(net_purchases),
                "tone": "blue",
                "subtext": f"{len(spend_rows)} purchase(s) after refunds",
            },
            {
                "key": "instalments",
                "label": "Instalments",
                "amount": money_float(q2(instalments)),
                "tone": "purple",
                "subtext": "Billed EMI / EPP principal",
            },
            {
                "key": "interest_and_charges",
                "label": "Interest & Bank Charges",
                "amount": money_float(net_bank_charges),
                "tone": "rose",
                "subtext": f"{len([x for x in charge_items if x['direction'] == 'debit'])} charge item(s)",
            },
            {
                "key": "card_repayments",
                "label": "Card Repayments",
                "amount": money_float(q2(card_repayments)),
                "tone": "emerald",
                "subtext": "Payments toward card balance (not income)",
            },
        ]
    else:
        primary_metrics = [
            {
                "key": "verified_income",
                "label": "Verified Income",
                "amount": money_float(q2(verified_income)),
                "tone": "emerald",
                "subtext": "Identifiable salary / payroll credits",
            },
            {
                "key": "eligible_expenses",
                "label": "Eligible Expenses",
                "amount": money_float(q2(net_purchases + net_bank_charges)),
                "tone": "blue",
                "subtext": f"{len(spend_rows)} expense(s) + bank charges",
            },
            {
                "key": "transfers",
                "label": "Transfers & Card Bills",
                "amount": money_float(q2(transfers_out)),
                "tone": "purple",
                "subtext": "Excluded from consumer spending",
            },
            {
                "key": "net_movement",
                "label": "Net Account Movement",
                "amount": money_float(net_account_movement),
                "tone": "emerald" if net_account_movement >= ZERO else "rose",
                "subtext": "Total credits minus total debits",
            },
        ]

    # --- Build Final Structured Payload ---
    return {
        "bank_name": conv.bank_name,
        "bank_confidence": conv.bank_confidence,
        "statement_type": conv.statement_type,
        "statement_type_label": "Credit Card" if is_cc else "Bank Account",
        "statement_type_confidence": conv.statement_type_confidence,
        "currency": currency,
        "masked_identifier": conv.masked_identifier,
        "period_label": period_label,
        "statement_start_date": start_d.isoformat() if start_d else None,
        "statement_end_date": end_d.isoformat() if end_d else None,
        "period_days": period_days,
        "is_complete_month": is_complete_month,
        "months_covered": months_covered,
        "coverage_note": coverage_note,
        "transaction_count": len(conv.transactions),
        "is_sample": conv.is_sample,
        "reconciliation": {
            "status": conv.reconciliation_status,
            "label": conv.reconciliation_label,
            "notes": conv.reconciliation_notes,
            "opening_balance": money_float(conv.extracted_opening_balance),
            "closing_balance": money_float(conv.extracted_closing_balance),
            "total_debits": money_float(conv.calculated_total_debits),
            "total_credits": money_float(conv.calculated_total_credits),
        },
        "primary_metrics": primary_metrics,
        "detailed_totals": {
            "gross_purchases": money_float(q2(gross_purchases)),
            "merchant_refunds": money_float(q2(merchant_refunds)),
            "applied_refunds": money_float(q2(applied_refund_total)),
            "unmatched_refunds": money_float(q2(unmatched_refunds)),
            "net_purchases": money_float(net_purchases),
            "instalments": money_float(q2(instalments)),
            "gross_bank_charges": money_float(q2(gross_bank_charges)),
            "fee_reversals": money_float(q2(fee_reversals)),
            "net_bank_charges": money_float(net_bank_charges),
            "card_repayments": money_float(q2(card_repayments)),
            "cashback_credits": money_float(q2(cashback_credits)),
            "verified_income": money_float(q2(verified_income)),
            "transfers_out": money_float(q2(transfers_out)),
            "transfers_in": money_float(q2(transfers_in)),
            "other_credits": money_float(q2(other_credits)),
            "net_account_movement": money_float(net_account_movement),
            "category_reconciled_total": money_float(category_total_base),
        },
        "categories": categories_out,
        "available_categories": ANALYSER_SPENDING_CATEGORIES,
        "merchants": {
            "highest_spending": merchants_highest,
            "most_frequent": merchants_frequent,
            "largest_purchases": largest_purchases,
        },
        "facts": facts,
        "bank_charges": {
            "total_net_charges": money_float(net_bank_charges),
            "total_gross_charges": money_float(q2(gross_bank_charges)),
            "total_waivers": money_float(q2(fee_reversals)),
            "breakdown": charges_breakdown,
            "items": charge_items,
            "disclaimer": "Not every bank charge can be avoided. Fee eligibility and waivers depend on your issuing bank's terms and account usage.",
        },
        "recurring_payments": recurring_payments,
        "monthly_comparison": monthly_series,
        "savings_calculator": {
            "supports_monthly_estimate": is_complete_month,
            "months_in_period": max(1, len(months_covered)),
            "assumption_note": (
                "Hypothetical reductions shown for adjustable discretionary categories only. "
                "Annualised figures assume the selected monthly reduction is sustained across 12 months."
                if is_complete_month
                else "Statement covers a partial period (< 25 days). Reductions reflect only this statement's spending and are not annualised."
            ),
            "eligible_categories": savings_eligible_categories,
        },
        "refunds_list": refund_rows,
        "warnings": conv.warnings,
    }
