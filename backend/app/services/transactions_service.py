"""
CardWise Transactions Intelligence Service.

Single source of truth for the redesigned Transactions page:
  - Reuses `FinancialAggregationService` for exact Decimal totals & 10-type financial classification.
  - Parses practical natural search expressions into visible removable filter chips (zero paid AI calls).
  - Computes dynamic filtered summaries across ALL matching records (independent of pagination).
  - Supports transaction detail enrichment, linked refunds/reversals, verified EMI schedule info,
    split category allocations, merchant history analytics, and audit/undo history.
"""

from __future__ import annotations

import calendar
import json
import re
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from ..categorization.engine import (
    CategorizationEngine,
    extract_installment_meta,
    extract_merchant_pattern,
    normalize_display_merchant,
)
from ..models import (
    Category,
    CreditCard,
    StatementImport,
    Transaction,
    TransactionAuditLog,
    TransactionSplit,
)
from .financial_aggregation import (
    FinancialAggregationService,
    LedgerEntry,
    month_bounds,
    shift_month,
    uae_today,
)
from .insights_engine import D, ZERO, money_float, q2

MONTH_NAME_MAP = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

CATEGORY_SEARCH_SYNONYMS = {
    "dining": "food & dining",
    "food": "food & dining",
    "restaurants": "food & dining",
    "groceries": "groceries",
    "grocery": "groceries",
    "fuel": "fuel",
    "petrol": "fuel",
    "insurance": "insurance",
    "subscriptions": "subscriptions & tech",
    "subscription": "subscriptions & tech",
    "shopping": "shopping & retail",
    "travel": "travel & lodging",
    "utilities": "bills & utilities",
    "bills": "bills & utilities",
    "health": "health & medical",
    "medical": "health & medical",
    "school": "school fees",
    "education": "school fees",
    "salik": "salik & parking",
    "parking": "salik & parking",
    "telecom": "telecommunications",
    "remittances": "remittances",
    "government": "government services",
}

FINANCIAL_TYPE_LABELS = {
    "purchase": "Purchase",
    "emi_principal": "Instalment",
    "interest": "Interest / Finance",
    "financing_charge": "Financing Charge",
    "bank_fee": "Bank Fee",
    "merchant_refund": "Merchant Refund",
    "card_repayment": "Card Repayment",
    "cashback_credit": "Cashback Credit",
    "reversal": "Fee Reversal",
    "other_credit": "Credit",
}

KNOWN_BANKS_SEARCH = [
    ("hsbc", "HSBC"),
    ("adcb", "ADCB"),
    ("fab", "FAB"),
    ("enbd", "Emirates NBD"),
    ("emirates nbd", "Emirates NBD"),
    ("emirates islamic", "Emirates Islamic"),
    ("mashreq", "Mashreq"),
    ("ajman", "Ajman"),
    ("standard chartered", "Standard Chartered"),
    ("dib", "Dubai Islamic Bank"),
    ("cbd", "CBD"),
    ("rakbank", "RAKBANK"),
]


def _human_classification_reason(tx: Transaction, entry: LedgerEntry) -> str:
    """Plain-English explanation for 'Why this category?' inside Transaction Details."""
    src = (tx.category_source or "unassigned").strip().lower()
    cat_name = entry.category_name or "Uncategorised"
    rule_hint = getattr(tx, "matched_rule_label", None)
    if not rule_hint and tx.notes and tx.notes.startswith("Rule:"):
        rule_hint = tx.notes.replace("Rule:", "", 1).strip()

    if src == "user_manual":
        return f"You manually confirmed this transaction under {cat_name}."
    if src == "custom_rule":
        return (
            f"Matched your personal merchant rule ({rule_hint}) for {cat_name}."
            if rule_hint
            else f"Matched one of your personal merchant rules for {cat_name}."
        )
    if entry.kind == "card_repayment":
        return "Recognised as a credit card bill payment from the credit direction and statement description."
    if entry.kind == "merchant_refund":
        return "Recognised as a merchant refund or return credit."
    if entry.kind == "emi_principal":
        return "Recognised as a monthly card instalment plan charge from the bank statement description."
    if entry.kind in ("interest", "financing_charge", "bank_fee"):
        reason = getattr(entry.charge_detail, "reason", None) if entry.charge_detail else None
        return reason or f"Recognised as a bank charge ({cat_name})."
    if src in ("verified_merchant", "default_rule", "user_reviewed"):
        return (
            f"Matched verified merchant details ({rule_hint}) to suggest {cat_name}."
            if rule_hint
            else f"Automatically matched to {cat_name} based on the merchant description."
        )
    if src == "keyword_rule":
        return f"Matched whole-word category keyword ({rule_hint or cat_name}) in the merchant description."
    return "No reliable automatic match was found yet — you can assign a category below."


def _clean_user_notes(notes: Optional[str]) -> Optional[str]:
    """Hide internal 'Rule: ...' strings from default customer-facing note display."""
    if not notes:
        return None
    cleaned = re.sub(r"^Rule:\s*[^\n]+$", "", notes.strip(), flags=re.IGNORECASE).strip()
    return cleaned or None


def parse_search_expression(
    raw_query: str,
    categories_by_name: Dict[str, Category],
    user_banks: List[str],
    reference_year: int,
    today: date,
) -> Dict[str, Any]:
    """
    Parse practical customer search expressions into structured filter hints + visible chips.
    Examples:
      'Amazon November' -> month=11, text='Amazon'
      'Talabat last month' -> preset='last_month', text='Talabat'
      'Above 1000' -> min_amount=1000
      'Below 100' -> max_amount=100
      'HSBC dining' -> bank='HSBC', category='Food & Dining'
      'Refunds' -> quick_type='merchant_refunds'
      'Insurance' -> category='Insurance'
      'Google subscriptions' -> category='Subscriptions & Tech', text='Google'
    """
    q = (raw_query or "").strip()
    parsed: Dict[str, Any] = {
        "raw_query": q,
        "text_query": "",
        "min_amount": None,
        "max_amount": None,
        "start_date": None,
        "end_date": None,
        "bank": None,
        "category_id": None,
        "quick_type": None,
        "chips": [],
    }
    if not q:
        return parsed

    remaining = q

    # 1. Amount expressions: above/over/> N and below/under/< N
    m_min = re.search(r"\b(?:above|over|more\s+than|>=?)\s*(?:aed\s*)?(\d+(?:,\d{3})*(?:\.\d+)?)\b", remaining, re.IGNORECASE)
    if m_min:
        val = float(m_min.group(1).replace(",", ""))
        parsed["min_amount"] = val
        parsed["chips"].append({"key": "min_amount", "label": f"Min AED {val:,.0f}"})
        remaining = remaining[:m_min.start()] + " " + remaining[m_min.end():]

    m_max = re.search(r"\b(?:below|under|less\s+than|<=?)\s*(?:aed\s*)?(\d+(?:,\d{3})*(?:\.\d+)?)\b", remaining, re.IGNORECASE)
    if m_max:
        val = float(m_max.group(1).replace(",", ""))
        parsed["max_amount"] = val
        parsed["chips"].append({"key": "max_amount", "label": f"Max AED {val:,.0f}"})
        remaining = remaining[:m_max.start()] + " " + remaining[m_max.end():]

    # 2. Relative date phrases: last month / this month
    if re.search(r"\blast\s+month\b", remaining, re.IGNORECASE):
        ly, lm = shift_month(today.year, today.month, -1)
        ms, me = month_bounds(ly, lm)
        parsed["start_date"] = ms
        parsed["end_date"] = me
        parsed["chips"].append({"key": "date_range", "label": f"Period: {ms.strftime('%b %Y')}"})
        remaining = re.sub(r"\blast\s+month\b", " ", remaining, flags=re.IGNORECASE)
    elif re.search(r"\bthis\s+month\b", remaining, re.IGNORECASE):
        ms, me = month_bounds(today.year, today.month)
        parsed["start_date"] = ms
        parsed["end_date"] = me
        parsed["chips"].append({"key": "date_range", "label": f"Period: {ms.strftime('%b %Y')}"})
        remaining = re.sub(r"\bthis\s+month\b", " ", remaining, flags=re.IGNORECASE)
    else:
        # Month name + optional 4-digit year (e.g. 'November', 'Nov 2026')
        for m_word, m_num in MONTH_NAME_MAP.items():
            m_re = re.search(rf"\b{m_word}(?:\s+(20\d{{2}}))?\b", remaining, re.IGNORECASE)
            if m_re:
                yr = int(m_re.group(1)) if m_re.group(1) else reference_year
                ms, me = month_bounds(yr, m_num)
                parsed["start_date"] = ms
                parsed["end_date"] = me
                parsed["chips"].append({"key": "date_range", "label": f"Month: {ms.strftime('%b %Y')}"})
                remaining = remaining[:m_re.start()] + " " + remaining[m_re.end():]
                break

    # 3. Quick transaction type phrases
    if re.search(r"\brefunds?\b", remaining, re.IGNORECASE):
        parsed["quick_type"] = "merchant_refunds"
        parsed["chips"].append({"key": "quick_type", "label": "Type: Merchant Refunds"})
        remaining = re.sub(r"\brefunds?\b", " ", remaining, flags=re.IGNORECASE)
    elif re.search(r"\b(?:card\s+payments?|repayments?)\b", remaining, re.IGNORECASE):
        parsed["quick_type"] = "card_payments"
        parsed["chips"].append({"key": "quick_type", "label": "Type: Card Payments"})
        remaining = re.sub(r"\b(?:card\s+payments?|repayments?)\b", " ", remaining, flags=re.IGNORECASE)
    elif re.search(r"\b(?:instalments?|installments?|emis?)\b", remaining, re.IGNORECASE):
        parsed["quick_type"] = "instalments"
        parsed["chips"].append({"key": "quick_type", "label": "Type: Instalments"})
        remaining = re.sub(r"\b(?:instalments?|installments?|emis?)\b", " ", remaining, flags=re.IGNORECASE)
    elif re.search(r"\b(?:bank\s+fees?|finance\s+charges?|interest)\b", remaining, re.IGNORECASE):
        parsed["quick_type"] = "bank_fees"
        parsed["chips"].append({"key": "quick_type", "label": "Type: Bank Fees"})
        remaining = re.sub(r"\b(?:bank\s+fees?|finance\s+charges?|interest)\b", " ", remaining, flags=re.IGNORECASE)

    # 4. Bank filter token (matches user's actual banks or known UAE bank aliases)
    user_bank_lows = [b.lower() for b in user_banks if b]
    for alias, display_bank in KNOWN_BANKS_SEARCH:
        m_b = re.search(rf"\b{re.escape(alias)}\b", remaining, re.IGNORECASE)
        if m_b and (any(alias in ub or display_bank.lower() in ub for ub in user_bank_lows) or not user_bank_lows):
            parsed["bank"] = display_bank
            parsed["chips"].append({"key": "bank", "label": f"Bank: {display_bank}"})
            remaining = remaining[:m_b.start()] + " " + remaining[m_b.end():]
            break

    # 5. Category hint token (e.g., dining, insurance, subscriptions, groceries)
    for syn, target_cat_low in CATEGORY_SEARCH_SYNONYMS.items():
        m_c = re.search(rf"\b{re.escape(syn)}\b", remaining, re.IGNORECASE)
        if m_c and target_cat_low in categories_by_name:
            cat_obj = categories_by_name[target_cat_low]
            parsed["category_id"] = cat_obj.id
            parsed["chips"].append({"key": "category", "label": f"Category: {cat_obj.name}"})
            remaining = remaining[:m_c.start()] + " " + remaining[m_c.end():]
            break

    rem_clean = re.sub(r"\s+", " ", remaining).strip(" ,;-")
    if rem_clean:
        parsed["text_query"] = rem_clean
        if parsed["chips"]:
            parsed["chips"].append({"key": "text", "label": f"Search: {rem_clean}"})

    return parsed


class TransactionsService:
    """Unified ledger query, search, split, merchant history & audit service."""

    def __init__(self, db: Session, user_id: int, as_of: Optional[date] = None):
        self.db = db
        self.user_id = user_id
        self.today = as_of or uae_today()
        self.agg = FinancialAggregationService(db=db, user_id=user_id, as_of=self.today)
        self.categories_by_name = {
            (c.name or "").strip().lower(): c for c in self.agg.categories.values()
        }
        self.statements_by_id: Dict[int, StatementImport] = {
            s.id: s
            for s in db.query(StatementImport).filter(StatementImport.user_id == user_id).all()
        }

    def _possible_duplicate_ids(self, entries: List[LedgerEntry]) -> set:
        """Identify potential duplicate transactions (same card, amount, merchant within 2 days)."""
        dup_ids = set()
        by_key: Dict[Tuple[int, Decimal, str], List[LedgerEntry]] = defaultdict(list)
        for e in entries:
            if e.kind in ("card_repayment", "emi_principal"):
                continue
            key = (e.tx.card_id, e.amount, extract_merchant_pattern(e.tx.description or ""))
            by_key[key].append(e)
        for group in by_key.values():
            if len(group) < 2:
                continue
            group.sort(key=lambda x: (x.tx.date, x.tx.id))
            for i in range(1, len(group)):
                if abs((group[i].tx.date - group[i - 1].tx.date).days) <= 2:
                    dup_ids.add(group[i - 1].tx.id)
                    dup_ids.add(group[i].tx.id)
        return dup_ids

    def _serialize_entry(self, e: LedgerEntry, possible_dup_ids: set) -> Dict[str, Any]:
        tx = e.tx
        card = self.agg.cards_by_id.get(tx.card_id)
        stmt = self.statements_by_id.get(tx.statement_id) if tx.statement_id else None
        raw_desc = tx.original_description or tx.description or ""
        display_merchant = normalize_display_merchant(tx.description or raw_desc)
        merchant_key = extract_merchant_pattern(tx.description or raw_desc)
        inst_meta = extract_installment_meta(raw_desc) if e.kind == "emi_principal" else None

        # Compute expected completion month ONLY when verified current & total instalments exist
        if inst_meta and inst_meta.get("remaining_instalments") is not None:
            rem_n = inst_meta["remaining_instalments"]
            comp_y, comp_m = shift_month(tx.date.year, tx.date.month, rem_n)
            inst_meta["expected_completion_month"] = date(comp_y, comp_m, 1).strftime("%b %Y")
            inst_meta["remaining_scheduled_amount_aed"] = money_float(q2(e.amount * Decimal(rem_n)))

        tx_splits = self.agg.splits_by_tx_id.get(tx.id, [])
        splits_out = []
        for sp in tx_splits:
            sp_cat = self.agg.categories.get(sp.category_id) if sp.category_id else None
            splits_out.append({
                "id": sp.id,
                "category_id": sp.category_id,
                "category_name": sp_cat.name if sp_cat else "Uncategorised",
                "category_color": (sp_cat.color if sp_cat else "#64748b"),
                "amount_aed": money_float(abs(D(sp.amount))),
                "notes": sp.notes,
            })

        is_credit_visual = (tx.transaction_type or "debit").lower() == "credit"
        src_low = (tx.category_source or "unassigned").strip().lower()
        cat_low = (e.category_name or "").strip().lower()
        needs_review = (
            not is_credit_visual
            and e.kind == "purchase"
            and not splits_out
            and (tx.category_id is None or src_low == "unassigned" or (cat_low == "other" and src_low != "user_manual"))
        )

        # Effective display category (respecting Finance reconciliation & Split indicator)
        if splits_out:
            disp_cat_name = f"Split ({len(splits_out)} categories)"
            disp_cat_color = "#6366f1"
            disp_cat_icon = "Split"
        elif e.kind in ("interest", "financing_charge", "bank_fee") and cat_low in ("", "payment & refund", "other", "uncategorised"):
            disp_cat_name = "Financial & Fees"
            disp_cat_color = "#f43f5e"
            disp_cat_icon = "CreditCard"
        elif tx.category_id is None or (cat_low == "other" and src_low == "unassigned"):
            disp_cat_name = "Uncategorised"
            disp_cat_color = "#64748b"
            disp_cat_icon = "HelpCircle"
        else:
            disp_cat_name = e.category_name
            disp_cat_color = e.category_color
            disp_cat_icon = e.category_icon

        return {
            "id": tx.id,
            "card_id": tx.card_id,
            "card_name": card.name if card else "Card",
            "card_bank": card.bank if card else "",
            "card_last4": card.last4 if card else "0000",
            "card_color": card.color if card else "#1e3a8a",
            "date": tx.date.isoformat(),
            "posting_date": tx.posting_date.isoformat() if getattr(tx, "posting_date", None) else None,
            "display_merchant": display_merchant,
            "merchant_pattern": merchant_key,
            "description": tx.description,
            "original_description": raw_desc,
            "amount": money_float(e.amount),
            "currency": (card.currency if card and card.currency else "AED"),
            "transaction_type": tx.transaction_type,
            "display_sign": "+" if is_credit_visual else "-",
            "financial_type": e.kind,
            "financial_type_label": FINANCIAL_TYPE_LABELS.get(e.kind, "Transaction"),
            "category_id": tx.category_id,
            "category_name": disp_cat_name,
            "category_color": disp_cat_color,
            "category_icon": disp_cat_icon,
            "category_source": tx.category_source or "unassigned",
            "is_uncategorised": disp_cat_name == "Uncategorised",
            "needs_review": needs_review,
            "why_this_category": _human_classification_reason(tx, e),
            "notes": _clean_user_notes(tx.notes),
            "spending_attribute": getattr(tx, "spending_attribute", "regular") or "regular",
            "exclude_from_analysis": bool(getattr(tx, "exclude_from_analysis", False)),
            "exclude_from_forecasts": bool(getattr(tx, "exclude_from_forecasts", False)),
            "is_possible_duplicate": tx.id in possible_dup_ids,
            "is_reviewed": bool(tx.is_reviewed),
            "statement_id": tx.statement_id,
            "statement_period_start": stmt.date_range_start.isoformat() if (stmt and stmt.date_range_start) else None,
            "statement_period_end": stmt.date_range_end.isoformat() if (stmt and stmt.date_range_end) else None,
            "instalment_info": inst_meta,
            "splits": splits_out,
        }

    def _matches_quick_filter(self, item: Dict[str, Any], quick_filter: str) -> bool:
        qf = (quick_filter or "all").strip().lower()
        ft = item["financial_type"]
        if qf == "all":
            return True
        if qf == "purchases":
            return ft == "purchase"
        if qf == "instalments":
            return ft == "emi_principal"
        if qf == "card_payments":
            return ft == "card_repayment"
        if qf == "merchant_refunds":
            return ft in ("merchant_refund", "cashback_credit", "reversal")
        if qf == "bank_fees":
            return ft in ("interest", "financing_charge", "bank_fee")
        if qf == "needs_review":
            return bool(item["needs_review"])
        return True

    def query_ledger(
        self,
        *,
        preset: str = "all_time",
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        card_id: Optional[int] = None,
        bank: Optional[str] = None,
        category_id: Optional[int] = None,
        quick_filter: str = "all",
        search: Optional[str] = None,
        merchant: Optional[str] = None,
        min_amount: Optional[float] = None,
        max_amount: Optional[float] = None,
        transaction_type: Optional[str] = None,
        statement_id: Optional[int] = None,
        only_uncategorised: bool = False,
        only_possible_duplicates: bool = False,
        spending_attribute: Optional[str] = None,
        include_excluded: bool = True,
        sort_by: str = "date_desc",
        page: int = 1,
        page_size: int = 50,
    ) -> Dict[str, Any]:
        """Query filtered transactions, dynamic Decimal summary across ALL matching rows, and pagination."""
        all_entries_incl = self.agg.active_entries(include_excluded=True)
        possible_dup_ids = self._possible_duplicate_ids(all_entries_incl)

        # Determine latest available month for fallback suggestion when current month is empty
        bounds = self.agg.date_bounds()
        latest_avail = None
        if bounds["max_date"]:
            max_d = date.fromisoformat(bounds["max_date"])
            ms, me = month_bounds(max_d.year, max_d.month)
            latest_avail = {
                "year": max_d.year,
                "month": max_d.month,
                "label": ms.strftime("%b %Y"),
                "start_date": ms.isoformat(),
                "end_date": me.isoformat(),
            }
        ref_year = date.fromisoformat(bounds["max_date"]).year if bounds["max_date"] else self.today.year

        # Parse smart search expression into chips & structured overrides
        user_banks = sorted({c.bank for c in self.agg.cards if c.bank})
        parsed_search = parse_search_expression(
            raw_query=search or "",
            categories_by_name=self.categories_by_name,
            user_banks=user_banks,
            reference_year=ref_year,
            today=self.today,
        )

        # Resolve date window (explicit custom dates or search-parsed month override preset)
        eff_start = start_date or parsed_search["start_date"]
        eff_end = end_date or parsed_search["end_date"]
        eff_preset = "custom" if (eff_start or eff_end) else (preset or "all_time")
        window = self.agg.resolve_window(preset=eff_preset, start_date=eff_start, end_date=eff_end)

        eff_bank = (bank or parsed_search["bank"] or "").strip().lower() or None
        eff_cat_id = category_id if category_id is not None else parsed_search["category_id"]
        eff_min = min_amount if min_amount is not None else parsed_search["min_amount"]
        eff_max = max_amount if max_amount is not None else parsed_search["max_amount"]
        eff_quick = quick_filter if (quick_filter and quick_filter != "all") else (parsed_search["quick_type"] or "all")
        text_q = (parsed_search["text_query"] or "").strip().lower()
        merchant_q = (merchant or "").strip().upper()

        # Filter entries BEFORE quick_filter so quick_filter pill counts stay accurate for current search/date/card
        base_entries: List[Tuple[LedgerEntry, Dict[str, Any]]] = []
        for e in all_entries_incl:
            if not include_excluded and bool(getattr(e.tx, "exclude_from_analysis", False)):
                continue
            if card_id is not None and e.tx.card_id != card_id:
                continue
            if window.start_date and e.tx.date < window.start_date:
                continue
            if window.end_date and e.tx.date > window.end_date:
                continue
            if statement_id is not None and e.tx.statement_id != statement_id:
                continue
            if transaction_type and (e.tx.transaction_type or "").lower() != transaction_type.lower():
                continue

            item = self._serialize_entry(e, possible_dup_ids)

            if eff_bank and eff_bank not in (item["card_bank"] or "").lower() and eff_bank not in (item["card_name"] or "").lower():
                continue
            if eff_cat_id is not None:
                # Match parent category OR any split allocation category
                split_cat_ids = {sp["category_id"] for sp in item["splits"]}
                if item["category_id"] != eff_cat_id and eff_cat_id not in split_cat_ids:
                    continue
            if eff_min is not None and item["amount"] < eff_min:
                continue
            if eff_max is not None and item["amount"] > eff_max:
                continue
            if only_uncategorised and not item["is_uncategorised"]:
                continue
            if only_possible_duplicates and not item["is_possible_duplicate"]:
                continue
            if spending_attribute and item["spending_attribute"] != spending_attribute:
                continue
            if merchant_q and item["merchant_pattern"] != merchant_q and merchant_q not in item["display_merchant"].upper():
                continue
            if text_q:
                hay = " ".join([
                    item["display_merchant"],
                    item["original_description"],
                    item["card_bank"],
                    item["card_name"],
                    item["card_last4"],
                    item["category_name"],
                    f"{item['amount']:.2f}",
                    item["notes"] or "",
                ]).lower()
                if text_q not in hay:
                    continue

            base_entries.append((e, item))

        # Compute quick filter badge counts on the base filtered set
        quick_counts = {
            "all": len(base_entries),
            "purchases": 0,
            "instalments": 0,
            "card_payments": 0,
            "merchant_refunds": 0,
            "bank_fees": 0,
            "needs_review": 0,
        }
        for _, it in base_entries:
            for k in ("purchases", "instalments", "card_payments", "merchant_refunds", "bank_fees", "needs_review"):
                if self._matches_quick_filter(it, k):
                    quick_counts[k] += 1

        # Apply active quick_filter
        matched = [(e, it) for e, it in base_entries if self._matches_quick_filter(it, eff_quick)]

        # Compute Dynamic Financial Summary across ALL matching non-excluded rows (NOT just paginated rows!)
        gross_purchases = ZERO
        merchant_refunds = ZERO
        instalment_charges = ZERO
        interest_and_fees = ZERO
        fee_reversals = ZERO
        card_repayments = ZERO
        excluded_count = 0

        for e, it in matched:
            if it["exclude_from_analysis"]:
                excluded_count += 1
                continue
            if e.kind == "purchase":
                if not e.is_financed_original_excluded:
                    gross_purchases += e.amount
            elif e.kind == "emi_principal":
                instalment_charges += e.amount
            elif e.kind in ("interest", "financing_charge", "bank_fee"):
                interest_and_fees += e.amount
            elif e.kind == "merchant_refund":
                merchant_refunds += e.amount
            elif e.kind == "reversal":
                if e.charge_detail and e.charge_detail.is_reversal:
                    fee_reversals += e.amount
                else:
                    merchant_refunds += e.amount
            elif e.kind == "card_repayment":
                card_repayments += e.amount

        purchases_after_refunds = q2(max(ZERO, gross_purchases - merchant_refunds))
        net_interest_and_fees = q2(max(ZERO, interest_and_fees - fee_reversals))

        # Sort matched list
        if sort_by == "date_asc":
            matched.sort(key=lambda x: (x[0].tx.date, x[0].tx.id))
        elif sort_by == "amount_desc":
            matched.sort(key=lambda x: (x[1]["amount"], x[0].tx.date), reverse=True)
        elif sort_by == "amount_asc":
            matched.sort(key=lambda x: (x[1]["amount"], x[0].tx.date))
        elif sort_by == "merchant_asc":
            matched.sort(key=lambda x: (x[1]["display_merchant"].lower(), x[0].tx.date))
        else:
            # Default: newest first chronologically
            matched.sort(key=lambda x: (x[0].tx.date, x[0].tx.id), reverse=True)

        total_count = len(matched)
        safe_ps = max(10, min(200, int(page_size or 50)))
        safe_page = max(1, int(page or 1))
        total_pages = max(1, (total_count + safe_ps - 1) // safe_ps)
        if safe_page > total_pages:
            safe_page = total_pages
        start_idx = (safe_page - 1) * safe_ps
        page_items = [it for _, it in matched[start_idx:start_idx + safe_ps]]

        matched_dates = [e.tx.date for e, _ in matched]
        actual_start = min(matched_dates).isoformat() if matched_dates else (window.start_date.isoformat() if window.start_date else None)
        actual_end = max(matched_dates).isoformat() if matched_dates else (window.end_date.isoformat() if window.end_date else None)

        return {
            "period": {
                "preset": window.preset,
                "label": window.label,
                "start_date": window.start_date.isoformat() if window.start_date else None,
                "end_date": window.end_date.isoformat() if window.end_date else None,
                "actual_data_start": actual_start,
                "actual_data_end": actual_end,
                "is_partial_period": bool(getattr(window, "is_partial_period", False)),
                "latest_available_month": latest_avail,
            },
            "search": {
                "raw_query": parsed_search["raw_query"],
                "parsed_chips": parsed_search["chips"],
            },
            "quick_counts": quick_counts,
            "summary": {
                "transaction_count": total_count,
                "excluded_from_analysis_count": excluded_count,
                "gross_purchases_aed": money_float(q2(gross_purchases)),
                "merchant_refunds_aed": money_float(q2(merchant_refunds)),
                "purchases_after_refunds_aed": money_float(purchases_after_refunds),
                "instalment_charges_aed": money_float(q2(instalment_charges)),
                "interest_and_fees_aed": money_float(net_interest_and_fees),
                "card_repayments_aed": money_float(q2(card_repayments)),
            },
            "pagination": {
                "page": safe_page,
                "page_size": safe_ps,
                "total_count": total_count,
                "total_pages": total_pages,
            },
            "available_banks": user_banks,
            "transactions": page_items,
        }

    def get_transaction_detail(self, tx_id: int) -> Optional[Dict[str, Any]]:
        """Return full transaction detail with linked refund, verified instalment schedule, splits & audit history."""
        all_entries = self.agg.active_entries(include_excluded=True)
        possible_dup_ids = self._possible_duplicate_ids(all_entries)
        target_entry = next((e for e in all_entries if e.tx.id == tx_id), None)
        if not target_entry:
            return None

        item = self._serialize_entry(target_entry, possible_dup_ids)

        # Find linked refund or reversal (opposite direction, same card & merchant within 45 days)
        linked_refund = None
        for other in all_entries:
            if other.tx.id == tx_id or other.tx.card_id != target_entry.tx.card_id:
                continue
            if abs((other.tx.date - target_entry.tx.date).days) > 45:
                continue
            if (target_entry.tx.transaction_type == "debit" and other.kind in ("merchant_refund", "reversal")) or (
                target_entry.kind in ("merchant_refund", "reversal") and other.tx.transaction_type == "debit"
            ):
                if extract_merchant_pattern(other.tx.description or "") == item["merchant_pattern"] or other.amount == target_entry.amount:
                    linked_refund = {
                        "id": other.tx.id,
                        "date": other.tx.date.isoformat(),
                        "display_merchant": normalize_display_merchant(other.tx.description or ""),
                        "amount_aed": money_float(other.amount),
                        "financial_type_label": FINANCIAL_TYPE_LABELS.get(other.kind, "Credit"),
                    }
                    break

        audit_rows = (
            self.db.query(TransactionAuditLog)
            .filter(
                TransactionAuditLog.user_id == self.user_id,
                TransactionAuditLog.transaction_id == tx_id,
            )
            .order_by(TransactionAuditLog.created_at.desc(), TransactionAuditLog.id.desc())
            .limit(15)
            .all()
        )
        audit_history = []
        for a in audit_rows:
            audit_history.append({
                "id": a.id,
                "action": a.action,
                "batch_id": a.batch_id,
                "previous_state": json.loads(a.previous_state_json) if a.previous_state_json else None,
                "new_state": json.loads(a.new_state_json) if a.new_state_json else None,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            })

        item["linked_refund_or_reversal"] = linked_refund
        item["audit_history"] = audit_history
        return item

    def get_merchant_history(self, merchant_pattern: str) -> Dict[str, Any]:
        """Aggregate complete history for a single normalized merchant (never combining unrelated merchants)."""
        pat = (merchant_pattern or "").strip().upper()
        all_entries = self.agg.active_entries(include_excluded=True)
        possible_dup_ids = self._possible_duplicate_ids(all_entries)

        matched: List[Tuple[LedgerEntry, Dict[str, Any]]] = []
        for e in all_entries:
            it = self._serialize_entry(e, possible_dup_ids)
            if it["merchant_pattern"] == pat:
                matched.append((e, it))

        matched.sort(key=lambda x: (x[0].tx.date, x[0].tx.id), reverse=True)

        gross_spend = ZERO
        refunds_total = ZERO
        purchase_count = 0
        refund_count = 0
        monthly_totals: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        cards_seen: Dict[int, Dict[str, Any]] = {}
        cat_counts: Dict[str, int] = defaultdict(int)

        for e, it in matched:
            if not it["exclude_from_analysis"]:
                ym = e.tx.date.strftime("%Y-%m")
                if e.tx.transaction_type == "credit" and e.kind in ("merchant_refund", "reversal"):
                    refunds_total += e.amount
                    refund_count += 1
                    monthly_totals[ym] -= e.amount
                elif e.kind in ("purchase", "emi_principal", "interest", "financing_charge", "bank_fee"):
                    if not e.is_financed_original_excluded:
                        gross_spend += e.amount
                        purchase_count += 1
                        monthly_totals[ym] += e.amount
            if it["card_id"] not in cards_seen:
                cards_seen[it["card_id"]] = {
                    "card_id": it["card_id"],
                    "card_name": it["card_name"],
                    "card_bank": it["card_bank"],
                    "card_last4": it["card_last4"],
                }
            if it["category_name"] and it["category_name"] != "Uncategorised":
                cat_counts[it["category_name"]] += 1

        net_spend = q2(max(ZERO, gross_spend - refunds_total))
        avg_purchase = q2(gross_spend / Decimal(purchase_count)) if purchase_count > 0 else ZERO
        dates = [e.tx.date for e, _ in matched]

        trend = []
        for ym in sorted(monthly_totals.keys()):
            y_s, m_s = ym.split("-")
            lbl = date(int(y_s), int(m_s), 1).strftime("%b %Y")
            trend.append({
                "month": ym,
                "label": lbl,
                "net_spend_aed": money_float(q2(max(ZERO, monthly_totals[ym]))),
            })

        display_name = matched[0][1]["display_merchant"] if matched else pat.title()
        primary_cat = max(cat_counts.items(), key=lambda kv: kv[1])[0] if cat_counts else "Uncategorised"

        return {
            "merchant_pattern": pat,
            "display_merchant": display_name,
            "primary_category": primary_cat,
            "total_net_expenditure_aed": money_float(net_spend),
            "gross_spend_aed": money_float(q2(gross_spend)),
            "refunds_total_aed": money_float(q2(refunds_total)),
            "purchase_count": purchase_count,
            "refund_count": refund_count,
            "average_purchase_aed": money_float(avg_purchase),
            "first_transaction_date": min(dates).isoformat() if dates else None,
            "latest_transaction_date": max(dates).isoformat() if dates else None,
            "cards_used": list(cards_seen.values()),
            "monthly_trend": trend,
            "transactions": [it for _, it in matched],
        }
