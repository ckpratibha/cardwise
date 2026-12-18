"""
CardWise — Maximum Credit Days Calculator Service.

Lightweight, strictly verified billing-cycle calculator embedded inside
Cashback Optimiser → "Which Card Should I Use?" when the user chooses
"Maximum Credit Days" as their priority.

Design & accuracy guarantees:
  - Uses ONLY verified statement closing dates and verified payment due dates
    (from CreditCard statement fields, verified billing cycle day, or imported
    StatementImport date ranges paired with a verified statement_due_date).
  - NEVER guesses billing dates from hardcoded column defaults
    (billing_cycle_day=1 / payment_due_day=25) or unverified grace-day fallbacks.
  - Properly handles month-end closing dates (28/29/30/31 clamping & leap years)
    without losing the card's true closing day across short months.
  - Accounts for transaction posting uncertainty (0–2 days before or on statement
    closing): ranks conservatively using the earliest expected due date while
    clearly disclosing the possible next-cycle due date if posting takes 1–3 days.
  - NEVER guarantees an interest-free period; always includes a plain-English
    disclaimer about issuer terms, posting timing, and full prior-balance payment.
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from ..models import CreditCard, StatementImport
from .financial_aggregation import shift_month, uae_today
from .my_cards_service import _next_date_on_day_after, _standardised_card_title

MIN_VERIFIED_GRACE_DAYS = 10
MAX_VERIFIED_GRACE_DAYS = 40
POSTING_CUTOFF_WINDOW_DAYS = 2

CREDIT_DAYS_WARNING = (
    "Estimated repayment dates and credit days are for planning only and do not guarantee "
    "an interest-free period. Actual due dates and interest eligibility depend on your bank's "
    "terms, merchant posting date, and paying your previous statement balance in full."
)


def _format_human_date(d: date) -> str:
    return f"{d.day} {d.strftime('%b %Y')}"


def _card_display_name(card: CreditCard) -> str:
    title, _ = _standardised_card_title(card)
    last4 = (card.last4 or "").strip()
    if last4 and last4 not in title:
        return f"{title} ending {last4}"
    return title


def _previous_date_on_day_before(day_of_month: int, ref: date) -> date:
    """Return the latest calendar date strictly before `ref` matching `day_of_month` (clamped)."""
    d_clamped = max(1, min(31, int(day_of_month)))
    cand = date(ref.year, ref.month, min(d_clamped, calendar.monthrange(ref.year, ref.month)[1]))
    if cand >= ref:
        py, pm = shift_month(ref.year, ref.month, -1)
        cand = date(py, pm, min(d_clamped, calendar.monthrange(py, pm)[1]))
    return cand


def _next_cycle_close_from_day(stmt_close: date, closing_day: int) -> date:
    """Advance one calendar month from `stmt_close` while preserving the un-clamped `closing_day`."""
    ny, nm = shift_month(stmt_close.year, stmt_close.month, 1)
    max_day = calendar.monthrange(ny, nm)[1]
    return date(ny, nm, min(max(1, min(31, int(closing_day))), max_day))


def _is_card_active(card: CreditCard) -> bool:
    st = (getattr(card, "card_status", None) or "").strip().lower()
    if st in ("archived", "closed"):
        return False
    return bool(card.is_active)


def _resolve_verified_billing_dates(
    card: CreditCard,
    card_imports: List[StatementImport],
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """
    Strictly resolve verified statement closing day and payment grace window.

    Returns:
      (verified_dict, None) on success, or
      (None, unavailable_reason) if reliable verified billing dates are missing.
    """
    # 1. Verified statement closing date / day
    closing_ref: Optional[date] = None
    closing_day: Optional[int] = None
    closing_source: Optional[str] = None

    if card.statement_period_end is not None:
        closing_ref = card.statement_period_end
        closing_day = closing_ref.day
        closing_source = "statement_period_end"
    elif card.statement_issue_date is not None:
        closing_ref = card.statement_issue_date
        closing_day = closing_ref.day
        closing_source = "statement_issue_date"
    else:
        for imp in card_imports:
            if imp.date_range_end is not None:
                closing_ref = imp.date_range_end
                closing_day = closing_ref.day
                closing_source = "imported_statement"
                break

    if closing_day is None and getattr(card, "billing_cycle_day_verified", False):
        raw_day = int(card.billing_cycle_day or 0)
        if 1 <= raw_day <= 31:
            closing_day = raw_day
            closing_source = "verified_cycle_day"

    # 2. Verified statement payment due date
    due_ref: Optional[date] = card.statement_due_date

    if closing_day is None and due_ref is None:
        return None, "No imported statement with verified closing and payment due dates."
    if closing_day is None:
        return None, "Verified statement closing date is not available."
    if due_ref is None:
        return None, "Verified payment due date is not available."

    # 3. Derive verified grace window (days between statement closing date and payment due date)
    grace_days: Optional[int] = None
    matched_close_ref: Optional[date] = None

    if closing_ref is not None:
        diff = (due_ref - closing_ref).days
        if MIN_VERIFIED_GRACE_DAYS <= diff <= MAX_VERIFIED_GRACE_DAYS:
            grace_days = diff
            matched_close_ref = closing_ref

    if grace_days is None:
        for imp in card_imports:
            if imp.date_range_end is not None:
                diff = (due_ref - imp.date_range_end).days
                if MIN_VERIFIED_GRACE_DAYS <= diff <= MAX_VERIFIED_GRACE_DAYS:
                    grace_days = diff
                    matched_close_ref = imp.date_range_end
                    break

    if grace_days is None:
        projected_close = _previous_date_on_day_before(closing_day, due_ref)
        diff = (due_ref - projected_close).days
        if MIN_VERIFIED_GRACE_DAYS <= diff <= MAX_VERIFIED_GRACE_DAYS:
            grace_days = diff
            matched_close_ref = projected_close

    if grace_days is None:
        return None, "Statement closing date and payment due date could not be reliably matched."

    return (
        {
            "closing_day": closing_day,
            "closing_ref": matched_close_ref or closing_ref,
            "closing_source": closing_source,
            "due_ref": due_ref,
            "grace_days": grace_days,
        },
        None,
    )


class CreditDaysService:
    """Rank a user's active credit cards by estimated repayment days for a purchase date."""

    def __init__(self, db: Session, user_id: int, as_of: Optional[date] = None):
        self.db = db
        self.user_id = user_id
        self.today = as_of or uae_today()

    def recommend_for_purchase_date(
        self,
        purchase_date: Optional[date] = None,
        amount_aed: Optional[float] = None,
    ) -> Dict[str, Any]:
        p_date = purchase_date or self.today

        all_cards = (
            self.db.query(CreditCard)
            .filter(CreditCard.user_id == self.user_id)
            .order_by(CreditCard.id.asc())
            .all()
        )
        active_cards = [c for c in all_cards if _is_card_active(c)]

        all_imports = (
            self.db.query(StatementImport)
            .filter(StatementImport.user_id == self.user_id)
            .order_by(
                StatementImport.date_range_end.desc(),
                StatementImport.import_timestamp.desc(),
            )
            .all()
        )
        imports_by_card: Dict[int, List[StatementImport]] = defaultdict(list)
        for imp in all_imports:
            imports_by_card[imp.card_id].append(imp)

        eligible_cards: List[Dict[str, Any]] = []
        unavailable_cards: List[Dict[str, Any]] = []

        for card in active_cards:
            display_name = _card_display_name(card)
            verified, unavailable_reason = _resolve_verified_billing_dates(
                card=card,
                card_imports=imports_by_card.get(card.id, []),
            )
            if not verified:
                unavailable_cards.append(
                    {
                        "card_id": card.id,
                        "display_name": display_name,
                        "bank": card.bank,
                        "last4": card.last4,
                        "status": "billing_dates_unavailable",
                        "status_label": "Billing dates unavailable",
                        "reason": unavailable_reason or "Billing dates unavailable.",
                    }
                )
                continue

            closing_day = int(verified["closing_day"])
            grace_days = int(verified["grace_days"])
            closing_ref: Optional[date] = verified["closing_ref"]
            due_ref: date = verified["due_ref"]

            stmt_close = _next_date_on_day_after(closing_day, p_date)
            expected_due = stmt_close + timedelta(days=grace_days)
            estimated_days = (expected_due - p_date).days

            days_until_close = (stmt_close - p_date).days
            posting_near_cutoff = 0 <= days_until_close <= POSTING_CUTOFF_WINDOW_DAYS

            next_stmt_close = _next_cycle_close_from_day(stmt_close, closing_day)
            next_expected_due = next_stmt_close + timedelta(days=grace_days)
            next_cycle_days = (next_expected_due - p_date).days

            month_max_day = calendar.monthrange(stmt_close.year, stmt_close.month)[1]
            month_end_adjusted = closing_day > month_max_day

            close_label = _format_human_date(stmt_close)
            if month_end_adjusted:
                close_label = f"{close_label} (adjusted from day {closing_day})"

            grace_basis = (
                f"{grace_days} days after closing (verified from {_format_human_date(closing_ref)} → {_format_human_date(due_ref)})"
                if closing_ref
                else f"{grace_days} days after closing"
            )

            breakdown = [
                {"label": "Purchase date", "value": _format_human_date(p_date)},
                {"label": "Expected statement closing date", "value": close_label},
                {"label": "Verified payment window", "value": grace_basis},
                {"label": "Expected payment date", "value": _format_human_date(expected_due)},
                {"label": "Estimated repayment days", "value": f"{estimated_days} days"},
            ]

            notes: List[str] = []
            if posting_near_cutoff:
                notes.append(
                    f"This purchase date is within {days_until_close} "
                    f"{'day' if days_until_close == 1 else 'days'} of the statement closing date "
                    f"({_format_human_date(stmt_close)}). Because card transactions typically take "
                    f"1–3 business days to post, a delayed posting could move it to the next cycle "
                    f"(closing {_format_human_date(next_stmt_close)}, expected payment "
                    f"{_format_human_date(next_expected_due)}, about {next_cycle_days} days). "
                    f"We rank conservatively using the earlier payment date."
                )
            else:
                notes.append(
                    f"Card transactions typically take 1–3 business days to post. Purchases made well "
                    f"before {_format_human_date(stmt_close)} normally appear on that statement."
                )

            if month_end_adjusted:
                notes.append(
                    f"This card closes around day {closing_day}; for shorter months it is adjusted "
                    f"to the last calendar day ({_format_human_date(stmt_close)})."
                )

            eligible_cards.append(
                {
                    "card_id": card.id,
                    "display_name": display_name,
                    "bank": card.bank,
                    "last4": card.last4,
                    "status": "eligible",
                    "estimated_repayment_days": estimated_days,
                    "expected_payment_date": expected_due.isoformat(),
                    "expected_payment_date_label": _format_human_date(expected_due),
                    "expected_statement_closing_date": stmt_close.isoformat(),
                    "expected_statement_closing_date_label": _format_human_date(stmt_close),
                    "verified_closing_day": closing_day,
                    "verified_grace_days": grace_days,
                    "posting_near_cutoff": posting_near_cutoff,
                    "possible_next_cycle_payment_date": (
                        next_expected_due.isoformat() if posting_near_cutoff else None
                    ),
                    "possible_next_cycle_payment_date_label": (
                        _format_human_date(next_expected_due) if posting_near_cutoff else None
                    ),
                    "possible_next_cycle_repayment_days": (
                        next_cycle_days if posting_near_cutoff else None
                    ),
                    "month_end_adjusted": month_end_adjusted,
                    "calculation_breakdown": breakdown,
                    "explanation_notes": notes,
                }
            )

        # Rank strictly by longest conservative repayment period
        eligible_cards.sort(
            key=lambda row: (
                -int(row["estimated_repayment_days"]),
                row["display_name"].lower(),
            )
        )

        recommended = eligible_cards[0] if eligible_cards else None

        return {
            "query": {
                "purchase_date": p_date.isoformat(),
                "purchase_date_label": _format_human_date(p_date),
                "amount_aed": round(float(amount_aed), 2) if amount_aed is not None else None,
                "today_uae": self.today.isoformat(),
            },
            "has_eligible_cards": len(eligible_cards) > 0,
            "recommended_card": recommended,
            "ranked_cards": eligible_cards,
            "unavailable_cards": unavailable_cards,
            "eligible_count": len(eligible_cards),
            "unavailable_count": len(unavailable_cards),
            "warning": CREDIT_DAYS_WARNING,
        }
