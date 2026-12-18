"""
CardWise Budgets & Reminders Service.

Single source of truth for:
  1. Monthly Budgets workspace (reusing FinancialAggregationService for 100% parity with
     Dashboard, Transactions & Analytics, with honest coverage states & historical budget snapshots).
  2. Independent Overall Monthly Spending Target vs. Budgeted Categories aggregate (never added together!).
  3. Budget Editing with scope ('this_month_only' vs 'this_and_future'), Pause, Intentional Zero,
     Remove (preserving category & transactions), Copy Last Month, and Undo snapshots.
  4. Automatic Budget Recommendations ("Suggest My Budget") using complete historical months only
     and protecting unavoidable/essential categories.
  5. Optional Provisional Daily Allowance & deduplicated Budget Threshold Alerts (80%, 100%, custom %).
  6. Remembered Merchants: friendly names, overlap/duplicate & conflict detection, affected-tx preview,
     safe merge preserving aliases, and token-aware matching.
  7. Optional Annual & Irregular Expense Planner (informational reserve guide — never double-counted).
"""

from __future__ import annotations

import calendar
import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..categorization.engine import (
    extract_merchant_pattern,
    keyword_matches_description,
    normalize_display_merchant,
)
from ..models import (
    AnnualExpensePlan,
    BudgetAlertLog,
    Category,
    CategoryRule,
    MonthlyBudgetHistory,
    Transaction,
    User,
    UserBudgetPreferences,
    UserCategoryBudget,
)
from .financial_aggregation import (
    FinancialAggregationService,
    month_bounds,
    shift_month,
    uae_today,
)
from .insights_engine import D, ZERO, money_float, q2

# Categories excluded from ordinary consumer spending budgets
BUDGET_EXCLUDED_CATEGORIES = {"payment & refund"}

# Separate commitment / obligation categories monitored outside ordinary discretionary budgets
OBLIGATION_CATEGORIES = {"installments", "financial & fees", "annual payments"}

# Essential / unavoidable categories NEVER auto-reduced by "Suggest My Budget"
ESSENTIAL_NON_REDUCIBLE_CATEGORIES = {
    "health & medical",
    "healthcare",
    "school fees",
    "education",
    "bills & utilities",
    "utilities",
    "telecommunications",
    "insurance",
    "rent & housing",
    "government services",
    "installments",
    "financial & fees",
    "payment & refund",
    "annual payments",
    "remittances",
}

ANNUAL_PLAN_CATEGORIES = [
    "Car Insurance",
    "School Fees",
    "Vehicle Registration",
    "Annual Card Fees",
    "Rent Payments",
    "Travel",
    "Other Annual Expense",
]


def _safe_json_list(raw: Optional[str], fallback: List[Any]) -> List[Any]:
    if not raw:
        return list(fallback)
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, list) else list(fallback)
    except Exception:
        return list(fallback)


def _normalize_rule_tokens(pattern: str) -> List[str]:
    """Extract meaningful merchant core tokens (stripping generic UAE locations/noise) for overlap detection."""
    cleaned = extract_merchant_pattern(pattern or "")
    noise = {
        "DUBAI", "ARE", "AE", "UAE", "ABU", "DHABI", "SHARJAH", "AJMAN", "LLC", "PJSC",
        "TRADING", "EST", "BR", "BRANCH", "NEW", "AL", "THE", "CO", "FZCO", "FZE", "SUPERMAR",
    }
    raw_tokens = re.findall(r"[A-Z0-9\u0600-\u06FF]+", (cleaned or pattern or "").upper())
    core = [t for t in raw_tokens if len(t) >= 2 and t not in noise]
    return core or raw_tokens


def _rules_overlap(pat_a: str, pat_b: str) -> bool:
    """
    Detect verified merchant name variations (e.g. 'AARAAMAM' & 'AARAAMAM DUBAI ARE',
    'NWZ WESTZONE SUPERMAR' & 'NEW WEST ZONE SUPERMAR DUBAI ARE') without merging unrelated merchants.
    """
    ua = re.sub(r"\s+", " ", (pat_a or "").upper().strip())
    ub = re.sub(r"\s+", " ", (pat_b or "").upper().strip())
    if not ua or not ub:
        return False
    if ua == ub:
        return True

    # Strip spaces for compact brand comparison (e.g. WESTZONE vs WEST ZONE)
    ta = _normalize_rule_tokens(ua)
    tb = _normalize_rule_tokens(ub)
    if not ta or not tb:
        return False

    set_a, set_b = set(ta), set(tb)
    # Direct token subset (e.g. {'AARAAMAM'} <= {'AARAAMAM', 'DUBAI'})
    if (len(set_a) >= 1 and set_a.issubset(set_b)) or (len(set_b) >= 1 and set_b.issubset(set_a)):
        # Guard against single super-generic words like 'MARKET' or 'STORE'
        smaller = set_a if len(set_a) <= len(set_b) else set_b
        generic = {"MARKET", "STORE", "SHOP", "MART", "CAFE", "HOTEL", "CENTER", "CENTRE", "ONLINE", "DUBAI", "SERVICES"}
        if not smaller.issubset(generic):
            return True

    # Joined compact check (e.g. 'NWZ WESTZONE' vs 'WEST ZONE')
    joined_a = "".join(ta)
    joined_b = "".join(tb)
    if len(joined_a) >= 6 and len(joined_b) >= 6:
        if joined_a in joined_b or joined_b in joined_a:
            return True
        # Check if core brand word of >= 6 chars matches across spacing differences (WESTZONE vs WEST+ZONE)
        for tok in set_a:
            if len(tok) >= 6 and tok in joined_b:
                return True
        for tok in set_b:
            if len(tok) >= 6 and tok in joined_a:
                return True

    # High Jaccard token similarity (>= 0.6) for multi-token names
    inter = set_a & set_b
    union = set_a | set_b
    if len(inter) >= 2 and (len(inter) / float(len(union))) >= 0.6:
        return True
    return False


def mask_email_address(email: Optional[str]) -> str:
    """Return privacy-masked email (e.g. d***@gmail.com)."""
    e = (email or "").strip()
    if "@" not in e:
        return "***"
    local, domain = e.split("@", 1)
    if len(local) <= 1:
        masked_local = "*"
    elif len(local) <= 3:
        masked_local = f"{local[0]}***"
    else:
        masked_local = f"{local[0]}{local[1]}***{local[-1]}"
    return f"{masked_local}@{domain}"


class BudgetsRemindersService:
    """Service orchestrating Monthly Budgets, Recommendations, Remembered Merchants & Annual Plans."""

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
        self.agg = FinancialAggregationService(db=db, user_id=user_id, card_id=card_id, as_of=self.today)

    def get_or_create_prefs(self) -> UserBudgetPreferences:
        prefs = (
            self.db.query(UserBudgetPreferences)
            .filter(UserBudgetPreferences.user_id == self.user_id)
            .first()
        )
        if not prefs:
            user = self.db.query(User).filter(User.id == self.user_id).first()
            init_days = [int(user.reminder_days_before or 7)] if user else [7]
            prefs = UserBudgetPreferences(
                user_id=self.user_id,
                overall_monthly_target_aed=None,
                overall_target_status="none",
                budget_alerts_enabled=True,
                alert_thresholds_json=json.dumps([80, 100]),
                daily_allowance_enabled=True,
                reminders_master_enabled=True,
                reminder_days_list_json=json.dumps(init_days),
            )
            self.db.add(prefs)
            self.db.commit()
            self.db.refresh(prefs)
        return prefs

    def _resolve_budget_config_for_month(self, month_key: str) -> Tuple[Dict[int, Dict[str, Any]], Dict[str, Any]]:
        """
        Resolve effective per-category budgets and independent overall target for `month_key`.
        Preserves historical snapshots: exact `MonthlyBudgetHistory` row for `month_key` wins;
        otherwise falls back to recurring `UserCategoryBudget` defaults (for current/future or
        historical months before any change).
        """
        prefs = self.get_or_create_prefs()
        current_month_key = f"{self.today.year:04d}-{self.today.month:02d}"

        # Load recurring defaults
        base_map: Dict[int, Dict[str, Any]] = {}
        for ub in (
            self.db.query(UserCategoryBudget)
            .filter(UserCategoryBudget.user_id == self.user_id)
            .all()
        ):
            st = (getattr(ub, "status", None) or "active").strip().lower()
            amt = D(ub.monthly_budget or 0.0)
            if amt > ZERO or st in ("paused", "intentional_zero"):
                base_map[ub.category_id] = {
                    "monthly_budget": money_float(q2(amt)),
                    "status": st,
                    "repeat_monthly": bool(getattr(ub, "repeat_monthly", True)),
                    "source": "recurring",
                }

        # Load MonthlyBudgetHistory rows for this user
        hist_rows = (
            self.db.query(MonthlyBudgetHistory)
            .filter(MonthlyBudgetHistory.user_id == self.user_id)
            .order_by(MonthlyBudgetHistory.month_key.asc())
            .all()
        )
        cat_hist_exact: Dict[int, MonthlyBudgetHistory] = {}
        overall_hist_exact: Optional[MonthlyBudgetHistory] = None
        for h in hist_rows:
            if h.month_key == month_key:
                if h.is_overall_target:
                    overall_hist_exact = h
                elif h.category_id is not None:
                    cat_hist_exact[h.category_id] = h

        effective_cats: Dict[int, Dict[str, Any]] = {}
        # Start from recurring defaults (unless month is strictly in future & repeat_monthly=False)
        for cid, cfg in base_map.items():
            if month_key > current_month_key and not cfg["repeat_monthly"]:
                continue
            effective_cats[cid] = dict(cfg)

        # Apply exact historical overrides for `month_key`
        for cid, h in cat_hist_exact.items():
            st = (h.status or "active").strip().lower()
            if st == "removed":
                effective_cats.pop(cid, None)
            else:
                effective_cats[cid] = {
                    "monthly_budget": money_float(q2(D(h.budget_amount))),
                    "status": st,
                    "repeat_monthly": base_map.get(cid, {}).get("repeat_monthly", True),
                    "source": "month_snapshot",
                }

        # Resolve independent overall monthly spending target
        if overall_hist_exact is not None:
            if overall_hist_exact.status == "removed":
                overall_cfg = {"amount_aed": None, "status": "none", "source": "month_snapshot"}
            else:
                overall_cfg = {
                    "amount_aed": money_float(q2(D(overall_hist_exact.budget_amount))),
                    "status": overall_hist_exact.status,
                    "source": "month_snapshot",
                }
        elif prefs.overall_monthly_target_aed is not None and prefs.overall_target_status in ("active", "paused"):
            overall_cfg = {
                "amount_aed": money_float(q2(D(prefs.overall_monthly_target_aed))),
                "status": prefs.overall_target_status,
                "source": "recurring",
            }
        else:
            overall_cfg = {"amount_aed": None, "status": "none", "source": "none"}

        return effective_cats, overall_cfg

    def _evaluate_and_log_alerts(
        self,
        month_key: str,
        budgeted_items: List[Dict[str, Any]],
        prefs: UserBudgetPreferences,
        has_data: bool,
    ) -> List[Dict[str, Any]]:
        """Evaluate configured alert thresholds (e.g. 80%, 100%, custom %) with deduplication."""
        if not prefs.budget_alerts_enabled or not has_data:
            return []

        thresholds = sorted({int(t) for t in _safe_json_list(prefs.alert_thresholds_json, [80, 100]) if 1 <= int(t) <= 300})
        existing_logs = {
            (row.category_id, row.threshold_pct)
            for row in self.db.query(BudgetAlertLog)
            .filter(BudgetAlertLog.user_id == self.user_id, BudgetAlertLog.month_key == month_key)
            .all()
        }

        alerts_out: List[Dict[str, Any]] = []
        new_logs_added = False

        for item in budgeted_items:
            if item["status"] != "active" or item["monthly_budget"] <= 0:
                continue
            pct = item["raw_used_pct"]
            cid = item["category_id"]
            # Check highest crossed threshold
            crossed = [t for t in thresholds if pct >= t]
            if not crossed:
                continue
            for t in crossed:
                already_notified = (cid, t) in existing_logs
                if not already_notified:
                    self.db.add(
                        BudgetAlertLog(
                            user_id=self.user_id,
                            month_key=month_key,
                            category_id=cid,
                            threshold_pct=t,
                            triggered_amount_aed=item["spent_aed"],
                            budget_amount_aed=item["monthly_budget"],
                        )
                    )
                    existing_logs.add((cid, t))
                    new_logs_added = True
            top_t = crossed[-1]
            alerts_out.append({
                "category_id": cid,
                "category_name": item["category_name"],
                "threshold_pct": top_t,
                "used_pct": round(pct, 1),
                "spent_aed": item["spent_aed"],
                "budget_aed": item["monthly_budget"],
                "over_by_aed": item["over_by_aed"],
                "message": (
                    f"{item['category_name']} exceeded its monthly budget by AED {item['over_by_aed']:,.2f}."
                    if item["over_by_aed"] > 0
                    else f"{item['category_name']} reached {round(pct)}% of its AED {item['monthly_budget']:,.0f} monthly budget."
                ),
            })

        if new_logs_added:
            self.db.commit()
        return alerts_out

    def monthly_budgets_workspace(self, month_key: Optional[str] = None) -> Dict[str, Any]:
        """Full Monthly Budgets tab payload reconciling 100% with Dashboard, Transactions & Analytics."""
        cur_m_key = f"{self.today.year:04d}-{self.today.month:02d}"
        eff_month = month_key if (month_key and len(month_key) == 7 and month_key[4] == "-") else cur_m_key
        yr, mo = int(eff_month[:4]), int(eff_month[5:7])
        ms, me = month_bounds(yr, mo)

        window = self.agg.resolve_window(month=eff_month)
        cur_agg = self.agg.aggregate_window(start_date=window.start_date, end_date=window.end_date)
        cat_purchases = self.agg.category_breakdown(window=window, metric_mode="purchases_only")
        coverage = self.agg.statement_coverage(window)
        prefs = self.get_or_create_prefs()

        # Build available months selector list (last 12 months + any months with data)
        available_month_keys = set()
        cy, cm = self.today.year, self.today.month
        for _ in range(12):
            available_month_keys.add(f"{cy:04d}-{cm:02d}")
            cy, cm = shift_month(cy, cm, -1)
        for e in self.agg.active_entries():
            available_month_keys.add(f"{e.tx.date.year:04d}-{e.tx.date.month:02d}")
        available_month_keys.add(eff_month)
        available_months = [
            {
                "month_key": mk,
                "label": date(int(mk[:4]), int(mk[5:7]), 1).strftime("%B %Y"),
                "is_current": mk == cur_m_key,
            }
            for mk in sorted(available_month_keys, reverse=True)
        ]

        # Honest data state
        has_any_statements = len(self.agg.entries) > 0 or coverage["last_successful_import_date"] is not None
        if not has_any_statements:
            data_state = "no_statement"
        elif coverage["cards_covered_count"] == 0 and cur_agg["transaction_count"] == 0:
            data_state = "no_statement"
        elif cur_agg["transaction_count"] == 0 and coverage["cards_covered_count"] > 0:
            data_state = "confirmed_zero"
        elif window.is_incomplete_month or coverage["missing_cards_count"] > 0:
            data_state = "partial"
        else:
            data_state = "complete"

        has_spending_coverage = data_state in ("complete", "partial", "confirmed_zero")

        # Map category spending from shared aggregation service (purchases after refunds!)
        spend_by_cat_id: Dict[int, Dict[str, Any]] = {}
        uncat_spend = ZERO
        for c in cat_purchases["categories"]:
            if c["category_id"] is not None:
                spend_by_cat_id[c["category_id"]] = c
            elif c.get("is_uncategorised"):
                uncat_spend += D(c["total_amount"])

        # Resolve per-month budgets and independent overall target
        eff_cat_budgets, overall_cfg = self._resolve_budget_config_for_month(eff_month)

        all_cats = (
            self.db.query(Category)
            .filter(or_(Category.user_id.is_(None), Category.user_id == self.user_id))
            .order_by(Category.name.asc())
            .all()
        )

        budgeted_categories: List[Dict[str, Any]] = []
        categories_without_budgets: List[Dict[str, Any]] = []

        sum_active_cat_budgets = ZERO
        spent_in_budgeted_cats = ZERO
        spent_in_unbudgeted_cats = uncat_spend

        for cat in all_cats:
            clow = (cat.name or "").strip().lower()
            if clow in BUDGET_EXCLUDED_CATEGORIES:
                # Payment & Refund is NEVER an ordinary spending budget!
                continue

            sp_row = spend_by_cat_id.get(cat.id)
            spent_d = D(sp_row["total_amount"]) if sp_row else ZERO
            gross_d = D(sp_row["gross_amount"]) if sp_row else ZERO
            refund_d = D(sp_row["refund_amount"]) if sp_row else ZERO
            tx_cnt = sp_row["transaction_count"] if sp_row else 0

            cfg = eff_cat_budgets.get(cat.id)
            is_obligation = clow in OBLIGATION_CATEGORIES

            # Only include obligation categories in budgets if explicitly configured by customer
            if is_obligation and not cfg:
                continue

            if cfg:
                b_amt = D(cfg["monthly_budget"])
                st = cfg["status"]  # active | paused | intentional_zero
                if st == "active" and b_amt > ZERO:
                    sum_active_cat_budgets += b_amt
                    spent_in_budgeted_cats += spent_d
                    raw_pct = float((spent_d / b_amt) * Decimal("100"))
                    bar_pct = min(100.0, raw_pct)
                    over_d = q2(max(ZERO, spent_d - b_amt))
                    rem_d = q2(max(ZERO, b_amt - spent_d))
                    status_label = (
                        f"AED {money_float(over_d):,.2f} over budget"
                        if over_d > ZERO
                        else f"AED {money_float(rem_d):,.2f} remaining"
                    )
                    health = "over" if over_d > ZERO else ("warning" if raw_pct >= 80.0 else "on_track")
                elif st == "intentional_zero":
                    spent_in_budgeted_cats += spent_d
                    raw_pct = 100.0 if spent_d > ZERO else 0.0
                    bar_pct = 100.0 if spent_d > ZERO else 0.0
                    over_d = q2(spent_d)
                    rem_d = ZERO
                    status_label = (
                        f"AED {money_float(over_d):,.2f} over AED 0 target"
                        if spent_d > ZERO
                        else "On track (AED 0 target)"
                    )
                    health = "over" if spent_d > ZERO else "on_track"
                else:  # paused
                    spent_in_unbudgeted_cats += spent_d
                    raw_pct = 0.0
                    bar_pct = 0.0
                    over_d = ZERO
                    rem_d = ZERO
                    status_label = "Paused for this month"
                    health = "paused"

                budgeted_categories.append({
                    "category_id": cat.id,
                    "category_name": cat.name,
                    "color": cat.color or "#6366f1",
                    "icon": cat.icon or "Tag",
                    "is_system": bool(cat.is_system),
                    "is_obligation": is_obligation,
                    "status": st,
                    "repeat_monthly": bool(cfg.get("repeat_monthly", True)),
                    "source": cfg.get("source", "recurring"),
                    "monthly_budget": money_float(q2(b_amt)),
                    "spent_aed": money_float(q2(spent_d)),
                    "gross_aed": money_float(q2(gross_d)),
                    "refund_aed": money_float(q2(refund_d)),
                    "transaction_count": tx_cnt,
                    "over_by_aed": money_float(over_d),
                    "remaining_aed": money_float(rem_d),
                    "raw_used_pct": round(raw_pct, 1),
                    "bar_pct": round(bar_pct, 1),
                    "health": health,
                    "status_label": status_label,
                })
            else:
                spent_in_unbudgeted_cats += spent_d
                categories_without_budgets.append({
                    "category_id": cat.id,
                    "category_name": cat.name,
                    "color": cat.color or "#6366f1",
                    "icon": cat.icon or "Tag",
                    "is_system": bool(cat.is_system),
                    "spent_aed": money_float(q2(spent_d)),
                    "transaction_count": tx_cnt,
                })

        # Prioritise categories exceeding their budgets, then highest % used, then paused
        health_order = {"over": 0, "warning": 1, "on_track": 2, "paused": 3}
        budgeted_categories.sort(
            key=lambda x: (
                health_order.get(x["health"], 9),
                -x["over_by_aed"],
                -x["raw_used_pct"],
                -x["spent_aed"],
            )
        )
        categories_without_budgets.sort(key=lambda x: (-x["spent_aed"], x["category_name"]))

        # Summary 3-Card Computation (NEVER adding overall target + category budgets together!)
        total_purchases_after_refunds = D(cur_agg["consumer_purchasing_spend"])
        has_independent_target = overall_cfg["status"] == "active" and overall_cfg["amount_aed"] is not None and D(overall_cfg["amount_aed"]) > ZERO

        if has_independent_target:
            summary_mode = "overall_target"
            summary_budget_label = "Monthly Budget (Overall Target)"
            summary_budget = D(overall_cfg["amount_aed"])
            summary_spent = total_purchases_after_refunds
            summary_scope_note = (
                f"Tracking all eligible purchases against your overall monthly target. "
                f"Category budgets total AED {money_float(q2(sum_active_cat_budgets)):,.2f} separately."
                if sum_active_cat_budgets > ZERO
                else "Tracking all eligible purchases against your independent overall monthly target."
            )
        else:
            summary_mode = "budgeted_categories"
            summary_budget_label = "Budgeted Categories"
            summary_budget = q2(sum_active_cat_budgets)
            summary_spent = q2(spent_in_budgeted_cats)
            summary_scope_note = (
                "Total of your active category budgets. Spending shown matches only those budgeted categories; unbudgeted spending is shown separately."
            )

        summary_remaining = q2(summary_budget - summary_spent) if summary_budget > ZERO else ZERO
        summary_over = q2(max(ZERO, summary_spent - summary_budget)) if summary_budget > ZERO else ZERO
        summary_raw_pct = float((summary_spent / summary_budget) * Decimal("100")) if summary_budget > ZERO else 0.0
        summary_bar_pct = min(100.0, summary_raw_pct)

        # Card scope explanation when global card filter is active
        card_scope_warning = None
        if self.card_id and self.agg.cards:
            c0 = self.agg.cards[0]
            card_scope_warning = (
                f"Card filter active: showing spending for {c0.bank} {c0.name} (•••• {c0.last4}) only, "
                f"compared against your all-cards monthly budgets."
            )

        # Separate monitoring for EMI commitments, Interest & Fees, Annual Expenses & Cashback
        annual_spend = ZERO
        for e in self.agg.active_entries(start_date=window.start_date, end_date=window.end_date):
            if e.kind == "purchase" and not e.is_financed_original_excluded:
                if (getattr(e.tx, "spending_attribute", "regular") or "regular").lower() == "annual" or (
                    (e.category_name or "").strip().lower() == "annual payments"
                ):
                    annual_spend += e.amount

        obligations_monitoring = {
            "emi_commitments_aed": cur_agg["emi_principal"],
            "interest_and_fees_aed": cur_agg["total_finance_and_fees"],
            "annual_expenses_aed": money_float(q2(annual_spend)),
            "card_repayments_aed": cur_agg["card_repayments"],
            "cashback_credits_aed": cur_agg["cashback_credits"],
            "merchant_refunds_aed": cur_agg["merchant_refunds"],
            "note": "Monitored separately from everyday category budgets so repayments, EMIs, and bank fees never distort retail budgets.",
        }

        # Optional Daily Spending Allowance (provisional / honest when incomplete or stale!)
        daily_allowance = None
        if prefs.daily_allowance_enabled and eff_month == cur_m_key and summary_budget > ZERO:
            days_in_mo = calendar.monthrange(yr, mo)[1]
            rem_days = max(1, days_in_mo - self.today.day + 1)
            if not has_spending_coverage:
                daily_allowance = {
                    "available": False,
                    "is_provisional": True,
                    "amount_per_day_aed": None,
                    "remaining_days": rem_days,
                    "reason": "Import a current-month statement to estimate your daily spending allowance.",
                }
            else:
                rem_for_daily = max(ZERO, summary_budget - summary_spent)
                per_day = q2(rem_for_daily / Decimal(str(rem_days)))
                daily_allowance = {
                    "available": True,
                    "is_provisional": True,
                    "amount_per_day_aed": money_float(per_day),
                    "remaining_budget_aed": money_float(rem_for_daily),
                    "remaining_days": rem_days,
                    "formula": f"Remaining {summary_budget_label} ({money_float(rem_for_daily):,.2f}) ÷ {rem_days} remaining days",
                    "note": "Provisional estimate based on imported statements (not live card feeds). Fixed EMIs and repayments are not double-counted.",
                }

        # Budget alerts (deduplicated)
        triggered_alerts = self._evaluate_and_log_alerts(eff_month, budgeted_categories, prefs, has_spending_coverage)

        # Latest available month with actual data
        latest_avail_key = None
        latest_avail_label = None
        all_tx = self.agg.active_entries()
        if all_tx:
            max_d = max(e.tx.date for e in all_tx)
            latest_avail_key = f"{max_d.year:04d}-{max_d.month:02d}"
            latest_avail_label = date(max_d.year, max_d.month, 1).strftime("%B %Y")

        return {
            "month_key": eff_month,
            "month_label": ms.strftime("%B %Y"),
            "period_start": ms.isoformat(),
            "period_end": me.isoformat(),
            "is_current_month": eff_month == cur_m_key,
            "is_incomplete_month": window.is_incomplete_month,
            "data_state": data_state,
            "has_spending_coverage": has_spending_coverage,
            "latest_available_month_key": latest_avail_key,
            "latest_available_month_label": latest_avail_label,
            "available_months": available_months,
            "statement_coverage": coverage,
            "card_scope_warning": card_scope_warning,
            "summary": {
                "mode": summary_mode,
                "budget_label": summary_budget_label,
                "monthly_budget_aed": money_float(summary_budget),
                "spent_so_far_aed": money_float(summary_spent),
                "remaining_budget_aed": money_float(summary_remaining),
                "over_by_aed": money_float(summary_over),
                "raw_used_pct": round(summary_raw_pct, 1),
                "bar_pct": round(summary_bar_pct, 1),
                "scope_note": summary_scope_note,
                "overall_target_aed": overall_cfg["amount_aed"],
                "overall_target_status": overall_cfg["status"],
                "category_budgets_sum_aed": money_float(q2(sum_active_cat_budgets)),
                "total_purchases_after_refunds_aed": money_float(total_purchases_after_refunds),
                "unbudgeted_spending_aed": money_float(q2(max(ZERO, spent_in_unbudgeted_cats))),
                "exceeded_count": sum(1 for c in budgeted_categories if c["health"] == "over"),
                "budgeted_count": len(budgeted_categories),
            },
            "budgeted_categories": budgeted_categories,
            "categories_without_budgets": categories_without_budgets,
            "obligations_monitoring": obligations_monitoring,
            "daily_allowance": daily_allowance,
            "alerts": {
                "enabled": bool(prefs.budget_alerts_enabled),
                "thresholds": _safe_json_list(prefs.alert_thresholds_json, [80, 100]),
                "daily_allowance_enabled": bool(prefs.daily_allowance_enabled),
                "triggered": triggered_alerts,
            },
            "annual_plans": self.list_annual_plans(),
        }

    # --- BUDGET EDITING & HISTORY ---

    def save_category_budget(
        self,
        category_id: int,
        month_key: str,
        monthly_budget: float,
        status: str = "active",  # active | paused | intentional_zero | removed
        scope: str = "this_and_future",  # this_month_only | this_and_future
        repeat_monthly: bool = True,
    ) -> Dict[str, Any]:
        cat = (
            self.db.query(Category)
            .filter(
                Category.id == category_id,
                or_(Category.user_id.is_(None), Category.user_id == self.user_id),
            )
            .first()
        )
        if not cat:
            raise ValueError("Category not found")
        if (cat.name or "").strip().lower() in BUDGET_EXCLUDED_CATEGORIES:
            raise ValueError("Payment & Refund represents repayments and refunds and cannot be set as a spending budget.")

        clean_status = (status or "active").strip().lower()
        if clean_status not in ("active", "paused", "intentional_zero", "removed"):
            clean_status = "active"
        clean_amt = max(0.0, round(float(monthly_budget or 0.0), 2))
        if clean_status == "intentional_zero":
            clean_amt = 0.0
        if clean_status == "removed":
            clean_amt = 0.0

        # Capture previous state for Undo
        prev_eff, _ = self._resolve_budget_config_for_month(month_key)
        prev_state = prev_eff.get(category_id)

        # Preserve historical performance: if changing 'this_and_future' and prior months exist with transactions
        # without an explicit snapshot, freeze their prior value into MonthlyBudgetHistory before mutating recurring default!
        if scope == "this_and_future" and prev_state is not None:
            prior_tx_months = {
                f"{e.tx.date.year:04d}-{e.tx.date.month:02d}"
                for e in self.agg.active_entries()
                if f"{e.tx.date.year:04d}-{e.tx.date.month:02d}" < month_key
            }
            for pmk in prior_tx_months:
                exists = (
                    self.db.query(MonthlyBudgetHistory)
                    .filter(
                        MonthlyBudgetHistory.user_id == self.user_id,
                        MonthlyBudgetHistory.month_key == pmk,
                        MonthlyBudgetHistory.category_id == category_id,
                        MonthlyBudgetHistory.is_overall_target.is_(False),
                    )
                    .first()
                )
                if not exists:
                    self.db.add(
                        MonthlyBudgetHistory(
                            user_id=self.user_id,
                            month_key=pmk,
                            category_id=category_id,
                            is_overall_target=False,
                            budget_amount=float(prev_state["monthly_budget"]),
                            status=prev_state["status"],
                        )
                    )

        # Upsert month snapshot for `month_key`
        snap = (
            self.db.query(MonthlyBudgetHistory)
            .filter(
                MonthlyBudgetHistory.user_id == self.user_id,
                MonthlyBudgetHistory.month_key == month_key,
                MonthlyBudgetHistory.category_id == category_id,
                MonthlyBudgetHistory.is_overall_target.is_(False),
            )
            .first()
        )
        if snap:
            snap.budget_amount = clean_amt
            snap.status = clean_status
            snap.updated_at = datetime.utcnow()
        else:
            self.db.add(
                MonthlyBudgetHistory(
                    user_id=self.user_id,
                    month_key=month_key,
                    category_id=category_id,
                    is_overall_target=False,
                    budget_amount=clean_amt,
                    status=clean_status,
                )
            )

        # If scope == 'this_and_future', also update recurring UserCategoryBudget
        if scope == "this_and_future":
            ub = (
                self.db.query(UserCategoryBudget)
                .filter(
                    UserCategoryBudget.user_id == self.user_id,
                    UserCategoryBudget.category_id == category_id,
                )
                .first()
            )
            if clean_status == "removed":
                if ub:
                    self.db.delete(ub)
                if cat.user_id == self.user_id:
                    cat.monthly_budget = 0.0
            else:
                if ub:
                    ub.monthly_budget = clean_amt
                    ub.status = clean_status
                    ub.repeat_monthly = bool(repeat_monthly)
                    ub.updated_at = datetime.utcnow()
                else:
                    self.db.add(
                        UserCategoryBudget(
                            user_id=self.user_id,
                            category_id=category_id,
                            monthly_budget=clean_amt,
                            status=clean_status,
                            repeat_monthly=bool(repeat_monthly),
                        )
                    )
                if cat.user_id == self.user_id:
                    cat.monthly_budget = clean_amt

        self.db.commit()
        return {
            "status": "success",
            "category_id": category_id,
            "month_key": month_key,
            "scope": scope,
            "previous_state": prev_state,
        }

    def save_overall_target(
        self,
        month_key: str,
        amount_aed: Optional[float],
        status: str = "active",  # active | paused | removed
        scope: str = "this_and_future",
    ) -> Dict[str, Any]:
        prefs = self.get_or_create_prefs()
        clean_st = (status or "active").strip().lower()
        clean_amt = max(0.0, round(float(amount_aed or 0.0), 2)) if amount_aed is not None else 0.0
        if clean_st == "removed" or (clean_st == "active" and clean_amt <= 0):
            clean_st = "removed"
            clean_amt = 0.0

        snap = (
            self.db.query(MonthlyBudgetHistory)
            .filter(
                MonthlyBudgetHistory.user_id == self.user_id,
                MonthlyBudgetHistory.month_key == month_key,
                MonthlyBudgetHistory.is_overall_target.is_(True),
            )
            .first()
        )
        if snap:
            snap.budget_amount = clean_amt
            snap.status = clean_st
            snap.updated_at = datetime.utcnow()
        else:
            self.db.add(
                MonthlyBudgetHistory(
                    user_id=self.user_id,
                    month_key=month_key,
                    category_id=None,
                    is_overall_target=True,
                    budget_amount=clean_amt,
                    status=clean_st,
                )
            )

        if scope == "this_and_future":
            if clean_st == "removed":
                prefs.overall_monthly_target_aed = None
                prefs.overall_target_status = "none"
            else:
                prefs.overall_monthly_target_aed = clean_amt
                prefs.overall_target_status = clean_st
            prefs.updated_at = datetime.utcnow()

        self.db.commit()
        return {"status": "success", "month_key": month_key, "overall_target_aed": clean_amt if clean_st != "removed" else None}

    def copy_last_month_budgets(self, target_month_key: str) -> Dict[str, Any]:
        yr, mo = int(target_month_key[:4]), int(target_month_key[5:7])
        py, pm = shift_month(yr, mo, -1)
        prev_key = f"{py:04d}-{pm:02d}"
        prev_cats, prev_overall = self._resolve_budget_config_for_month(prev_key)
        copied = 0
        for cid, cfg in prev_cats.items():
            self.save_category_budget(
                category_id=cid,
                month_key=target_month_key,
                monthly_budget=cfg["monthly_budget"],
                status=cfg["status"],
                scope="this_month_only",
                repeat_monthly=cfg.get("repeat_monthly", True),
            )
            copied += 1
        if prev_overall["status"] in ("active", "paused") and prev_overall["amount_aed"]:
            self.save_overall_target(
                month_key=target_month_key,
                amount_aed=prev_overall["amount_aed"],
                status=prev_overall["status"],
                scope="this_month_only",
            )
        return {"status": "success", "source_month": prev_key, "target_month": target_month_key, "copied_count": copied}

    # --- AUTOMATIC BUDGET RECOMMENDATIONS ("Suggest My Budget") ---

    def suggest_budget(
        self,
        mode: str = "reduce_10",  # maintain | reduce_5 | reduce_10 | reduce_20 | custom_target
        custom_savings_target_aed: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Compute honest, editable budget suggestions from complete historical calendar months only.
        Never reduces essential/unavoidable expenses (Medical, School Fees, Insurance, Utilities,
        EMI principal, Interest/Fees) and excludes one-time/annual tagged purchases.
        """
        # Identify complete historical calendar months (strictly before current ongoing month)
        cur_m_key = f"{self.today.year:04d}-{self.today.month:02d}"
        month_keys_with_data = sorted({
            f"{e.tx.date.year:04d}-{e.tx.date.month:02d}"
            for e in self.agg.active_entries()
            if f"{e.tx.date.year:04d}-{e.tx.date.month:02d}" < cur_m_key
        })

        # Take up to last 6 complete months
        analysed_months = month_keys_with_data[-6:]
        if not analysed_months:
            return {
                "has_sufficient_history": False,
                "months_analysed": [],
                "months_analysed_count": 0,
                "message": "We need at least one complete month of imported statements before recommending budgets. You can still set your budgets manually anytime.",
                "recommendations": [],
                "total_historical_avg_aed": 0.0,
                "total_suggested_aed": 0.0,
                "total_potential_reduction_aed": 0.0,
            }

        m_cnt = Decimal(str(len(analysed_months)))
        cat_totals: Dict[int, Decimal] = defaultdict(lambda: ZERO)
        cat_meta: Dict[int, Category] = {}
        excluded_one_time_amt = ZERO
        excluded_essential_amt = ZERO

        for mk in analysed_months:
            y, m = int(mk[:4]), int(mk[5:7])
            ms, me = month_bounds(y, m)
            for e in self.agg.active_entries(start_date=ms, end_date=me):
                if e.kind != "purchase" or e.is_financed_original_excluded:
                    continue
                tx_attr = (getattr(e.tx, "spending_attribute", "regular") or "regular").strip().lower()
                if tx_attr in ("one_time", "annual"):
                    excluded_one_time_amt += e.amount
                    continue
                if e.category_id is None:
                    continue
                cat_obj = self.agg.categories.get(e.category_id)
                if not cat_obj:
                    continue
                clow = (cat_obj.name or "").strip().lower()
                if clow in BUDGET_EXCLUDED_CATEGORIES or clow in OBLIGATION_CATEGORIES:
                    continue
                cat_totals[cat_obj.id] += e.amount
                cat_meta[cat_obj.id] = cat_obj
            # Subtract refunds matched to categories in same month
            win = self.agg.resolve_window(month=mk)
            cb = self.agg.category_breakdown(window=win, metric_mode="purchases_only")
            for c_item in cb["categories"]:
                cid = c_item["category_id"]
                if cid in cat_totals and D(c_item["refund_amount"]) > ZERO:
                    cat_totals[cid] = max(ZERO, cat_totals[cid] - D(c_item["refund_amount"]))

        discretionary_total_avg = ZERO
        prelim = []
        for cid, tot in cat_totals.items():
            if tot <= ZERO:
                continue
            avg_d = q2(tot / m_cnt)
            cat_obj = cat_meta[cid]
            clow = (cat_obj.name or "").strip().lower()
            is_essential = clow in ESSENTIAL_NON_REDUCIBLE_CATEGORIES
            if is_essential:
                excluded_essential_amt += avg_d
            else:
                discretionary_total_avg += avg_d
            prelim.append((cat_obj, avg_d, is_essential))

        # Determine reduction rate on adjustable (discretionary) categories only
        mode_low = (mode or "reduce_10").strip().lower()
        if mode_low == "maintain":
            red_rate = ZERO
        elif mode_low == "reduce_5":
            red_rate = Decimal("0.05")
        elif mode_low == "reduce_20":
            red_rate = Decimal("0.20")
        elif mode_low == "custom_target" and custom_savings_target_aed and custom_savings_target_aed > 0 and discretionary_total_avg > ZERO:
            req_rate = D(custom_savings_target_aed) / discretionary_total_avg
            red_rate = min(Decimal("0.40"), max(ZERO, req_rate))
        else:
            red_rate = Decimal("0.10")

        recs = []
        tot_avg = ZERO
        tot_sugg = ZERO
        tot_red = ZERO
        for cat_obj, avg_d, is_essential in sorted(prelim, key=lambda x: x[1], reverse=True):
            if is_essential:
                sugg_d = avg_d
                pot_red = ZERO
                note = "Essential expense — kept at historical average (editable)"
            else:
                sugg_d = q2(avg_d * (Decimal("1") - red_rate))
                # Round neatly to nearest AED 10 when >= 50 for customer readability
                if sugg_d >= Decimal("50"):
                    sugg_d = (sugg_d / Decimal("10")).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * Decimal("10")
                pot_red = q2(max(ZERO, avg_d - sugg_d))
                note = "Adjustable discretionary category" if pot_red > ZERO else "Maintained at historical average"

            tot_avg += avg_d
            tot_sugg += sugg_d
            tot_red += pot_red
            recs.append({
                "category_id": cat_obj.id,
                "category_name": cat_obj.name,
                "color": cat_obj.color or "#6366f1",
                "icon": cat_obj.icon or "Tag",
                "is_essential": is_essential,
                "historical_monthly_avg_aed": money_float(avg_d),
                "suggested_budget_aed": money_float(sugg_d),
                "potential_reduction_aed": money_float(pot_red),
                "note": note,
            })

        return {
            "has_sufficient_history": True,
            "mode": mode_low,
            "months_analysed": [
                {"month_key": mk, "label": date(int(mk[:4]), int(mk[5:7]), 1).strftime("%b %Y")}
                for mk in analysed_months
            ],
            "months_analysed_count": len(analysed_months),
            "recommendations": recs,
            "total_historical_avg_aed": money_float(q2(tot_avg)),
            "total_suggested_aed": money_float(q2(tot_sugg)),
            "total_potential_reduction_aed": money_float(q2(tot_red)),
            "excluded_one_time_and_annual_aed": money_float(q2(excluded_one_time_amt)),
            "disclaimer": (
                "Suggested reductions are editable planning estimates based on complete past months — "
                "never guaranteed savings. Essential expenses, EMIs, and repayments are never reduced automatically."
            ),
        }

    # --- REMEMBERED MERCHANTS (SIMPLIFIED RULES + OVERLAP / CONFLICT AUDIT) ---

    def _rule_patterns(self, rule: CategoryRule) -> List[str]:
        pats = [rule.pattern]
        for a in _safe_json_list(getattr(rule, "aliases_json", None), []):
            if a and str(a).upper() not in {p.upper() for p in pats}:
                pats.append(str(a).upper())
        return pats

    def _count_matching_transactions(self, patterns: List[str], match_type: str = "contains") -> int:
        txs = (
            self.db.query(Transaction)
            .filter(Transaction.user_id == self.user_id)
            .all()
        )
        matched_ids = set()
        for tx in txs:
            desc = tx.description or ""
            for pat in patterns:
                if match_type == "exact":
                    ok = desc.strip().upper() == pat.strip().upper()
                elif match_type == "starts_with":
                    ok = desc.strip().upper().startswith(pat.strip().upper())
                elif match_type == "regex":
                    try:
                        ok = bool(re.search(pat, desc, re.IGNORECASE))
                    except re.error:
                        ok = False
                else:
                    # Safe token-aware matching: prevents 'SPA' from matching 'SPARDHA'!
                    ok = keyword_matches_description(pat, desc)
                if ok:
                    matched_ids.add(tx.id)
                    break
        return len(matched_ids)

    def remembered_merchants_overview(self) -> Dict[str, Any]:
        """Return customer-friendly Remembered Merchants list + verified overlap/conflict suggestions."""
        rules = (
            self.db.query(CategoryRule)
            .filter(CategoryRule.user_id == self.user_id)
            .order_by(CategoryRule.priority.desc(), CategoryRule.id.desc())
            .all()
        )

        items = []
        for r in rules:
            pats = self._rule_patterns(r)
            friendly = (getattr(r, "friendly_name", None) or "").strip() or normalize_display_merchant(r.pattern)
            tx_cnt = self._count_matching_transactions(pats, r.match_type or "contains")
            items.append({
                "id": r.id,
                "friendly_name": friendly,
                "pattern": r.pattern,
                "aliases": pats[1:],
                "match_type": r.match_type,
                "category_id": r.category_id,
                "category_name": r.category.name if r.category else "Other",
                "category_color": r.category.color if r.category else "#64748b",
                "is_active": bool(r.is_active),
                "matched_transactions_count": tx_cnt,
            })

        # Detect overlapping rules (e.g. AARAAMAM & AARAAMAM DUBAI ARE; NWZ WESTZONE & NEW WEST ZONE)
        visited = set()
        overlap_groups = []
        for i, ra in enumerate(items):
            if ra["id"] in visited:
                continue
            group = [ra]
            for j in range(i + 1, len(items)):
                rb = items[j]
                if rb["id"] in visited:
                    continue
                if _rules_overlap(ra["pattern"], rb["pattern"]):
                    group.append(rb)
            if len(group) >= 2:
                for g in group:
                    visited.add(g["id"])
                cat_ids = {g["category_id"] for g in group}
                has_conflict = len(cat_ids) > 1
                all_pats = []
                for g in group:
                    all_pats.extend([g["pattern"], *g["aliases"]])
                affected_cnt = self._count_matching_transactions(all_pats, "contains")
                # Pick cleanest friendly name (prefer shortest readable name)
                suggested_name = min((g["friendly_name"] for g in group), key=len)
                overlap_groups.append({
                    "suggested_friendly_name": suggested_name,
                    "primary_rule_id": group[0]["id"],
                    "merge_rule_ids": [g["id"] for g in group[1:]],
                    "rules": group,
                    "has_category_conflict": has_conflict,
                    "conflict_categories": sorted({g["category_name"] for g in group}),
                    "affected_transactions_count": affected_cnt,
                })

        # Recent distinct merchants from user transactions for quick "Remember a merchant" picker
        seen_m: Dict[str, Dict[str, Any]] = {}
        existing_pats = {r.pattern.upper() for r in rules}
        for e in reversed(self.agg.active_entries()):
            if e.kind != "purchase":
                continue
            pat = extract_merchant_pattern(e.tx.description or "")
            if not pat or pat.upper() in existing_pats or pat in seen_m:
                continue
            seen_m[pat] = {
                "merchant_pattern": pat,
                "friendly_name": normalize_display_merchant(e.tx.description or ""),
                "current_category_id": e.category_id,
                "current_category_name": e.category_name,
            }
            if len(seen_m) >= 30:
                break

        return {
            "merchants": items,
            "overlap_groups": overlap_groups,
            "conflict_count": sum(1 for g in overlap_groups if g["has_category_conflict"]),
            "suggested_merchants_to_remember": list(seen_m.values()),
        }

    def merge_rules(
        self,
        primary_rule_id: int,
        merge_rule_ids: List[int],
        target_category_id: int,
        friendly_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Group verified merchant variations under one merchant identity, preserving aliases & transactions."""
        primary = (
            self.db.query(CategoryRule)
            .filter(CategoryRule.id == primary_rule_id, CategoryRule.user_id == self.user_id)
            .first()
        )
        if not primary:
            raise ValueError("Primary merchant rule not found")

        cat = (
            self.db.query(Category)
            .filter(
                Category.id == target_category_id,
                or_(Category.user_id.is_(None), Category.user_id == self.user_id),
            )
            .first()
        )
        if not cat:
            raise ValueError("Target category not found")

        aliases = list(self._rule_patterns(primary))
        merged_count = 0
        for mid in merge_rule_ids:
            if mid == primary_rule_id:
                continue
            other = (
                self.db.query(CategoryRule)
                .filter(CategoryRule.id == mid, CategoryRule.user_id == self.user_id)
                .first()
            )
            if not other:
                continue
            for p in self._rule_patterns(other):
                if p.upper() not in {x.upper() for x in aliases}:
                    aliases.append(p.upper())
            self.db.delete(other)
            merged_count += 1

        primary.category_id = target_category_id
        primary.friendly_name = (friendly_name or "").strip() or normalize_display_merchant(primary.pattern)
        primary.aliases_json = json.dumps(aliases[1:])
        self.db.commit()
        return {
            "status": "success",
            "primary_rule_id": primary.id,
            "merged_count": merged_count,
            "aliases": aliases[1:],
        }

    # --- ANNUAL & IRREGULAR EXPENSE PLANNER ---

    def list_annual_plans(self) -> List[Dict[str, Any]]:
        plans = (
            self.db.query(AnnualExpensePlan)
            .filter(AnnualExpensePlan.user_id == self.user_id)
            .order_by(AnnualExpensePlan.expected_date.asc())
            .all()
        )
        out = []
        for p in plans:
            exp_amt = D(p.expected_amount_aed)
            aside = D(p.amount_set_aside_aed or 0.0)
            remaining = q2(max(ZERO, exp_amt - aside))
            days_left = (p.expected_date - self.today).days
            months_left = max(1, (p.expected_date.year - self.today.year) * 12 + (p.expected_date.month - self.today.month))
            if days_left <= 0:
                months_left = 1
            monthly_reserve = q2(remaining / Decimal(str(months_left))) if remaining > ZERO else ZERO
            pct_saved = float(min(Decimal("100"), (aside / exp_amt * Decimal("100")))) if exp_amt > ZERO else 0.0
            out.append({
                "id": p.id,
                "title": p.title,
                "category_name": p.category_name,
                "expected_amount_aed": money_float(q2(exp_amt)),
                "expected_date": p.expected_date.isoformat(),
                "amount_set_aside_aed": money_float(q2(aside)),
                "remaining_amount_aed": money_float(remaining),
                "months_remaining": months_left,
                "suggested_monthly_reserve_aed": money_float(monthly_reserve),
                "progress_pct": round(pct_saved, 1),
                "notes": p.notes,
            })
        return out
