import re
from datetime import date
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session
from ..auth import get_current_user
from ..database import get_db
from ..models import User
from ..schemas import (
    DashboardSummary,
    SpendByCategory,
    MonthlyTrend,
    CardComparison,
)
from ..services.analytics_service import AnalyticsTrendsService
from ..services.insights_engine import FINANCE_CHARGE_RE
from ..services.financial_aggregation import (
    FINANCIAL_METRIC_DEFINITIONS,
    FinancialAggregationService,
)
from ..services.pdf_report import (
    generate_analytics_csv_report,
    generate_analytics_pdf_report,
)

router = APIRouter(prefix="/api/analytics", tags=["Analytics"])


@router.get("/definitions")
def get_metric_definitions(
    current_user: User = Depends(get_current_user),
):
    """Return documented financial metric definitions used consistently across CardWise."""
    return {
        "currency": "AED",
        "timezone": "Asia/Dubai",
        "definitions": FINANCIAL_METRIC_DEFINITIONS,
    }


@router.get("/summary", response_model=DashboardSummary)
def get_dashboard_summary(
    card_id: Optional[int] = Query(None),
    preset: Optional[str] = Query(None),
    month: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc = FinancialAggregationService(db=db, user_id=current_user.id, card_id=card_id)
    window = svc.resolve_window(preset=preset, start_date=start_date, end_date=end_date, month=month)
    return DashboardSummary(**svc.dashboard_summary(window=window))


@router.get("/date-bounds")
def get_date_bounds(
    card_id: Optional[int] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc = FinancialAggregationService(db=db, user_id=current_user.id, card_id=card_id)
    return svc.date_bounds()


@router.get("/category-breakdown", response_model=List[SpendByCategory])
def get_category_breakdown(
    card_id: Optional[int] = Query(None),
    preset: Optional[str] = Query(None),
    month: Optional[str] = Query(None),  # YYYY-MM
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    top_n: Optional[int] = Query(None, ge=1, le=20),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Reconciled Spend by Category breakdown using the shared aggregation service.
    Defaults to `this_month` (Asia/Dubai) when no explicit preset/dates are passed
    so Dashboard and Analytics always reconcile 100% with the active period total.
    """
    svc = FinancialAggregationService(db=db, user_id=current_user.id, card_id=card_id)
    window = svc.resolve_window(preset=preset, start_date=start_date, end_date=end_date, month=month)
    data = svc.category_breakdown(window=window, top_n=top_n)
    items = data["top_categories_grouped"] if top_n else data["categories"]
    return [SpendByCategory(**item) for item in items]


@router.get("/monthly-trends", response_model=List[MonthlyTrend])
def get_monthly_trends(
    card_id: Optional[int] = Query(None),
    months: Optional[int] = Query(None, le=36),
    preset: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    trend_mode: Optional[str] = Query(None),  # adaptive | six_months
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc = FinancialAggregationService(db=db, user_id=current_user.id, card_id=card_id)
    window = svc.resolve_window(
        preset=preset or ("all_time" if (not start_date and not end_date and not months) else None),
        start_date=start_date,
        end_date=end_date,
    )
    return [MonthlyTrend(**row) for row in svc.monthly_trends(window=window, months=months, trend_mode=trend_mode)]


@router.get("/payment-obligations")
def get_payment_obligations(
    card_id: Optional[int] = Query(None),
    as_of: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Current point-in-time payment obligations, reconciled repayments, manual confirmations,
    and non-overlapping Payment Planner (strictly independent of historical spending date filters).
    """
    svc = FinancialAggregationService(db=db, user_id=current_user.id, card_id=card_id, as_of=as_of)
    return svc.payment_obligations()


@router.get("/cards-comparison", response_model=List[CardComparison])
def get_cards_comparison(
    preset: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc = FinancialAggregationService(db=db, user_id=current_user.id)
    window = svc.resolve_window(preset=preset, start_date=start_date, end_date=end_date)
    return [CardComparison(**row) for row in svc.card_balances_and_freshness(window=window)]


@router.get("/top-merchants")
def get_top_merchants(
    card_id: Optional[int] = Query(None),
    preset: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    limit: int = Query(10, le=50),
    sort_by: str = Query("highest_spending"),
    spending_attribute: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc = FinancialAggregationService(db=db, user_id=current_user.id, card_id=card_id)
    window = svc.resolve_window(preset=preset, start_date=start_date, end_date=end_date)
    return svc.top_merchants(
        window=window,
        limit=limit,
        sort_by=sort_by,
        spending_attribute=spending_attribute,
    )


@router.get("/workspace")
def get_analytics_workspace(
    card_id: Optional[int] = Query(None),
    preset: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    metric_mode: str = Query("purchases_only"),
    include_current_month: bool = Query(False),
    spending_attribute: str = Query("all"),
    merchant_sort: str = Query("highest_spending"),
    card_sort: str = Query("highest_expenditure"),
    as_of: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Single reconciled payload powering all 4 Analytics & Trends tabs."""
    svc = AnalyticsTrendsService(db=db, user_id=current_user.id, card_id=card_id, as_of=as_of)
    window = svc.agg.resolve_window(preset=preset, start_date=start_date, end_date=end_date)
    return svc.workspace(
        window=window,
        metric_mode=metric_mode,
        include_current_month=include_current_month,
        spending_attribute=spending_attribute,
        merchant_sort=merchant_sort,
        card_sort=card_sort,
    )


@router.get("/category-detail")
def get_analytics_category_detail(
    category_id: Optional[int] = Query(None),
    category_name: Optional[str] = Query(None),
    card_id: Optional[int] = Query(None),
    preset: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    metric_mode: str = Query("purchases_only"),
    spending_attribute: str = Query("all"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc = AnalyticsTrendsService(db=db, user_id=current_user.id, card_id=card_id)
    window = svc.agg.resolve_window(preset=preset, start_date=start_date, end_date=end_date)
    return svc.category_detail(
        window=window,
        category_id=category_id,
        category_name=category_name,
        metric_mode=metric_mode,
        spending_attribute=spending_attribute,
    )


@router.get("/compare")
def compare_analytics_periods(
    period_a_start: date = Query(...),
    period_a_end: date = Query(...),
    period_b_start: date = Query(...),
    period_b_end: date = Query(...),
    card_id: Optional[int] = Query(None),
    like_for_like: bool = Query(False),
    spending_attribute: str = Query("all"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if period_a_end < period_a_start or period_b_end < period_b_start:
        raise HTTPException(status_code=400, detail="End date must be on or after start date.")
    svc = AnalyticsTrendsService(db=db, user_id=current_user.id, card_id=card_id)
    return svc.compare_periods(
        period_a_start=period_a_start,
        period_a_end=period_a_end,
        period_b_start=period_b_start,
        period_b_end=period_b_end,
        like_for_like=like_for_like,
        spending_attribute=spending_attribute,
    )


@router.get("/calendar-heatmap")
def get_calendar_heatmap(
    month: Optional[str] = Query(None),  # YYYY-MM
    card_id: Optional[int] = Query(None),
    weekend_mode: str = Query("sat_sun"),  # sat_sun | fri_sat
    spending_attribute: str = Query("all"),
    as_of: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc = AnalyticsTrendsService(db=db, user_id=current_user.id, card_id=card_id, as_of=as_of)
    return svc.calendar_heatmap(
        month_key=month,
        weekend_mode=weekend_mode,
        spending_attribute=spending_attribute,
    )


@router.get("/report/csv")
def download_analytics_csv_report(
    card_id: Optional[int] = Query(None),
    preset: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    metric_mode: str = Query("purchases_only"),
    include_current_month: bool = Query(False),
    spending_attribute: str = Query("all"),
    hide_amounts: bool = Query(False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc = AnalyticsTrendsService(db=db, user_id=current_user.id, card_id=card_id)
    window = svc.agg.resolve_window(preset=preset, start_date=start_date, end_date=end_date)
    ws = svc.workspace(
        window=window,
        metric_mode=metric_mode,
        include_current_month=include_current_month,
        spending_attribute=spending_attribute,
    )
    cards_label = (
        f"{svc.agg.cards[0].bank} {svc.agg.cards[0].name} (**** {svc.agg.cards[0].last4})"
        if (card_id and svc.agg.cards)
        else f"All Active Cards ({len(svc.agg.cards)})"
    )
    csv_text = generate_analytics_csv_report(ws, selected_cards_label=cards_label, hide_amounts=hide_amounts)
    return Response(
        content=csv_text.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="cardwise_analytics_report.csv"'},
    )


@router.get("/report/pdf")
def download_analytics_pdf_report(
    card_id: Optional[int] = Query(None),
    preset: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    metric_mode: str = Query("purchases_only"),
    include_current_month: bool = Query(False),
    spending_attribute: str = Query("all"),
    hide_amounts: bool = Query(False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc = AnalyticsTrendsService(db=db, user_id=current_user.id, card_id=card_id)
    window = svc.agg.resolve_window(preset=preset, start_date=start_date, end_date=end_date)
    ws = svc.workspace(
        window=window,
        metric_mode=metric_mode,
        include_current_month=include_current_month,
        spending_attribute=spending_attribute,
    )
    cards_label = (
        f"{svc.agg.cards[0].bank} {svc.agg.cards[0].name} (**** {svc.agg.cards[0].last4})"
        if (card_id and svc.agg.cards)
        else f"All Active Cards ({len(svc.agg.cards)})"
    )
    pdf_bytes = generate_analytics_pdf_report(ws, selected_cards_label=cards_label, hide_amounts=hide_amounts)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="cardwise_analytics_report.pdf"'},
    )
