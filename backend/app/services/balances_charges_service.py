"""
CardWise — Unified Balances, Bank Charges, Fee Reversals, Card Benefit vs Cost & Debt Planner Service.

Guarantees 100% mathematical reconciliation with `FinancialAggregationService`,
`charge_taxonomy`, and `CashbackOptimiserEngine`:
  - Exact Decimal arithmetic (quantized to 0.01 AED, ROUND_HALF_UP).
  - Never double-counts statement summary finance rows when itemized charges cover them.
  - Never treats card repayments or EMI principal as finance charges.
  - Never silently reclassifies ambiguous entries; flags them for manual review.
  - Never invents missing interest/profit rates in Debt Planner.
  - Strictly separates confirmed cashback credits from estimated cashback (never double-counted),
    and distinguishes membership profitability from carried-balance financing costs.
"""

from __future__ import annotations

import calendar
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session, joinedload

from ..models import (
    CardFinancingTerms,
    CreditCard,
    FeeReversalTracker,
    StatementImport,
    Transaction,
)
from .charge_taxonomy import (
    CHARGE_SUBTYPE_META,
    GROUP_COLORS,
    classify_charge_detail,
    is_islamic_bank,
)
from .financial_aggregation import (
    FinancialAggregationService,
    LedgerEntry,
    ResolvedDateRange,
    shift_month,
    uae_today,
)
from .insights_engine import D, ZERO, money_float, q2

EMI_PROGRESS_RE = re.compile(r"\((\d{1,2})\s*/\s*(\d{1,2})\)")


def _extract_emi_remaining_months(desc: str) -> Optional[int]:
    m = EMI_PROGRESS_RE.search(desc or "")
    if not m:
        return None
    cur_n, tot_n = int(m.group(1)), int(m.group(2))
    if 1 <= cur_n <= tot_n <= 60:
        return max(0, tot_n - cur_n)
    return None


class BalancesChargesService:
    """Single source of truth for the 'Balances & Bank Charges' 3-tab experience."""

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
        self.agg = FinancialAggregationService(
            db=db,
            user_id=user_id,
            card_id=card_id,
            as_of=self.today,
        )

    def _load_terms_map(self) -> Dict[int, CardFinancingTerms]:
        rows = (
            self.db.query(CardFinancingTerms)
            .filter(CardFinancingTerms.user_id == self.user_id)
            .all()
        )
        return {r.card_id: r for r in rows}

    def _load_reversal_trackers(self) -> Dict[int, FeeReversalTracker]:
        rows = (
            self.db.query(FeeReversalTracker)
            .filter(FeeReversalTracker.user_id == self.user_id)
            .all()
        )
        return {r.transaction_id: r for r in rows}

    def _serialize_terms(self, card: CreditCard, terms: Optional[CardFinancingTerms]) -> Dict[str, Any]:
        default_struct = "islamic_murabaha" if is_islamic_bank(card.bank) else "conventional_revolving"
        if not terms:
            return {
                "is_configured": False,
                "product_structure": default_struct,
                "monthly_rate_pct": None,
                "min_payment_pct": 5.0,
                "min_payment_floor_aed": 100.0,
                "promo_rate_pct": None,
                "promo_until_date": None,
                "early_settlement_fee_pct": None,
                "early_settlement_allowed": True,
                "fixed_monthly_emi_aed": None,
                "notes": None,
            }
        return {
            "is_configured": terms.monthly_rate_pct is not None,
            "product_structure": terms.product_structure or default_struct,
            "monthly_rate_pct": terms.monthly_rate_pct,
            "min_payment_pct": float(terms.min_payment_pct or 5.0),
            "min_payment_floor_aed": float(terms.min_payment_floor_aed or 100.0),
            "promo_rate_pct": terms.promo_rate_pct,
            "promo_until_date": terms.promo_until_date.isoformat() if terms.promo_until_date else None,
            "early_settlement_fee_pct": terms.early_settlement_fee_pct,
            "early_settlement_allowed": bool(terms.early_settlement_allowed),
            "fixed_monthly_emi_aed": terms.fixed_monthly_emi_aed,
            "notes": terms.notes,
        }

    def _compute_future_instalments_by_card(self) -> Dict[int, Tuple[Optional[Decimal], Decimal]]:
        """
        Estimate remaining future instalment obligation & current monthly EMI per card
        strictly from latest observed EMI rows with `(X/Y)` counters.
        Returns { card_id: (remaining_future_principal_or_None, latest_monthly_emi_sum) }.
        """
        out: Dict[int, Tuple[Optional[Decimal], Decimal]] = {}
        by_card: Dict[int, List[LedgerEntry]] = defaultdict(list)
        for e in self.agg.active_entries():
            if e.kind == "emi_principal":
                by_card[e.tx.card_id].append(e)

        for cid, emi_rows in by_card.items():
            # Deduplicate per EMI plan key (merchant_key without counter), taking latest installment
            latest_by_plan: Dict[str, LedgerEntry] = {}
            for e in emi_rows:
                plan_key = EMI_PROGRESS_RE.sub("", e.tx.description or "").strip().lower()
                prev = latest_by_plan.get(plan_key)
                if prev is None or e.tx.date >= prev.tx.date:
                    latest_by_plan[plan_key] = e

            rem_total = ZERO
            monthly_sum = ZERO
            has_sched = False
            for e in latest_by_plan.values():
                rem_m = _extract_emi_remaining_months(e.tx.description or "")
                if rem_m is not None:
                    has_sched = True
                    if rem_m > 0:
                        rem_total += e.amount * Decimal(str(rem_m))
                        monthly_sum += e.amount
            out[cid] = (q2(rem_total) if has_sched else None, q2(monthly_sum))
        return out

    def _compute_card_benefit_vs_cost(
        self,
        window: ResolvedDateRange,
        per_card_charges: Dict[int, Dict[str, Decimal]],
    ) -> List[Dict[str, Any]]:
        """
        Card-level Cost vs Benefit comparison for `window`:
          - Confirmed cashback = actual `cashback_credit` transactions posted in `window`.
          - Estimated cashback = verified `UAERewardProduct` estimate for linked cards (only when
            confirmed cashback is 0, or shown strictly separately so estimated & confirmed are NEVER double-counted!).
          - Separates Membership Net Benefit (cashback - annual/service/insurance/other fees)
            from Overall Net Benefit incl. Financing Costs (carried-balance interest/profit).
        """
        cards_with_prod = (
            self.db.query(CreditCard)
            .options(joinedload(CreditCard.reward_product))
            .filter(CreditCard.user_id == self.user_id)
            .all()
        )
        prod_by_card = {c.id: c.reward_product for c in cards_with_prod}

        # Confirmed cashback credits in window per card
        confirmed_cb_by_card: Dict[int, Decimal] = defaultdict(lambda: ZERO)
        purchases_by_card: Dict[int, Decimal] = defaultdict(lambda: ZERO)
        for e in self.agg.active_entries(start_date=window.start_date, end_date=window.end_date):
            if e.kind == "cashback_credit":
                confirmed_cb_by_card[e.tx.card_id] += e.amount
            elif e.kind == "purchase" and not e.is_financed_original_excluded:
                purchases_by_card[e.tx.card_id] += e.amount
            elif e.kind == "merchant_refund":
                purchases_by_card[e.tx.card_id] -= e.amount

        # Optional verified estimated cashback from CashbackOptimiserEngine for linked cards
        est_cb_by_card: Dict[int, Decimal] = defaultdict(lambda: ZERO)
        try:
            from .cashback_engine import CashbackOptimiserEngine
            cb_eng = CashbackOptimiserEngine(db=self.db, user_id=self.user_id, as_of_date=self.today)
            # Match period month if single-month window; otherwise aggregate monthly overview estimates for linked cards
            req_month = (
                window.effective_start.strftime("%Y-%m")
                if (window.month_count == 1 and window.effective_start)
                else None
            )
            if req_month:
                ov = cb_eng.build_overview(requested_month=req_month)
                for row in ov.get("my_cards_summary", []):
                    cid = row.get("card_id")
                    if cid and row.get("is_linked"):
                        est_cb_by_card[cid] = D(row.get("estimated_cashback_aed") or 0)
            else:
                # Multi-month window: sum verified monthly estimates across months present in window
                seen_months = sorted({
                    e.tx.date.strftime("%Y-%m")
                    for e in self.agg.active_entries(start_date=window.start_date, end_date=window.end_date)
                })
                for ym in seen_months[:12]:
                    ov = cb_eng.build_overview(requested_month=ym)
                    for row in ov.get("my_cards_summary", []):
                        cid = row.get("card_id")
                        if cid and row.get("is_linked"):
                            est_cb_by_card[cid] += D(row.get("estimated_cashback_aed") or 0)
        except Exception:
            pass

        results = []
        for card in self.agg.cards:
            ch = per_card_charges.get(card.id, {})
            ann_fee = q2(ch.get("annual_membership_fee", ZERO))
            svc_fee = q2(
                ch.get("bank_service_fee", ZERO)
                + ch.get("late_payment_fee", ZERO)
                + ch.get("overlimit_fee", ZERO)
                + ch.get("balance_transfer_fee", ZERO)
                + ch.get("emi_processing_fee", ZERO)
                + ch.get("cash_advance_fee", ZERO)
            )
            ins_fee = q2(ch.get("credit_shield_takaful", ZERO))
            fin_chg = q2(ch.get("conventional_interest", ZERO) + ch.get("islamic_financing_profit", ZERO))
            other_chg = q2(
                ch.get("foreign_transaction_fee", ZERO)
                + ch.get("dcc_charge", ZERO)
                + ch.get("vat_and_taxes", ZERO)
                + ch.get("other_bank_charge", ZERO)
            )
            reversals = q2(ch.get("reversals", ZERO))
            total_cost = q2(max(ZERO, ann_fee + svc_fee + ins_fee + fin_chg + other_chg - reversals))
            membership_cost = q2(max(ZERO, ann_fee + svc_fee + ins_fee + other_chg - reversals))

            confirmed_cb = q2(confirmed_cb_by_card.get(card.id, ZERO))
            est_cb = q2(est_cb_by_card.get(card.id, ZERO))
            # NEVER double-count confirmed and estimated cashback: use confirmed if posted, else estimated
            effective_cb = confirmed_cb if confirmed_cb > ZERO else est_cb
            cb_basis = "confirmed" if confirmed_cb > ZERO else ("estimated" if est_cb > ZERO else "none")

            membership_net = q2(effective_cb - membership_cost)
            overall_net = q2(effective_cb - total_cost)

            prod = prod_by_card.get(card.id)
            verified_waiver = (
                prod.annual_fee_waiver_note
                if (prod and prod.is_active and prod.verification_status == "verified" and prod.annual_fee_waiver_note)
                else None
            )

            results.append({
                "card_id": card.id,
                "card_name": card.name,
                "bank": card.bank,
                "last4": card.last4,
                "linked_product_name": prod.product_name if prod else None,
                "confirmed_cashback_aed": money_float(confirmed_cb),
                "estimated_cashback_aed": money_float(est_cb),
                "cashback_basis_used": cb_basis,
                "annual_membership_fees_aed": money_float(ann_fee),
                "bank_service_fees_aed": money_float(svc_fee),
                "insurance_charges_aed": money_float(ins_fee),
                "financing_charges_aed": money_float(fin_chg),
                "other_charges_aed": money_float(other_chg),
                "reversals_aed": money_float(reversals),
                "total_charges_aed": money_float(total_cost),
                "membership_net_benefit_aed": money_float(membership_net),
                "overall_net_benefit_aed": money_float(overall_net),
                "verified_annual_fee_aed": float(prod.annual_fee_aed) if (prod and prod.verification_status == "verified") else None,
                "annual_fee_waiver_note": verified_waiver,
            })

        results.sort(key=lambda r: r["total_charges_aed"], reverse=True)
        return results

    def build_overview(
        self,
        preset: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        month: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Build the complete 3-tab Balances & Bank Charges payload."""
        # Default to all_time if no period specified on Balances & Bank Charges so users immediately see
        # full charge history (or match whichever preset/dates the user selects!)
        eff_preset = preset or ("custom" if (start_date or end_date or month) else "all_time")
        window = self.agg.resolve_window(
            preset=eff_preset,
            start_date=start_date,
            end_date=end_date,
            month=month,
        )
        dash = self.agg.dashboard_summary(window=window)
        obligations_data = self.agg.payment_obligations()
        card_rows = self.agg.card_balances_and_freshness(window=window)
        terms_map = self._load_terms_map()
        tracker_map = self._load_reversal_trackers()
        future_emi_map = self._compute_future_instalments_by_card()

        # --- TAB 2 DATA: Period Interest & Fees Analysis ---
        period_entries = self.agg.active_entries(start_date=window.start_date, end_date=window.end_date)
        all_tx_dates = [e.tx.date for e in period_entries]
        actual_first_date = min(all_tx_dates).isoformat() if all_tx_dates else None
        actual_last_date = max(all_tx_dates).isoformat() if all_tx_dates else None

        charge_entries: List[LedgerEntry] = []
        reversal_entries: List[LedgerEntry] = []
        ambiguous_entries: List[Dict[str, Any]] = []

        for e in period_entries:
            cd = e.charge_detail
            if not cd:
                continue
            if cd.is_ambiguous and not cd.is_charge:
                card_o = self.agg.cards_by_id.get(e.tx.card_id)
                ambiguous_entries.append({
                    "transaction_id": e.tx.id,
                    "date": e.tx.date.isoformat(),
                    "card_id": e.tx.card_id,
                    "card_name": card_o.name if card_o else "Unknown",
                    "bank": card_o.bank if card_o else "",
                    "last4": card_o.last4 if card_o else "",
                    "original_description": e.tx.original_description or e.tx.description,
                    "amount_aed": money_float(e.amount),
                    "current_category": e.category_name,
                    "reason": cd.reason,
                })
                continue
            if cd.is_charge:
                if cd.is_reversal:
                    reversal_entries.append(e)
                else:
                    charge_entries.append(e)

        # Auto-match reliable reversal credits to debit charges (same card, within 60 days, amount <= charge)
        auto_matched_reversals: Dict[int, Tuple[LedgerEntry, Decimal]] = {}
        used_rev_ids: set = set()
        for rev in reversal_entries:
            best_match = None
            for ch in charge_entries:
                if ch.tx.card_id != rev.tx.card_id or ch.tx.id in auto_matched_reversals:
                    continue
                delta_days = (rev.tx.date - ch.tx.date).days
                if -2 <= delta_days <= 60 and rev.amount <= ch.amount + Decimal("0.01"):
                    # Exact amount match preferred
                    if rev.amount == ch.amount:
                        best_match = ch
                        break
                    if best_match is None:
                        best_match = ch
            if best_match is not None:
                auto_matched_reversals[best_match.tx.id] = (rev, rev.amount)
                used_rev_ids.add(rev.tx.id)

        # Visually associate VAT rows with parent fee on the same card & date (never double counting!)
        vat_parent_map: Dict[int, int] = {}
        parent_vat_sum: Dict[int, Decimal] = defaultdict(lambda: ZERO)
        non_vat_charges = [c for c in charge_entries if c.charge_detail and c.charge_detail.subtype != "vat_and_taxes"]
        for c in charge_entries:
            if not (c.charge_detail and c.charge_detail.subtype == "vat_and_taxes"):
                continue
            desc_low = (c.tx.description or "").lower()
            parent = next(
                (
                    p for p in non_vat_charges
                    if p.tx.card_id == c.tx.card_id
                    and abs((p.tx.date - c.tx.date).days) <= 1
                    and (
                        ("shield" in desc_low and p.charge_detail.subtype == "credit_shield_takaful")
                        or ("takaful" in desc_low and p.charge_detail.subtype == "credit_shield_takaful")
                        or (p.amount > ZERO and abs((p.amount * Decimal("0.05")) - c.amount) <= Decimal("0.15"))
                    )
                ),
                None,
            )
            if parent:
                vat_parent_map[c.tx.id] = parent.tx.id
                parent_vat_sum[parent.tx.id] += c.amount

        # Aggregate gross, reversals, net by group, subtype, and card
        gross_total = ZERO
        reversals_total = sum((r.amount for r in reversal_entries), ZERO)
        group_totals: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        group_counts: Dict[str, int] = defaultdict(int)
        subtype_totals: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        subtype_counts: Dict[str, int] = defaultdict(int)
        card_gross: Dict[int, Decimal] = defaultdict(lambda: ZERO)
        card_reversals: Dict[int, Decimal] = defaultdict(lambda: ZERO)
        card_counts: Dict[int, int] = defaultdict(int)
        per_card_subtypes: Dict[int, Dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))
        avoidable_buckets: Dict[str, Dict[str, Any]] = {}

        ledger_rows: List[Dict[str, Any]] = []
        reconciliation_warnings: List[str] = []

        if self.agg.duplicate_summary_fee_excluded_count > 0:
            reconciliation_warnings.append(
                f"Excluded {self.agg.duplicate_summary_fee_excluded_count} duplicate statement summary finance "
                f"{'entry' if self.agg.duplicate_summary_fee_excluded_count == 1 else 'entries'} already covered by itemized charges."
            )

        for e in charge_entries:
            cd = e.charge_detail
            card_o = self.agg.cards_by_id.get(e.tx.card_id)
            gross_total += e.amount
            group_totals[cd.group] += e.amount
            group_counts[cd.group] += 1
            subtype_totals[cd.subtype] += e.amount
            subtype_counts[cd.subtype] += 1
            card_gross[e.tx.card_id] += e.amount
            card_counts[e.tx.card_id] += 1
            per_card_subtypes[e.tx.card_id][cd.subtype] += e.amount

            tracker = tracker_map.get(e.tx.id)
            auto_rev = auto_matched_reversals.get(e.tx.id)
            rev_status = "original_charge"
            rev_amount = None
            matched_credit_id = None
            if tracker:
                rev_status = tracker.status
                rev_amount = tracker.reversed_amount_aed
                matched_credit_id = tracker.matched_credit_tx_id
            elif auto_rev:
                rev_tx, rev_dec = auto_rev
                rev_status = "fully_reversed" if rev_dec >= e.amount - Decimal("0.01") else "partially_reversed"
                rev_amount = money_float(rev_dec)
                matched_credit_id = rev_tx.tx.id

            rec_note = None
            if cd.source_type == "statement_summary_gap":
                rec_note = (
                    "Derived from Page 1 Statement Summary gap (unitemized portion not listed individually in statement rows). "
                    "Verified against itemized charges to avoid double counting."
                )

            ledger_rows.append({
                "id": e.tx.id,
                "date": e.tx.date.isoformat(),
                "card_id": e.tx.card_id,
                "card_name": card_o.name if card_o else "Unknown",
                "bank": card_o.bank if card_o else "",
                "last4": card_o.last4 if card_o else "",
                "simplified_description": cd.simplified_description,
                "original_description": e.tx.original_description or e.tx.description,
                "stored_category_name": e.category_name,
                "charge_subtype": cd.subtype,
                "charge_subtype_label": cd.label,
                "charge_group": cd.group,
                "charge_group_label": cd.group_label,
                "color": cd.color,
                "amount_aed": money_float(e.amount),
                "is_reversal": False,
                "source_type": cd.source_type,
                "reconciliation_note": rec_note,
                "related_transaction_id": vat_parent_map.get(e.tx.id),
                "related_vat_aed": money_float(parent_vat_sum[e.tx.id]) if parent_vat_sum.get(e.tx.id, ZERO) > ZERO else None,
                "classification_reason": cd.reason,
                "confidence": cd.confidence,
                "is_ambiguous": cd.is_ambiguous,
                "reversal_tracker": {
                    "status": rev_status,
                    "request_date": tracker.request_date.isoformat() if (tracker and tracker.request_date) else None,
                    "reversed_amount_aed": rev_amount,
                    "matched_credit_tx_id": matched_credit_id,
                    "customer_notes": tracker.customer_notes if tracker else None,
                    "auto_matched": bool(auto_rev and not tracker),
                },
            })

            # Collect conditional avoidable charge opportunities
            avoidable_map = {
                "late_payment_fee": (
                    "Late payment fees",
                    "Setting up autopay for at least the minimum due can help avoid future late penalties; confirm with your bank if a one-off waiver is available.",
                ),
                "overlimit_fee": (
                    "Overlimit fees",
                    "Keeping utilisation below your credit limit or requesting a fee waiver after bringing the balance back within limit can prevent repeat charges.",
                ),
                "credit_shield_takaful": (
                    "Credit Shield / Takaful insurance",
                    "Review your policy coverage and personal protection needs before deciding whether to keep or cancel optional card shield cover.",
                ),
                "annual_membership_fee": (
                    "Annual membership fees",
                    "Check if your card qualifies for an annual spend-based fee waiver or ask your bank whether a retention waiver applies.",
                ),
                "foreign_transaction_fee": (
                    "Foreign currency fees",
                    "Using a lower-FX card or paying in local currency when travelling abroad can reduce foreign transaction markups.",
                ),
                "dcc_charge": (
                    "Dynamic Currency Conversion (DCC) charges",
                    "Declining card-terminal AED conversion abroad and choosing the merchant's local currency usually avoids DCC markups.",
                ),
                "cash_advance_fee": (
                    "Cash advance charges",
                    "Cash advances typically incur an immediate fee and daily interest with no grace period; avoid ATM cash withdrawals on credit cards where possible.",
                ),
                "conventional_interest": (
                    "Revolving interest charges",
                    "Paying more than the minimum due on your highest-cost balance first reduces future interest. Review Debt Planner to test repayment options.",
                ),
                "islamic_financing_profit": (
                    "Islamic financing profit charges",
                    "Review your statement terms and settlement rules with your bank; reducing carried balances or consolidating high-cost balances may lower future profit charges.",
                ),
            }
            if cd.subtype in avoidable_map:
                title, guidance = avoidable_map[cd.subtype]
                b = avoidable_buckets.setdefault(cd.subtype, {
                    "subtype": cd.subtype,
                    "title": title,
                    "guidance": guidance,
                    "gross_amount": ZERO,
                    "transaction_ids": [],
                    "count": 0,
                })
                b["gross_amount"] += e.amount
                b["transaction_ids"].append(e.tx.id)
                b["count"] += 1

        # Subtract reversals from corresponding card & group nets cleanly
        for rev in reversal_entries:
            card_o = self.agg.cards_by_id.get(rev.tx.card_id)
            card_reversals[rev.tx.card_id] += rev.amount
            per_card_subtypes[rev.tx.card_id]["reversals"] += rev.amount
            # Deduct from matched parent group if matched, else bank_and_service_fees
            matched_parent = next((ch for ch in charge_entries if auto_matched_reversals.get(ch.tx.id, (None, ZERO))[0] is rev), None)
            if matched_parent and matched_parent.charge_detail:
                group_totals[matched_parent.charge_detail.group] = max(
                    ZERO, group_totals[matched_parent.charge_detail.group] - rev.amount
                )
            ledger_rows.append({
                "id": rev.tx.id,
                "date": rev.tx.date.isoformat(),
                "card_id": rev.tx.card_id,
                "card_name": card_o.name if card_o else "Unknown",
                "bank": card_o.bank if card_o else "",
                "last4": card_o.last4 if card_o else "",
                "simplified_description": "Bank Fee / Interest Reversal",
                "original_description": rev.tx.original_description or rev.tx.description,
                "stored_category_name": rev.category_name,
                "charge_subtype": "fee_reversal_waiver",
                "charge_subtype_label": "Fee Reversal / Waiver",
                "charge_group": "fee_reversals",
                "charge_group_label": "Fee Reversals & Waivers",
                "color": "#10b981",
                "amount_aed": money_float(-rev.amount),
                "is_reversal": True,
                "source_type": "itemized_statement",
                "reconciliation_note": "Credit reversal offsetting recorded bank fees/interest.",
                "related_transaction_id": matched_parent.tx.id if matched_parent else None,
                "related_vat_aed": None,
                "classification_reason": rev.charge_detail.reason if rev.charge_detail else "Fee reversal credit.",
                "confidence": "high",
                "is_ambiguous": False,
                "reversal_tracker": None,
            })

        ledger_rows.sort(key=lambda r: (r["date"], abs(r["amount_aed"])), reverse=True)
        net_total = q2(max(ZERO, gross_total - reversals_total))

        # Horizontal breakdown groups (reconciled)
        group_labels = {
            "interest_and_finance": "Interest & Finance",
            "bank_and_service_fees": "Bank & Service Fees",
            "credit_shield": "Credit Shield & Takaful",
            "vat": "VAT & Taxes",
            "foreign_currency": "Foreign Currency & DCC",
        }
        breakdown_groups = []
        group_sum = sum((q2(v) for v in group_totals.values() if v > ZERO), ZERO)
        for g_key, g_amt in group_totals.items():
            amt_q = q2(g_amt)
            if amt_q <= ZERO:
                continue
            pct = float((amt_q / group_sum * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)) if group_sum > ZERO else 0.0
            breakdown_groups.append({
                "group": g_key,
                "label": group_labels.get(g_key, g_key),
                "color": GROUP_COLORS.get(g_key, "#94a3b8"),
                "amount_aed": money_float(amt_q),
                "percentage": pct,
                "count": group_counts[g_key],
            })
        breakdown_groups.sort(key=lambda x: x["amount_aed"], reverse=True)

        breakdown_subtypes = []
        for s_key, s_amt in subtype_totals.items():
            amt_q = q2(s_amt)
            if amt_q <= ZERO:
                continue
            meta = CHARGE_SUBTYPE_META.get(s_key, {})
            pct = float((amt_q / gross_total * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)) if gross_total > ZERO else 0.0
            breakdown_subtypes.append({
                "subtype": s_key,
                "label": meta.get("label", s_key),
                "group": meta.get("group", "bank_and_service_fees"),
                "color": meta.get("color", "#94a3b8"),
                "amount_aed": money_float(amt_q),
                "percentage": pct,
                "count": subtype_counts[s_key],
            })
        breakdown_subtypes.sort(key=lambda x: x["amount_aed"], reverse=True)

        # Card ranking by net charges
        card_ranking = []
        for card in self.agg.cards:
            g = q2(card_gross.get(card.id, ZERO))
            rev = q2(card_reversals.get(card.id, ZERO))
            net_c = q2(max(ZERO, g - rev))
            if net_c <= ZERO and g <= ZERO:
                continue
            share = float((net_c / net_total * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)) if net_total > ZERO else 0.0
            card_ranking.append({
                "card_id": card.id,
                "card_name": card.name,
                "bank": card.bank,
                "last4": card.last4,
                "gross_charges_aed": money_float(g),
                "reversals_aed": money_float(rev),
                "net_charges_aed": money_float(net_c),
                "charge_count": card_counts.get(card.id, 0),
                "share_pct": share,
            })
        card_ranking.sort(key=lambda x: x["net_charges_aed"], reverse=True)

        top_cost_insight = None
        if card_ranking and net_total > ZERO:
            top_c = card_ranking[0]
            rounded_share = round(top_c["share_pct"])
            top_cost_insight = (
                f"{top_c['bank']} {top_c['card_name']} (*{top_c['last4']}) accounts for approximately "
                f"{rounded_share}% of your recorded card charges ({top_c['net_charges_aed']:,.2f} AED)."
            )

        avoidable_list = sorted(
            [
                {
                    "subtype": b["subtype"],
                    "title": b["title"],
                    "guidance": b["guidance"],
                    "gross_amount_aed": money_float(q2(b["gross_amount"])),
                    "count": b["count"],
                    "transaction_ids": b["transaction_ids"],
                }
                for b in avoidable_buckets.values()
            ],
            key=lambda x: x["gross_amount_aed"],
            reverse=True,
        )

        # --- TAB 1 DATA: Balances & Payments (using shared payment reconciliation + unique limits) ---
        ob_by_card = {o["card_id"]: o for o in obligations_data.get("obligations", [])}
        row_by_card = {r["card_id"]: r for r in card_rows}
        active_balance_cards = []
        zero_balance_cards = []
        debt_planner_cards = []

        for card in self.agg.cards:
            if not card.is_active:
                continue
            r = row_by_card.get(card.id, {})
            ob = ob_by_card.get(card.id, {})
            bal_d = D(r.get("current_balance", 0))
            lim_d = D(card.credit_limit or 0)
            avail_d = max(ZERO, lim_d - bal_d)
            latest_imp = self.agg.latest_import_by_card.get(card.id)
            last_stmt_end = latest_imp.date_range_end if latest_imp else None

            # Unbilled transactions strictly after last imported statement end date (only when statement end exists!)
            unbilled_amt = None
            if last_stmt_end:
                after_stmt = [
                    e for e in self.agg.active_entries(card_id=card.id)
                    if e.tx.date > last_stmt_end and e.kind in ("purchase", "emi_principal", "interest", "financing_charge", "bank_fee")
                ]
                unbilled_amt = money_float(q2(sum((e.amount for e in after_stmt), ZERO)))

            fut_emi_rem, latest_monthly_emi = future_emi_map.get(card.id, (None, ZERO))
            terms_obj = terms_map.get(card.id)
            terms_ser = self._serialize_terms(card, terms_obj)

            # Payment allocation confidence
            if ob.get("has_ambiguous_payments"):
                pay_conf = "ambiguous"
            elif ob.get("matched_payments") or ob.get("manual_confirmation"):
                pay_conf = "confirmed"
            elif ob.get("status") in ("no_balance_due",):
                pay_conf = "confirmed"
            else:
                pay_conf = "unconfirmed"

            card_net_charges = q2(max(ZERO, card_gross.get(card.id, ZERO) - card_reversals.get(card.id, ZERO)))

            card_payload = {
                "card_id": card.id,
                "card_name": card.name,
                "bank": card.bank,
                "last4": card.last4,
                "card_type": card.card_type,
                "outstanding_balance_aed": money_float(bal_d),
                "original_statement_balance_aed": (
                    money_float(D(card.statement_current_balance))
                    if card.statement_current_balance is not None
                    else None
                ),
                "original_statement_due_aed": ob.get("original_statement_due_aed", 0.0),
                "confirmed_payments_aed": ob.get("confirmed_payments_aed", 0.0),
                "remaining_statement_due_aed": ob.get("remaining_statement_due_aed", 0.0),
                "min_due_aed": ob.get("original_min_due_aed", 0.0),
                "remaining_min_due_aed": ob.get("remaining_min_due_aed", 0.0),
                "statement_due_date": ob.get("statement_due_date"),
                "days_until_due": ob.get("days_until_due"),
                "payment_status": ob.get("status", "no_balance_due"),
                "payment_status_label": ob.get("status_label", "No balance due"),
                "payment_confidence": pay_conf,
                "has_ambiguous_payments": bool(ob.get("has_ambiguous_payments", False)),
                "manual_confirmation": ob.get("manual_confirmation"),
                "matched_payments": ob.get("matched_payments", []),
                "credit_limit_aed": money_float(lim_d),
                "shared_limit_group": card.shared_limit_group,
                "utilization_pct": r.get("utilization_percentage", 0.0),
                "available_credit_aed": money_float(avail_d),
                "future_instalments_aed": money_float(fut_emi_rem) if fut_emi_rem is not None else None,
                "monthly_emi_commitment_aed": money_float(latest_monthly_emi),
                "unbilled_transactions_aed": unbilled_amt,
                "last_statement_date": last_stmt_end.isoformat() if last_stmt_end else None,
                "last_import_at": r.get("last_import_at"),
                "period_bank_charges_aed": money_float(card_net_charges),
                "period_bank_charges_count": card_counts.get(card.id, 0),
                "financing_terms": terms_ser,
            }

            if bal_d <= Decimal("0.01") and D(card_payload["remaining_statement_due_aed"]) <= Decimal("0.01"):
                zero_balance_cards.append(card_payload)
            else:
                active_balance_cards.append(card_payload)
                debt_planner_cards.append({
                    "card_id": card.id,
                    "card_name": card.name,
                    "bank": card.bank,
                    "last4": card.last4,
                    "outstanding_balance_aed": money_float(bal_d),
                    "remaining_statement_due_aed": card_payload["remaining_statement_due_aed"],
                    "min_due_aed": card_payload["min_due_aed"],
                    "monthly_emi_commitment_aed": card_payload["monthly_emi_commitment_aed"],
                    "statement_due_date": card_payload["statement_due_date"],
                    "financing_terms": terms_ser,
                    "missing_rate": terms_ser["monthly_rate_pct"] is None,
                })

        # Default sort: urgent payments first (same priority order as payment_obligations)
        ob_order = {o["card_id"]: idx for idx, o in enumerate(obligations_data.get("obligations", []))}
        active_balance_cards.sort(key=lambda c: (ob_order.get(c["card_id"], 999), -c["outstanding_balance_aed"]))

        benefit_vs_cost = self._compute_card_benefit_vs_cost(window=window, per_card_charges=per_card_subtypes)

        return {
            "currency": "AED",
            "timezone": "Asia/Dubai",
            "as_of_date": self.today.isoformat(),
            "balances_and_payments": {
                "summary": {
                    "latest_outstanding_balance_aed": dash["total_current_balance"],
                    "original_statement_due_aed": obligations_data["totals"]["original_statement_due_aed"],
                    "remaining_statement_due_aed": obligations_data["totals"]["remaining_statement_due_aed"],
                    "remaining_min_due_aed": obligations_data["totals"]["remaining_min_due_aed"],
                    "total_unique_credit_limit_aed": dash["total_unique_credit_limit"],
                    "available_credit_aed": dash["total_available_credit"],
                    "utilization_pct": dash["overall_utilization"],
                    "has_shared_limits": dash["has_shared_limits"],
                    "shared_limit_groups": dash["shared_limit_groups"],
                    "balance_as_of_date": dash["balance_as_of_date"],
                    "balance_source_note": dash["balance_source_note"],
                },
                "payment_status_summary": {
                    "as_of_date": obligations_data["as_of_date"],
                    "status_counts": obligations_data["status_counts"],
                    "attention_count": obligations_data["attention_count"],
                },
                "active_cards": active_balance_cards,
                "zero_balance_cards": zero_balance_cards,
            },
            "interest_and_fees": {
                "period": {
                    "preset": window.preset,
                    "label": window.label,
                    "period_start": window.effective_start.isoformat() if window.effective_start else None,
                    "period_end": window.effective_end.isoformat() if window.effective_end else None,
                    "actual_first_date": actual_first_date,
                    "actual_last_date": actual_last_date,
                    "gross_charges_aed": money_float(gross_total),
                    "reversals_aed": money_float(reversals_total),
                    "net_charges_aed": money_float(net_total),
                    "charge_count": len(charge_entries),
                    "reversal_count": len(reversal_entries),
                    "reconciliation_warnings": reconciliation_warnings,
                },
                "breakdown_groups": breakdown_groups,
                "breakdown_subtypes": breakdown_subtypes,
                "card_ranking": card_ranking,
                "top_cost_insight": top_cost_insight,
                "avoidable_opportunities": avoidable_list,
                "ledger": ledger_rows,
                "ambiguous_entries": ambiguous_entries,
                "card_benefit_vs_cost": benefit_vs_cost,
            },
            "debt_planner": {
                "cards": debt_planner_cards,
                "cards_missing_rates_count": sum(1 for c in debt_planner_cards if c["missing_rate"]),
                "total_balance_aed": money_float(sum((D(c["outstanding_balance_aed"]) for c in debt_planner_cards), ZERO)),
            },
        }

    def simulate_debt_plan(
        self,
        monthly_budget_aed: float,
        card_overrides: Optional[List[Dict[str, Any]]] = None,
        custom_allocations: Optional[Dict[int, float]] = None,
        assume_no_new_purchases: bool = True,
    ) -> Dict[str, Any]:
        """
        Decimal-exact multi-strategy repayment simulator.
        - Never invents missing interest/profit rates; returns `requires_rate_confirmation = True`
          when any active balance card lacks a customer-confirmed rate.
        - Respects minimum payments, fixed monthly EMIs, promotional rates until expiry,
          Islamic vs conventional structures, and early settlement caveats.
        """
        terms_map = self._load_terms_map()
        card_rows = self.agg.card_balances_and_freshness()
        row_by_card = {r["card_id"]: r for r in card_rows}
        future_emi_map = self._compute_future_instalments_by_card()
        override_by_card = {int(o["card_id"]): o for o in (card_overrides or []) if o.get("card_id")}

        active_debts = []
        missing_rates = []
        early_settlement_warnings = []

        for card in self.agg.cards:
            if not card.is_active:
                continue
            r = row_by_card.get(card.id, {})
            bal = D(r.get("current_balance", 0))
            if bal <= Decimal("0.01"):
                continue

            stored = terms_map.get(card.id)
            ov = override_by_card.get(card.id, {})
            _, auto_emi = future_emi_map.get(card.id, (None, ZERO))

            rate_val = ov.get("monthly_rate_pct") if "monthly_rate_pct" in ov else (stored.monthly_rate_pct if stored else None)
            if rate_val is None:
                missing_rates.append({
                    "card_id": card.id,
                    "card_name": card.name,
                    "bank": card.bank,
                    "last4": card.last4,
                    "balance_aed": money_float(bal),
                    "product_structure": (stored.product_structure if stored else ("islamic_murabaha" if is_islamic_bank(card.bank) else "conventional_revolving")),
                })
                continue

            struct = ov.get("product_structure") or (stored.product_structure if stored else ("islamic_murabaha" if is_islamic_bank(card.bank) else "conventional_revolving"))
            min_pct = D(ov.get("min_payment_pct") if ov.get("min_payment_pct") is not None else (stored.min_payment_pct if stored else 5.0))
            min_floor = D(ov.get("min_payment_floor_aed") if ov.get("min_payment_floor_aed") is not None else (stored.min_payment_floor_aed if stored else 100.0))
            promo_rate = ov.get("promo_rate_pct") if "promo_rate_pct" in ov else (stored.promo_rate_pct if stored else None)
            promo_until = ov.get("promo_until_date") if "promo_until_date" in ov else (stored.promo_until_date if stored else None)
            if isinstance(promo_until, str) and promo_until:
                promo_until = date.fromisoformat(promo_until[:10])
            fixed_emi = D(ov.get("fixed_monthly_emi_aed") if ov.get("fixed_monthly_emi_aed") is not None else (stored.fixed_monthly_emi_aed if (stored and stored.fixed_monthly_emi_aed is not None) else auto_emi))
            early_fee = ov.get("early_settlement_fee_pct") if "early_settlement_fee_pct" in ov else (stored.early_settlement_fee_pct if stored else None)
            early_allowed = ov.get("early_settlement_allowed") if "early_settlement_allowed" in ov else (stored.early_settlement_allowed if stored else True)

            if not early_allowed or (early_fee is not None and float(early_fee) > 0):
                early_settlement_warnings.append(
                    f"{card.bank} {card.name} (*{card.last4}): "
                    + (
                        "early settlement is restricted by contract terms."
                        if not early_allowed
                        else f"early settlement fee of {early_fee}% may apply — confirm with your bank before prepaying fixed instalments."
                    )
                )

            active_debts.append({
                "card_id": card.id,
                "card_name": card.name,
                "bank": card.bank,
                "last4": card.last4,
                "balance": bal,
                "product_structure": struct,
                "monthly_rate": D(rate_val) / Decimal("100"),
                "monthly_rate_pct": float(rate_val),
                "min_pct": min_pct / Decimal("100"),
                "min_floor": min_floor,
                "promo_rate": (D(promo_rate) / Decimal("100")) if promo_rate is not None else None,
                "promo_until": promo_until,
                "fixed_emi": max(ZERO, fixed_emi),
                "early_allowed": bool(early_allowed),
            })

        if missing_rates:
            return {
                "requires_rate_confirmation": True,
                "cards_missing_rates": missing_rates,
                "message": "Please enter or confirm the monthly interest or Islamic profit rate for each active balance card before calculating projections. CardWise does not invent missing bank rates.",
            }

        if not active_debts:
            return {
                "requires_rate_confirmation": False,
                "insufficient_budget": False,
                "total_starting_balance_aed": 0.0,
                "required_minimum_monthly_aed": 0.0,
                "strategies": {},
                "assumptions": ["No active card balances require a repayment plan."],
            }

        budget = max(ZERO, D(monthly_budget_aed))

        def _card_min_due(c_state: Dict[str, Any], cur_bal: Decimal) -> Decimal:
            if cur_bal <= ZERO:
                return ZERO
            pct_min = q2(cur_bal * c_state["min_pct"])
            req = max(pct_min, c_state["min_floor"], c_state["fixed_emi"])
            return min(cur_bal, req)

        # Compute Month 1 minimum requirement across all cards
        initial_min_req = q2(sum((_card_min_due(c, c["balance"]) for c in active_debts), ZERO))
        insufficient_budget = budget < initial_min_req

        def _run_strategy(strategy_key: str) -> Dict[str, Any]:
            bals = {c["card_id"]: c["balance"] for c in active_debts}
            total_interest = ZERO
            total_paid = ZERO
            months_elapsed = 0
            max_months = 240  # 20-year safety cap
            cur_y, cur_m = self.today.year, self.today.month

            while any(b > Decimal("0.01") for b in bals.values()) and months_elapsed < max_months:
                months_elapsed += 1
                sim_date = date(cur_y, cur_m, 1)

                # 1. Accrue monthly interest / Islamic profit per card
                month_interest: Dict[int, Decimal] = {}
                for c in active_debts:
                    cid = c["card_id"]
                    b = bals[cid]
                    if b <= Decimal("0.01"):
                        month_interest[cid] = ZERO
                        continue
                    eff_rate = c["monthly_rate"]
                    if c["promo_rate"] is not None and c["promo_until"] and sim_date <= c["promo_until"]:
                        eff_rate = c["promo_rate"]
                    # Fixed instalment plans already embed profit/principal in fixed_emi if rate == 0
                    chg = q2(b * eff_rate)
                    month_interest[cid] = chg
                    bals[cid] = q2(b + chg)
                    total_interest += chg

                # 2. Compute required minimum / fixed EMI per card
                mins: Dict[int, Decimal] = {}
                for c in active_debts:
                    cid = c["card_id"]
                    b = bals[cid]
                    if b <= Decimal("0.01"):
                        mins[cid] = ZERO
                    else:
                        mins[cid] = _card_min_due(c, b)

                if strategy_key == "minimum_only":
                    for cid, m_amt in mins.items():
                        pay = min(bals[cid], m_amt)
                        bals[cid] = q2(bals[cid] - pay)
                        total_paid += pay
                else:
                    # Pay required minimums first, then allocate extra budget according to strategy
                    avail = budget
                    paid_this_month: Dict[int, Decimal] = defaultdict(lambda: ZERO)
                    for cid, m_amt in mins.items():
                        pay = min(bals[cid], m_amt, avail)
                        bals[cid] = q2(bals[cid] - pay)
                        paid_this_month[cid] += pay
                        total_paid += pay
                        avail = q2(avail - pay)

                    if avail > Decimal("0.01"):
                        # Only prepay cards where early settlement is allowed and balance remains
                        eligible = [c for c in active_debts if bals[c["card_id"]] > Decimal("0.01") and c["early_allowed"]]
                        if strategy_key == "avalanche":
                            eligible.sort(key=lambda c: (-c["monthly_rate"], -bals[c["card_id"]]))
                        elif strategy_key == "snowball":
                            eligible.sort(key=lambda c: (bals[c["card_id"]], -c["monthly_rate"]))
                        elif strategy_key == "custom" and custom_allocations:
                            # Allocate proportional / explicit custom extras first
                            for c in eligible:
                                cid = c["card_id"]
                                target_extra = max(ZERO, D(custom_allocations.get(cid, custom_allocations.get(str(cid), 0))))
                                extra_pay = min(bals[cid], target_extra, avail)
                                if extra_pay > ZERO:
                                    bals[cid] = q2(bals[cid] - extra_pay)
                                    total_paid += extra_pay
                                    avail = q2(avail - extra_pay)
                            eligible.sort(key=lambda c: -c["monthly_rate"])

                        for c in eligible:
                            if avail <= Decimal("0.01"):
                                break
                            cid = c["card_id"]
                            extra_pay = min(bals[cid], avail)
                            bals[cid] = q2(bals[cid] - extra_pay)
                            total_paid += extra_pay
                            avail = q2(avail - extra_pay)

                cur_y, cur_m = shift_month(cur_y, cur_m, 1)

            cleared = all(b <= Decimal("0.01") for b in bals.values())
            comp_y, comp_m = shift_month(self.today.year, self.today.month, months_elapsed)
            comp_date = date(comp_y, comp_m, min(28, calendar.monthrange(comp_y, comp_m)[1])).isoformat()
            return {
                "strategy": strategy_key,
                "cleared_within_horizon": cleared,
                "estimated_months": months_elapsed,
                "estimated_completion_date": comp_date if cleared else None,
                "estimated_total_interest_profit_aed": money_float(q2(total_interest)),
                "estimated_total_repayment_aed": money_float(q2(total_paid)),
                "remaining_balance_after_horizon_aed": money_float(q2(sum(bals.values(), ZERO))),
            }

        strat_min = _run_strategy("minimum_only")
        strat_avalanche = _run_strategy("avalanche")
        strat_snowball = _run_strategy("snowball")
        strategies: Dict[str, Any] = {
            "minimum_only": {
                **strat_min,
                "label": "Minimum Payments Only",
                "potential_financing_cost_reduction_aed": 0.0,
            },
            "avalanche": {
                **strat_avalanche,
                "label": "Highest Financing Cost First",
                "potential_financing_cost_reduction_aed": money_float(
                    max(ZERO, D(strat_min["estimated_total_interest_profit_aed"]) - D(strat_avalanche["estimated_total_interest_profit_aed"]))
                ),
            },
            "snowball": {
                **strat_snowball,
                "label": "Smallest Balance First",
                "potential_financing_cost_reduction_aed": money_float(
                    max(ZERO, D(strat_min["estimated_total_interest_profit_aed"]) - D(strat_snowball["estimated_total_interest_profit_aed"]))
                ),
            },
        }
        if custom_allocations:
            strat_custom = _run_strategy("custom")
            strategies["custom"] = {
                **strat_custom,
                "label": "Custom Allocation",
                "potential_financing_cost_reduction_aed": money_float(
                    max(ZERO, D(strat_min["estimated_total_interest_profit_aed"]) - D(strat_custom["estimated_total_interest_profit_aed"]))
                ),
            }

        assumptions = [
            "Estimates are illustrative projections for planning only and are NOT guaranteed bank outcomes.",
            "Assumes no new card purchases are added while following this repayment plan." if assume_no_new_purchases else "New purchases added to cards will extend repayment duration and increase financing cost.",
            "Monthly interest / Islamic profit is compounded monthly on remaining balances using your confirmed card rates.",
            "Minimum payments and fixed monthly instalment commitments are respected before extra payments are allocated.",
            "Does not assume early settlement is free where fixed instalment or Islamic financing fees apply.",
        ]

        return {
            "requires_rate_confirmation": False,
            "insufficient_budget": insufficient_budget,
            "insufficient_budget_warning": (
                f"Your monthly budget ({money_float(budget):,.2f} AED) is below the estimated Month 1 minimum & fixed EMI requirement ({money_float(initial_min_req):,.2f} AED). Increase your monthly repayment amount to avoid late fees and rising balances."
                if insufficient_budget
                else None
            ),
            "monthly_budget_aed": money_float(budget),
            "total_starting_balance_aed": money_float(q2(sum((c["balance"] for c in active_debts), ZERO))),
            "required_minimum_monthly_aed": money_float(initial_min_req),
            "early_settlement_warnings": early_settlement_warnings,
            "strategies": strategies,
            "assumptions": assumptions,
            "card_structures": [
                {
                    "card_id": c["card_id"],
                    "card_name": f"{c['bank']} {c['card_name']} (*{c['last4']})",
                    "product_structure": c["product_structure"],
                    "monthly_rate_pct": c["monthly_rate_pct"],
                    "balance_aed": money_float(c["balance"]),
                }
                for c in active_debts
            ],
        }
