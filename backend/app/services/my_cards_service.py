"""
CardWise — My Cards Digital Wallet, Statement Coverage Matrix, Card Details & Simulators Service.

Single source of truth for the redesigned 'My Cards' page:
  - Reuses `FinancialAggregationService`, `BalancesChargesService`, and `CashbackOptimiserEngine`.
  - Distinguishes confirmed zero balances, manually entered balances, statement-confirmed balances,
    and unknown / unimported balances (NEVER auto-displaying AED 0.00 for unknown balances!).
  - Prioritises verified statement-extracted cycle & payment dates over generic calendar defaults;
    handles varying month lengths, leap years, and year boundaries cleanly.
  - Deduplicates shared credit facilities & supplementary cards across portfolio totals.
  - Generates a 6-month or 12-month Statement Coverage Calendar Matrix.
  - Provides read-only Repayment Utilisation Simulation and Purchase Timing estimation.
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session, joinedload

from ..models import (
    CreditCard,
    PendingStatement,
    StatementImport,
    Transaction,
)
from .balances_charges_service import BalancesChargesService
from .financial_aggregation import (
    FinancialAggregationService,
    month_bounds,
    shift_month,
    uae_today,
)
from .insights_engine import D, ZERO, money_float, q2


def _add_one_month_safe(d: date) -> date:
    """Add 1 calendar month safely handling 28/29/30/31 month lengths, leap years & Dec->Jan."""
    ny, nm = shift_month(d.year, d.month, 1)
    max_day = calendar.monthrange(ny, nm)[1]
    return date(ny, nm, min(d.day, max_day))


def _next_date_on_day_after(day_of_month: int, ref: date) -> date:
    """Return the earliest calendar date >= ref matching day_of_month (clamped to month length)."""
    d_clamped = max(1, min(31, int(day_of_month)))
    cand = date(ref.year, ref.month, min(d_clamped, calendar.monthrange(ref.year, ref.month)[1]))
    if cand < ref:
        ny, nm = shift_month(ref.year, ref.month, 1)
        cand = date(ny, nm, min(d_clamped, calendar.monthrange(ny, nm)[1]))
    return cand


def _standardised_card_title(card: CreditCard) -> Tuple[str, Optional[str]]:
    """
    Build consistent customer-facing card title + optional secondary nickname:
      Example: ('HSBC Live+ ending 4392', 'My Dining Card')
    """
    bank = (card.bank or "").strip()
    official = (card.official_product_name or "").strip()
    nick = (card.name or "").strip()
    primary_label = official or nick or "Credit Card"
    title = f"{bank} {primary_label}".strip() if bank and bank.lower() not in primary_label.lower() else primary_label
    secondary_nick = nick if (official and nick and nick.lower() != official.lower()) else None
    return title, secondary_nick


class MyCardsService:
    """Unified digital wallet & portfolio intelligence service for My Cards."""

    def __init__(self, db: Session, user_id: int, as_of: Optional[date] = None):
        self.db = db
        self.user_id = user_id
        self.today = as_of or uae_today()
        self.agg = FinancialAggregationService(db=db, user_id=user_id, as_of=self.today)
        self.bal_svc = BalancesChargesService(db=db, user_id=user_id, as_of=self.today)

    def _effective_status(self, card: CreditCard) -> str:
        st = (getattr(card, "card_status", None) or "").strip().lower()
        if st in ("active", "archived", "closed"):
            return st
        return "active" if card.is_active else "archived"

    def _facility_key(
        self,
        card: CreditCard,
        cards_by_id: Dict[int, CreditCard],
        primary_ids_with_supp: Optional[set] = None,
    ) -> Optional[str]:
        """Return shared facility identifier if card shares a facility or is supplementary."""
        if card.is_supplementary and card.primary_card_id and card.primary_card_id in cards_by_id:
            primary = cards_by_id[card.primary_card_id]
            if primary.shared_limit_group and primary.shared_limit_group.strip():
                return f"group:{primary.shared_limit_group.strip().lower()}"
            return f"primary:{primary.id}"
        if card.shared_limit_group and card.shared_limit_group.strip():
            return f"group:{card.shared_limit_group.strip().lower()}"
        if primary_ids_with_supp and card.id in primary_ids_with_supp:
            return f"primary:{card.id}"
        return None

    def _card_dates_and_cycle(
        self,
        card: CreditCard,
        latest_imp: Optional[StatementImport],
    ) -> Dict[str, Any]:
        """Compute verified vs estimated statement & payment dates without generic 1st-of-month assumptions."""
        p_start = card.statement_period_start or (latest_imp.date_range_start if latest_imp else None)
        p_end = card.statement_period_end or (latest_imp.date_range_end if latest_imp else None)
        issue_date = card.statement_issue_date or p_end
        due_date = card.statement_due_date

        cycle_verified = bool(getattr(card, "billing_cycle_day_verified", False) or p_end is not None)
        verified_cycle_day = p_end.day if p_end else (card.billing_cycle_day if cycle_verified else None)

        # Next expected statement date (handles leap years & month ends cleanly)
        expected_next_stmt = None
        if p_end:
            cand = _add_one_month_safe(p_end)
            while cand < self.today:
                cand = _add_one_month_safe(cand)
            expected_next_stmt = cand
        elif verified_cycle_day:
            expected_next_stmt = _next_date_on_day_after(verified_cycle_day, self.today)

        # Next expected payment due date
        expected_next_due = None
        due_is_estimated = False
        if due_date:
            if due_date >= self.today:
                expected_next_due = due_date
            else:
                cand = _add_one_month_safe(due_date)
                while cand < self.today:
                    cand = _add_one_month_safe(cand)
                expected_next_due = cand
                due_is_estimated = True
        elif card.payment_due_day:
            expected_next_due = _next_date_on_day_after(card.payment_due_day, self.today)
            due_is_estimated = True

        return {
            "statement_period_start": p_start.isoformat() if p_start else None,
            "statement_period_end": p_end.isoformat() if p_end else None,
            "statement_issue_date": issue_date.isoformat() if issue_date else None,
            "statement_issue_is_estimated": bool(issue_date and not card.statement_issue_date),
            "payment_due_date": due_date.isoformat() if due_date else None,
            "expected_next_statement_date": expected_next_stmt.isoformat() if expected_next_stmt else None,
            "expected_next_statement_is_estimated": True,
            "expected_next_payment_date": expected_next_due.isoformat() if expected_next_due else None,
            "expected_next_payment_is_estimated": due_is_estimated,
            "billing_cycle_day": verified_cycle_day,
            "billing_cycle_verified": cycle_verified,
        }

    def build_coverage_matrix(
        self,
        all_cards: List[CreditCard],
        imports_by_card: Dict[int, List[StatementImport]],
        pending_by_card: Dict[int, List[PendingStatement]],
        months: int = 6,
    ) -> Dict[str, Any]:
        """
        Build a compact Statement Coverage Calendar Matrix (rows = cards, columns = last 6 or 12 months).
        States: imported_complete | partial | missing | not_yet_expected | not_applicable | needs_review.
        """
        n_m = 12 if int(months or 6) >= 12 else 6
        sy, sm = shift_month(self.today.year, self.today.month, -(n_m - 1))
        col_months: List[Tuple[int, int, str, str]] = []
        cy, cm = sy, sm
        for _ in range(n_m):
            ms, _ = month_bounds(cy, cm)
            col_months.append((cy, cm, f"{cy:04d}-{cm:02d}", ms.strftime("%b %Y")))
            cy, cm = shift_month(cy, cm, 1)

        rows = []
        for card in all_cards:
            c_status = self._effective_status(card)
            c_imps = imports_by_card.get(card.id, [])
            c_pends = pending_by_card.get(card.id, [])
            c_entries = self.agg.active_entries(card_id=card.id)
            title, _ = _standardised_card_title(card)
            created_d = card.created_at.date() if card.created_at else date(2020, 1, 1)

            cells = []
            for y, m, ym_key, ym_lbl in col_months:
                ms, me = month_bounds(y, m)
                # Not applicable if card was opened strictly after this month (and has no historical imports in it)
                has_imp_in_m = any(
                    (imp.date_range_start and imp.date_range_end and imp.date_range_start <= me and imp.date_range_end >= ms)
                    for imp in c_imps
                )
                txs_in_m = [e for e in c_entries if ms <= e.tx.date <= me]
                has_pending_in_m = any(
                    (p.created_at and p.created_at.year == y and p.created_at.month == m)
                    for p in c_pends
                )

                if c_status == "closed" and not has_imp_in_m and not txs_in_m and ms > (
                    max((i.date_range_end for i in c_imps if i.date_range_end), default=created_d)
                ):
                    state = "not_applicable"
                elif created_d > me and not has_imp_in_m and not txs_in_m:
                    state = "not_applicable"
                elif has_pending_in_m and not has_imp_in_m:
                    state = "needs_review"
                elif has_imp_in_m:
                    # Check if the overlapping import spans at least 20 days of the month or ends within 6 days of month end
                    ov_imps = [
                        imp for imp in c_imps
                        if imp.date_range_start and imp.date_range_end and imp.date_range_start <= me and imp.date_range_end >= ms
                    ]
                    best_span = max(
                        ((min(imp.date_range_end, me) - max(imp.date_range_start, ms)).days + 1 for imp in ov_imps),
                        default=0,
                    )
                    state = "imported_complete" if best_span >= 15 else "partial"
                elif len(txs_in_m) > 0:
                    state = "partial"
                elif y == self.today.year and m == self.today.month:
                    # Current incomplete month — statement usually not issued yet!
                    state = "not_yet_expected"
                else:
                    state = "missing" if c_status == "active" else "not_applicable"

                cells.append({
                    "month_key": ym_key,
                    "month_label": ym_lbl,
                    "state": state,
                })

            rows.append({
                "card_id": card.id,
                "card_title": title,
                "last4": card.last4,
                "card_status": c_status,
                "cells": cells,
            })

        return {
            "months": n_m,
            "columns": [{"key": k, "label": lbl} for _, _, k, lbl in col_months],
            "rows": rows,
        }

    def build_portfolio(self, coverage_months: int = 6) -> Dict[str, Any]:
        """Build complete My Cards portfolio payload + Statement Coverage Matrix."""
        all_cards = (
            self.db.query(CreditCard)
            .options(joinedload(CreditCard.reward_product))
            .filter(CreditCard.user_id == self.user_id)
            .order_by(CreditCard.id.asc())
            .all()
        )
        cards_by_id = {c.id: c for c in all_cards}

        all_imports = (
            self.db.query(StatementImport)
            .filter(StatementImport.user_id == self.user_id)
            .order_by(StatementImport.import_timestamp.desc())
            .all()
        )
        imports_by_card: Dict[int, List[StatementImport]] = defaultdict(list)
        for imp in all_imports:
            imports_by_card[imp.card_id].append(imp)

        all_pending = (
            self.db.query(PendingStatement)
            .filter(PendingStatement.user_id == self.user_id, PendingStatement.status == "pending")
            .all()
        )
        pending_by_card: Dict[int, List[PendingStatement]] = defaultdict(list)
        for p in all_pending:
            if p.card_id:
                pending_by_card[p.card_id].append(p)

        obligations_data = self.agg.payment_obligations()
        ob_by_card = {o["card_id"]: o for o in obligations_data.get("obligations", [])}
        fin_overview = self.bal_svc.build_overview(preset="all_time")
        charges_by_card = {
            r["card_id"]: r["net_charges_aed"]
            for r in fin_overview.get("interest_and_fees", {}).get("card_ranking", [])
        }
        this_month_win = self.agg.resolve_window(preset="this_month")

        # Existing shared facility names for dropdown reuse in Add/Edit Card modal
        shared_facility_names = sorted({
            c.shared_limit_group.strip()
            for c in all_cards
            if c.shared_limit_group and c.shared_limit_group.strip()
        })
        primary_ids_with_supp = {
            c.primary_card_id
            for c in all_cards
            if c.is_supplementary and c.primary_card_id and c.primary_card_id in cards_by_id
        }

        # First pass: compute per-card balance states & facility rollups
        facility_limit: Dict[str, Decimal] = {}
        facility_balance: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        facility_members: Dict[str, List[int]] = defaultdict(list)
        facility_labels: Dict[str, str] = {}

        card_items: List[Dict[str, Any]] = []
        active_cards_count = 0
        archived_cards_count = 0
        known_bal_active_count = 0
        unknown_bal_active_count = 0
        total_known_balance = ZERO
        ungrouped_active_limit = ZERO
        active_facility_keys: set = set()
        latest_balance_dates: List[str] = []

        for card in all_cards:
            c_status = self._effective_status(card)
            c_imps = imports_by_card.get(card.id, [])
            latest_imp = c_imps[0] if c_imps else None
            c_entries = self.agg.active_entries(card_id=card.id)
            tx_count = len(c_entries)
            dates_info = self._card_dates_and_cycle(card, latest_imp)
            title, nickname = _standardised_card_title(card)
            lim_d = D(card.credit_limit or 0)

            # Determine explicit balance_state & known balance (NEVER invent AED 0.00 for unknown cards!)
            raw_src = (getattr(card, "balance_source", None) or "").strip().lower()
            if card.statement_current_balance is not None:
                bal_d = max(ZERO, D(card.statement_current_balance))
                balance_known = True
                if raw_src == "manual" and not c_imps:
                    balance_state = "manual_entry"
                    balance_state_label = "Manually entered"
                else:
                    balance_state = "confirmed_zero" if bal_d <= Decimal("0.01") else "statement_confirmed"
                    balance_state_label = "Confirmed zero balance" if bal_d <= Decimal("0.01") else "Statement balance"
            elif card.statement_total_due is not None:
                bal_d = max(ZERO, D(card.statement_total_due))
                balance_known = True
                balance_state = "manual_entry" if (raw_src == "manual" and not c_imps) else ("confirmed_zero" if bal_d <= Decimal("0.01") else "statement_confirmed")
                balance_state_label = "Manually entered" if balance_state == "manual_entry" else "Statement balance"
            elif tx_count > 0:
                life_agg = self.agg.aggregate_window(card_id=card.id)
                bal_d = max(ZERO, D(life_agg["net_card_activity"]))
                balance_known = True
                balance_state = "ledger_estimated"
                balance_state_label = "Estimated from transactions"
            else:
                bal_d = None
                balance_known = False
                balance_state = "unknown_no_statement"
                balance_state_label = "Awaiting first statement"

            # Determine spending_state + Latest Statement Spending vs Current Month Spending
            cur_m_entries = self.agg.active_entries(
                start_date=this_month_win.start_date,
                end_date=this_month_win.end_date,
                card_id=card.id,
            )
            has_cur_m_imp = any(
                imp.date_range_end and imp.date_range_end >= this_month_win.start_date
                for imp in c_imps
            )
            cur_m_agg = self.agg.aggregate_window(
                start_date=this_month_win.start_date,
                end_date=this_month_win.end_date,
                card_id=card.id,
            )
            latest_stmt_spend = None
            latest_stmt_period_label = None
            if latest_imp and latest_imp.date_range_start and latest_imp.date_range_end:
                ls_agg = self.agg.aggregate_window(
                    start_date=latest_imp.date_range_start,
                    end_date=latest_imp.date_range_end,
                    card_id=card.id,
                )
                latest_stmt_spend = ls_agg["total_period_expenditure"]
                latest_stmt_period_label = (
                    f"{latest_imp.date_range_start.strftime('%d %b')} – {latest_imp.date_range_end.strftime('%d %b %Y')}"
                )
            elif tx_count > 0:
                last_d = max(e.tx.date for e in c_entries)
                ms, me = month_bounds(last_d.year, last_d.month)
                ls_agg = self.agg.aggregate_window(start_date=ms, end_date=me, card_id=card.id)
                latest_stmt_spend = ls_agg["total_period_expenditure"]
                latest_stmt_period_label = ms.strftime("%b %Y")

            if not c_imps and tx_count == 0:
                spending_state = "no_statement_imported"
                spending_state_label = "No statement imported"
                spend_this_month = None
            elif has_cur_m_imp or len(cur_m_entries) > 0:
                spend_this_month = cur_m_agg["total_period_expenditure"]
                if spend_this_month == 0 and has_cur_m_imp:
                    spending_state = "confirmed_zero"
                    spending_state_label = "Confirmed zero spending"
                else:
                    spending_state = "complete_coverage" if has_cur_m_imp else "partial_coverage"
                    spending_state_label = "Complete coverage" if has_cur_m_imp else "Partial coverage"
            else:
                spending_state = "awaiting_statement"
                spending_state_label = "Awaiting current statement"
                spend_this_month = None

            # Payment status from shared payment reconciliation engine (override only when balance is unknown!)
            ob = ob_by_card.get(card.id)
            if not balance_known:
                pay_status = "awaiting_statement"
                pay_status_label = "Awaiting statement"
                orig_due = None
                rem_due = None
                min_due = None
                rem_min_due = None
                confirmed_pmt = 0.0
                manual_conf = None
                days_until_due = None
            elif ob:
                pay_status = ob["status"]
                pay_status_label = ob["status_label"]
                orig_due = ob["original_statement_due_aed"]
                rem_due = ob["remaining_statement_due_aed"]
                min_due = ob["original_min_due_aed"]
                rem_min_due = ob["remaining_min_due_aed"]
                confirmed_pmt = ob["confirmed_payments_aed"]
                manual_conf = ob["manual_confirmation"]
                days_until_due = ob["days_until_due"]
            else:
                # Archived/closed card with a balance or zero balance
                orig_due = float(card.statement_total_due) if card.statement_total_due is not None else (money_float(bal_d) if bal_d is not None else 0.0)
                rem_due = orig_due
                min_due = float(card.statement_min_due or 0.0)
                rem_min_due = min_due
                confirmed_pmt = 0.0
                manual_conf = None
                days_until_due = (card.statement_due_date - self.today).days if card.statement_due_date else None
                pay_status = "no_balance_due" if rem_due <= 0.01 else "past_due_unconfirmed"
                pay_status_label = "No payment due" if rem_due <= 0.01 else "Payment confirmation required"

            # Available credit & utilisation (unknown when balance is unknown!)
            if balance_known and bal_d is not None:
                calc_avail = max(ZERO, lim_d - bal_d)
                avail_d = D(card.bank_available_credit) if card.bank_available_credit is not None else calc_avail
                avail_diff_note = None
                if card.bank_available_credit is not None and abs(avail_d - calc_avail) >= Decimal("1.00"):
                    avail_diff_note = (
                        f"Bank-reported available credit ({money_float(avail_d):,.2f} AED) differs from "
                        f"limit minus statement balance ({money_float(calc_avail):,.2f} AED) due to pending holds, "
                        f"blocked amounts, or unbilled instalments."
                    )
                util_pct = (
                    float((bal_d / lim_d * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
                    if lim_d > ZERO
                    else 0.0
                )
            else:
                avail_d = None
                avail_diff_note = None
                util_pct = None

            # Track active portfolio metrics & shared facilities
            fkey = self._facility_key(card, cards_by_id, primary_ids_with_supp)
            if c_status == "active":
                active_cards_count += 1
                if balance_known and bal_d is not None:
                    known_bal_active_count += 1
                    # Avoid double-counting supplementary balance if primary card already includes full statement balance
                    if not card.is_supplementary:
                        total_known_balance += bal_d
                else:
                    unknown_bal_active_count += 1

                if fkey:
                    active_facility_keys.add(fkey)
                    facility_limit[fkey] = max(facility_limit.get(fkey, ZERO), lim_d)
                    if balance_known and bal_d is not None and not card.is_supplementary:
                        facility_balance[fkey] += bal_d
                    facility_members[fkey].append(card.id)
                    if card.shared_limit_group and card.shared_limit_group.strip():
                        facility_labels[fkey] = card.shared_limit_group.strip()
                    elif card.is_supplementary and card.primary_card_id in cards_by_id:
                        facility_labels[fkey] = f"Shared with {cards_by_id[card.primary_card_id].name}"
                    else:
                        facility_labels[fkey] = f"Shared with {card.name}"
                elif not card.is_supplementary:
                    ungrouped_active_limit += lim_d

                if latest_imp and latest_imp.import_timestamp:
                    latest_balance_dates.append(latest_imp.import_timestamp.date().isoformat())
                elif card.balance_updated_at:
                    latest_balance_dates.append(card.balance_updated_at.date().isoformat())
            else:
                archived_cards_count += 1

            bal_as_of = (
                latest_imp.import_timestamp.date().isoformat()
                if (latest_imp and latest_imp.import_timestamp)
                else (card.balance_updated_at.date().isoformat() if card.balance_updated_at else None)
            )

            prod = card.reward_product
            card_items.append({
                "id": card.id,
                "display_title": title,
                "nickname": nickname,
                "name": card.name,
                "bank": card.bank,
                "official_product_name": card.official_product_name,
                "cardholder_display_name": card.cardholder_display_name,
                "last4": card.last4,
                "card_type": card.card_type,
                "color": card.color,
                "card_status": c_status,
                "is_active": c_status == "active",
                "is_supplementary": bool(card.is_supplementary),
                "primary_card_id": card.primary_card_id,
                "credit_facility_type": "shared" if fkey else "individual",
                "shared_limit_group": card.shared_limit_group,
                "facility_key": fkey,
                "credit_limit_aed": money_float(lim_d),
                "balance_known": balance_known,
                "balance_state": balance_state,
                "balance_state_label": balance_state_label,
                "balance_source": card.balance_source or ("statement" if c_imps else ("unknown" if not balance_known else "manual")),
                "balance_as_of_date": bal_as_of,
                "outstanding_balance_aed": money_float(bal_d) if bal_d is not None else None,
                "available_credit_aed": money_float(avail_d) if avail_d is not None else None,
                "bank_available_credit_aed": card.bank_available_credit,
                "available_credit_diff_note": avail_diff_note,
                "utilization_pct": util_pct,
                "spending_state": spending_state,
                "spending_state_label": spending_state_label,
                "spend_this_month_aed": spend_this_month,
                "latest_statement_spending_aed": latest_stmt_spend,
                "latest_statement_period_label": latest_stmt_period_label,
                "original_statement_due_aed": orig_due,
                "remaining_statement_due_aed": rem_due,
                "min_due_aed": min_due,
                "remaining_min_due_aed": rem_min_due,
                "confirmed_payments_aed": confirmed_pmt,
                "payment_status": pay_status,
                "payment_status_label": pay_status_label,
                "days_until_due": days_until_due,
                "manual_confirmation": manual_conf,
                "dates": dates_info,
                "finance_charges_aed": charges_by_card.get(card.id, 0.0),
                "transaction_count": tx_count,
                "statement_count": len(c_imps),
                "last_import_at": latest_imp.import_timestamp.isoformat() if (latest_imp and latest_imp.import_timestamp) else None,
                "has_saved_password": bool(card.statement_password),
                "reward_product_id": card.reward_product_id,
                "linked_product_name": prod.product_name if prod else None,
                "annual_fee_renewal_date": card.annual_fee_renewal_date.isoformat() if card.annual_fee_renewal_date else None,
            })

        # Second pass: align shared-facility / supplementary available credit with the true shared facility pool
        for ci in card_items:
            fk = ci.get("facility_key")
            if fk and len(facility_members.get(fk, [])) > 1 and ci["balance_known"]:
                fac_lim = facility_limit.get(fk, ZERO)
                fac_bal = facility_balance.get(fk, ZERO)
                fac_avail = max(ZERO, fac_lim - fac_bal)
                ci["facility_limit_aed"] = money_float(fac_lim)
                ci["facility_balance_aed"] = money_float(fac_bal)
                ci["facility_label"] = facility_labels.get(fk)
                if ci.get("bank_available_credit_aed") is None:
                    ci["available_credit_aed"] = money_float(fac_avail)
                if ci["is_supplementary"] and fac_lim > ZERO:
                    ci["utilization_pct"] = float(
                        (fac_bal / fac_lim * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
                    )

        # Compute unique portfolio credit limit (excluding unknown-balance cards from misleading utilisation)
        total_unique_limit = q2(
            ungrouped_active_limit + sum((facility_limit[k] for k in active_facility_keys), ZERO)
        )
        # Also compute limit across active cards WITH known balances so unknown-balance cards don't distort utilisation
        known_limit = ZERO
        counted_fkeys: set = set()
        for ci in card_items:
            if not ci["is_active"] or not ci["balance_known"] or ci["is_supplementary"]:
                continue
            fk = ci["facility_key"]
            if fk:
                if fk not in counted_fkeys:
                    counted_fkeys.add(fk)
                    known_limit += facility_limit.get(fk, ZERO)
            else:
                known_limit += D(ci["credit_limit_aed"])

        avail_credit = q2(max(ZERO, total_unique_limit - total_known_balance))
        known_avail_credit = q2(max(ZERO, known_limit - total_known_balance))
        util_base = known_limit if unknown_bal_active_count > 0 else total_unique_limit
        portfolio_util = (
            float((total_known_balance / util_base * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
            if util_base > ZERO
            else 0.0
        )

        incomplete_note = None
        if unknown_bal_active_count > 0:
            incomplete_note = (
                f"Incomplete portfolio coverage: {unknown_bal_active_count} active "
                f"{'card has' if unknown_bal_active_count == 1 else 'cards have'} "
                f"no statement imported yet. Unknown balances are never treated as AED 0.00; utilisation is "
                f"calculated across the {known_bal_active_count} active cards with known balances."
            )

        coverage_matrix = self.build_coverage_matrix(
            all_cards=all_cards,
            imports_by_card=imports_by_card,
            pending_by_card=pending_by_card,
            months=coverage_months,
        )

        return {
            "as_of_date": self.today.isoformat(),
            "summary": {
                "total_cards_count": len(all_cards),
                "active_cards_count": active_cards_count,
                "archived_cards_count": archived_cards_count,
                "cards_with_known_balance_count": known_bal_active_count,
                "cards_with_unknown_balance_count": unknown_bal_active_count,
                "total_outstanding_balance_aed": money_float(q2(total_known_balance)),
                "total_unique_credit_limit_aed": money_float(total_unique_limit),
                "known_balance_credit_limit_aed": money_float(q2(known_limit)),
                "available_credit_aed": money_float(known_avail_credit if unknown_bal_active_count > 0 else avail_credit),
                "overall_utilization_pct": portfolio_util,
                "has_shared_limits": len(active_facility_keys) > 0,
                "shared_facility_names": shared_facility_names,
                "balance_as_of_date": max(latest_balance_dates) if latest_balance_dates else None,
                "balance_source_note": "Based on last imported statements (not a live bank balance)",
                "incomplete_portfolio_coverage": unknown_bal_active_count > 0,
                "incomplete_coverage_note": incomplete_note,
            },
            "cards": card_items,
            "coverage_matrix": coverage_matrix,
        }

    def get_card_details(self, card_id: int) -> Optional[Dict[str, Any]]:
        """Build 5-tab Card Details view payload (Overview, Transactions, Statements, Benefits, Settings)."""
        portfolio = self.build_portfolio(coverage_months=6)
        card_item = next((c for c in portfolio["cards"] if c["id"] == card_id), None)
        if not card_item:
            return None

        card = (
            self.db.query(CreditCard)
            .options(joinedload(CreditCard.reward_product))
            .filter(CreditCard.id == card_id, CreditCard.user_id == self.user_id)
            .first()
        )
        if not card:
            return None

        # Statements history
        imps = (
            self.db.query(StatementImport)
            .filter(StatementImport.user_id == self.user_id, StatementImport.card_id == card_id)
            .order_by(StatementImport.import_timestamp.desc())
            .all()
        )
        statements_out = [
            {
                "id": imp.id,
                "filename": imp.filename,
                "file_format": imp.file_format,
                "statement_period_start": imp.date_range_start.isoformat() if imp.date_range_start else None,
                "statement_period_end": imp.date_range_end.isoformat() if imp.date_range_end else None,
                "import_date": imp.import_timestamp.isoformat() if imp.import_timestamp else None,
                "imported_count": imp.imported_count,
                "skipped_duplicates": imp.skipped_duplicates,
                "total_debits_aed": round(float(imp.total_debits or 0), 2),
                "total_credits_aed": round(float(imp.total_credits or 0), 2),
                "coverage_status": (
                    "complete"
                    if (imp.date_range_start and imp.date_range_end and (imp.date_range_end - imp.date_range_start).days >= 15)
                    else "partial"
                ),
            }
            for imp in imps
        ]

        # Active instalments on this card
        emi_rows = [e for e in self.agg.active_entries(card_id=card_id) if e.kind == "emi_principal"]
        latest_emi_month = max((e.tx.date.strftime("%Y-%m") for e in emi_rows), default=None)
        current_emis = [
            {
                "id": e.tx.id,
                "date": e.tx.date.isoformat(),
                "description": e.tx.description,
                "amount_aed": money_float(e.amount),
            }
            for e in emi_rows
            if latest_emi_month and e.tx.date.strftime("%Y-%m") == latest_emi_month
        ]

        # Benefits integrated with verified Cashback Optimiser
        benefits_out: Dict[str, Any] = {
            "is_linked": False,
            "product_name": None,
            "verification_status": None,
            "annual_fee_aed": None,
            "annual_fee_waiver_note": None,
            "annual_fee_renewal_date": card.annual_fee_renewal_date.isoformat() if card.annual_fee_renewal_date else None,
            "min_monthly_spend_aed": None,
            "monthly_cashback_cap_aed": None,
            "category_rates": [],
            "official_source_url": None,
            "last_verified_date": None,
            "current_month_spend_aed": None,
            "remaining_cashback_cap_aed": None,
        }
        prod = card.reward_product
        if prod and prod.is_active and prod.verification_status == "verified":
            benefits_out.update({
                "is_linked": True,
                "product_name": prod.product_name,
                "verification_status": prod.verification_status,
                "annual_fee_aed": float(prod.annual_fee_aed or 0),
                "annual_fee_waiver_note": prod.annual_fee_waiver_note,
                "min_monthly_spend_aed": float(prod.min_monthly_spend_aed or 0),
                "monthly_cashback_cap_aed": float(prod.monthly_cashback_cap_aed) if prod.monthly_cashback_cap_aed is not None else None,
                "official_source_url": prod.official_source_url,
                "last_verified_date": prod.last_verified_date.isoformat() if prod.last_verified_date else None,
                "category_rates": [
                    {
                        "category_name": r.category_name,
                        "rate_pct": float(r.rate_pct),
                        "monthly_cap_aed": float(r.monthly_cap_aed) if r.monthly_cap_aed is not None else None,
                        "spend_scope": r.spend_scope,
                    }
                    for r in (prod.category_rules or [])
                ],
            })
            try:
                from .cashback_engine import CashbackOptimiserEngine
                cb = CashbackOptimiserEngine(db=self.db, user_id=self.user_id, as_of_date=self.today)
                ov = cb.build_overview()
                row = next((r for r in ov.get("my_cards_summary", []) if r.get("card_id") == card_id), None)
                if row:
                    benefits_out["current_month_spend_aed"] = row.get("eligible_spend_aed")
                    benefits_out["remaining_cashback_cap_aed"] = row.get("remaining_total_cap_aed")
            except Exception:
                pass

        return {
            "card": card_item,
            "statements": statements_out,
            "current_instalments": current_emis,
            "benefits": benefits_out,
            "purchase_timing": self.estimate_purchase_timing(card_id=card_id),
            "deletion_impact": {
                "transaction_count": card_item["transaction_count"],
                "statement_count": card_item["statement_count"],
                "warning": (
                    f"Permanently deleting this card will remove {card_item['transaction_count']} transactions "
                    f"and {card_item['statement_count']} imported statements from Dashboard, Analytics, and Savings & Insights. "
                    f"Use Archive instead if you want to preserve historical records."
                ),
            },
        }

    def simulate_repayment_utilization(self, card_id: int, payment_amount_aed: float) -> Optional[Dict[str, Any]]:
        """
        Read-only Repayment Utilisation Simulator (NEVER modifies database records).
        Computes current vs estimated balance, available credit, and utilisation after a hypothetical payment.
        """
        portfolio = self.build_portfolio(coverage_months=6)
        card_item = next((c for c in portfolio["cards"] if c["id"] == card_id), None)
        if not card_item:
            return None

        pay_d = max(ZERO, D(payment_amount_aed))
        lim_d = D(card_item["credit_limit_aed"])

        if not card_item["balance_known"] or card_item["outstanding_balance_aed"] is None:
            return {
                "is_simulation": True,
                "disclaimer": "Simulation only — does not modify actual financial records.",
                "balance_known": False,
                "message": "Import a statement or enter a current balance before simulating repayment impact.",
            }

        cur_bal = D(card_item["outstanding_balance_aed"])
        new_bal = q2(max(ZERO, cur_bal - pay_d))
        cur_avail = q2(max(ZERO, lim_d - cur_bal))
        new_avail = q2(max(ZERO, lim_d - new_bal))
        cur_util = float((cur_bal / lim_d * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)) if lim_d > ZERO else 0.0
        new_util = float((new_bal / lim_d * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)) if lim_d > ZERO else 0.0

        # Portfolio-wide simulated impact too
        port_bal = D(portfolio["summary"]["total_outstanding_balance_aed"])
        port_lim = D(portfolio["summary"]["known_balance_credit_limit_aed"] or portfolio["summary"]["total_unique_credit_limit_aed"])
        port_new_bal = q2(max(ZERO, port_bal - min(cur_bal, pay_d)))
        port_cur_util = portfolio["summary"]["overall_utilization_pct"]
        port_new_util = float((port_new_bal / port_lim * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)) if port_lim > ZERO else 0.0

        return {
            "is_simulation": True,
            "disclaimer": "Simulation only — does not modify actual balances, statements, or transactions.",
            "balance_known": True,
            "payment_amount_aed": money_float(pay_d),
            "current_outstanding_balance_aed": money_float(cur_bal),
            "estimated_balance_after_payment_aed": money_float(new_bal),
            "current_available_credit_aed": money_float(cur_avail),
            "estimated_available_credit_after_payment_aed": money_float(new_avail),
            "current_utilization_pct": cur_util,
            "estimated_utilization_after_payment_pct": new_util,
            "portfolio_current_utilization_pct": port_cur_util,
            "portfolio_estimated_utilization_after_payment_pct": port_new_util,
        }

    def estimate_purchase_timing(self, card_id: int, purchase_date: Optional[date] = None) -> Optional[Dict[str, Any]]:
        """
        Estimate statement closing date & expected payment due date for a hypothetical new purchase.
        Requires verified statement cycle dates; discloses posting delay & NEVER guarantees interest-free period.
        """
        card = (
            self.db.query(CreditCard)
            .filter(CreditCard.id == card_id, CreditCard.user_id == self.user_id)
            .first()
        )
        if not card:
            return None
        latest_imp = (
            self.db.query(StatementImport)
            .filter(StatementImport.user_id == self.user_id, StatementImport.card_id == card_id)
            .order_by(StatementImport.import_timestamp.desc())
            .first()
        )
        dates_info = self._card_dates_and_cycle(card, latest_imp)
        if not dates_info["billing_cycle_verified"] or not dates_info["billing_cycle_day"]:
            return {
                "available": False,
                "reason": "Import at least one statement so CardWise can verify this card's statement closing date.",
            }

        p_date = purchase_date or self.today
        # Assume up to 2 business days posting uncertainty
        cycle_day = int(dates_info["billing_cycle_day"])
        stmt_close = _next_date_on_day_after(cycle_day, p_date)
        posting_near_cutoff = (stmt_close - p_date).days <= 2

        # Determine grace gap from verified statement_period_end & payment_due_date if both exist, else 25 days
        grace_days = 25
        if dates_info["statement_period_end"] and dates_info["payment_due_date"]:
            pe = date.fromisoformat(dates_info["statement_period_end"])
            pd = date.fromisoformat(dates_info["payment_due_date"])
            diff = (pd - pe).days
            if 10 <= diff <= 40:
                grace_days = diff
        est_due = stmt_close + timedelta(days=grace_days)

        return {
            "available": True,
            "purchase_date": p_date.isoformat(),
            "estimated_statement_date": stmt_close.isoformat(),
            "estimated_payment_due_date": est_due.isoformat(),
            "posting_cutoff_warning": (
                "This purchase is within 2 days of your statement closing date. Merchant posting delays (1–3 business days) may place it on the following statement cycle."
                if posting_near_cutoff
                else "Merchant posting typically takes 1–3 business days, which can shift purchases made near your statement cut-off."
            ),
            "interest_free_disclaimer": (
                "Estimated dates are for planning only and do NOT guarantee an interest-free period. "
                "Grace periods typically apply only when your previous statement was paid in full and exclude cash advances or certain transactions."
            ),
        }
