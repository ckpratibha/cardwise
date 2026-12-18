"""
CardWise Analytics & Trends Service.

Built strictly on top of the shared `FinancialAggregationService` so every single
figure reconciles 100% with Dashboard, Transactions, Savings & Insights, Balances &
Bank Charges, and Cashback Optimiser.
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from ..categorization.engine import (
    BALANCE_TRANSFER_REGEX,
    INSTALLMENT_REGEX,
    NON_INSTALLMENT_TRANSFER_REGEX,
    normalize_display_merchant,
)
from ..models import StatementImport
from .financial_aggregation import (
    FINANCIAL_METRIC_DEFINITIONS,
    FinancialAggregationService,
    ResolvedDateRange,
    month_bounds,
    shift_month,
)
from .insights_engine import D, ZERO, money_float, pct_change, q2


def _safe_delta(current: Decimal, previous: Decimal) -> Dict[str, Any]:
    diff = q2(current - previous)
    if previous <= ZERO and current > ZERO:
        return {
            "aed_diff": money_float(diff),
            "pct_change": None,
            "change_label": "New Spending",
            "direction": "new",
        }
    if previous <= ZERO and current <= ZERO:
        return {
            "aed_diff": 0.0,
            "pct_change": 0.0,
            "change_label": "No change",
            "direction": "flat",
        }
    pct = pct_change(current, previous)
    if pct is None:
        return {
            "aed_diff": money_float(diff),
            "pct_change": None,
            "change_label": "Not comparable",
            "direction": "flat",
        }
    sign = "+" if pct > 0 else ""
    return {
        "aed_diff": money_float(diff),
        "pct_change": pct,
        "change_label": f"{sign}{pct:.1f}%",
        "direction": "up" if diff > ZERO else ("down" if diff < ZERO else "flat"),
    }


class AnalyticsTrendsService:
    """High-level Analytics & Trends orchestrator backed by FinancialAggregationService."""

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
        self.agg = FinancialAggregationService(db=db, user_id=user_id, card_id=card_id, as_of=as_of)

    def _has_any_statements_or_txs(self) -> bool:
        if len(self.agg.entries) > 0:
            return True
        q = self.db.query(StatementImport).filter(StatementImport.user_id == self.user_id)
        if self.card_id:
            q = q.filter(StatementImport.card_id == self.card_id)
        return q.count() > 0

    def _build_insights(
        self,
        window: ResolvedDateRange,
        cur_agg: Dict[str, Any],
        prev_agg: Optional[Dict[str, Any]],
        coverage: Dict[str, Any],
        month_cov: Dict[str, Any],
        purchase_cats: List[Dict[str, Any]],
        merchants: List[Dict[str, Any]],
        uncat_info: Dict[str, Any],
        comparison_suppressed: bool,
    ) -> List[Dict[str, Any]]:
        """
        Generate at most 3 concise, verified spending insights from actual recorded data.
        Rules:
          - Never fabricate savings or explanations.
          - Never make unqualified % comparisons across incomplete/inconsistent statement coverage.
          - Every insight carries a concrete `drilldown` action to view its underlying transactions.
        """
        insights: List[Dict[str, Any]] = []
        p_start = window.effective_start.isoformat() if window.effective_start else ""
        p_end = window.effective_end.isoformat() if window.effective_end else ""

        # 1. Uncategorised spending review insight (if significant)
        if uncat_info["uncategorised_count"] >= 2 or uncat_info["uncategorised_amount_aed"] >= 500.0:
            insights.append({
                "id": "uncategorised_review",
                "tone": "amber",
                "title": "Spending needs categorisation",
                "message": (
                    f"{uncat_info['uncategorised_count']} "
                    f"{'transaction' if uncat_info['uncategorised_count'] == 1 else 'transactions'} "
                    f"totalling AED {uncat_info['uncategorised_amount_aed']:,.2f} require review."
                ),
                "amount_aed": uncat_info["uncategorised_amount_aed"],
                "action_label": "Review Categories",
                "action_type": "needs_review",
                "drilldown": {"quickFilter": "needs_review", "startDate": p_start, "endDate": p_end},
            })

        # 2. Comparable period change (ONLY when statement coverage is comparable & prior > 0)
        if (
            prev_agg
            and not comparison_suppressed
            and not window.is_incomplete_month
            and D(prev_agg["total_period_expenditure"]) > ZERO
            and D(cur_agg["total_period_expenditure"]) > ZERO
        ):
            cur_tot = D(cur_agg["total_period_expenditure"])
            prev_tot = D(prev_agg["total_period_expenditure"])
            delta = _safe_delta(cur_tot, prev_tot)
            diff_abs = abs(delta["aed_diff"])
            if diff_abs >= 50.0 and delta["pct_change"] is not None:
                verb = "increased" if delta["aed_diff"] > 0 else "decreased"
                insights.append({
                    "id": "period_change",
                    "tone": "blue",
                    "title": f"Total card charges {verb}",
                    "message": (
                        f"Your total card charges {verb} by AED {diff_abs:,.2f} "
                        f"({abs(delta['pct_change']):.1f}%) compared with the prior comparable period."
                    ),
                    "amount_aed": diff_abs,
                    "action_label": "View Transactions",
                    "action_type": "transactions",
                    "drilldown": {"startDate": p_start, "endDate": p_end},
                })

        # 3. Top purchase category insight
        real_cats = [c for c in purchase_cats if not c.get("is_uncategorised") and not c.get("is_visual_group")]
        if real_cats:
            top_c = real_cats[0]
            insights.append({
                "id": "top_category",
                "tone": "indigo",
                "title": f"Highest purchase category: {top_c['category_name']}",
                "message": (
                    f"{top_c['category_name']} accounted for AED {top_c['total_amount']:,.2f} "
                    f"({top_c['percentage']}% of purchases across {top_c['transaction_count']} "
                    f"{'transaction' if top_c['transaction_count'] == 1 else 'transactions'})."
                ),
                "amount_aed": top_c["total_amount"],
                "action_label": "View Transactions",
                "action_type": "transactions",
                "drilldown": {
                    "categoryId": top_c["category_id"] or "",
                    "startDate": p_start,
                    "endDate": p_end,
                },
            })

        # 4. Most frequent or top merchant insight (fills up to max 3)
        if len(insights) < 3 and merchants:
            by_freq = sorted(merchants, key=lambda m: (-m["count"], -m["total_spent"]))
            top_m = by_freq[0] if by_freq[0]["count"] >= 3 else merchants[0]
            if top_m["count"] >= 3:
                msg = (
                    f"You made {top_m['count']} purchases at {top_m['merchant']} "
                    f"totalling AED {top_m['total_spent']:,.2f}."
                )
            else:
                msg = (
                    f"Your highest merchant spend was {top_m['merchant']} at "
                    f"AED {top_m['total_spent']:,.2f} across {top_m['count']} "
                    f"{'transaction' if top_m['count'] == 1 else 'transactions'}."
                )
            insights.append({
                "id": "top_merchant",
                "tone": "purple",
                "title": f"Top merchant: {top_m['merchant']}",
                "message": msg,
                "amount_aed": top_m["total_spent"],
                "action_label": "View Transactions",
                "action_type": "transactions",
                "drilldown": {
                    "search": top_m["merchant"],
                    "startDate": p_start,
                    "endDate": p_end,
                },
            })

        # 5. Interest & bank fees notice if space remains and fees > 0
        if len(insights) < 3 and cur_agg["total_finance_and_fees"] > 0:
            insights.append({
                "id": "bank_charges",
                "tone": "rose",
                "title": "Interest and bank fees recorded",
                "message": (
                    f"Recorded interest and bank fees totalled AED {cur_agg['total_finance_and_fees']:,.2f} "
                    f"across {cur_agg['finance_charges_count']} "
                    f"{'charge' if cur_agg['finance_charges_count'] == 1 else 'charges'}."
                ),
                "amount_aed": cur_agg["total_finance_and_fees"],
                "action_label": "View Charges",
                "action_type": "transactions",
                "drilldown": {"quickFilter": "bank_fees", "startDate": p_start, "endDate": p_end},
            })

        return insights[:3]

    def _build_by_card_comparison(
        self,
        window: ResolvedDateRange,
        spending_attribute: Optional[str],
        sort_by: str,
    ) -> List[Dict[str, Any]]:
        """
        Pure spending comparison by card (NOT mixing current outstanding balances into spend bars!).
        Never marks a card as 'unused' if statement coverage for the period is missing.
        """
        coverage = self.agg.statement_coverage(window)
        covered_ids = set(coverage["covered_card_ids"])
        card_bal_rows = {c["card_id"]: c for c in self.agg.card_balances_and_freshness(window=window)}

        items = []
        total_charges_all = ZERO

        for card in self.agg.cards:
            c_agg = self.agg.aggregate_window(
                start_date=window.start_date,
                end_date=window.end_date,
                card_id=card.id,
                spending_attribute=spending_attribute,
            )
            c_rows = self.agg.active_entries(
                start_date=window.start_date,
                end_date=window.end_date,
                card_id=card.id,
                spending_attribute=spending_attribute,
            )
            purchase_cnt = sum(1 for e in c_rows if e.kind == "purchase" and not e.is_financed_original_excluded)
            has_cov = card.id in covered_ids or len(c_rows) > 0
            tot_net = D(c_agg["total_period_expenditure"])
            total_charges_all += tot_net

            if not has_cov:
                usage_status = "missing_statement_coverage"
                usage_label = "No statement data for this period"
            elif tot_net <= ZERO and purchase_cnt == 0:
                usage_status = "confirmed_zero_spend"
                usage_label = "Confirmed AED 0.00 spend"
            else:
                usage_status = "active_spend"
                usage_label = "Active"

            bal_info = card_bal_rows.get(card.id, {})
            interest_only = q2(D(c_agg["buckets"].get("interest", 0)))
            bank_fees_only = q2(D(c_agg["buckets"].get("bank_fees", 0)) + D(c_agg["buckets"].get("financing_charges", 0)))

            items.append({
                "card_id": card.id,
                "card_name": card.name,
                "bank": card.bank,
                "last4": card.last4,
                "color": card.color or "#3b82f6",
                "purchases_after_refunds": c_agg["consumer_purchasing_spend"],
                "instalments": c_agg["emi_principal"],
                "interest_and_fees": c_agg["total_finance_and_fees"],
                "interest_only": money_float(interest_only),
                "bank_fees_only": money_float(bank_fees_only),
                "payments_made": c_agg["card_repayments"],
                "merchant_refunds": c_agg["merchant_refunds"],
                "total_net_charges": c_agg["total_period_expenditure"],
                "_dec_total": tot_net,
                "transaction_count": c_agg["transaction_count"],
                "purchase_count": purchase_cnt,
                "has_statement_coverage": has_cov,
                "usage_status": usage_status,
                "usage_label": usage_label,
                # Separate, clearly dated supplementary balance info
                "supplementary_outstanding_balance": bal_info.get("current_balance", 0.0),
                "credit_limit": bal_info.get("credit_limit", float(card.credit_limit or 0)),
                "utilization_percentage": bal_info.get("utilization_percentage", 0.0),
                "last_import_at": bal_info.get("last_import_at"),
                "last_transaction_date": bal_info.get("last_transaction_date"),
            })

        for it in items:
            pct = (it["_dec_total"] / total_charges_all * Decimal("100")) if total_charges_all > ZERO else ZERO
            it["percentage_of_total_charges"] = float(pct.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
            it.pop("_dec_total", None)

        s_mode = (sort_by or "highest_expenditure").strip().lower()
        if s_mode == "highest_frequency":
            items.sort(key=lambda x: (-x["purchase_count"], -x["total_net_charges"]))
        elif s_mode == "highest_interest":
            items.sort(key=lambda x: (-x["interest_only"], -x["interest_and_fees"], -x["total_net_charges"]))
        elif s_mode == "highest_fees":
            items.sort(key=lambda x: (-x["bank_fees_only"], -x["interest_and_fees"], -x["total_net_charges"]))
        elif s_mode == "lowest_usage":
            # Only rank covered cards first as lowest usage; never label missing-statement cards as unused!
            items.sort(key=lambda x: (0 if x["has_statement_coverage"] else 1, x["total_net_charges"], x["purchase_count"]))
        else:
            items.sort(key=lambda x: (-x["total_net_charges"], -x["purchase_count"]))

        return items

    def workspace(
        self,
        window: ResolvedDateRange,
        metric_mode: str = "purchases_only",
        include_current_month: bool = False,
        spending_attribute: str = "all",
        merchant_sort: str = "highest_spending",
        card_sort: str = "highest_expenditure",
    ) -> Dict[str, Any]:
        """Single reconciled Analytics & Trends payload powering all 4 tabs."""
        has_any_data = self._has_any_statements_or_txs()
        cur_agg = self.agg.aggregate_window(
            start_date=window.start_date,
            end_date=window.end_date,
            spending_attribute=spending_attribute,
        )
        prev_agg = (
            self.agg.aggregate_window(
                start_date=window.comparison_start,
                end_date=window.comparison_end,
                spending_attribute=spending_attribute,
            )
            if (window.comparison_start and window.comparison_end)
            else None
        )
        coverage = self.agg.statement_coverage(window)
        month_cov = self.agg.period_month_coverage(window)
        attr_summary = self.agg.attribute_exclusion_summary(
            start_date=window.start_date,
            end_date=window.end_date,
            spending_attribute=spending_attribute,
        )

        # Determine honest UI state
        if not has_any_data:
            data_state = "no_statements"
        elif cur_agg["transaction_count"] == 0:
            if coverage["cards_covered_count"] > 0 and spending_attribute in ("", "all", "all_purchases"):
                data_state = "confirmed_zero"
            elif coverage["cards_covered_count"] == 0 and spending_attribute in ("", "all", "all_purchases"):
                data_state = "missing_coverage"
            else:
                data_state = "no_matching_transactions"
        else:
            data_state = "loaded"

        # Category breakdowns (both Purchases Only default and All Card Charges)
        cat_purchases = self.agg.category_breakdown(
            window=window,
            top_n=5,
            metric_mode="purchases_only",
            include_current_month=include_current_month,
            spending_attribute=spending_attribute,
        )
        cat_all = self.agg.category_breakdown(
            window=window,
            top_n=5,
            metric_mode="all_charges",
            include_current_month=include_current_month,
            spending_attribute=spending_attribute,
        )

        # Prior period category comparison (matching metric_mode)
        prev_cat_map: Dict[str, Decimal] = {}
        comparison_suppressed = False
        comparison_suppression_reason = None
        if window.comparison_start and window.comparison_end:
            cur_cards = {e.tx.card_id for e in self.agg.active_entries(start_date=window.start_date, end_date=window.end_date)}
            prev_cards = {e.tx.card_id for e in self.agg.active_entries(start_date=window.comparison_start, end_date=window.comparison_end)}
            if cur_cards != prev_cards and (cur_cards or prev_cards):
                comparison_suppressed = True
                comparison_suppression_reason = (
                    f"Statement coverage differs ({len(cur_cards)} "
                    f"{'card' if len(cur_cards) == 1 else 'cards'} in this period vs "
                    f"{len(prev_cards)} in the prior period)."
                )
            prev_win = ResolvedDateRange(
                preset="custom",
                start_date=window.comparison_start,
                end_date=window.comparison_end,
                effective_start=window.comparison_start,
                effective_end=window.comparison_end,
                label="Prior Period",
                is_partial_period=window.is_partial_period,
                is_incomplete_month=False,
                elapsed_days=None,
                total_days_in_month=None,
                month_count=window.month_count,
                comparison_start=None,
                comparison_end=None,
                comparison_note=None,
            )
            prev_cat_data = self.agg.category_breakdown(
                window=prev_win,
                metric_mode=metric_mode,
                include_current_month=include_current_month,
                spending_attribute=spending_attribute,
            )
            for pc in prev_cat_data["categories"]:
                prev_cat_map[pc["category_name"]] = D(pc["total_amount"])

        active_cat_bundle = cat_purchases if metric_mode == "purchases_only" else cat_all
        enriched_categories = []
        for c in active_cat_bundle["categories"]:
            prev_val = prev_cat_map.get(c["category_name"], ZERO)
            cur_val = D(c["total_amount"])
            delta = _safe_delta(cur_val, prev_val) if (window.comparison_start and not comparison_suppressed) else None

            # Budget comparison matched to selected period (full vs elapsed)
            monthly_b = D(c["monthly_budget"])
            full_b = D(c["period_budget"])
            elapsed_b = D(c["elapsed_period_budget"])
            eff_b = elapsed_b if (window.month_count > 1 and not include_current_month and elapsed_b > ZERO) else full_b
            if window.month_count == 1:
                eff_b = monthly_b
            budget_diff = q2(cur_val - eff_b) if eff_b > ZERO else None
            if eff_b > ZERO:
                if budget_diff > ZERO:
                    budget_status = "over"
                    budget_label = f"AED {money_float(budget_diff):,.2f} over budget"
                else:
                    budget_status = "under"
                    budget_label = f"AED {money_float(abs(budget_diff)):,.2f} remaining"
            else:
                budget_status = "none"
                budget_label = "No budget set"

            enriched_categories.append({
                **c,
                "prior_period_amount": money_float(prev_val),
                "period_change": delta,
                "effective_budget": money_float(eff_b),
                "budget_diff_aed": money_float(budget_diff) if budget_diff is not None else None,
                "budget_status": budget_status,
                "budget_label": budget_label,
                "is_explicit_other": (c["category_name"].strip().lower() == "other" and not c.get("is_uncategorised")),
            })

        # Separate Uncategorised vs explicitly assigned Other
        uncat_row = next((c for c in cat_all["categories"] if c.get("is_uncategorised")), None)
        explicit_other_row = next(
            (c for c in cat_all["categories"] if c["category_name"].strip().lower() == "other" and not c.get("is_uncategorised")),
            None,
        )
        uncat_info = {
            "uncategorised_count": uncat_row["transaction_count"] if uncat_row else 0,
            "uncategorised_amount_aed": uncat_row["total_amount"] if uncat_row else 0.0,
            "explicit_other_count": explicit_other_row["transaction_count"] if explicit_other_row else 0,
            "explicit_other_amount_aed": explicit_other_row["total_amount"] if explicit_other_row else 0.0,
        }

        # Adaptive spending trend (avoid single isolated data point!)
        trend_series = self.agg.adaptive_trends(
            window=window,
            trend_mode="adaptive",
            spending_attribute=spending_attribute,
        )
        if len(trend_series) <= 1:
            trend_series = self.agg.adaptive_trends(
                window=window,
                trend_mode="six_months",
                months=6,
                spending_attribute=spending_attribute,
            )

        # Clean merchant rankings (retail purchases only, net of refunds; BTs/EMIs/fees excluded!)
        merchants_all = self.agg.top_merchants(
            window=window,
            limit=50,
            sort_by=merchant_sort,
            spending_attribute=spending_attribute,
        )
        card_map = {c.id: f"{c.bank} {c.name} (*{c.last4})" for c in self.agg.cards}
        for m in merchants_all:
            m["card_labels"] = [card_map[cid] for cid in m.get("card_ids", []) if cid in card_map]

        # Count non-purchase rows excluded from merchant rankings for transparency
        all_win_rows = self.agg.active_entries(start_date=window.start_date, end_date=window.end_date)
        excluded_non_purchase_cnt = sum(
            1
            for e in all_win_rows
            if e.kind in ("emi_principal", "interest", "financing_charge", "bank_fee", "card_repayment", "cashback_credit")
            or BALANCE_TRANSFER_REGEX.search(e.tx.description or "")
        )

        # By-Card spending comparison
        by_card = self._build_by_card_comparison(
            window=window,
            spending_attribute=spending_attribute,
            sort_by=card_sort,
        )

        # Personalised spending insights (max 3, strictly verified from data)
        insights = self._build_insights(
            window=window,
            cur_agg=cur_agg,
            prev_agg=prev_agg,
            coverage=coverage,
            month_cov=month_cov,
            purchase_cats=cat_purchases["categories"],
            merchants=merchants_all,
            uncat_info=uncat_info,
            comparison_suppressed=comparison_suppressed,
        )

        # Latest balance freshness across active cards
        import_times = [c["last_import_at"] for c in by_card if c.get("last_import_at")]
        balance_as_of_date = max(import_times)[:10] if import_times else (
            max((c["last_transaction_date"] for c in by_card if c.get("last_transaction_date")), default=None)
        )

        return {
            "state": data_state,
            "currency": "AED",
            "timezone": "Asia/Dubai",
            "period": {
                "preset": window.preset,
                "label": window.label,
                "start_date": window.effective_start.isoformat() if window.effective_start else None,
                "end_date": window.effective_end.isoformat() if window.effective_end else None,
                "is_partial_period": window.is_partial_period,
                "is_incomplete_month": window.is_incomplete_month,
                "month_count": window.month_count,
                "complete_months_count": month_cov["complete_months_count"],
                "incomplete_months_count": month_cov["incomplete_months_count"],
                "missing_months_count": month_cov["missing_months_count"],
                "include_current_month": include_current_month,
                "average_basis": active_cat_bundle["average_basis"],
                "comparison_note": window.comparison_note,
                "comparison_suppressed": comparison_suppressed,
                "comparison_suppression_reason": comparison_suppression_reason,
                "statement_coverage": coverage,
                "month_coverage": month_cov,
                "attribute_filter": attr_summary,
                "balance_as_of_date": balance_as_of_date,
            },
            "overview": {
                "total_card_charges": cur_agg["total_period_expenditure"],
                "purchases_after_refunds": cur_agg["consumer_purchasing_spend"],
                "gross_purchases": cur_agg["buckets"].get("purchases", 0.0),
                "instalments": cur_agg["emi_principal"],
                "interest_and_fees": cur_agg["total_finance_and_fees"],
                "payments_made": cur_agg["card_repayments"],
                "merchant_refunds": cur_agg["merchant_refunds"],
                "cashback_credits": cur_agg["cashback_credits"],
                "reversals": cur_agg["reversals"],
                "other_credits": cur_agg["other_credits"],
                "total_debits": cur_agg["total_debits"],
                "total_credits": cur_agg["total_credits"],
                "net_card_activity": cur_agg["net_card_activity"],
                "transaction_count": cur_agg["transaction_count"],
                "how_we_calculate": {
                    "buckets": cur_agg["buckets"],
                    "bucket_counts": cur_agg["bucket_counts"],
                    "definitions": FINANCIAL_METRIC_DEFINITIONS,
                    "duplicate_import_count": self.agg.duplicate_import_count,
                    "financed_original_excluded_count": self.agg.financed_original_excluded_count,
                },
                "refund_reconciliation": {
                    "total_refunds_aed": cur_agg["merchant_refunds"],
                    "matched_refunds_applied_aed": cat_all["matched_refunds_applied_aed"],
                    "unallocated_refunds_aed": cat_all["unallocated_refunds_aed"],
                    "unallocated_refund_items": cat_all["unallocated_refund_items"],
                    "reconciled_category_total_aed": cat_all["reconciled_total"],
                    "policy_note": (
                        "Merchant refunds are recorded on their statement date and matched to their "
                        "originating purchase category. Cross-period or unmatched refunds are listed "
                        "separately so totals always reconcile to the fils."
                    ),
                },
                "trend": trend_series,
                "top_categories_bars": cat_all["categories"][:5],
                "top_categories_donut": cat_all["top_categories_grouped"],
                "all_categories_count": len(cat_all["categories"]),
                "top_merchants": merchants_all[:5],
                "all_merchants_count": len(merchants_all),
                "insights": insights,
            },
            "categories_tab": {
                "metric_mode": metric_mode,
                "reconciled_total": active_cat_bundle["reconciled_total"],
                "positive_categories_sum": active_cat_bundle["positive_categories_sum"],
                "unallocated_refunds_aed": active_cat_bundle["unallocated_refunds_aed"],
                "unallocated_refund_items": active_cat_bundle["unallocated_refund_items"],
                "categories": enriched_categories,
                "donut_categories": active_cat_bundle["top_categories_grouped"],
                "other_vs_uncategorised": uncat_info,
            },
            "merchants_tab": {
                "sort_by": merchant_sort,
                "merchants": merchants_all,
                "excluded_non_purchase_count": excluded_non_purchase_cnt,
                "excluded_note": (
                    "Only eligible retail purchases (net of merchant refunds) are ranked. "
                    "Balance transfers, EMI principal, card repayments, interest, bank fees, "
                    "and cashback credits are automatically excluded."
                ),
            },
            "by_card_tab": {
                "sort_by": card_sort,
                "cards": by_card,
                "balance_as_of_date": balance_as_of_date,
                "balance_note": "Current outstanding balances are shown separately from period spending and reflect your latest imported statements (not live bank feeds).",
            },
        }

    def category_detail(
        self,
        window: ResolvedDateRange,
        category_id: Optional[int] = None,
        category_name: Optional[str] = None,
        metric_mode: str = "purchases_only",
        spending_attribute: str = "all",
    ) -> Dict[str, Any]:
        """Detailed drill-down for a single category: monthly trend, top merchants, cards, transactions, budget."""
        target_name = (category_name or "").strip()
        target_cat = self.agg.categories.get(category_id) if category_id is not None else None
        if target_cat:
            target_name = target_cat.name

        is_uncat_target = (category_id is None and target_name.lower() in ("", "uncategorised"))
        rows = self.agg.active_entries(
            start_date=window.start_date,
            end_date=window.end_date,
            spending_attribute=spending_attribute,
        )
        merchant_cat_lookup = self.agg._build_merchant_category_lookup()

        monthly_map: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        merch_map: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        merch_cnt: Dict[str, int] = defaultdict(int)
        card_map_amt: Dict[int, Decimal] = defaultdict(lambda: ZERO)
        tx_items: List[Dict[str, Any]] = []
        gross_total = ZERO
        refund_total = ZERO

        for e in rows:
            if metric_mode == "purchases_only" and e.kind in ("emi_principal", "interest", "financing_charge", "bank_fee"):
                continue
            if e.kind == "purchase" and e.is_financed_original_excluded:
                continue

            # Handle splits transparently
            tx_splits = self.agg.splits_by_tx_id.get(e.tx.id)
            if e.kind in ("purchase", "emi_principal") and tx_splits:
                for sp in tx_splits:
                    sp_cat = self.agg.categories.get(sp.category_id) if sp.category_id else None
                    sp_match = (is_uncat_target and sp_cat is None) or (
                        not is_uncat_target and sp_cat is not None and (
                            (category_id is not None and sp_cat.id == category_id)
                            or sp_cat.name.lower() == target_name.lower()
                        )
                    )
                    if not sp_match:
                        continue
                    amt = abs(D(sp.amount))
                    mkey = f"{e.tx.date.year:04d}-{e.tx.date.month:02d}"
                    monthly_map[mkey] += amt
                    disp_m = normalize_display_merchant(e.tx.description or "")
                    merch_map[disp_m] += amt
                    merch_cnt[disp_m] += 1
                    card_map_amt[e.tx.card_id] += amt
                    gross_total += amt
                    card_obj = self.agg.cards_by_id.get(e.tx.card_id)
                    tx_items.append({
                        "id": e.tx.id,
                        "date": e.tx.date.isoformat(),
                        "merchant": disp_m,
                        "original_description": e.tx.original_description or e.tx.description,
                        "amount": money_float(amt),
                        "transaction_type": "debit",
                        "is_split_part": True,
                        "card_label": f"{card_obj.bank} {card_obj.name} (*{card_obj.last4})" if card_obj else "",
                    })
                continue

            matched = False
            sign = Decimal("1")
            src = (e.tx.category_source or "unassigned").strip().lower()
            raw_cat_low = (e.category_name or "").strip().lower()

            if e.kind in ("purchase", "emi_principal", "interest", "financing_charge", "bank_fee"):
                if e.kind in ("interest", "financing_charge", "bank_fee") and raw_cat_low in ("", "payment & refund", "other", "uncategorised"):
                    eff_name = "Financial & Fees"
                    eff_uncat = False
                else:
                    eff_uncat = e.category_id is None or raw_cat_low == "uncategorised" or (raw_cat_low == "other" and src == "unassigned")
                    eff_name = "Uncategorised" if eff_uncat else e.category_name
                if is_uncat_target:
                    matched = eff_uncat
                else:
                    matched = (not eff_uncat) and (
                        (category_id is not None and e.category_id == category_id)
                        or eff_name.lower() == target_name.lower()
                    )
            elif e.kind == "merchant_refund":
                sign = Decimal("-1")
                if raw_cat_low not in ("", "payment & refund", "uncategorised") and e.category_id is not None:
                    matched = (category_id is not None and e.category_id == category_id) or raw_cat_low == target_name.lower()
                else:
                    ref_mkey = self.agg._canonical_merchant_key(e.tx.description or "", strip_refund_words=True)
                    resolved = merchant_cat_lookup.get((e.tx.card_id, ref_mkey)) or merchant_cat_lookup.get((None, ref_mkey))
                    if resolved:
                        mcid, mname, _, _ = resolved
                        matched = (category_id is not None and mcid == category_id) or mname.lower() == target_name.lower()

            if not matched:
                continue

            mkey = f"{e.tx.date.year:04d}-{e.tx.date.month:02d}"
            disp_m = normalize_display_merchant(e.tx.description or "")
            if sign > ZERO:
                gross_total += e.amount
                monthly_map[mkey] += e.amount
                merch_map[disp_m] += e.amount
                merch_cnt[disp_m] += 1
                card_map_amt[e.tx.card_id] += e.amount
            else:
                refund_total += e.amount
                monthly_map[mkey] -= e.amount
                card_map_amt[e.tx.card_id] -= e.amount

            card_obj = self.agg.cards_by_id.get(e.tx.card_id)
            tx_items.append({
                "id": e.tx.id,
                "date": e.tx.date.isoformat(),
                "merchant": disp_m,
                "original_description": e.tx.original_description or e.tx.description,
                "amount": money_float(e.amount * sign),
                "transaction_type": e.tx.transaction_type,
                "is_split_part": False,
                "card_label": f"{card_obj.bank} {card_obj.name} (*{card_obj.last4})" if card_obj else "",
            })

        tx_items.sort(key=lambda x: x["date"], reverse=True)
        monthly_trend = [
            {
                "month_key": mk,
                "month_label": date(int(mk[:4]), int(mk[5:7]), 1).strftime("%b %Y"),
                "amount": money_float(q2(max(ZERO, val))),
            }
            for mk, val in sorted(monthly_map.items())
        ]
        top_merchants = [
            {"merchant": m, "amount": money_float(q2(a)), "count": merch_cnt[m]}
            for m, a in sorted(merch_map.items(), key=lambda kv: kv[1], reverse=True)[:10]
        ]
        card_breakdown = []
        for cid, val in sorted(card_map_amt.items(), key=lambda kv: kv[1], reverse=True):
            cobj = self.agg.cards_by_id.get(cid)
            card_breakdown.append({
                "card_id": cid,
                "card_label": f"{cobj.bank} {cobj.name} (*{cobj.last4})" if cobj else f"Card #{cid}",
                "amount": money_float(q2(max(ZERO, val))),
            })

        monthly_budget = money_float(self.agg.user_budgets.get(category_id, ZERO)) if category_id is not None else 0.0
        return {
            "category_id": category_id,
            "category_name": target_name or "Uncategorised",
            "color": (target_cat.color if target_cat else "#64748b"),
            "monthly_budget": monthly_budget,
            "gross_amount": money_float(q2(gross_total)),
            "refund_amount": money_float(q2(refund_total)),
            "net_amount": money_float(q2(max(ZERO, gross_total - refund_total))),
            "transaction_count": len(tx_items),
            "monthly_trend": monthly_trend,
            "top_merchants": top_merchants,
            "card_breakdown": card_breakdown,
            "transactions": tx_items[:100],
        }

    def compare_periods(
        self,
        period_a_start: date,
        period_a_end: date,
        period_b_start: date,
        period_b_end: date,
        like_for_like: bool = False,
        spending_attribute: str = "all",
    ) -> Dict[str, Any]:
        """Side-by-side comparison of any two reporting periods with coverage guards & 'New Spending' labels."""
        cards_a = {e.tx.card_id for e in self.agg.active_entries(start_date=period_a_start, end_date=period_a_end)}
        cards_b = {e.tx.card_id for e in self.agg.active_entries(start_date=period_b_start, end_date=period_b_end)}
        common_cards = sorted(cards_a & cards_b)
        coverage_differs = (cards_a != cards_b) and bool(cards_a or cards_b)

        def _agg_for_range(s: date, e: date) -> Dict[str, Any]:
            if like_for_like and common_cards:
                # Aggregate strictly across common cards
                acc = {
                    "consumer_purchasing_spend": ZERO,
                    "emi_principal": ZERO,
                    "total_finance_and_fees": ZERO,
                    "merchant_refunds": ZERO,
                    "total_period_expenditure": ZERO,
                    "card_repayments": ZERO,
                    "transaction_count": 0,
                }
                for cid in common_cards:
                    sub = self.agg.aggregate_window(start_date=s, end_date=e, card_id=cid, spending_attribute=spending_attribute)
                    for k in acc:
                        if k == "transaction_count":
                            acc[k] += sub[k]
                        else:
                            acc[k] += D(sub[k])
                return {k: (v if k == "transaction_count" else money_float(q2(v))) for k, v in acc.items()}
            return self.agg.aggregate_window(start_date=s, end_date=e, spending_attribute=spending_attribute)

        agg_a = _agg_for_range(period_a_start, period_a_end)
        agg_b = _agg_for_range(period_b_start, period_b_end)

        def _mk_win(s: date, e: date, lbl: str) -> ResolvedDateRange:
            _, end_last = month_bounds(e.year, e.month)
            is_inc = (e.year == self.agg.today.year and e.month == self.agg.today.month and self.agg.today < end_last)
            return ResolvedDateRange(
                preset="custom",
                start_date=s,
                end_date=e,
                effective_start=s,
                effective_end=e,
                label=lbl,
                is_partial_period=(s.day != 1 or e < end_last),
                is_incomplete_month=is_inc,
                elapsed_days=None,
                total_days_in_month=None,
                month_count=max(1, (e.year - s.year) * 12 + (e.month - s.month) + 1),
                comparison_start=None,
                comparison_end=None,
                comparison_note=None,
            )

        win_a = _mk_win(period_a_start, period_a_end, f"{period_a_start.strftime('%d %b %Y')} – {period_a_end.strftime('%d %b %Y')}")
        win_b = _mk_win(period_b_start, period_b_end, f"{period_b_start.strftime('%d %b %Y')} – {period_b_end.strftime('%d %b %Y')}")

        # Build metrics table (Period B = current/newer vs Period A = baseline/earlier)
        metric_specs = [
            ("purchases", "Purchases After Refunds", "consumer_purchasing_spend"),
            ("instalments", "Instalments", "emi_principal"),
            ("interest_and_fees", "Interest & Fees", "total_finance_and_fees"),
            ("refunds", "Merchant Refunds", "merchant_refunds"),
            ("total_charges", "Total Card Charges", "total_period_expenditure"),
            ("payments", "Payments Made", "card_repayments"),
        ]
        metrics = []
        for mkey, label, field in metric_specs:
            val_a = D(agg_a[field])
            val_b = D(agg_b[field])
            metrics.append({
                "key": mkey,
                "label": label,
                "period_a_aed": money_float(val_a),
                "period_b_aed": money_float(val_b),
                **_safe_delta(val_b, val_a),
            })

        # Category comparison
        cats_a = {c["category_name"]: c for c in self.agg.category_breakdown(win_a, spending_attribute=spending_attribute)["categories"]}
        cats_b = {c["category_name"]: c for c in self.agg.category_breakdown(win_b, spending_attribute=spending_attribute)["categories"]}
        cat_rows = []
        for cname in sorted(set(cats_a.keys()) | set(cats_b.keys())):
            va = D(cats_a[cname]["total_amount"]) if cname in cats_a else ZERO
            vb = D(cats_b[cname]["total_amount"]) if cname in cats_b else ZERO
            meta = cats_b.get(cname) or cats_a.get(cname) or {}
            cat_rows.append({
                "category_name": cname,
                "color": meta.get("color", "#64748b"),
                "period_a_aed": money_float(va),
                "period_b_aed": money_float(vb),
                **_safe_delta(vb, va),
            })
        cat_rows.sort(key=lambda r: abs(r["aed_diff"]), reverse=True)

        # Merchant comparison
        ma = {m["merchant_key"]: m for m in self.agg.top_merchants(win_a, limit=30, spending_attribute=spending_attribute)}
        mb = {m["merchant_key"]: m for m in self.agg.top_merchants(win_b, limit=30, spending_attribute=spending_attribute)}
        merch_rows = []
        for mk in set(ma.keys()) | set(mb.keys()):
            va = D(ma[mk]["total_spent"]) if mk in ma else ZERO
            vb = D(mb[mk]["total_spent"]) if mk in mb else ZERO
            label = (mb.get(mk) or ma.get(mk))["merchant"]
            merch_rows.append({
                "merchant": label,
                "period_a_aed": money_float(va),
                "period_b_aed": money_float(vb),
                **_safe_delta(vb, va),
            })
        merch_rows.sort(key=lambda r: abs(r["aed_diff"]), reverse=True)

        # Neutral, factual biggest contributors explanation (never judgmental)
        top_contributors = [
            {
                "category_name": r["category_name"],
                "aed_diff": r["aed_diff"],
                "change_label": r["change_label"],
                "summary": (
                    f"{r['category_name']} changed by "
                    f"{'+' if r['aed_diff'] >= 0 else '-'}AED {abs(r['aed_diff']):,.2f} ({r['change_label']})."
                ),
            }
            for r in cat_rows[:3]
            if abs(r["aed_diff"]) > 0
        ]

        warnings = []
        if win_a.is_incomplete_month or win_b.is_incomplete_month:
            warnings.append("One of the selected periods includes an incomplete month (Month to Date). Compare equivalent elapsed days for a fair view.")
        if coverage_differs and not like_for_like:
            warnings.append(
                f"Card coverage differs between periods ({len(cards_a)} cards in Period A vs {len(cards_b)} in Period B). "
                f"Enable Like-for-Like ({len(common_cards)} shared cards) for an apples-to-apples comparison."
            )

        return {
            "period_a": {"start_date": period_a_start.isoformat(), "end_date": period_a_end.isoformat(), "label": win_a.label, "cards_count": len(cards_a)},
            "period_b": {"start_date": period_b_start.isoformat(), "end_date": period_b_end.isoformat(), "label": win_b.label, "cards_count": len(cards_b)},
            "like_for_like": like_for_like,
            "common_cards_count": len(common_cards),
            "coverage_differs": coverage_differs,
            "warnings": warnings,
            "metrics": metrics,
            "categories": cat_rows[:15],
            "merchants": merch_rows[:15],
            "biggest_contributors": top_contributors,
        }

    def calendar_heatmap(
        self,
        month_key: Optional[str] = None,
        weekend_mode: str = "sat_sun",  # sat_sun (UAE standard) | fri_sat
        spending_attribute: str = "all",
    ) -> Dict[str, Any]:
        """
        Daily spending heatmap for a calendar month using UAE timezone (Asia/Dubai).
        Distinguishes:
          - has_spending
          - confirmed_no_spending
          - missing_statement_data
          - partial_data
          - future_date
        Computes weekday vs weekend average per applicable day (configurable weekend days).
        """
        today = self.agg.today
        if month_key and len(month_key) == 7 and month_key[4] == "-":
            yr, mo = int(month_key[:4]), int(month_key[5:7])
        else:
            # Default to latest month with data (or current month if none)
            active_all = self.agg.active_entries(spending_attribute=spending_attribute)
            if active_all:
                latest_d = max(e.tx.date for e in active_all)
                yr, mo = latest_d.year, latest_d.month
            else:
                yr, mo = today.year, today.month

        ms, me = month_bounds(yr, mo)
        wk_mode = (weekend_mode or "sat_sun").strip().lower()
        weekend_weekdays = {4, 5} if wk_mode == "fri_sat" else {5, 6}  # Python weekday: Mon=0..Sun=6

        # Statement coverage intervals in this month
        imp_q = self.db.query(StatementImport).filter(StatementImport.user_id == self.user_id)
        if self.card_id:
            imp_q = imp_q.filter(StatementImport.card_id == self.card_id)
        imports = imp_q.all()
        active_cards_cnt = max(1, sum(1 for c in self.agg.cards if c.is_active))

        rows = self.agg.active_entries(
            start_date=ms,
            end_date=me,
            spending_attribute=spending_attribute,
        )
        # Also detect cards that have ANY transactions in this month (covers manual/CSV imports without date_range_start/end)
        cards_with_tx_in_month = {e.tx.card_id for e in rows}
        day_txs: Dict[date, List[Any]] = defaultdict(list)
        day_spend: Dict[date, Decimal] = defaultdict(lambda: ZERO)
        largest_purchase: Optional[Dict[str, Any]] = None

        for e in rows:
            if e.kind == "purchase" and not e.is_financed_original_excluded:
                day_txs[e.tx.date].append(e)
                day_spend[e.tx.date] += e.amount
                if largest_purchase is None or e.amount > D(largest_purchase["amount_aed"]):
                    largest_purchase = {
                        "date": e.tx.date.isoformat(),
                        "merchant": normalize_display_merchant(e.tx.description or ""),
                        "amount_aed": money_float(e.amount),
                        "category_name": e.category_name,
                    }
            elif e.kind == "merchant_refund":
                day_txs[e.tx.date].append(e)
                day_spend[e.tx.date] -= e.amount

        max_daily = max((max(ZERO, v) for v in day_spend.values()), default=ZERO)
        days_out = []
        covered_days_count = 0
        days_without_purchases = 0
        total_covered_spend = ZERO
        highest_day: Optional[Dict[str, Any]] = None

        weekday_spend = ZERO
        weekday_days = 0
        weekend_spend = ZERO
        weekend_days = 0

        cur = ms
        while cur <= me:
            is_future = cur > today
            is_wknd = cur.weekday() in weekend_weekdays

            covered_by_imp = {
                imp.card_id
                for imp in imports
                if imp.date_range_start and imp.date_range_end
                and imp.date_range_start <= cur <= imp.date_range_end
            }
            covered_cards_today = covered_by_imp | cards_with_tx_in_month
            tx_cnt = len(day_txs.get(cur, []))
            net_d = q2(max(ZERO, day_spend.get(cur, ZERO)))

            if is_future:
                status = "future_date"
                intensity = 0
            elif len(covered_cards_today) == 0:
                status = "missing_statement_data"
                intensity = 0
            else:
                covered_days_count += 1
                total_covered_spend += net_d
                if is_wknd:
                    weekend_spend += net_d
                    weekend_days += 1
                else:
                    weekday_spend += net_d
                    weekday_days += 1

                if net_d > ZERO:
                    status = "partial_data" if (len(covered_cards_today) < active_cards_cnt and len(imports) > 0) else "has_spending"
                    ratio = float(net_d / max_daily) if max_daily > ZERO else 0.0
                    intensity = 4 if ratio >= 0.75 else (3 if ratio >= 0.45 else (2 if ratio >= 0.15 else 1))
                    if highest_day is None or net_d > D(highest_day["amount_aed"]):
                        highest_day = {"date": cur.isoformat(), "amount_aed": money_float(net_d), "transaction_count": tx_cnt}
                else:
                    status = "partial_data" if (len(covered_cards_today) < active_cards_cnt and len(imports) > 0) else "confirmed_no_spending"
                    intensity = 0
                    days_without_purchases += 1

            days_out.append({
                "date": cur.isoformat(),
                "day": cur.day,
                "weekday": cur.weekday(),
                "is_weekend": is_wknd,
                "amount_aed": money_float(net_d),
                "transaction_count": tx_cnt,
                "status": status,
                "intensity": intensity,
            })
            cur += timedelta(days=1)

        avg_daily = q2(total_covered_spend / Decimal(str(max(1, covered_days_count)))) if covered_days_count > 0 else ZERO
        avg_weekday = q2(weekday_spend / Decimal(str(max(1, weekday_days)))) if weekday_days > 0 else ZERO
        avg_weekend = q2(weekend_spend / Decimal(str(max(1, weekend_days)))) if weekend_days > 0 else ZERO

        return {
            "month_key": f"{yr:04d}-{mo:02d}",
            "month_label": ms.strftime("%B %Y"),
            "timezone": "Asia/Dubai",
            "weekend_mode": wk_mode,
            "days": days_out,
            "summary": {
                "covered_days_count": covered_days_count,
                "highest_spending_day": highest_day,
                "average_daily_spending_aed": money_float(avg_daily),
                "days_without_recorded_purchases": days_without_purchases,
                "largest_purchase": largest_purchase,
                "weekday_average_per_day_aed": money_float(avg_weekday),
                "weekday_days_count": weekday_days,
                "weekend_average_per_day_aed": money_float(avg_weekend),
                "weekend_days_count": weekend_days,
            },
        }
