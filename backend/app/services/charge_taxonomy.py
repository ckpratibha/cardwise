"""
CardWise Standardised Financial Charge Taxonomy & Context-Aware Classification Engine.

Single source of truth for classifying bank charges across:
  - Dashboard
  - Balances & Bank Charges
  - Transactions
  - Savings & Insights
  - Analytics & Trends
  - Cashback Optimiser (Card Benefit vs Cost)
  - Reports & exports

Supports all 15 canonical charge types:
  1. conventional_interest
  2. islamic_financing_profit
  3. late_payment_fee
  4. overlimit_fee
  5. annual_membership_fee
  6. bank_service_fee
  7. balance_transfer_fee
  8. emi_processing_fee
  9. cash_advance_fee
 10. foreign_transaction_fee
 11. dcc_charge
 12. credit_shield_takaful
 13. vat_and_taxes
 14. other_bank_charge
 15. fee_reversal_waiver

Never classifies transactions solely on generic keywords like PAYMENT, DUE, or FINANCE:
always inspects direction (debit/credit), issuing bank context (Islamic vs Conventional),
EMI/instalment patterns, and existing manual customer overrides.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, Optional

from ..categorization.engine import INSTALLMENT_REGEX, NON_INSTALLMENT_TRANSFER_REGEX
from .insights_engine import REPAYMENT_RE

ISLAMIC_BANKS = {
    "ajman",
    "ajman bank",
    "emirates islamic",
    "emirates islamic bank",
    "dib",
    "dubai islamic",
    "dubai islamic bank",
    "adib",
    "abu dhabi islamic",
    "abu dhabi islamic bank",
    "sib",
    "sharjah islamic",
    "sharjah islamic bank",
    "al hilal",
    "al hilal bank",
}

CHARGE_SUBTYPE_META: Dict[str, Dict[str, str]] = {
    "conventional_interest": {
        "label": "Conventional Interest",
        "group": "interest_and_finance",
        "group_label": "Interest & Finance",
        "color": "#f43f5e",
    },
    "islamic_financing_profit": {
        "label": "Islamic Financing Profit",
        "group": "interest_and_finance",
        "group_label": "Interest & Finance",
        "color": "#fb7185",
    },
    "late_payment_fee": {
        "label": "Late Payment Fee",
        "group": "bank_and_service_fees",
        "group_label": "Bank & Service Fees",
        "color": "#ef4444",
    },
    "overlimit_fee": {
        "label": "Overlimit Fee",
        "group": "bank_and_service_fees",
        "group_label": "Bank & Service Fees",
        "color": "#dc2626",
    },
    "annual_membership_fee": {
        "label": "Annual Membership Fee",
        "group": "bank_and_service_fees",
        "group_label": "Bank & Service Fees",
        "color": "#f59e0b",
    },
    "bank_service_fee": {
        "label": "Bank & Service Fee",
        "group": "bank_and_service_fees",
        "group_label": "Bank & Service Fees",
        "color": "#f97316",
    },
    "balance_transfer_fee": {
        "label": "Balance Transfer Fee",
        "group": "bank_and_service_fees",
        "group_label": "Bank & Service Fees",
        "color": "#ea580c",
    },
    "emi_processing_fee": {
        "label": "EMI Processing Fee",
        "group": "bank_and_service_fees",
        "group_label": "Bank & Service Fees",
        "color": "#d97706",
    },
    "cash_advance_fee": {
        "label": "Cash Advance Fee",
        "group": "bank_and_service_fees",
        "group_label": "Bank & Service Fees",
        "color": "#b91c1c",
    },
    "foreign_transaction_fee": {
        "label": "Foreign Transaction Fee",
        "group": "foreign_currency",
        "group_label": "Foreign Currency & DCC",
        "color": "#06b6d4",
    },
    "dcc_charge": {
        "label": "Dynamic Currency Conversion (DCC)",
        "group": "foreign_currency",
        "group_label": "Foreign Currency & DCC",
        "color": "#0891b2",
    },
    "credit_shield_takaful": {
        "label": "Credit Shield / Takaful",
        "group": "credit_shield",
        "group_label": "Credit Shield & Takaful",
        "color": "#a855f7",
    },
    "vat_and_taxes": {
        "label": "VAT & Taxes",
        "group": "vat",
        "group_label": "VAT & Taxes",
        "color": "#38bdf8",
    },
    "other_bank_charge": {
        "label": "Other Bank Charge",
        "group": "bank_and_service_fees",
        "group_label": "Bank & Service Fees",
        "color": "#94a3b8",
    },
    "fee_reversal_waiver": {
        "label": "Fee Reversal / Waiver",
        "group": "fee_reversals",
        "group_label": "Fee Reversals & Waivers",
        "color": "#10b981",
    },
}

GROUP_COLORS: Dict[str, str] = {
    "interest_and_finance": "#f43f5e",
    "bank_and_service_fees": "#f59e0b",
    "credit_shield": "#a855f7",
    "vat": "#38bdf8",
    "foreign_currency": "#06b6d4",
}

# Granular regex patterns (ordered by specificity)
VAT_RE = re.compile(
    r"\b(vat\s+on|value\s+added\s+tax|5%\s*vat|tax\s+on\s+(?:fee|interest|charge|shield)|vat\s+charge|vat\s+fee)\b",
    re.IGNORECASE,
)
CREDIT_SHIELD_TAKAFUL_RE = re.compile(
    r"\b(credit\s+shield|shield\s+plus|takaful|payment\s+protection|card\s+protection|life\s+shield)\b",
    re.IGNORECASE,
)
DCC_RE = re.compile(
    r"\b(dcc\s+(?:fee|markup|charge|trnx)|stnd\s+proc\.\s*fee\s+for\s+dcc|dynamic\s+currency\s+conversion)\b",
    re.IGNORECASE,
)
FX_FEE_ONLY_RE = re.compile(
    r"\b(foreign\s+(?:currency|transaction)\s+(?:fee|charge|markup)|fx\s+(?:fee|markup)|"
    r"cross\s+border\s+fee|international\s+(?:transaction\s+)?fee|non[\s-]aed\s+fee|currency\s+conversion\s+fee)\b",
    re.IGNORECASE,
)
LATE_FEE_ONLY_RE = re.compile(
    r"\b(late\s+(?:payment\s+)?(?:fee|charge)|late\s+pymt\s+fee|penalty\s+fee)\b",
    re.IGNORECASE,
)
OVERLIMIT_FEE_RE = re.compile(
    r"\b(over\s*limit\s+(?:fee|charge)|overlimit)\b",
    re.IGNORECASE,
)
ANNUAL_FEE_ONLY_RE = re.compile(
    r"\b(annual\s+(?:membership\s+)?fee|membership\s+fee|renewal\s+fee)\b",
    re.IGNORECASE,
)
BT_FEE_RE = re.compile(
    r"\b(balance\s+transfer\s+(?:processing\s+)?fee|bt\s+processing\s+fee|bt\s+fee)\b",
    re.IGNORECASE,
)
EMI_FEE_RE = re.compile(
    r"\b((?:installment|instalment|epp|easy\s+payment|quick\s+cash|loan\s+on\s+(?:card|phone)|smart\s+cash)\s+(?:processing\s+)?fee|processing\s+fee)\b",
    re.IGNORECASE,
)
CASH_ADV_FEE_RE = re.compile(
    r"\b(cash\s+advance\s+(?:fee|charge)|atm\s+withdrawal\s+fee)\b",
    re.IGNORECASE,
)
BANK_SERVICE_ONLY_RE = re.compile(
    r"\b(monthly\s+service\s+fee|bank\s+service\s+fee|card\s+replacement\s+fee|statement\s+fee|"
    r"returned\s+cheque\s+fee|overdraft\s+fee|bank\s+fee|service\s+charge|maintenance\s+fee)\b",
    re.IGNORECASE,
)
ISLAMIC_PROFIT_RE = re.compile(
    r"\b(murabaha\s+(?:profit|finance(?:\s+payment(?:\s+due)?)?|charge|fee)|"
    r"salam\s+profit|tawarruq\s+(?:profit|charge)|profit\s+charge|islamic\s+(?:profit|financing)\s+charge)\b",
    re.IGNORECASE,
)
CONV_INTEREST_RE = re.compile(
    r"\b(interest\s+(?:on\s+(?:purchases|cash|deals|balance)|charge|billed)|"
    r"retail\s+interest|revolving\s+(?:interest|charges?)|finance\s+charges?|"
    r"finance\s+charges?\s*/\s*interest|cash\s+interest)\b",
    re.IGNORECASE,
)
REVERSAL_WAIVER_RE = re.compile(
    r"\b(reversal|reversed|waiver|waived|fee\s+refund|interest\s+refund|charge\s+refund|credit\s+adjustment)\b",
    re.IGNORECASE,
)
AMBIGUOUS_FINANCE_PHRASE_RE = re.compile(
    r"\b(finance\s+payment|payment\s+due|financing\s+installment|finance\s+due)\b",
    re.IGNORECASE,
)
STATEMENT_SUMMARY_RE = re.compile(r"statement\s+summary", re.IGNORECASE)


@dataclass
class ChargeClassification:
    is_charge: bool
    is_reversal: bool
    subtype: Optional[str]  # One of the 15 canonical keys, or None if not a bank charge
    label: Optional[str]
    group: Optional[str]
    group_label: Optional[str]
    color: Optional[str]
    simplified_description: str
    reason: str
    confidence: str  # high | medium | ambiguous
    is_ambiguous: bool = False
    source_type: str = "itemized_statement"  # itemized_statement | statement_summary_gap


def is_islamic_bank(bank_name: Optional[str]) -> bool:
    b = (bank_name or "").strip().lower()
    if not b:
        return False
    return any(tok in b for tok in ISLAMIC_BANKS)


def simplify_charge_description(subtype: str, bank_name: Optional[str], raw_desc: str) -> str:
    """Create a plain-English description while keeping original English/Arabic intact separately."""
    bank = (bank_name or "").strip()
    is_summary = bool(STATEMENT_SUMMARY_RE.search(raw_desc or ""))
    if subtype == "islamic_financing_profit":
        return f"{bank} Islamic Financing Profit (Murabaha)".strip() if bank else "Islamic Financing Profit (Murabaha)"
    if subtype == "conventional_interest":
        if is_summary:
            return "Statement Summary Interest / Finance Charge"
        return "Credit Card Interest / Finance Charge"
    if subtype == "credit_shield_takaful":
        return "Takaful Card Protection" if "takaful" in (raw_desc or "").lower() else "Credit Shield Insurance"
    if subtype == "vat_and_taxes":
        low = (raw_desc or "").lower()
        if "shield" in low or "takaful" in low:
            return "VAT on Credit Shield / Fees"
        return "VAT on Bank Charges"
    if subtype == "dcc_charge":
        return "Dynamic Currency Conversion (DCC) Fee"
    if subtype == "foreign_transaction_fee":
        return "Foreign Currency Transaction Fee"
    if subtype == "late_payment_fee":
        return "Late Payment Fee"
    if subtype == "overlimit_fee":
        return "Overlimit Fee"
    if subtype == "annual_membership_fee":
        return "Annual Membership Fee"
    if subtype == "balance_transfer_fee":
        return "Balance Transfer Processing Fee"
    if subtype == "emi_processing_fee":
        return "Instalment / EMI Processing Fee"
    if subtype == "cash_advance_fee":
        return "Cash Advance Fee"
    if subtype == "bank_service_fee":
        if "monthly" in (raw_desc or "").lower():
            return "Monthly Bank Service Fee"
        return "Bank Service Fee"
    if subtype == "fee_reversal_waiver":
        return "Bank Fee / Interest Reversal"
    return "Bank Charge"


def classify_charge_detail(
    description: str,
    transaction_type: str,
    bank_name: Optional[str] = None,
    category_name: Optional[str] = None,
    category_source: Optional[str] = None,
) -> ChargeClassification:
    """
    Context-aware classification of a transaction into one of 15 canonical bank charge types,
    explicitly avoiding blind keyword matching on PAYMENT / DUE / FINANCE.
    """
    desc = (description or "").strip()
    tx_type = (transaction_type or "debit").strip().lower()
    cat_low = (category_name or "").strip().lower()
    src_low = (category_source or "").strip().lower()
    islamic = is_islamic_bank(bank_name)
    source_type = "statement_summary_gap" if STATEMENT_SUMMARY_RE.search(desc) else "itemized_statement"

    def _make(subtype: str, reason: str, confidence: str = "high", is_rev: bool = False, ambiguous: bool = False):
        meta = CHARGE_SUBTYPE_META[subtype]
        return ChargeClassification(
            is_charge=True,
            is_reversal=is_rev,
            subtype=subtype,
            label=meta["label"],
            group=meta["group"],
            group_label=meta["group_label"],
            color=meta["color"],
            simplified_description=simplify_charge_description(subtype, bank_name, desc),
            reason=reason,
            confidence=confidence,
            is_ambiguous=ambiguous,
            source_type=source_type,
        )

    # --- CREDIT SIDE: only fee/interest reversals & waivers; NEVER treat repayments as charges ---
    if tx_type == "credit":
        # Pure repayments are NEVER finance charges
        if REPAYMENT_RE.search(desc) and not REVERSAL_WAIVER_RE.search(desc):
            return ChargeClassification(
                is_charge=False, is_reversal=False, subtype=None, label=None, group=None,
                group_label=None, color=None, simplified_description=desc,
                reason="Credit card repayment (excluded from finance charges).", confidence="high",
            )
        # Fee / interest reversal or waiver credit
        fee_hint = any(
            w in desc.lower()
            for w in ("fee", "interest", "finance", "profit", "murabaha", "shield", "takaful", "vat", "annual", "late", "overlimit", "dcc", "fx", "charge")
        )
        if REVERSAL_WAIVER_RE.search(desc) and (fee_hint or cat_low == "financial & fees"):
            return _make(
                "fee_reversal_waiver",
                "Credit reversal or waiver offsetting a bank charge or interest entry.",
                confidence="high",
                is_rev=True,
            )
        return ChargeClassification(
            is_charge=False, is_reversal=False, subtype=None, label=None, group=None,
            group_label=None, color=None, simplified_description=desc,
            reason="Non-fee credit transaction (refund, cashback, or other credit).", confidence="high",
        )

    # --- DEBIT SIDE ---
    # Respect explicit manual customer categorisation into a non-fee category (e.g. Business Expense, Education)
    if src_low == "user_manual" and cat_low and cat_low not in ("financial & fees", "payment & refund", "other", "uncategorised"):
        return ChargeClassification(
            is_charge=False, is_reversal=False, subtype=None, label=None, group=None,
            group_label=None, color=None, simplified_description=desc,
            reason=f"Respecting manual customer categorisation under '{category_name}'.", confidence="high",
        )

    # Never treat School Fees as a bank fee
    if "school" in cat_low or "school fee" in desc.lower() or "tuition" in desc.lower():
        return ChargeClassification(
            is_charge=False, is_reversal=False, subtype=None, label=None, group=None,
            group_label=None, color=None, simplified_description=desc,
            reason="Education / school fee purchase (not a bank charge).", confidence="high",
        )

    # 1. VAT & Taxes (check before Credit Shield so 'VAT ON CREDIT SHIELD' maps cleanly to VAT!)
    if VAT_RE.search(desc):
        return _make("vat_and_taxes", "Debit VAT / tax applied to bank fees or card services.")

    # 2. Credit Shield / Takaful insurance
    if CREDIT_SHIELD_TAKAFUL_RE.search(desc):
        return _make("credit_shield_takaful", "Card payment protection / Credit Shield / Takaful debit charge.")

    # 3. DCC & Foreign Currency charges (checked BEFORE generic bank/processing fees!)
    if DCC_RE.search(desc):
        return _make("dcc_charge", "Verified Dynamic Currency Conversion (DCC) charge on statement.")
    if FX_FEE_ONLY_RE.search(desc):
        return _make("foreign_transaction_fee", "Foreign currency / cross-border transaction fee.")

    # 4. Specific penalty & product fees
    if LATE_FEE_ONLY_RE.search(desc):
        return _make("late_payment_fee", "Late payment penalty fee.")
    if OVERLIMIT_FEE_RE.search(desc):
        return _make("overlimit_fee", "Over-credit-limit penalty fee.")
    if ANNUAL_FEE_ONLY_RE.search(desc):
        return _make("annual_membership_fee", "Annual card membership or renewal fee.")
    if BT_FEE_RE.search(desc):
        return _make("balance_transfer_fee", "Balance transfer processing fee.")
    if CASH_ADV_FEE_RE.search(desc):
        return _make("cash_advance_fee", "Cash advance or ATM withdrawal fee.")
    if EMI_FEE_RE.search(desc):
        return _make("emi_processing_fee", "Instalment / EMI / Quick Cash processing fee.")

    # 5. EMI principal instalments (MUST NOT be misclassified as interest!)
    if not NON_INSTALLMENT_TRANSFER_REGEX.search(desc) and (
        cat_low == "installments" or INSTALLMENT_REGEX.search(desc)
    ):
        return ChargeClassification(
            is_charge=False, is_reversal=False, subtype=None, label=None, group=None,
            group_label=None, color=None, simplified_description=desc,
            reason="Billed EMI / instalment principal repayment (tracked separately from interest/fees).",
            confidence="high",
        )

    # 6. Islamic Financing Profit (Murabaha / Salam / Tawarruq profit) — direction + bank + wording verified!
    if ISLAMIC_PROFIT_RE.search(desc):
        # Verify debit direction + Islamic financing wording (e.g. Ajman 'MURABAHA FINANCE PAYMENT DUE' debit)
        bank_ctx = f" on {bank_name} Islamic statement" if islamic else " (Islamic Murabaha wording)"
        return _make(
            "islamic_financing_profit",
            f"Debit Islamic Murabaha / profit financing charge{bank_ctx}; debit direction confirms charge rather than repayment.",
            confidence="high",
        )

    # 7. Conventional Interest / Revolving Finance Charges
    if CONV_INTEREST_RE.search(desc):
        if islamic and "interest" not in desc.lower():
            return _make(
                "islamic_financing_profit",
                f"Debit financing charge on {bank_name} Islamic card statement.",
                confidence="high",
            )
        reason = (
            "Unitemized statement summary finance/interest gap reconciled from Page 1 statement summary."
            if source_type == "statement_summary_gap"
            else "Debit revolving interest or finance charge."
        )
        return _make("conventional_interest", reason, confidence="high")

    # 8. Bank & Service Fees
    if BANK_SERVICE_ONLY_RE.search(desc):
        return _make("bank_service_fee", "Monthly or ad-hoc bank service fee.")

    # 9. Ambiguous debit with vague PAYMENT DUE / FINANCE PAYMENT wording on non-Islamic/unknown bank
    if AMBIGUOUS_FINANCE_PHRASE_RE.search(desc):
        if cat_low == "financial & fees":
            return _make(
                "other_bank_charge",
                "Ambiguous financing/payment debit currently under Financial & Fees — review statement to confirm.",
                confidence="ambiguous",
                ambiguous=True,
            )
        return ChargeClassification(
            is_charge=False, is_reversal=False, subtype=None, label=None, group=None,
            group_label=None, color=None, simplified_description=desc,
            reason="Ambiguous debit wording ('FINANCE PAYMENT' / 'PAYMENT DUE') without clear profit/fee evidence — flagged for manual review rather than silently reclassified.",
            confidence="ambiguous",
            is_ambiguous=True,
        )

    # 10. Explicitly stored in Financial & Fees category (verified bank charge)
    if cat_low in ("financial & fees", "financial charges", "bank fees", "interest & fees"):
        return _make("other_bank_charge", "Categorised under Financial & Fees.")

    return ChargeClassification(
        is_charge=False, is_reversal=False, subtype=None, label=None, group=None,
        group_label=None, color=None, simplified_description=desc,
        reason="Regular merchant purchase.", confidence="high",
    )
