"""
CardWise Shared Financial Aggregation Service.

Single source of truth for Dashboard, Analytics, Cards, and Budget reporting.
Guarantees:
  1. Exact Decimal arithmetic (quantized to 0.01 AED, ROUND_HALF_UP).
  2. UAE timezone boundaries (Asia/Dubai, UTC+4) for all calendar presets.
  3. Consistent 10-type transaction classification reusing `insights_engine` &
     `categorization` regexes with zero duplication:
       Debits:  purchase, emi_principal, financing_charge, interest, bank_fee
       Credits: merchant_refund, card_repayment, cashback_credit, reversal, other_credit
  4. Credit card repayments NEVER reduce consumer purchasing expenditure.
  5. Overlapping statement duplicate protection & EMI double-counting prevention.
  6. Exact reconciliation: sum(category totals) == total period expenditure (0.00 fils variance),
     including uncategorised rows and Top-N grouping under "Other".
  7. Proper multi-month budget scaling (monthly average & period budget) — never
     comparing accumulated multi-month/all-time spend directly to a 1-month budget.
  8. Explicit separation of current outstanding balances vs historical period totals,
     and renaming (debits - all credits) to `net_card_activity` with clear explanation.
"""

from __future__ import annotations

import calendar
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from ..categorization.engine import (
    BALANCE_TRANSFER_REGEX,
    INSTALLMENT_REGEX,
    NON_INSTALLMENT_TRANSFER_REGEX,
    extract_merchant_pattern,
    normalize_display_merchant,
)
from ..parsers.base import is_offsetting_contra_pair
from ..models import (
    CardPaymentConfirmation,
    Category,
    CreditCard,
    StatementImport,
    Transaction,
    TransactionSplit,
    UserCategoryBudget,
)
from .charge_taxonomy import ChargeClassification, classify_charge_detail
from .insights_engine import (
    ANNUAL_SERVICE_FEE_RE,
    CREDIT_SHIELD_RE,
    D,
    EMI_CONVERSION_CREDIT_RE,
    FX_FEE_RE,
    INTEREST_CHARGE_RE,
    LATE_FEE_RE,
    REPAYMENT_RE,
    VAT_ON_FEE_RE,
    ZERO,
    money_float,
    normalize_merchant_key,
    pct_change,
    q2,
)

UAE_TZ = timezone(timedelta(hours=4))

CASHBACK_CREDIT_RE = re.compile(
    r"\b(cashback|cash\s+back|rebate|reward(?:s)?\s+(?:credit|redemption|cashback)|touchpoints\s+redemption|plus\s+points\s+redemption)\b",
    re.IGNORECASE,
)

REVERSAL_CREDIT_RE = re.compile(
    r"\b(reversal|reversed|fee\s+waiver|interest\s+waiver|waiver|charge\s+waiver|adjustment\s+credit|dispute\s+credit|chargeback)\b",
    re.IGNORECASE,
)

MERCHANT_REFUND_RE = re.compile(
    r"\b(refund|return|merchandise\s+return|credit\s+voucher|credit\s+memo|cancel(?:led|lation)\s+refund)\b",
    re.IGNORECASE,
)

FINANCING_CHARGE_RE = re.compile(
    r"\b(credit\s+shield|takaful|shield\s+plus|payment\s+protection|card\s+protection|"
    r"installment\s+fee|instalment\s+fee|epp\s+(?:fee|processing)|processing\s+fee|"
    r"balance\s+transfer\s+fee|quick\s+cash\s+fee|loan\s+on\s+(?:card|phone)\s+fee)\b",
    re.IGNORECASE,
)

BANK_FEE_RE = re.compile(
    r"\b(late\s+(?:payment\s+)?fee|over\s*limit\s+fee|overlimit|penalty|returned\s+cheque\s+fee|"
    r"annual\s+(?:membership\s+)?fee|monthly\s+service\s+fee|membership\s+fee|card\s+replacement\s+fee|"
    r"cash\s+advance\s+fee|foreign\s+(?:currency|transaction)\s+fee|fx\s+fee|dcc\s+(?:fee|markup|trnx)|"
    r"stnd\s+proc\.\s*fee\s+for\s+dcc|cross\s+border\s+fee|international\s+fee|"
    r"bank\s+fee|service\s+charge|statement\s+fee|vat\s+on|value\s+added\s+tax|5%\s*vat)\b",
    re.IGNORECASE,
)

# Documented financial metric definitions exposed to UI tooltips & documentation
FINANCIAL_METRIC_DEFINITIONS: Dict[str, Dict[str, str]] = {
    "consumer_purchasing_spend": {
        "label": "Consumer Purchasing Spend",
        "formula": "Gross Purchases - Merchant Refunds",
        "description": (
            "Net retail spending on goods and services. Credit card repayments never reduce "
            "this figure; EMI principal instalments, interest, and bank fees are reported separately."
        ),
    },
    "total_period_expenditure": {
        "label": "Total Period Expenditure",
        "formula": "Purchases + EMI Principal + Financing Charges + Interest + Bank Fees - Merchant Refunds - Fee Reversals",
        "description": (
            "Total net billed outflow in the selected period across all spending categories. "
            "The Spend by Category breakdown reconciles 100% to this total (including Other/Uncategorised)."
        ),
    },
    "emi_principal": {
        "label": "EMI Principal",
        "formula": "Sum of billed EMI / Easy Payment Plan / Loan instalment rows",
        "description": (
            "Monthly instalment repayments billed during the period. Original lump-sum purchases "
            "converted to an EMI plan are excluded from Purchases to prevent double counting."
        ),
    },
    "financing_and_bank_charges": {
        "label": "Interest, Financing & Bank Fees",
        "formula": "Interest + Financing Charges + Bank Fees - Fee/Interest Waivers",
        "description": (
            "Total non-merchant cost of borrowing and card maintenance: revolving/Murabaha interest, "
            "Credit Shield/Takaful, instalment processing fees, late/overlimit/FX/annual fees, and VAT on fees."
        ),
    },
    "card_repayments": {
        "label": "Card Repayments",
        "formula": "Sum of bill payment credits (Autopay, Payment Received, Transfers)",
        "description": (
            "Payments made towards your card balance. Shown separately so repayments never mask "
            "or artificially reduce your reported spending."
        ),
    },
    "net_card_activity": {
        "label": "Net Card Activity",
        "formula": "Total Period Debits - Total Period Credits (including Repayments)",
        "description": (
            "Net change in card ledger activity during the period. A negative figure means your "
            "repayments and credits exceeded new charges (you paid down your balance) — it does NOT "
            "mean negative spending."
        ),
    },
    "current_outstanding_balance": {
        "label": "Current Outstanding Balance",
        "formula": "Latest statement balance per card (or lifetime ledger balance if no statement summary)",
        "description": (
            "Point-in-time balance currently owed across your cards (including unbilled instalment "
            "principal when reported on your statement). Independent of historical date range filters."
        ),
    },
    "refund_reporting_policy": {
        "label": "Refund Reporting Date & Attribution Policy",
        "formula": "Reported on statement transaction date; attributed to originating merchant category",
        "description": (
            "Merchant refunds are recorded in the period of their statement posting/transaction date so closed "
            "statements never silently shift. Each refund is matched to its merchant's purchase category; "
            "unmatched or cross-period excess refunds are shown explicitly and never silently dropped."
        ),
    },
}


def uae_today() -> date:
    """Return today's calendar date in UAE timezone (Asia/Dubai, UTC+4)."""
    return datetime.now(UAE_TZ).date()


def month_bounds(year: int, month: int) -> Tuple[date, date]:
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def shift_month(year: int, month: int, delta_months: int) -> Tuple[int, int]:
    total = (year * 12 + (month - 1)) + delta_months
    return total // 12, (total % 12) + 1


def count_months_inclusive(start_d: date, end_d: date) -> int:
    if end_d < start_d:
        return 1
    return max(1, (end_d.year - start_d.year) * 12 + (end_d.month - start_d.month) + 1)


@dataclass
class ResolvedDateRange:
    preset: str
    start_date: Optional[date]
    end_date: Optional[date]
    effective_start: Optional[date]
    effective_end: Optional[date]
    label: str
    is_partial_period: bool
    is_incomplete_month: bool
    elapsed_days: Optional[int]
    total_days_in_month: Optional[int]
    month_count: int
    comparison_start: Optional[date]
    comparison_end: Optional[date]
    comparison_note: Optional[str]


def resolve_date_range(
    preset: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    month: Optional[str] = None,
    min_tx_date: Optional[date] = None,
    max_tx_date: Optional[date] = None,
    as_of: Optional[date] = None,
) -> ResolvedDateRange:
    """Resolve a canonical UAE-timezone date window + comparable previous period."""
    today = as_of or uae_today()
    cur_first, cur_last = month_bounds(today.year, today.month)
    is_cur_month_incomplete = today < cur_last

    # Legacy `month=YYYY-MM` parameter support
    if month and not start_date and not end_date:
        parts = month.split("-")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            y, m = int(parts[0]), int(parts[1])
            s, e = month_bounds(y, m)
            is_inc = (y == today.year and m == today.month and today < e)
            eff_e = min(e, today) if is_inc else e
            py, pm = shift_month(y, m, -1)
            ps, pe = month_bounds(py, pm)
            if is_inc:
                pe = date(py, pm, min(today.day, calendar.monthrange(py, pm)[1]))
                comp_note = f"Equivalent elapsed period ({ps.strftime('%d %b')}–{pe.strftime('%d %b')})"
            else:
                comp_note = f"Previous full month ({ps.strftime('%b %Y')})"
            return ResolvedDateRange(
                preset="custom",
                start_date=s,
                end_date=eff_e,
                effective_start=s,
                effective_end=eff_e,
                label=s.strftime("%B %Y") + (" (Month-to-Date)" if is_inc else ""),
                is_partial_period=is_inc,
                is_incomplete_month=is_inc,
                elapsed_days=today.day if is_inc else calendar.monthrange(y, m)[1],
                total_days_in_month=calendar.monthrange(y, m)[1],
                month_count=1,
                comparison_start=ps,
                comparison_end=pe,
                comparison_note=comp_note,
            )

    norm_preset = (preset or "").strip().lower()
    if not norm_preset:
        if start_date or end_date:
            norm_preset = "custom"
        else:
            norm_preset = "this_month"

    if norm_preset in ("this_month", "current_month"):
        # Use current calendar month in UAE timezone (1st through today).
        s = cur_first
        e = today
        py, pm = shift_month(today.year, today.month, -1)
        ps, p_last = month_bounds(py, pm)
        pe = date(py, pm, min(today.day, p_last.day)) if is_cur_month_incomplete else p_last
        comp_note = (
            f"Same elapsed period last month ({ps.strftime('%d %b')}–{pe.strftime('%d %b %Y')}, {today.day} days)"
            if is_cur_month_incomplete
            else f"Full previous month ({ps.strftime('%b %Y')})"
        )
        return ResolvedDateRange(
            preset="this_month",
            start_date=s,
            end_date=e,
            effective_start=s,
            effective_end=e,
            label=f"This Month ({s.strftime('%b %Y')})" + (" · Month to Date" if is_cur_month_incomplete else ""),
            is_partial_period=is_cur_month_incomplete,
            is_incomplete_month=is_cur_month_incomplete,
            elapsed_days=today.day,
            total_days_in_month=cur_last.day,
            month_count=1,
            comparison_start=ps,
            comparison_end=pe,
            comparison_note=comp_note,
        )

    if norm_preset == "last_month":
        py, pm = shift_month(today.year, today.month, -1)
        s, e = month_bounds(py, pm)
        p2y, p2m = shift_month(py, pm, -1)
        ps, pe = month_bounds(p2y, p2m)
        return ResolvedDateRange(
            preset="last_month",
            start_date=s,
            end_date=e,
            effective_start=s,
            effective_end=e,
            label=f"Last Month ({s.strftime('%b %Y')})",
            is_partial_period=False,
            is_incomplete_month=False,
            elapsed_days=e.day,
            total_days_in_month=e.day,
            month_count=1,
            comparison_start=ps,
            comparison_end=pe,
            comparison_note=f"Prior complete month ({ps.strftime('%b %Y')})",
        )

    if norm_preset in ("last_3m", "last_6m", "last_12m"):
        n_months = 3 if norm_preset == "last_3m" else (6 if norm_preset == "last_6m" else 12)
        sy, sm = shift_month(today.year, today.month, -(n_months - 1))
        s = date(sy, sm, 1)
        e = today
        span_days = (e - s).days + 1
        pe = s - timedelta(days=1)
        ps = pe - timedelta(days=span_days - 1)
        return ResolvedDateRange(
            preset=norm_preset,
            start_date=s,
            end_date=e,
            effective_start=s,
            effective_end=e,
            label=f"Last {n_months} Months ({s.strftime('%b %Y')}–{e.strftime('%b %Y')})",
            is_partial_period=is_cur_month_incomplete,
            is_incomplete_month=is_cur_month_incomplete,
            elapsed_days=today.day if is_cur_month_incomplete else cur_last.day,
            total_days_in_month=cur_last.day,
            month_count=n_months,
            comparison_start=ps,
            comparison_end=pe,
            comparison_note=f"Preceding {span_days}-day window ({ps.isoformat()} to {pe.isoformat()})",
        )

    if norm_preset in ("this_year", "ytd"):
        s = date(today.year, 1, 1)
        e = today
        m_cnt = today.month
        ps = date(today.year - 1, 1, 1)
        pe_day = min(today.day, calendar.monthrange(today.year - 1, today.month)[1])
        pe = date(today.year - 1, today.month, pe_day)
        return ResolvedDateRange(
            preset="this_year",
            start_date=s,
            end_date=e,
            effective_start=s,
            effective_end=e,
            label=f"This Year ({today.year} YTD)",
            is_partial_period=True,
            is_incomplete_month=is_cur_month_incomplete,
            elapsed_days=today.day,
            total_days_in_month=cur_last.day,
            month_count=m_cnt,
            comparison_start=ps,
            comparison_end=pe,
            comparison_note=f"Prior year same elapsed period ({ps.isoformat()} to {pe.isoformat()})",
        )

    if norm_preset in ("all_time", "all"):
        eff_s = min_tx_date
        eff_e = max(max_tx_date, today) if max_tx_date else today
        m_cnt = count_months_inclusive(eff_s, eff_e) if eff_s else 1
        return ResolvedDateRange(
            preset="all_time",
            start_date=None,
            end_date=None,
            effective_start=eff_s,
            effective_end=eff_e,
            label=(
                f"All Time ({eff_s.strftime('%b %Y')}–{eff_e.strftime('%b %Y')})"
                if eff_s
                else "All Time"
            ),
            is_partial_period=is_cur_month_incomplete,
            is_incomplete_month=is_cur_month_incomplete,
            elapsed_days=today.day,
            total_days_in_month=cur_last.day,
            month_count=m_cnt,
            comparison_start=None,
            comparison_end=None,
            comparison_note="Full transaction history (no prior comparison window)",
        )

    # Custom range
    eff_s = start_date or min_tx_date or cur_first
    eff_e = end_date or max_tx_date or today
    if eff_s and eff_e and eff_s > eff_e:
        eff_s, eff_e = eff_e, eff_s
    m_cnt = count_months_inclusive(eff_s, eff_e) if (eff_s and eff_e) else 1
    span_days = ((eff_e - eff_s).days + 1) if (eff_s and eff_e) else 1
    pe = (eff_s - timedelta(days=1)) if eff_s else None
    ps = (pe - timedelta(days=span_days - 1)) if pe else None
    is_partial = False
    if eff_s and eff_e:
        _, end_m_last = month_bounds(eff_e.year, eff_e.month)
        if eff_s.day != 1 or eff_e < end_m_last:
            is_partial = True
    return ResolvedDateRange(
        preset="custom",
        start_date=start_date,
        end_date=end_date,
        effective_start=eff_s,
        effective_end=eff_e,
        label=f"{eff_s.isoformat() if eff_s else 'Start'} to {eff_e.isoformat() if eff_e else 'Today'}",
        is_partial_period=is_partial,
        is_incomplete_month=bool(eff_e and eff_e.year == today.year and eff_e.month == today.month and eff_e < cur_last),
        elapsed_days=today.day if (eff_e and eff_e.year == today.year and eff_e.month == today.month) else None,
        total_days_in_month=cur_last.day,
        month_count=m_cnt,
        comparison_start=ps,
        comparison_end=pe,
        comparison_note=f"Preceding {span_days}-day period ({ps.isoformat()} to {pe.isoformat()})" if (ps and pe) else None,
    )


def classify_ledger_row(tx: Transaction, cat_name: Optional[str], bank_name: Optional[str] = None) -> str:
    """
    Classify a Transaction into one of 10 canonical financial types:
      Debits:  purchase | emi_principal | financing_charge | interest | bank_fee
      Credits: card_repayment | merchant_refund | cashback_credit | reversal | other_credit
    Delegates bank charge & Islamic Murabaha detection to shared `charge_taxonomy`.
    """
    desc = (tx.description or "").strip()
    cat_low = (cat_name or "").strip().lower()
    tx_type = (tx.transaction_type or "debit").strip().lower()

    if tx_type == "credit":
        if EMI_CONVERSION_CREDIT_RE.search(desc):
            return "reversal"
        if CASHBACK_CREDIT_RE.search(desc):
            return "cashback_credit"
        if REVERSAL_CREDIT_RE.search(desc):
            return "reversal"
        if MERCHANT_REFUND_RE.search(desc):
            return "merchant_refund"
        if REPAYMENT_RE.search(desc):
            return "card_repayment"
        if "payment" in cat_low and not any(k in desc.lower() for k in ("refund", "return", "cashback")):
            if any(w in desc.lower() for w in ("payment", "pymt", "autopay", "transfer", "deposit", "thank you", "bill")):
                return "card_repayment"
            return "merchant_refund"
        if cat_low and cat_low not in ("other", "uncategorised", "payment & refund", "financial & fees"):
            return "merchant_refund"
        return "other_credit"

    # --- Debit classification via shared charge taxonomy ---
    cd = classify_charge_detail(
        description=desc,
        transaction_type=tx_type,
        bank_name=bank_name,
        category_name=cat_name,
        category_source=getattr(tx, "category_source", None),
    )
    if cd.is_charge and not cd.is_reversal:
        if cd.subtype in ("conventional_interest", "islamic_financing_profit"):
            return "interest"
        if cd.subtype in ("credit_shield_takaful", "balance_transfer_fee", "emi_processing_fee"):
            return "financing_charge"
        return "bank_fee"

    # EMI / Installment principal & Balance Transfer financing rows (never consumer merchant purchases)
    if not NON_INSTALLMENT_TRANSFER_REGEX.search(desc) and (
        cat_low == "installments"
        or INSTALLMENT_REGEX.search(desc)
        or BALANCE_TRANSFER_REGEX.search(desc)
    ):
        return "emi_principal"

    return "purchase"


@dataclass
class LedgerEntry:
    tx: Transaction
    amount: Decimal
    kind: str  # One of the 10 canonical types
    category_id: Optional[int]
    category_name: str
    category_color: str
    category_icon: str
    merchant_key: str
    is_duplicate_import: bool = False
    is_offsetting_contra: bool = False
    is_financed_original_excluded: bool = False
    charge_detail: Optional[ChargeClassification] = None


class FinancialAggregationService:
    """Shared Decimal-exact financial aggregation engine for a single tenant user."""

    def __init__(
        self,
        db: Session,
        user_id: int,
        card_id: Optional[int] = None,
        as_of: Optional[date] = None,
    ):
        self.db = db
        self.user_id = user_id
        self.card_id = card_id
        self.today = as_of or uae_today()

        # Cards (tenant-scoped)
        card_q = db.query(CreditCard).filter(CreditCard.user_id == user_id)
        if card_id:
            card_q = card_q.filter(CreditCard.id == card_id)
        self.cards: List[CreditCard] = card_q.order_by(CreditCard.id.asc()).all()
        self.cards_by_id: Dict[int, CreditCard] = {c.id: c for c in self.cards}

        # Categories & per-user monthly budgets
        self.categories: Dict[int, Category] = {
            c.id: c
            for c in db.query(Category)
            .filter((Category.user_id.is_(None)) | (Category.user_id == user_id))
            .all()
        }
        self.user_budgets: Dict[int, Decimal] = {
            b.category_id: D(b.monthly_budget)
            for b in db.query(UserCategoryBudget)
            .filter(UserCategoryBudget.user_id == user_id)
            .all()
        }

        # Latest statement import freshness per card
        self.latest_import_by_card: Dict[int, StatementImport] = {}
        imp_q = db.query(StatementImport).filter(StatementImport.user_id == user_id)
        if card_id:
            imp_q = imp_q.filter(StatementImport.card_id == card_id)
        for imp in imp_q.order_by(StatementImport.import_timestamp.desc()).all():
            if imp.card_id not in self.latest_import_by_card:
                self.latest_import_by_card[imp.card_id] = imp

        # Load split allocations per transaction (used in category & budget breakdowns without double counting)
        self.splits_by_tx_id: Dict[int, List[TransactionSplit]] = defaultdict(list)
        for sp in db.query(TransactionSplit).filter(TransactionSplit.user_id == user_id).all():
            self.splits_by_tx_id[sp.transaction_id].append(sp)

        # Load & classify all tenant transactions (deduped & EMI-reconciled)
        self.entries: List[LedgerEntry] = []
        self.duplicate_import_count: int = 0
        self.offsetting_contra_excluded_count: int = 0
        self.financed_original_excluded_count: int = 0
        self.duplicate_summary_fee_excluded_count: int = 0
        self._load_entries()

    def _load_entries(self) -> None:
        tx_q = self.db.query(Transaction).filter(Transaction.user_id == self.user_id)
        if self.card_id:
            tx_q = tx_q.filter(Transaction.card_id == self.card_id)
        raw_txs = tx_q.order_by(Transaction.date.asc(), Transaction.id.asc()).all()

        seen_across_statements: Dict[Tuple[int, date, Decimal, str, str], Optional[int]] = {}
        entries: List[LedgerEntry] = []

        for tx in raw_txs:
            cat = self.categories.get(tx.category_id) if tx.category_id else None
            cat_name = cat.name if cat else "Uncategorised"
            cat_color = (cat.color if cat else "#64748b") or "#64748b"
            cat_icon = (cat.icon if cat else "HelpCircle") or "HelpCircle"
            amt = abs(D(tx.amount))
            card_obj = self.cards_by_id.get(tx.card_id)
            bank_name = card_obj.bank if card_obj else None
            kind = classify_ledger_row(tx, cat_name, bank_name=bank_name)
            cd = classify_charge_detail(
                description=tx.description or "",
                transaction_type=tx.transaction_type or "debit",
                bank_name=bank_name,
                category_name=cat_name,
                category_source=getattr(tx, "category_source", None),
            )
            m_key = normalize_merchant_key(tx.description or "")

            entry = LedgerEntry(
                tx=tx,
                amount=amt,
                kind=kind,
                category_id=cat.id if cat else None,
                category_name=cat_name,
                category_color=cat_color,
                category_icon=cat_icon,
                merchant_key=m_key,
                charge_detail=cd,
            )

            # Deduplicate identical rows imported across DIFFERENT overlapping statements
            sig = (tx.card_id, tx.date, amt, (tx.transaction_type or "debit").lower(), m_key)
            if sig in seen_across_statements:
                first_stmt_id = seen_across_statements[sig]
                if tx.statement_id is not None and first_stmt_id is not None and tx.statement_id != first_stmt_id:
                    entry.is_duplicate_import = True
                    self.duplicate_import_count += 1
            else:
                seen_across_statements[sig] = tx.statement_id

            entries.append(entry)

        # Prevent duplicate statement summary fees + itemized fee transactions on the same card & period
        summary_fee_re = re.compile(r"statement\s+summary", re.IGNORECASE)
        for e in entries:
            if e.is_duplicate_import or e.kind not in ("interest", "financing_charge", "bank_fee"):
                continue
            if not summary_fee_re.search(e.tx.description or ""):
                continue
            itemized_same_period = sum(
                (
                    other.amount
                    for other in entries
                    if other.tx.id != e.tx.id
                    and not other.is_duplicate_import
                    and other.tx.card_id == e.tx.card_id
                    and other.kind in ("interest", "financing_charge", "bank_fee")
                    and not summary_fee_re.search(other.tx.description or "")
                    and abs((other.tx.date - e.tx.date).days) <= 10
                ),
                ZERO,
            )
            if itemized_same_period > ZERO and abs(itemized_same_period - e.amount) <= Decimal("0.05"):
                e.is_duplicate_import = True
                self.duplicate_summary_fee_excluded_count += 1

        # Exclude consecutive same-card, same-date, equal-amount opposite-direction (Credit+Debit)
        # zero-net contra pairs (e.g., Ajman Bank 'SPECIAL DEPOSIT ACCOUNT PROFIT AND BONUS Cr'
        # immediately followed by 'MURABAHA FINANCE PAYMENT DUE Dr').
        entries_by_card: Dict[int, List[LedgerEntry]] = defaultdict(list)
        for e in entries:
            if not e.is_duplicate_import:
                entries_by_card[e.tx.card_id].append(e)
        for card_list in entries_by_card.values():
            idx = 0
            n_len = len(card_list)
            while idx + 1 < n_len:
                a = card_list[idx]
                b = card_list[idx + 1]
                if is_offsetting_contra_pair(
                    a.tx.date,
                    a.tx.transaction_type,
                    float(a.amount),
                    a.tx.description or "",
                    b.tx.date,
                    b.tx.transaction_type,
                    float(b.amount),
                    b.tx.description or "",
                ):
                    a.is_offsetting_contra = True
                    b.is_offsetting_contra = True
                    self.offsetting_contra_excluded_count += 2
                    idx += 2
                    continue
                idx += 1

        # Prevent EMI double counting: if an EMI conversion credit exists for a matching purchase
        # (same card, same amount, within 35 days), mark the original lump-sum purchase excluded.
        conversion_credits = [
            e for e in entries
            if not e.is_duplicate_import
            and e.tx.transaction_type == "credit"
            and EMI_CONVERSION_CREDIT_RE.search(e.tx.description or "")
        ]
        used_purchase_ids = set()
        for cc in conversion_credits:
            for p in entries:
                if (
                    p.tx.id in used_purchase_ids
                    or p.is_duplicate_import
                    or p.kind != "purchase"
                    or p.tx.card_id != cc.tx.card_id
                ):
                    continue
                if p.amount == cc.amount and 0 <= (cc.tx.date - p.tx.date).days <= 35:
                    p.is_financed_original_excluded = True
                    used_purchase_ids.add(p.tx.id)
                    self.financed_original_excluded_count += 1
                    break

        self.entries = entries

    def active_entries(
        self,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        card_id: Optional[int] = None,
        include_excluded: bool = False,
        spending_attribute: Optional[str] = None,
    ) -> List[LedgerEntry]:
        attr_filter = (spending_attribute or "").strip().lower()
        if attr_filter in ("", "all", "all_purchases"):
            attr_filter = ""
        out = []
        for e in self.entries:
            if e.is_duplicate_import or e.is_offsetting_contra:
                continue
            if not include_excluded and bool(getattr(e.tx, "exclude_from_analysis", False)):
                continue
            if card_id is not None and e.tx.card_id != card_id:
                continue
            if start_date and e.tx.date < start_date:
                continue
            if end_date and e.tx.date > end_date:
                continue
            if attr_filter and e.kind in ("purchase", "merchant_refund"):
                tx_attr = (getattr(e.tx, "spending_attribute", None) or "regular").strip().lower()
                if tx_attr != attr_filter:
                    continue
            out.append(e)
        return out

    def attribute_exclusion_summary(
        self,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        card_id: Optional[int] = None,
        spending_attribute: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Compute exact impact of spending_attribute filter and manually excluded transactions."""
        attr_filter = (spending_attribute or "all").strip().lower()
        if attr_filter in ("", "all_purchases"):
            attr_filter = "all"
        all_rows = self.active_entries(
            start_date=start_date,
            end_date=end_date,
            card_id=card_id,
            include_excluded=True,
            spending_attribute="all",
        )
        manual_excluded_amt = ZERO
        manual_excluded_cnt = 0
        attr_excluded_amt = ZERO
        attr_excluded_cnt = 0
        by_attr: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        by_attr_cnt: Dict[str, int] = defaultdict(int)

        for e in all_rows:
            if e.kind == "purchase" and e.is_financed_original_excluded:
                continue
            if bool(getattr(e.tx, "exclude_from_analysis", False)):
                if e.kind in ("purchase", "emi_principal", "interest", "financing_charge", "bank_fee"):
                    manual_excluded_amt += e.amount
                    manual_excluded_cnt += 1
                continue
            if e.kind == "purchase":
                tx_attr = (getattr(e.tx, "spending_attribute", None) or "regular").strip().lower()
                by_attr[tx_attr] += e.amount
                by_attr_cnt[tx_attr] += 1
                if attr_filter != "all" and tx_attr != attr_filter:
                    attr_excluded_amt += e.amount
                    attr_excluded_cnt += 1

        return {
            "active_attribute": attr_filter,
            "excluded_by_attribute_aed": money_float(q2(attr_excluded_amt)),
            "excluded_by_attribute_count": attr_excluded_cnt,
            "manually_excluded_aed": money_float(q2(manual_excluded_amt)),
            "manually_excluded_count": manual_excluded_cnt,
            "by_attribute": {
                k: {"amount_aed": money_float(q2(v)), "count": by_attr_cnt[k]}
                for k, v in by_attr.items()
            },
        }

    def date_bounds(self) -> Dict[str, Any]:
        active = self.active_entries()
        if not active:
            return {"min_date": None, "max_date": None, "total_transactions": 0}
        dates = [e.tx.date for e in active]
        return {
            "min_date": min(dates).isoformat(),
            "max_date": max(dates).isoformat(),
            "total_transactions": len(active),
        }

    def resolve_window(
        self,
        preset: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        month: Optional[str] = None,
    ) -> ResolvedDateRange:
        active = self.active_entries()
        min_d = min((e.tx.date for e in active), default=None)
        max_d = max((e.tx.date for e in active), default=None)
        return resolve_date_range(
            preset=preset,
            start_date=start_date,
            end_date=end_date,
            month=month,
            min_tx_date=min_d,
            max_tx_date=max_d,
            as_of=self.today,
        )

    def aggregate_window(
        self,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        card_id: Optional[int] = None,
        spending_attribute: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Compute all 10 separated transaction buckets + reconciled expenditure & net activity."""
        rows = self.active_entries(
            start_date=start_date,
            end_date=end_date,
            card_id=card_id,
            spending_attribute=spending_attribute,
        )

        totals: Dict[str, Decimal] = {
            "purchases": ZERO,
            "emi_principal": ZERO,
            "financing_charges": ZERO,
            "interest": ZERO,
            "bank_fees": ZERO,
            "merchant_refunds": ZERO,
            "card_repayments": ZERO,
            "cashback_credits": ZERO,
            "reversals": ZERO,
            "other_credits": ZERO,
        }
        counts: Dict[str, int] = {k: 0 for k in totals}
        fee_reversals = ZERO
        emi_conversion_credits = ZERO

        for e in rows:
            if e.kind == "purchase":
                if e.is_financed_original_excluded:
                    continue
                totals["purchases"] += e.amount
                counts["purchases"] += 1
            elif e.kind == "emi_principal":
                totals["emi_principal"] += e.amount
                counts["emi_principal"] += 1
            elif e.kind == "financing_charge":
                totals["financing_charges"] += e.amount
                counts["financing_charges"] += 1
            elif e.kind == "interest":
                totals["interest"] += e.amount
                counts["interest"] += 1
            elif e.kind == "bank_fee":
                totals["bank_fees"] += e.amount
                counts["bank_fees"] += 1
            elif e.kind == "merchant_refund":
                totals["merchant_refunds"] += e.amount
                counts["merchant_refunds"] += 1
            elif e.kind == "card_repayment":
                totals["card_repayments"] += e.amount
                counts["card_repayments"] += 1
            elif e.kind == "cashback_credit":
                totals["cashback_credits"] += e.amount
                counts["cashback_credits"] += 1
            elif e.kind == "reversal":
                totals["reversals"] += e.amount
                counts["reversals"] += 1
                if EMI_CONVERSION_CREDIT_RE.search(e.tx.description or ""):
                    emi_conversion_credits += e.amount
                else:
                    fee_reversals += e.amount
            else:
                totals["other_credits"] += e.amount
                counts["other_credits"] += 1

        total_debits = q2(
            totals["purchases"]
            + totals["emi_principal"]
            + totals["financing_charges"]
            + totals["interest"]
            + totals["bank_fees"]
        )
        total_credits = q2(
            totals["merchant_refunds"]
            + totals["card_repayments"]
            + totals["cashback_credits"]
            + totals["reversals"]
            + totals["other_credits"]
        )
        # Consumer purchasing spend: purchases minus merchant refunds (repayments NEVER reduce this)
        net_purchasing_spend = q2(max(ZERO, totals["purchases"] - totals["merchant_refunds"]))
        total_finance_and_fees = q2(
            max(ZERO, totals["interest"] + totals["financing_charges"] + totals["bank_fees"] - fee_reversals)
        )
        # Total period expenditure: purchases + EMIs + finance/fees, netted for merchant refunds & fee reversals
        total_period_expenditure = q2(
            max(ZERO, total_debits - totals["merchant_refunds"] - fee_reversals)
        )
        # Net Card Activity = Debits - All Credits (including repayments & conversion credits)
        net_card_activity = q2(total_debits - total_credits)

        return {
            "buckets": {k: money_float(v) for k, v in totals.items()},
            "bucket_counts": counts,
            "total_debits": money_float(total_debits),
            "total_credits": money_float(total_credits),
            "consumer_purchasing_spend": money_float(net_purchasing_spend),
            "emi_principal": money_float(totals["emi_principal"]),
            "total_finance_and_fees": money_float(total_finance_and_fees),
            "finance_charges_count": counts["interest"] + counts["financing_charges"] + counts["bank_fees"],
            "card_repayments": money_float(totals["card_repayments"]),
            "merchant_refunds": money_float(totals["merchant_refunds"]),
            "cashback_credits": money_float(totals["cashback_credits"]),
            "reversals": money_float(totals["reversals"]),
            "other_credits": money_float(totals["other_credits"]),
            "total_period_expenditure": money_float(total_period_expenditure),
            "net_card_activity": money_float(net_card_activity),
            "emi_conversion_credits": money_float(emi_conversion_credits),
            "transaction_count": len(rows),
        }

    def _find_system_category(self, name_lower: str) -> Optional[Category]:
        for c in self.categories.values():
            if (c.name or "").strip().lower() == name_lower:
                return c
        return None

    @staticmethod
    def _canonical_merchant_key(raw_description: str, strip_refund_words: bool = False) -> str:
        """
        Gateway-safe merchant key shared with the Transactions page.
        Strips gateway prefixes (RAZ*, PAYPAL*, SQ*) without merging unrelated sub-merchants.
        When strip_refund_words=True, removes REFUND/RETURN/CREDIT tokens so 'AMAZON.AE REFUND'
        reconciles directly to 'AMAZON.AE'.
        """
        desc = raw_description or ""
        if strip_refund_words:
            desc = re.sub(
                r"\b(refund|return|merchandise\s+return|credit\s+voucher|credit\s+memo|cancel(?:led|lation)|reversal|reversed)\b",
                " ",
                desc,
                flags=re.IGNORECASE,
            )
        pat = extract_merchant_pattern(desc)
        if pat:
            return pat
        return normalize_merchant_key(desc)

    def _build_merchant_category_lookup(self) -> Dict[Tuple[Optional[int], str], Tuple[Optional[int], str, str, str]]:
        """
        Index the user's purchase history by (card_id, canonical_merchant_key) and (None, canonical_merchant_key)
        so merchant refunds stored under 'Payment & Refund' or 'Uncategorised' automatically resolve
        to their originating purchase category (including partial & prior-period refunds!).
        """
        lookup: Dict[Tuple[Optional[int], str], Tuple[Optional[int], str, str, str]] = {}
        for e in self.entries:
            if e.is_duplicate_import or e.kind != "purchase" or e.is_financed_original_excluded:
                continue
            raw_cat_low = (e.category_name or "").strip().lower()
            if e.category_id is None or raw_cat_low in ("", "payment & refund", "uncategorised"):
                continue
            mkey = self._canonical_merchant_key(e.tx.description or "", strip_refund_words=False)
            if not mkey:
                continue
            val = (e.category_id, e.category_name, e.category_color, e.category_icon)
            lookup[(e.tx.card_id, mkey)] = val
            lookup[(None, mkey)] = val
        return lookup

    def period_month_coverage(self, window: ResolvedDateRange) -> Dict[str, Any]:
        """
        Inspect every calendar month inside `window` to distinguish:
          - Complete calendar months with statement/transaction coverage
          - Incomplete (in-progress) calendar months (e.g. ongoing December)
          - Missing months (complete calendar months with zero statements/transactions)
        Ensures monthly averages NEVER divide by incomplete or missing months by default.
        """
        eff_s = window.effective_start
        eff_e = window.effective_end
        if not eff_s or not eff_e:
            return {
                "months": [],
                "total_months_in_window": window.month_count,
                "complete_months_count": 0,
                "incomplete_months_count": 0,
                "missing_months_count": 0,
                "complete_month_keys": [],
                "incomplete_month_keys": [],
                "missing_month_keys": [],
                "has_current_month": False,
                "current_month_key": f"{self.today.year:04d}-{self.today.month:02d}",
                "elapsed_month_fraction": 1.0,
            }

        imp_q = self.db.query(StatementImport).filter(StatementImport.user_id == self.user_id)
        if self.card_id:
            imp_q = imp_q.filter(StatementImport.card_id == self.card_id)
        all_imports = imp_q.all()

        months_out: List[Dict[str, Any]] = []
        complete_keys: List[str] = []
        incomplete_keys: List[str] = []
        missing_keys: List[str] = []
        cur_m_key = f"{self.today.year:04d}-{self.today.month:02d}"
        elapsed_frac = 1.0

        cy, cm = eff_s.year, eff_s.month
        ey, em = eff_e.year, eff_e.month
        while (cy, cm) <= (ey, em) and len(months_out) < 60:
            ms, me = month_bounds(cy, cm)
            mkey = f"{cy:04d}-{cm:02d}"
            is_ongoing = (cy == self.today.year and cm == self.today.month and self.today < me)
            is_future = ms > self.today
            slot_s = max(ms, eff_s)
            slot_e = min(me, eff_e)
            tx_in_m = self.active_entries(start_date=slot_s, end_date=slot_e)
            cards_with_tx = {e.tx.card_id for e in tx_in_m}
            cards_with_imp = {
                imp.card_id
                for imp in all_imports
                if imp.date_range_start and imp.date_range_end
                and imp.date_range_start <= slot_e and imp.date_range_end >= slot_s
            }
            covered_cards = cards_with_tx | cards_with_imp
            has_data = len(covered_cards) > 0

            if is_ongoing:
                elapsed_frac = round(self.today.day / float(me.day), 4)
                status = "incomplete_with_data" if has_data else "incomplete_no_data"
                incomplete_keys.append(mkey)
            elif is_future:
                status = "future"
            elif has_data:
                status = "complete"
                complete_keys.append(mkey)
            else:
                status = "missing"
                missing_keys.append(mkey)

            months_out.append({
                "month_key": mkey,
                "month_label": ms.strftime("%b %Y"),
                "start_date": slot_s.isoformat(),
                "end_date": slot_e.isoformat(),
                "is_complete_calendar_month": not is_ongoing and not is_future,
                "is_incomplete_month": is_ongoing,
                "has_data": has_data,
                "cards_covered_count": len(covered_cards),
                "transaction_count": len(tx_in_m),
                "status": status,
            })
            cy, cm = shift_month(cy, cm, 1)

        return {
            "months": months_out,
            "total_months_in_window": len(months_out) or window.month_count,
            "complete_months_count": len(complete_keys),
            "incomplete_months_count": len(incomplete_keys),
            "missing_months_count": len(missing_keys),
            "complete_month_keys": complete_keys,
            "incomplete_month_keys": incomplete_keys,
            "missing_month_keys": missing_keys,
            "has_current_month": cur_m_key in incomplete_keys,
            "current_month_key": cur_m_key,
            "elapsed_month_fraction": elapsed_frac,
        }

    def category_breakdown(
        self,
        window: ResolvedDateRange,
        top_n: Optional[int] = None,
        metric_mode: str = "all_charges",
        include_current_month: bool = False,
        spending_attribute: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Compute reconciled category breakdown for `window`.
        Guarantees:
          1. Exact Decimal reconciliation (0.00 AED variance):
             - In `all_charges` mode: sum(positive_categories) - unallocated_refunds == total_period_expenditure.
             - In `purchases_only` mode: sum(positive_categories) - unallocated_refunds == consumer_purchasing_spend.
          2. Merchant refunds stored under 'Payment & Refund' or 'Uncategorised' are attributed to
             their originating merchant's purchase category (handling partial & prior-period refunds)
             instead of corrupting 'Uncategorised' or silently being dropped when negative!
          3. Unmatched or cross-period excess refunds are explicitly tracked in `unallocated_refunds_aed`
             and NEVER silently dropped or double-subtracted.
          4. Monthly averages default to `complete_months` (never dividing by missing/ongoing months!),
             with optional `include_current_month=True` toggle and separate `current_month_mtd_amount`.
          5. Clearly distinguishes 'Uncategorised', explicit 'Other', and visual tail 'Other Categories'.
        """
        mode = (metric_mode or "all_charges").strip().lower()
        if mode not in ("all_charges", "purchases_only"):
            mode = "all_charges"

        rows = self.active_entries(
            start_date=window.start_date,
            end_date=window.end_date,
            spending_attribute=spending_attribute,
        )
        fin_cat = self._find_system_category("financial & fees")
        merchant_cat_lookup = self._build_merchant_category_lookup()
        month_cov = self.period_month_coverage(window)
        complete_m_set = set(month_cov["complete_month_keys"])
        incomplete_m_set = set(month_cov["incomplete_month_keys"])

        cat_gross: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        cat_refunds: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        cat_complete_gross: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        cat_complete_refunds: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        cat_mtd_gross: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        cat_mtd_refunds: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        cat_counts: Dict[str, int] = defaultdict(int)
        cat_meta: Dict[str, Dict[str, Any]] = {}

        unmatched_refunds_total = ZERO
        unmatched_refund_items: List[Dict[str, Any]] = []

        def _ensure_meta(key: str, cid: Optional[int], name: str, color: str, icon: str, is_uncat: bool = False):
            if key not in cat_meta:
                cat_meta[key] = {
                    "category_id": cid,
                    "category_name": name,
                    "color": color,
                    "icon": icon,
                    "is_uncategorised": is_uncat,
                }

        for e in rows:
            src = (e.tx.category_source or "unassigned").strip().lower()
            raw_cat_low = (e.category_name or "").strip().lower()
            tx_mkey = f"{e.tx.date.year:04d}-{e.tx.date.month:02d}"
            in_complete = tx_mkey in complete_m_set
            in_incomplete = tx_mkey in incomplete_m_set

            if e.kind in ("financing_charge", "interest", "bank_fee"):
                if mode == "purchases_only":
                    continue
                if raw_cat_low in ("", "payment & refund", "other", "uncategorised") or e.category_id is None:
                    key = fin_cat.name if fin_cat else "Financial & Fees"
                    _ensure_meta(
                        key,
                        fin_cat.id if fin_cat else None,
                        key,
                        (fin_cat.color if fin_cat else "#64748b") or "#64748b",
                        (fin_cat.icon if fin_cat else "CreditCard") or "CreditCard",
                        False,
                    )
                else:
                    key = e.category_name
                    _ensure_meta(key, e.category_id, key, e.category_color, e.category_icon, False)
                cat_gross[key] += e.amount
                if in_complete:
                    cat_complete_gross[key] += e.amount
                if in_incomplete:
                    cat_mtd_gross[key] += e.amount
                cat_counts[key] += 1
            elif e.kind in ("purchase", "emi_principal"):
                if mode == "purchases_only" and e.kind == "emi_principal":
                    continue
                if e.is_financed_original_excluded:
                    continue
                tx_splits = self.splits_by_tx_id.get(e.tx.id)
                if tx_splits:
                    for sp in tx_splits:
                        sp_amt = abs(D(sp.amount))
                        sp_cat = self.categories.get(sp.category_id) if sp.category_id else None
                        if sp_cat:
                            sp_key = sp_cat.name
                            _ensure_meta(
                                sp_key,
                                sp_cat.id,
                                sp_cat.name,
                                (sp_cat.color or "#64748b"),
                                (sp_cat.icon or "Tag"),
                                False,
                            )
                        else:
                            sp_key = "Uncategorised"
                            _ensure_meta(sp_key, None, "Uncategorised", "#64748b", "HelpCircle", True)
                        cat_gross[sp_key] += sp_amt
                        if in_complete:
                            cat_complete_gross[sp_key] += sp_amt
                        if in_incomplete:
                            cat_mtd_gross[sp_key] += sp_amt
                        cat_counts[sp_key] += 1
                    continue
                is_uncat = (
                    e.category_id is None
                    or raw_cat_low == "uncategorised"
                    or (raw_cat_low == "other" and src == "unassigned")
                )
                if is_uncat:
                    key = "Uncategorised"
                    _ensure_meta(key, None, "Uncategorised", "#64748b", "HelpCircle", True)
                elif raw_cat_low == "payment & refund":
                    key = "Uncategorised"
                    _ensure_meta(key, None, "Uncategorised", "#64748b", "HelpCircle", True)
                else:
                    key = e.category_name or "Other"
                    _ensure_meta(key, e.category_id, key, e.category_color, e.category_icon, False)
                cat_gross[key] += e.amount
                if in_complete:
                    cat_complete_gross[key] += e.amount
                if in_incomplete:
                    cat_mtd_gross[key] += e.amount
                cat_counts[key] += 1
            elif e.kind == "merchant_refund" or (
                e.kind == "reversal" and not EMI_CONVERSION_CREDIT_RE.search(e.tx.description or "")
            ):
                is_fee_rev = (
                    e.kind == "reversal"
                    and (
                        raw_cat_low in ("financial & fees", "payment & refund", "other", "uncategorised", "")
                        or any(w in (e.tx.description or "").lower() for w in ("fee", "interest", "charge", "waiver", "shield", "vat"))
                    )
                )
                if is_fee_rev:
                    if mode == "purchases_only":
                        continue
                    key = fin_cat.name if fin_cat else "Financial & Fees"
                    _ensure_meta(
                        key,
                        fin_cat.id if fin_cat else None,
                        key,
                        (fin_cat.color if fin_cat else "#64748b") or "#64748b",
                        (fin_cat.icon if fin_cat else "CreditCard") or "CreditCard",
                        False,
                    )
                    cat_refunds[key] += e.amount
                    if in_complete:
                        cat_complete_refunds[key] += e.amount
                    if in_incomplete:
                        cat_mtd_refunds[key] += e.amount
                elif raw_cat_low not in ("", "payment & refund", "uncategorised") and e.category_id is not None:
                    key = e.category_name
                    _ensure_meta(key, e.category_id, key, e.category_color, e.category_icon, False)
                    cat_refunds[key] += e.amount
                    if in_complete:
                        cat_complete_refunds[key] += e.amount
                    if in_incomplete:
                        cat_mtd_refunds[key] += e.amount
                else:
                    # Attribute refund stored under 'Payment & Refund' / 'Uncategorised' back to merchant's purchase category!
                    ref_mkey = self._canonical_merchant_key(e.tx.description or "", strip_refund_words=True)
                    matched = (
                        merchant_cat_lookup.get((e.tx.card_id, ref_mkey))
                        or merchant_cat_lookup.get((None, ref_mkey))
                    )
                    if matched:
                        mcid, mname, mcol, micon = matched
                        _ensure_meta(mname, mcid, mname, mcol, micon, False)
                        cat_refunds[mname] += e.amount
                        if in_complete:
                            cat_complete_refunds[mname] += e.amount
                        if in_incomplete:
                            cat_mtd_refunds[mname] += e.amount
                    else:
                        unmatched_refunds_total += e.amount
                        unmatched_refund_items.append({
                            "transaction_id": e.tx.id,
                            "date": e.tx.date.isoformat(),
                            "merchant": normalize_display_merchant(e.tx.description or ""),
                            "amount_aed": money_float(e.amount),
                            "reason": "No matching purchase category found in card history",
                        })

        # Compute complete-month divisor and budget scaling cleanly
        complete_cnt = month_cov["complete_months_count"]
        has_inc = month_cov["incomplete_months_count"] > 0
        if include_current_month:
            active_m_with_data = complete_cnt + (
                1 if any(m["is_incomplete_month"] and m["has_data"] for m in month_cov["months"]) else 0
            )
            avg_divisor_int = max(1, active_m_with_data or window.month_count)
            average_basis = "include_current_month"
        else:
            avg_divisor_int = max(1, complete_cnt) if complete_cnt > 0 else 1
            average_basis = "complete_months" if complete_cnt > 0 else "current_month_only"

        # Elapsed budget multiplier: complete months with data + elapsed fraction of ongoing month (if included)
        if window.month_count == 1:
            elapsed_budget_mult = (
                Decimal(str(month_cov["elapsed_month_fraction"]))
                if window.is_incomplete_month
                else Decimal("1")
            )
        else:
            elapsed_budget_mult = Decimal(str(complete_cnt))
            if include_current_month and has_inc:
                elapsed_budget_mult += Decimal(str(month_cov["elapsed_month_fraction"]))
            if elapsed_budget_mult <= ZERO:
                elapsed_budget_mult = Decimal("1")

        positive_items = []
        positive_sum = ZERO
        excess_category_refunds = ZERO
        total_matched_refunds_applied = ZERO

        for key in set(cat_gross.keys()) | set(cat_refunds.keys()):
            gross_d = q2(cat_gross[key])
            ref_d = q2(cat_refunds[key])
            raw_net = q2(gross_d - ref_d)

            if raw_net <= ZERO:
                # Category refunds exceeded current-period debits (e.g. refund for prior-period flight)
                if gross_d > ZERO:
                    total_matched_refunds_applied += gross_d
                excess_d = q2(ref_d - gross_d)
                if excess_d > ZERO:
                    excess_category_refunds += excess_d
                    unmatched_refund_items.append({
                        "transaction_id": None,
                        "date": None,
                        "merchant": key,
                        "amount_aed": money_float(excess_d),
                        "reason": f"Refund exceeded {key} charges in this period (likely from an earlier period)",
                    })
                continue

            total_matched_refunds_applied += ref_d
            positive_sum += raw_net
            meta = cat_meta[key]
            cid = meta["category_id"]
            monthly_b = self.user_budgets.get(cid, ZERO) if cid is not None else ZERO
            m_cnt_full = Decimal(str(max(1, window.month_count)))
            period_b = q2(monthly_b * m_cnt_full) if monthly_b > ZERO else ZERO
            elapsed_b = q2(monthly_b * elapsed_budget_mult) if monthly_b > ZERO else ZERO

            comp_net = q2(max(ZERO, cat_complete_gross[key] - cat_complete_refunds[key]))
            mtd_net = q2(max(ZERO, cat_mtd_gross[key] - cat_mtd_refunds[key]))

            if complete_cnt > 0 and not include_current_month:
                comp_avg = q2(comp_net / Decimal(str(complete_cnt)))
                disp_avg = comp_avg
            elif complete_cnt > 0 and include_current_month:
                comp_avg = q2(comp_net / Decimal(str(complete_cnt)))
                disp_avg = q2(raw_net / Decimal(str(avg_divisor_int)))
            else:
                comp_avg = raw_net
                disp_avg = raw_net

            tx_cnt = max(0, cat_counts[key])
            avg_tx = q2(raw_net / Decimal(str(tx_cnt))) if tx_cnt > 0 else ZERO

            positive_items.append(
                {
                    "category_id": cid,
                    "category_name": meta["category_name"],
                    "color": meta["color"],
                    "icon": meta["icon"],
                    "gross_amount": money_float(gross_d),
                    "refund_amount": money_float(ref_d),
                    "total_amount": money_float(raw_net),
                    "_dec_amount": raw_net,
                    "transaction_count": tx_cnt,
                    "average_transaction": money_float(avg_tx),
                    "monthly_budget": money_float(monthly_b),
                    "period_budget": money_float(period_b),
                    "elapsed_period_budget": money_float(elapsed_b),
                    "monthly_average": money_float(disp_avg),
                    "complete_month_average": money_float(comp_avg),
                    "current_month_mtd_amount": money_float(mtd_net),
                    "complete_months_count": complete_cnt,
                    "average_basis": average_basis,
                    "budget_mode": "monthly" if window.month_count == 1 else "multi_month",
                    "months_in_period": window.month_count,
                    "is_visual_group": False,
                    "is_uncategorised": bool(meta.get("is_uncategorised", False)),
                    "grouped_category_names": [],
                }
            )

        positive_items.sort(key=lambda x: x["_dec_amount"], reverse=True)

        for item in positive_items:
            pct = (item["_dec_amount"] / positive_sum * Decimal("100")) if positive_sum > ZERO else ZERO
            item["percentage"] = float(pct.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))

        # Optional Top-N grouping: NEVER merge tail into existing "Other" or "Uncategorised"!
        grouped_items = positive_items
        if top_n is not None and len(positive_items) > top_n:
            head = [dict(x) for x in positive_items[:top_n]]
            tail = positive_items[top_n:]
            tail_amt = sum((x["_dec_amount"] for x in tail), ZERO)
            tail_cnt = sum(x["transaction_count"] for x in tail)
            if tail_amt > ZERO:
                pct = (tail_amt / positive_sum * Decimal("100")) if positive_sum > ZERO else ZERO
                div_d = Decimal(str(max(1, avg_divisor_int)))
                head.append(
                    {
                        "category_id": None,
                        "category_name": "Other Categories",
                        "color": "#475569",
                        "icon": "Layers",
                        "gross_amount": money_float(sum((D(x["gross_amount"]) for x in tail), ZERO)),
                        "refund_amount": money_float(sum((D(x["refund_amount"]) for x in tail), ZERO)),
                        "total_amount": money_float(tail_amt),
                        "_dec_amount": tail_amt,
                        "percentage": float(pct.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)),
                        "transaction_count": tail_cnt,
                        "average_transaction": money_float(q2(tail_amt / Decimal(str(max(1, tail_cnt))))),
                        "monthly_budget": 0.0,
                        "period_budget": 0.0,
                        "elapsed_period_budget": 0.0,
                        "monthly_average": money_float(q2(tail_amt / div_d)),
                        "complete_month_average": money_float(q2(tail_amt / Decimal(str(max(1, complete_cnt or 1))))),
                        "current_month_mtd_amount": money_float(sum((D(x["current_month_mtd_amount"]) for x in tail), ZERO)),
                        "complete_months_count": complete_cnt,
                        "average_basis": average_basis,
                        "budget_mode": "monthly" if window.month_count == 1 else "multi_month",
                        "months_in_period": window.month_count,
                        "grouped_categories_count": len(tail),
                        "is_visual_group": True,
                        "is_uncategorised": False,
                        "grouped_category_names": [x["category_name"] for x in tail],
                    }
                )
            grouped_items = head

        unallocated_refunds = q2(unmatched_refunds_total + excess_category_refunds)
        reconciled_net = q2(max(ZERO, positive_sum - unallocated_refunds))

        def strip_internal(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
            return [{k: v for k, v in it.items() if not k.startswith("_")} for it in items]

        return {
            "categories": strip_internal(positive_items),
            "top_categories_grouped": strip_internal(grouped_items),
            "positive_categories_sum": money_float(positive_sum),
            "unallocated_refunds_aed": money_float(unallocated_refunds),
            "matched_refunds_applied_aed": money_float(q2(total_matched_refunds_applied)),
            "unallocated_refund_items": unmatched_refund_items,
            "reconciled_total": money_float(reconciled_net),
            "metric_mode": mode,
            "month_count": window.month_count,
            "complete_months_count": complete_cnt,
            "average_basis": average_basis,
            "month_coverage": month_cov,
            "budget_mode": "monthly" if window.month_count == 1 else "multi_month",
        }

    def card_balances_and_freshness(
        self,
        window: Optional[ResolvedDateRange] = None,
    ) -> List[Dict[str, Any]]:
        """Compute current point-in-time balances (distinct from historical period spend) + import freshness."""
        results = []
        for card in self.cards:
            # Point-in-time balance: prefer latest statement current balance, then total due, else lifetime ledger net
            if card.statement_current_balance is not None:
                cur_bal = max(ZERO, D(card.statement_current_balance))
            elif card.statement_total_due is not None:
                cur_bal = max(ZERO, D(card.statement_total_due))
            else:
                life = self.aggregate_window(card_id=card.id)
                cur_bal = max(ZERO, D(life["net_card_activity"]))

            limit_d = D(card.credit_limit)
            util = float((cur_bal / limit_d * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)) if limit_d > ZERO else 0.0

            w_agg = self.aggregate_window(
                start_date=window.start_date if window else None,
                end_date=window.end_date if window else None,
                card_id=card.id,
            )

            latest_imp = self.latest_import_by_card.get(card.id)
            card_entries = self.active_entries(card_id=card.id)
            last_tx_date = max((e.tx.date for e in card_entries), default=None)

            results.append(
                {
                    "card_id": card.id,
                    "card_name": card.name,
                    "bank": card.bank,
                    "last4": card.last4,
                    "color": card.color,
                    "credit_limit": money_float(limit_d),
                    "current_balance": money_float(cur_bal),
                    "utilization_percentage": util,
                    "total_spent_current_month": w_agg["total_period_expenditure"],
                    "consumer_purchasing_spend": w_agg["consumer_purchasing_spend"],
                    "emi_principal": w_agg["emi_principal"],
                    "card_repayments": w_agg["card_repayments"],
                    "last_import_at": latest_imp.import_timestamp.isoformat() if latest_imp and latest_imp.import_timestamp else None,
                    "last_statement_filename": latest_imp.filename if latest_imp else None,
                    "last_transaction_date": last_tx_date.isoformat() if last_tx_date else None,
                }
            )
        return results

    def shared_credit_limits(self, card_rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Compute unique total credit limit across active cards, deduplicating any cards that
        share a credit limit group so total available credit is NEVER inflated.
        """
        by_group: Dict[str, List[Tuple[CreditCard, Dict[str, Any]]]] = defaultdict(list)
        ungrouped_limit = ZERO
        row_map = {r["card_id"]: r for r in card_rows}

        for card in self.cards:
            if not card.is_active:
                continue
            r = row_map.get(card.id)
            if not r:
                continue
            grp = (card.shared_limit_group or "").strip()
            if grp:
                by_group[grp.lower()].append((card, r))
            else:
                ungrouped_limit += D(r["credit_limit"])

        shared_groups_out: List[Dict[str, Any]] = []
        grouped_unique_limit = ZERO
        for _gkey, items in by_group.items():
            display_name = (items[0][0].shared_limit_group or "").strip()
            unique_lim = max((D(r["credit_limit"]) for _, r in items), default=ZERO)
            combined_bal = sum((D(r["current_balance"]) for _, r in items), ZERO)
            grouped_unique_limit += unique_lim
            g_util = (
                float((combined_bal / unique_lim * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
                if unique_lim > ZERO
                else 0.0
            )
            shared_groups_out.append({
                "group_name": display_name,
                "unique_limit_aed": money_float(unique_lim),
                "combined_balance_aed": money_float(combined_bal),
                "available_credit_aed": money_float(max(ZERO, unique_lim - combined_bal)),
                "utilization_pct": g_util,
                "card_ids": [c.id for c, _ in items],
                "card_labels": [f"{c.bank} {c.name} (*{c.last4})" for c, _ in items],
            })

        total_unique_limit = q2(ungrouped_limit + grouped_unique_limit)
        return {
            "total_unique_credit_limit": money_float(total_unique_limit),
            "has_shared_limits": any(len(g["card_ids"]) >= 2 for g in shared_groups_out) or len(shared_groups_out) > 0,
            "shared_limit_groups": shared_groups_out,
        }

    def statement_coverage(self, window: ResolvedDateRange) -> Dict[str, Any]:
        """
        Compute accurate statement coverage for the selected reporting period.
        - Accounts for active vs closed/inactive cards and newly added cards.
        - Does NOT assume one statement per calendar month automatically guarantees full coverage.
        - Detects latest complete month when selected period has partial/missing coverage.
        """
        active_cards = [c for c in self.cards if c.is_active]
        eff_start = window.effective_start
        eff_end = window.effective_end

        # Load all statements for this user/card scope
        imp_q = self.db.query(StatementImport).filter(StatementImport.user_id == self.user_id)
        if self.card_id:
            imp_q = imp_q.filter(StatementImport.card_id == self.card_id)
        all_imports = imp_q.order_by(StatementImport.import_timestamp.desc()).all()
        imports_by_card: Dict[int, List[StatementImport]] = defaultdict(list)
        for imp in all_imports:
            imports_by_card[imp.card_id].append(imp)

        expected_cards: List[CreditCard] = []
        covered_card_ids: List[int] = []
        missing_cards: List[Dict[str, Any]] = []
        partial_cycle_cards: List[int] = []

        for card in active_cards:
            # Check if card has transactions or statements overlapping this window
            card_txs_in_win = self.active_entries(
                start_date=window.start_date,
                end_date=window.end_date,
                card_id=card.id,
            )
            card_imps = imports_by_card.get(card.id, [])
            overlapping_imps = []
            for imp in card_imps:
                if eff_start and eff_end and imp.date_range_start and imp.date_range_end:
                    if imp.date_range_start <= eff_end and imp.date_range_end >= eff_start:
                        overlapping_imps.append(imp)
                elif window.preset == "all_time":
                    overlapping_imps.append(imp)

            # Skip cards created strictly after the selected period if they have no transactions in it
            if (
                eff_end
                and card.created_at
                and card.created_at.date() > eff_end
                and not card_txs_in_win
                and not overlapping_imps
            ):
                # Only treat as newly added if there are historical transactions before created_at on other cards
                if any(e.tx.date <= eff_end for e in self.active_entries()):
                    continue

            expected_cards.append(card)

            has_txs = len(card_txs_in_win) > 0
            has_imp = len(overlapping_imps) > 0
            if has_txs or has_imp:
                covered_card_ids.append(card.id)
                # Check statement cycle boundary completeness when eff_start/eff_end exist
                if eff_start and eff_end and overlapping_imps:
                    min_imp_s = min((i.date_range_start for i in overlapping_imps if i.date_range_start), default=None)
                    max_imp_e = max((i.date_range_end for i in overlapping_imps if i.date_range_end), default=None)
                    if min_imp_s and max_imp_e and (min_imp_s > eff_start + timedelta(days=5) or max_imp_e < eff_end - timedelta(days=5)):
                        partial_cycle_cards.append(card.id)
            else:
                latest_imp = self.latest_import_by_card.get(card.id)
                missing_cards.append({
                    "card_id": card.id,
                    "card_name": card.name,
                    "bank": card.bank,
                    "last4": card.last4,
                    "last_import_at": latest_imp.import_timestamp.isoformat() if latest_imp and latest_imp.import_timestamp else None,
                    "last_statement_end": latest_imp.date_range_end.isoformat() if latest_imp and latest_imp.date_range_end else None,
                })

        # Determine latest complete month across all history (a completed calendar month before today with max card coverage)
        month_card_sets: Dict[Tuple[int, int], set] = defaultdict(set)
        for e in self.active_entries():
            month_card_sets[(e.tx.date.year, e.tx.date.month)].add(e.tx.card_id)
        for imp in all_imports:
            if imp.date_range_start and imp.date_range_end:
                month_card_sets[(imp.date_range_end.year, imp.date_range_end.month)].add(imp.card_id)

        latest_complete_month_key = None
        latest_complete_month_label = None
        for ym in sorted(month_card_sets.keys(), reverse=True):
            y, m = ym
            _, m_end = month_bounds(y, m)
            if m_end < self.today and len(month_card_sets[ym]) > 0:
                latest_complete_month_key = f"{y:04d}-{m:02d}"
                latest_complete_month_label = date(y, m, 1).strftime("%B %Y")
                break

        expected_cnt = len(expected_cards)
        covered_cnt = len(covered_card_ids)
        missing_cnt = len(missing_cards)
        is_complete = (expected_cnt > 0 and missing_cnt == 0 and not window.is_incomplete_month)

        warning_message = None
        if expected_cnt == 0:
            warning_message = "Add a credit card and import a statement to see coverage."
        elif missing_cnt > 0:
            if window.is_incomplete_month and latest_complete_month_label:
                warning_message = (
                    f"{covered_cnt} of {expected_cnt} active cards have statements for {window.label}. "
                    f"Latest complete month with full statement data: {latest_complete_month_label}."
                )
            elif latest_complete_month_label and window.effective_start and latest_complete_month_key != window.effective_start.strftime("%Y-%m"):
                warning_message = (
                    f"{covered_cnt} of {expected_cnt} active cards covered for {window.label} "
                    f"({missing_cnt} missing). {latest_complete_month_label} is the latest complete month."
                )
            else:
                warning_message = (
                    f"{covered_cnt} of {expected_cnt} active cards have statement data for {window.label}. "
                    f"{missing_cnt} {'card is' if missing_cnt == 1 else 'cards are'} missing statements."
                )
        elif window.is_incomplete_month:
            extra = f" Latest complete month: {latest_complete_month_label}." if latest_complete_month_label else ""
            warning_message = f"{window.label} is still in progress ({window.elapsed_days} of {window.total_days_in_month} days elapsed).{extra}"
        elif partial_cycle_cards:
            warning_message = "Some imported statements cross calendar-month boundaries, so cycle dates may partially span adjacent months."

        last_import_times = [imp.import_timestamp for imp in all_imports if imp.import_timestamp]
        last_import_iso = max(last_import_times).isoformat() if last_import_times else None

        return {
            "cards_covered_count": covered_cnt,
            "cards_expected_count": expected_cnt,
            "missing_cards_count": missing_cnt,
            "covered_card_ids": covered_card_ids,
            "missing_cards": missing_cards,
            "partial_cycle_cards_count": len(partial_cycle_cards),
            "is_complete_coverage": is_complete,
            "is_incomplete_month": window.is_incomplete_month,
            "selected_period_label": window.label,
            "latest_complete_month_key": latest_complete_month_key,
            "latest_complete_month_label": latest_complete_month_label,
            "last_successful_import_date": last_import_iso,
            "warning_message": warning_message,
        }

    def payment_obligations(self) -> Dict[str, Any]:
        """
        Point-in-time payment obligations & non-overlapping Payment Planner.
        Strictly independent of historical spending date filters; stamped with UAE `as_of_date`.

        Statuses (9 canonical values):
          - confirmed_overdue
          - past_due_unconfirmed
          - due_today
          - due_within_7_days
          - partially_paid
          - minimum_paid
          - upcoming
          - fully_paid
          - no_balance_due
        """
        confs = (
            self.db.query(CardPaymentConfirmation)
            .filter(CardPaymentConfirmation.user_id == self.user_id)
            .all()
        )
        conf_map: Dict[Tuple[int, date], CardPaymentConfirmation] = {
            (c.card_id, c.statement_due_date): c for c in confs
        }

        reversal_debit_re = re.compile(r"\b(reversal|reversed|returned|bounced|dishonou?r|unpaid\s+cheque)\b", re.IGNORECASE)
        used_repayment_tx_ids: set = set()

        # Precompute open statement due dates per card (currently 1 latest statement per card)
        obligations: List[Dict[str, Any]] = []
        status_priority = {
            "confirmed_overdue": 0,
            "past_due_unconfirmed": 1,
            "due_today": 2,
            "due_within_7_days": 3,
            "partially_paid": 4,
            "minimum_paid": 5,
            "upcoming": 6,
            "fully_paid": 7,
            "no_balance_due": 8,
        }
        status_labels = {
            "confirmed_overdue": "Confirmed overdue payment",
            "past_due_unconfirmed": "Unconfirmed payment status (past due)",
            "due_today": "Due today",
            "due_within_7_days": "Upcoming obligation (due within 7 days)",
            "partially_paid": "Partially paid — remaining balance",
            "minimum_paid": "Minimum payment covered — remaining balance",
            "upcoming": "Upcoming obligation",
            "fully_paid": "Full statement balance paid",
            "no_balance_due": "No balance due",
        }

        for card in self.cards:
            if not card.is_active:
                continue

            # Resolve due date & original statement obligations
            due_date = card.statement_due_date
            due_source = "statement" if due_date else "estimated"
            if not due_date:
                d_day = max(1, min(31, int(card.payment_due_day or 25)))
                last_d = calendar.monthrange(self.today.year, self.today.month)[1]
                cand = date(self.today.year, self.today.month, min(d_day, last_d))
                if cand < self.today:
                    ny, nm = shift_month(self.today.year, self.today.month, 1)
                    cand = date(ny, nm, min(d_day, calendar.monthrange(ny, nm)[1]))
                due_date = cand

            if card.statement_total_due is not None:
                orig_due = max(ZERO, D(card.statement_total_due))
            elif card.statement_current_balance is not None:
                orig_due = max(ZERO, D(card.statement_current_balance))
            else:
                orig_due = ZERO

            orig_min_due = max(ZERO, D(card.statement_min_due)) if card.statement_min_due is not None else ZERO
            if orig_min_due > orig_due:
                orig_min_due = orig_due

            days_until_due = (due_date - self.today).days

            # Strict per-card repayment reconciliation inside the statement cycle window
            # Window: [due_date - 35 days, due_date + 14 days]
            win_start = due_date - timedelta(days=35)
            win_end = due_date + timedelta(days=14)
            card_entries = self.active_entries(card_id=card.id)

            # Identify any debit payment reversals on this card so reversed payments don't falsely mark paid
            debit_reversals = [
                e for e in card_entries
                if e.tx.transaction_type == "debit"
                and win_start <= e.tx.date <= win_end + timedelta(days=7)
                and reversal_debit_re.search(e.tx.description or "")
            ]
            matched_reversal_ids: set = set()

            reconciled_payments = ZERO
            reconciled_txs: List[Dict[str, Any]] = []
            reversed_payments = ZERO
            ambiguous_payments = ZERO
            has_ambiguous = False

            # Check if card has multiple statements whose due windows overlap (potential ambiguity)
            card_imps = (
                self.db.query(StatementImport)
                .filter(StatementImport.user_id == self.user_id, StatementImport.card_id == card.id)
                .order_by(StatementImport.date_range_end.desc())
                .limit(2)
                .all()
            )
            prev_stmt_end = card_imps[1].date_range_end if len(card_imps) >= 2 else None

            for e in card_entries:
                if e.kind != "card_repayment" or e.tx.id in used_repayment_tx_ids:
                    continue
                if not (win_start <= e.tx.date <= win_end):
                    continue

                # Check if this repayment was subsequently reversed
                matching_rev = next(
                    (
                        r for r in debit_reversals
                        if r.tx.id not in matched_reversal_ids
                        and r.amount == e.amount
                        and 0 <= (r.tx.date - e.tx.date).days <= 10
                    ),
                    None,
                )
                if matching_rev:
                    matched_reversal_ids.add(matching_rev.tx.id)
                    reversed_payments += e.amount
                    continue

                # If repayment occurred strictly before the statement closing window AND overlaps a prior statement cycle,
                # flag as ambiguous instead of auto-applying
                if prev_stmt_end and e.tx.date <= prev_stmt_end and e.tx.date < due_date - timedelta(days=25):
                    has_ambiguous = True
                    ambiguous_payments += e.amount
                    continue

                # Apply repayment strictly to this single obligation (never reused)
                used_repayment_tx_ids.add(e.tx.id)
                reconciled_payments += e.amount
                reconciled_txs.append({
                    "transaction_id": e.tx.id,
                    "date": e.tx.date.isoformat(),
                    "description": e.tx.description,
                    "amount_aed": money_float(e.amount),
                })

            manual_conf = conf_map.get((card.id, due_date))
            manual_info = None
            confirmed_payments = reconciled_payments

            if manual_conf:
                manual_amt = D(manual_conf.confirmed_amount_aed) if manual_conf.confirmed_amount_aed is not None else None
                if manual_conf.status == "fully_paid":
                    confirmed_payments = max(reconciled_payments, orig_due)
                elif manual_conf.status == "minimum_paid":
                    confirmed_payments = max(reconciled_payments, manual_amt if manual_amt is not None else orig_min_due)
                elif manual_conf.status == "partially_paid" and manual_amt is not None:
                    confirmed_payments = max(reconciled_payments, manual_amt)
                manual_info = {
                    "id": manual_conf.id,
                    "status": manual_conf.status,
                    "confirmed_amount_aed": money_float(D(manual_conf.confirmed_amount_aed)) if manual_conf.confirmed_amount_aed is not None else None,
                    "note": manual_conf.note,
                    "updated_at": manual_conf.updated_at.isoformat() if manual_conf.updated_at else None,
                }

            confirmed_payments = q2(min(confirmed_payments, orig_due)) if orig_due > ZERO else q2(confirmed_payments)
            rem_due = q2(max(ZERO, orig_due - confirmed_payments))
            rem_min = q2(max(ZERO, orig_min_due - confirmed_payments))

            # Assign exact 9 canonical statuses
            if orig_due <= Decimal("0.01"):
                st = "no_balance_due"
            elif rem_due <= Decimal("0.01") or (manual_conf and manual_conf.status == "fully_paid"):
                st = "fully_paid"
                rem_due = ZERO
                rem_min = ZERO
            elif manual_conf and manual_conf.status == "confirmed_overdue":
                st = "confirmed_overdue"
            elif days_until_due < 0:
                st = "past_due_unconfirmed"
            elif (
                (manual_conf and manual_conf.status == "minimum_paid")
                or (orig_min_due > ZERO and confirmed_payments >= orig_min_due and rem_due > Decimal("0.01"))
            ):
                st = "minimum_paid"
                rem_min = ZERO
            elif confirmed_payments > ZERO and rem_due > Decimal("0.01"):
                st = "partially_paid"
            elif days_until_due == 0:
                st = "due_today"
            elif 1 <= days_until_due <= 7:
                st = "due_within_7_days"
            else:
                st = "upcoming"

            obligations.append({
                "card_id": card.id,
                "card_name": card.name,
                "bank": card.bank,
                "last4": card.last4,
                "statement_due_date": due_date.isoformat(),
                "due_source": due_source,
                "days_until_due": days_until_due,
                "original_statement_due_aed": money_float(orig_due),
                "original_min_due_aed": money_float(orig_min_due),
                "reconciled_payments_aed": money_float(reconciled_payments),
                "confirmed_payments_aed": money_float(confirmed_payments),
                "reversed_payments_aed": money_float(reversed_payments),
                "ambiguous_payments_aed": money_float(ambiguous_payments),
                "has_ambiguous_payments": has_ambiguous,
                "remaining_statement_due_aed": money_float(rem_due),
                "remaining_min_due_aed": money_float(rem_min),
                "status": st,
                "status_label": status_labels[st],
                "matched_payments": reconciled_txs,
                "manual_confirmation": manual_info,
                "needs_attention": st in ("confirmed_overdue", "past_due_unconfirmed", "due_today", "due_within_7_days", "partially_paid"),
            })

        obligations.sort(key=lambda o: (status_priority.get(o["status"], 99), o["days_until_due"], -o["remaining_statement_due_aed"]))

        # Non-overlapping Payment Planner buckets (zero double-counting across windows!)
        b_past_due_full = ZERO
        b_past_due_min = ZERO
        b_past_due_cnt = 0

        b_0_7_full = ZERO
        b_0_7_min = ZERO
        b_0_7_cnt = 0

        b_8_15_full = ZERO
        b_8_15_min = ZERO
        b_8_15_cnt = 0

        b_16_30_full = ZERO
        b_16_30_min = ZERO
        b_16_30_cnt = 0

        total_orig_due = ZERO
        total_rem_due = ZERO
        total_rem_min = ZERO

        for o in obligations:
            total_orig_due += D(o["original_statement_due_aed"])
            rem_f = D(o["remaining_statement_due_aed"])
            rem_m = D(o["remaining_min_due_aed"])
            if rem_f <= ZERO:
                continue
            total_rem_due += rem_f
            total_rem_min += rem_m
            d_left = o["days_until_due"]
            if d_left < 0:
                b_past_due_full += rem_f
                b_past_due_min += rem_m
                b_past_due_cnt += 1
            elif 0 <= d_left <= 7:
                b_0_7_full += rem_f
                b_0_7_min += rem_m
                b_0_7_cnt += 1
            elif 8 <= d_left <= 15:
                b_8_15_full += rem_f
                b_8_15_min += rem_m
                b_8_15_cnt += 1
            elif 16 <= d_left <= 30:
                b_16_30_full += rem_f
                b_16_30_min += rem_m
                b_16_30_cnt += 1

        attention_items = [o for o in obligations if o["needs_attention"]]
        status_counts = defaultdict(int)
        for o in obligations:
            status_counts[o["status"]] += 1

        return {
            "as_of_date": self.today.isoformat(),
            "obligations": obligations,
            "top_urgent": attention_items[:3],
            "attention_count": len(attention_items),
            "status_counts": dict(status_counts),
            "totals": {
                "original_statement_due_aed": money_float(total_orig_due),
                "remaining_statement_due_aed": money_float(total_rem_due),
                "remaining_min_due_aed": money_float(total_rem_min),
            },
            "planner": {
                # Mutually exclusive windows (summing them NEVER double counts any card!)
                "disjoint_windows": {
                    "past_due": {
                        "label": "Past due (requires confirmation)",
                        "card_count": b_past_due_cnt,
                        "full_due_aed": money_float(b_past_due_full),
                        "min_due_aed": money_float(b_past_due_min),
                    },
                    "next_7_days": {
                        "label": "Due in next 7 days (days 0–7)",
                        "card_count": b_0_7_cnt,
                        "full_due_aed": money_float(b_0_7_full),
                        "min_due_aed": money_float(b_0_7_min),
                    },
                    "days_8_to_15": {
                        "label": "Due in 8–15 days",
                        "card_count": b_8_15_cnt,
                        "full_due_aed": money_float(b_8_15_full),
                        "min_due_aed": money_float(b_8_15_min),
                    },
                    "days_16_to_30": {
                        "label": "Due in 16–30 days",
                        "card_count": b_16_30_cnt,
                        "full_due_aed": money_float(b_16_30_full),
                        "min_due_aed": money_float(b_16_30_min),
                    },
                },
                # Cumulative upcoming horizons (excluding past-due so windows are never double-counted)
                "cumulative_upcoming": {
                    "next_7_days_full_aed": money_float(b_0_7_full),
                    "next_7_days_min_aed": money_float(b_0_7_min),
                    "next_15_days_full_aed": money_float(b_0_7_full + b_8_15_full),
                    "next_15_days_min_aed": money_float(b_0_7_min + b_8_15_min),
                    "next_30_days_full_aed": money_float(b_0_7_full + b_8_15_full + b_16_30_full),
                    "next_30_days_min_aed": money_float(b_0_7_min + b_8_15_min + b_16_30_min),
                },
                "minimum_payment_warning": (
                    "Paying only the minimum due avoids late payment fees, NOT finance charges. "
                    "Any unpaid statement balance typically accrues ~3.25%–3.75% monthly interest on UAE cards."
                ),
            },
        }

    def adaptive_trends(
        self,
        window: ResolvedDateRange,
        trend_mode: str = "adaptive",
        months: Optional[int] = None,
        spending_attribute: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Adaptive granularity spending trend series — eliminates single-point / 2-dot charts!
        - trend_mode == 'six_months': independent 6-month monthly view.
        - trend_mode == 'adaptive':
            * this_month -> daily buckets
            * last_month -> weekly buckets (4–5 crisp weeks across the month)
            * last_3m / last_6m / this_year -> monthly buckets
            * all_time -> monthly (or yearly if > 24 months)
            * custom -> daily if <= 31 days, weekly if <= 90 days, monthly otherwise
        Marks missing periods with `has_data = False` instead of presenting fake AED 0.00.
        """
        active = self.active_entries()
        min_d = min((e.tx.date for e in active), default=None)
        max_d = max((e.tx.date for e in active), default=None)

        # Build bucket list as (key, label, start_d, end_d, granularity, is_incomplete)
        buckets: List[Tuple[str, str, date, date, str, bool]] = []

        if trend_mode == "six_months":
            anchor = window.effective_end or max_d or self.today
            n_m = months or 6
            sy, sm = shift_month(anchor.year, anchor.month, -(n_m - 1))
            cy, cm = sy, sm
            for _ in range(n_m):
                ms, me = month_bounds(cy, cm)
                is_inc = (cy == self.today.year and cm == self.today.month and self.today < me)
                buckets.append((f"{cy:04d}-{cm:02d}", ms.strftime("%b %Y") + (" (MTD)" if is_inc else ""), ms, me, "month", is_inc))
                cy, cm = shift_month(cy, cm, 1)
        elif window.preset == "this_month" and window.effective_start and window.effective_end:
            cur_d = window.effective_start
            while cur_d <= window.effective_end:
                buckets.append((cur_d.isoformat(), cur_d.strftime("%d %b"), cur_d, cur_d, "day", False))
                cur_d += timedelta(days=1)
        elif window.preset == "last_month" and window.effective_start and window.effective_end:
            # Split last month into crisp weekly buckets (Days 1-7, 8-14, 15-21, 22-end)
            s_d = window.effective_start
            e_d = window.effective_end
            wk = 1
            cur_d = s_d
            while cur_d <= e_d:
                wk_end = min(e_d, cur_d + timedelta(days=6))
                lbl = f"W{wk} ({cur_d.day}–{wk_end.day} {cur_d.strftime('%b')})"
                buckets.append((f"{cur_d.isoformat()}_w{wk}", lbl, cur_d, wk_end, "week", False))
                cur_d = wk_end + timedelta(days=1)
                wk += 1
        elif window.preset == "custom" and window.effective_start and window.effective_end:
            span = (window.effective_end - window.effective_start).days + 1
            if span <= 31:
                cur_d = window.effective_start
                while cur_d <= window.effective_end:
                    buckets.append((cur_d.isoformat(), cur_d.strftime("%d %b"), cur_d, cur_d, "day", False))
                    cur_d += timedelta(days=1)
            elif span <= 90:
                wk = 1
                cur_d = window.effective_start
                while cur_d <= window.effective_end:
                    wk_end = min(window.effective_end, cur_d + timedelta(days=6))
                    buckets.append((f"w{wk}_{cur_d.isoformat()}", f"{cur_d.strftime('%d %b')}–{wk_end.strftime('%d %b')}", cur_d, wk_end, "week", False))
                    cur_d = wk_end + timedelta(days=1)
                    wk += 1
            else:
                cy, cm = window.effective_start.year, window.effective_start.month
                ey, em = window.effective_end.year, window.effective_end.month
                while (cy, cm) <= (ey, em) and len(buckets) < 48:
                    ms, me = month_bounds(cy, cm)
                    eff_s = max(ms, window.effective_start)
                    eff_e = min(me, window.effective_end)
                    is_inc = (cy == self.today.year and cm == self.today.month and self.today < me)
                    buckets.append((f"{cy:04d}-{cm:02d}", ms.strftime("%b %Y") + (" (MTD)" if is_inc else ""), eff_s, eff_e, "month", is_inc))
                    cy, cm = shift_month(cy, cm, 1)
        elif window.preset == "all_time" and min_d and max_d and count_months_inclusive(min_d, max_d) > 24:
            for yr in range(min_d.year, max(max_d.year, self.today.year) + 1):
                ys, ye = date(yr, 1, 1), date(yr, 12, 31)
                is_inc = (yr == self.today.year and self.today < ye)
                buckets.append((str(yr), f"{yr}" + (" (YTD)" if is_inc else ""), ys, min(ye, self.today) if is_inc else ye, "year", is_inc))
        else:
            # Monthly buckets for last_3m, last_6m, this_year, or <=24m all_time
            if window.effective_start and window.effective_end:
                r_start, r_end = window.effective_start, window.effective_end
            elif min_d and max_d:
                r_start, r_end = date(min_d.year, min_d.month, 1), max(max_d, self.today)
            else:
                sy, sm = shift_month(self.today.year, self.today.month, -5)
                r_start, r_end = date(sy, sm, 1), self.today
            cy, cm = r_start.year, r_start.month
            ey, em = r_end.year, r_end.month
            while (cy, cm) <= (ey, em) and len(buckets) < 48:
                ms, me = month_bounds(cy, cm)
                is_inc = (cy == self.today.year and cm == self.today.month and self.today < me)
                buckets.append((f"{cy:04d}-{cm:02d}", ms.strftime("%b %Y") + (" (MTD)" if is_inc else ""), ms, me, "month", is_inc))
                cy, cm = shift_month(cy, cm, 1)

        out = []
        for b_key, b_label, bs, be, gran, is_inc in buckets:
            agg = self.aggregate_window(start_date=bs, end_date=be, spending_attribute=spending_attribute)
            has_data = agg["transaction_count"] > 0
            clean_label = b_label.replace("(MTD)", "(Month to Date)")
            out.append({
                "month_key": b_key,
                "month_label": clean_label,
                "bucket_granularity": gran,
                "has_data": has_data,
                "is_incomplete_month": is_inc,
                "total_debits": agg["total_debits"],
                "total_credits": agg["total_credits"],
                "net_spend": agg["net_card_activity"],
                "net_card_activity": agg["net_card_activity"],
                "consumer_purchasing_spend": agg["consumer_purchasing_spend"],
                "total_period_expenditure": agg["total_period_expenditure"],
                "emi_principal": agg["emi_principal"],
                "total_finance_and_fees": agg["total_finance_and_fees"],
                "card_repayments": agg["card_repayments"],
                "merchant_refunds": agg["merchant_refunds"],
            })
        return out

    def monthly_trends(
        self,
        window: ResolvedDateRange,
        months: Optional[int] = None,
        trend_mode: Optional[str] = None,
        spending_attribute: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Monthly or adaptive spending trend series."""
        if trend_mode in ("adaptive", "six_months"):
            return self.adaptive_trends(
                window=window,
                trend_mode=trend_mode,
                months=months,
                spending_attribute=spending_attribute,
            )

        active = self.active_entries()
        min_d = min((e.tx.date for e in active), default=None)
        max_d = max((e.tx.date for e in active), default=None)

        if months and not window.start_date and not window.end_date:
            anchor = max(self.today, max_d) if max_d else self.today
            sy, sm = shift_month(anchor.year, anchor.month, -(months - 1))
            range_start = date(sy, sm, 1)
            range_end = anchor
        elif window.effective_start and window.effective_end:
            range_start = window.effective_start
            range_end = window.effective_end
        elif min_d and max_d:
            range_start = date(min_d.year, min_d.month, 1)
            range_end = max(max_d, self.today)
        else:
            sy, sm = shift_month(self.today.year, self.today.month, -5)
            range_start = date(sy, sm, 1)
            range_end = self.today

        if months and window.preset == "this_month":
            sy, sm = shift_month(self.today.year, self.today.month, -(months - 1))
            range_start = date(sy, sm, 1)
            range_end = self.today

        slots: List[Tuple[int, int]] = []
        cy, cm = range_start.year, range_start.month
        ey, em = range_end.year, range_end.month
        while (cy, cm) <= (ey, em) and len(slots) < 48:
            slots.append((cy, cm))
            cy, cm = shift_month(cy, cm, 1)

        out = []
        for y, m in slots:
            ms, me = month_bounds(y, m)
            eff_s = max(ms, window.start_date) if (window.start_date and not months) else ms
            eff_e = min(me, window.end_date) if (window.end_date and not months) else me
            is_inc = (y == self.today.year and m == self.today.month and self.today < me)
            agg = self.aggregate_window(start_date=eff_s, end_date=eff_e)
            out.append(
                {
                    "month_key": f"{y:04d}-{m:02d}",
                    "month_label": ms.strftime("%b %Y") + (" (MTD)" if is_inc else ""),
                    "bucket_granularity": "month",
                    "has_data": agg["transaction_count"] > 0,
                    "is_incomplete_month": is_inc,
                    "total_debits": agg["total_debits"],
                    "total_credits": agg["total_credits"],
                    "net_spend": agg["net_card_activity"],
                    "net_card_activity": agg["net_card_activity"],
                    "consumer_purchasing_spend": agg["consumer_purchasing_spend"],
                    "total_period_expenditure": agg["total_period_expenditure"],
                    "emi_principal": agg["emi_principal"],
                    "total_finance_and_fees": agg["total_finance_and_fees"],
                    "card_repayments": agg["card_repayments"],
                    "merchant_refunds": agg["merchant_refunds"],
                }
            )
        return out

    def top_merchants(
        self,
        window: ResolvedDateRange,
        limit: int = 10,
        sort_by: str = "highest_spending",
        spending_attribute: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Top merchants strictly for eligible retail purchases netted for applicable merchant refunds.
        Explicitly excludes:
          - Balance transfers (e.g. 'BT from BBME SR'), credit card loans, internal transfers
          - EMI principal repayments & financed original lump-sum purchases
          - Interest, Islamic financing profit, Credit Shield/Takaful, bank fees, VAT on fees
          - Card repayments, cashback credits, fee reversals
        Uses the same gateway-safe merchant normalisation as the Transactions page.
        """
        rows = self.active_entries(
            start_date=window.start_date,
            end_date=window.end_date,
            spending_attribute=spending_attribute,
        )
        merch_gross: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        merch_refund: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        merch_cnt: Dict[str, int] = defaultdict(int)
        merch_largest: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        merch_label: Dict[str, str] = {}
        merch_cat: Dict[str, Tuple[str, str]] = {}
        merch_cards: Dict[str, set] = defaultdict(set)

        for e in rows:
            desc = e.tx.description or ""
            if e.kind == "purchase":
                if e.is_financed_original_excluded:
                    continue
                if BALANCE_TRANSFER_REGEX.search(desc) or (
                    INSTALLMENT_REGEX.search(desc) and not NON_INSTALLMENT_TRANSFER_REGEX.search(desc)
                ):
                    continue
                k = self._canonical_merchant_key(desc, strip_refund_words=False) or (desc.strip().upper() or "UNKNOWN")
                merch_gross[k] += e.amount
                merch_cnt[k] += 1
                if e.amount > merch_largest[k]:
                    merch_largest[k] = e.amount
                merch_cards[k].add(e.tx.card_id)
                if k not in merch_label:
                    merch_label[k] = normalize_display_merchant(desc)
                if k not in merch_cat:
                    merch_cat[k] = (e.category_name, e.category_color)
            elif e.kind == "merchant_refund":
                k = self._canonical_merchant_key(desc, strip_refund_words=True) or (desc.strip().upper() or "UNKNOWN")
                merch_refund[k] += e.amount

        total_net_all = ZERO
        prelim = []
        for k, gross in merch_gross.items():
            ref = merch_refund.get(k, ZERO)
            net = q2(gross - ref)
            if net <= ZERO:
                continue
            total_net_all += net
            cnt = merch_cnt[k]
            cat_name, cat_color = merch_cat.get(k, ("Uncategorised", "#64748b"))
            prelim.append({
                "merchant": merch_label.get(k, k),
                "merchant_key": k,
                "gross_spent": money_float(q2(gross)),
                "refund_amount": money_float(q2(ref)),
                "total_spent": money_float(net),
                "_dec_net": net,
                "count": cnt,
                "average_purchase": money_float(q2(net / Decimal(str(max(1, cnt))))),
                "largest_purchase": money_float(q2(merch_largest[k])),
                "category_name": cat_name,
                "category_color": cat_color,
                "card_ids": sorted(merch_cards[k]),
            })

        for item in prelim:
            pct = (item["_dec_net"] / total_net_all * Decimal("100")) if total_net_all > ZERO else ZERO
            item["percentage"] = float(pct.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
            item.pop("_dec_net", None)

        mode = (sort_by or "highest_spending").strip().lower()
        if mode == "most_frequent":
            prelim.sort(key=lambda x: (-x["count"], -x["total_spent"]))
        elif mode == "largest_purchases":
            prelim.sort(key=lambda x: (-x["largest_purchase"], -x["total_spent"]))
        else:
            prelim.sort(key=lambda x: (-x["total_spent"], -x["count"]))

        return prelim[:limit]

    def dashboard_summary(self, window: ResolvedDateRange) -> Dict[str, Any]:
        """Unified summary payload used by Dashboard and Analytics."""
        card_rows = self.card_balances_and_freshness(window=window)
        limit_info = self.shared_credit_limits(card_rows)
        total_unique_limit = D(limit_info["total_unique_credit_limit"])
        total_current_balance = sum((D(c["current_balance"]) for c in card_rows), ZERO)
        total_available = max(ZERO, total_unique_limit - total_current_balance)
        util = (
            float((total_current_balance / total_unique_limit * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
            if total_unique_limit > ZERO
            else 0.0
        )

        cur_agg = self.aggregate_window(start_date=window.start_date, end_date=window.end_date)
        prev_agg = (
            self.aggregate_window(start_date=window.comparison_start, end_date=window.comparison_end)
            if (window.comparison_start and window.comparison_end)
            else None
        )

        # Coverage-aware comparison: suppress misleading % change when card coverage differs across periods
        coverage = self.statement_coverage(window=window)
        comparison_suppressed = False
        comparison_suppression_reason = None
        like_for_like = None

        cur_exp = D(cur_agg["total_period_expenditure"])
        prev_exp = D(prev_agg["total_period_expenditure"]) if prev_agg else ZERO
        mom_pct = pct_change(cur_exp, prev_exp)
        if mom_pct is None:
            mom_pct = 0.0

        if window.comparison_start and window.comparison_end:
            cur_cards_with_data = {
                e.tx.card_id for e in self.active_entries(start_date=window.start_date, end_date=window.end_date)
            }
            prev_cards_with_data = {
                e.tx.card_id for e in self.active_entries(start_date=window.comparison_start, end_date=window.comparison_end)
            }
            if cur_cards_with_data != prev_cards_with_data and (cur_cards_with_data or prev_cards_with_data):
                comparison_suppressed = True
                comparison_suppression_reason = (
                    f"Statement coverage differs ({len(cur_cards_with_data)} "
                    f"{'card' if len(cur_cards_with_data) == 1 else 'cards'} in this period vs "
                    f"{len(prev_cards_with_data)} in the prior period)."
                )
                common_ids = sorted(cur_cards_with_data & prev_cards_with_data)
                if common_ids:
                    lfl_cur = sum(
                        (D(self.aggregate_window(start_date=window.start_date, end_date=window.end_date, card_id=cid)["total_period_expenditure"]) for cid in common_ids),
                        ZERO,
                    )
                    lfl_prev = sum(
                        (D(self.aggregate_window(start_date=window.comparison_start, end_date=window.comparison_end, card_id=cid)["total_period_expenditure"]) for cid in common_ids),
                        ZERO,
                    )
                    lfl_pct = pct_change(lfl_cur, lfl_prev)
                    like_for_like = {
                        "common_cards_count": len(common_ids),
                        "current_expenditure_aed": money_float(lfl_cur),
                        "previous_expenditure_aed": money_float(lfl_prev),
                        "change_pct": lfl_pct if lfl_pct is not None else 0.0,
                    }

        cat_data = self.category_breakdown(window=window)
        top_cat = cat_data["categories"][0] if cat_data["categories"] else None
        top_cat_name = top_cat["category_name"] if top_cat else None
        top_cat_amount = top_cat["total_amount"] if top_cat else 0.0

        uncat_item = next((c for c in cat_data["categories"] if c.get("is_uncategorised")), None)
        uncat_count = uncat_item["transaction_count"] if uncat_item else 0
        uncat_amount = uncat_item["total_amount"] if uncat_item else 0.0

        unreviewed_count = sum(
            1 for e in self.active_entries() if not bool(e.tx.is_reviewed)
        )

        # Latest import & balance freshness across displayed cards
        import_times = [c["last_import_at"] for c in card_rows if c["last_import_at"]]
        latest_import_at = max(import_times) if import_times else None
        last_tx_dates = [c["last_transaction_date"] for c in card_rows if c["last_transaction_date"]]
        balance_as_of_date = (
            latest_import_at[:10]
            if latest_import_at
            else (max(last_tx_dates) if last_tx_dates else None)
        )
        has_stmt_balances = any(c.statement_current_balance is not None or c.statement_total_due is not None for c in self.cards)
        balance_source_note = (
            "Based on last imported statements (not a live bank balance)"
            if (has_stmt_balances or latest_import_at)
            else "Estimated from recorded transactions (not a live bank balance)"
        )

        return {
            "total_cards": len(self.cards),
            "total_credit_limit": money_float(total_unique_limit),
            "total_unique_credit_limit": money_float(total_unique_limit),
            "has_shared_limits": limit_info["has_shared_limits"],
            "shared_limit_groups": limit_info["shared_limit_groups"],
            "total_current_balance": money_float(total_current_balance),
            "total_available_credit": money_float(total_available),
            "overall_utilization": util,
            "balance_as_of_date": balance_as_of_date,
            "balance_source_note": balance_source_note,
            # Period totals (strictly matched to `window`)
            "total_spent_this_month": cur_agg["total_period_expenditure"],
            "total_spent_last_month": prev_agg["total_period_expenditure"] if prev_agg else 0.0,
            "month_over_month_change_pct": mom_pct,
            "comparison_suppressed": comparison_suppressed,
            "comparison_suppression_reason": comparison_suppression_reason,
            "like_for_like_comparison": like_for_like,
            "total_payments_this_month": cur_agg["card_repayments"],
            "total_finance_charges": cur_agg["total_finance_and_fees"],
            "finance_charges_count": cur_agg["finance_charges_count"],
            "top_category": top_cat_name,
            "top_category_amount": top_cat_amount,
            "uncategorised_count": uncat_count,
            "uncategorised_amount": uncat_amount,
            "unreviewed_transactions_count": unreviewed_count,
            # Extended consistent financial metrics
            "period_preset": window.preset,
            "period_label": window.label,
            "period_start": window.effective_start.isoformat() if window.effective_start else None,
            "period_end": window.effective_end.isoformat() if window.effective_end else None,
            "is_partial_period": window.is_partial_period,
            "is_incomplete_month": window.is_incomplete_month,
            "month_count": window.month_count,
            "comparison_note": window.comparison_note,
            "consumer_purchasing_spend": cur_agg["consumer_purchasing_spend"],
            "total_period_expenditure": cur_agg["total_period_expenditure"],
            "emi_principal": cur_agg["emi_principal"],
            "total_debits": cur_agg["total_debits"],
            "total_credits": cur_agg["total_credits"],
            "card_repayments": cur_agg["card_repayments"],
            "merchant_refunds": cur_agg["merchant_refunds"],
            "cashback_credits": cur_agg["cashback_credits"],
            "reversals": cur_agg["reversals"],
            "other_credits": cur_agg["other_credits"],
            "net_card_activity": cur_agg["net_card_activity"],
            "buckets": cur_agg["buckets"],
            "bucket_counts": cur_agg["bucket_counts"],
            "reconciled_category_total": cat_data["reconciled_total"],
            "duplicate_import_count": self.duplicate_import_count,
            "financed_original_excluded_count": self.financed_original_excluded_count,
            "latest_import_at": latest_import_at,
            "statement_coverage": coverage,
            "currency": "AED",
            "timezone": "Asia/Dubai",
        }
