"""
CardWise Budgets & Reminders API Router (`/api/budgets/*`).

All routes require authentication and enforce strict per-tenant isolation via `current_user.id`.
"""

import json
from datetime import date, datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import AnnualExpensePlan, User
from ..services.budgets_service import ANNUAL_PLAN_CATEGORIES, BudgetsRemindersService
from ..services.financial_aggregation import uae_today

router = APIRouter(prefix="/api/budgets", tags=["Budgets & Reminders"])


class CategoryBudgetSaveRequest(BaseModel):
    month_key: Optional[str] = None
    monthly_budget: float = Field(0.0, ge=0)
    status: str = "active"  # active | paused | intentional_zero | removed
    scope: str = "this_and_future"  # this_month_only | this_and_future
    repeat_monthly: bool = True


class OverallTargetSaveRequest(BaseModel):
    month_key: Optional[str] = None
    amount_aed: Optional[float] = Field(None, ge=0)
    status: str = "active"  # active | paused | removed
    scope: str = "this_and_future"


class CopyLastMonthRequest(BaseModel):
    month_key: str


class BudgetPreferencesUpdateRequest(BaseModel):
    budget_alerts_enabled: Optional[bool] = None
    alert_thresholds: Optional[List[int]] = None
    daily_allowance_enabled: Optional[bool] = None
    reminders_master_enabled: Optional[bool] = None
    reminder_days_list: Optional[List[int]] = None


class SuggestApplyItem(BaseModel):
    category_id: int
    monthly_budget: float = Field(..., ge=0)


class SuggestApplyRequest(BaseModel):
    month_key: Optional[str] = None
    scope: str = "this_and_future"
    items: List[SuggestApplyItem]


class MergeRulesRequest(BaseModel):
    primary_rule_id: int
    merge_rule_ids: List[int]
    target_category_id: int
    friendly_name: Optional[str] = None


class AnnualPlanCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    category_name: str = "Other Annual Expense"
    expected_amount_aed: float = Field(..., gt=0)
    expected_date: date
    amount_set_aside_aed: float = Field(0.0, ge=0)
    notes: Optional[str] = None


class AnnualPlanUpdateRequest(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=160)
    category_name: Optional[str] = None
    expected_amount_aed: Optional[float] = Field(None, gt=0)
    expected_date: Optional[date] = None
    amount_set_aside_aed: Optional[float] = Field(None, ge=0)
    notes: Optional[str] = None


@router.get("/workspace")
def get_budgets_workspace(
    month: Optional[str] = Query(None),  # YYYY-MM
    card_id: Optional[int] = Query(None),
    as_of: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc = BudgetsRemindersService(db=db, user_id=current_user.id, card_id=card_id, as_of=as_of)
    return svc.monthly_budgets_workspace(month_key=month)


@router.put("/category/{category_id}")
def save_category_budget(
    category_id: int,
    payload: CategoryBudgetSaveRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    today = uae_today()
    eff_month = payload.month_key or f"{today.year:04d}-{today.month:02d}"
    svc = BudgetsRemindersService(db=db, user_id=current_user.id)
    try:
        return svc.save_category_budget(
            category_id=category_id,
            month_key=eff_month,
            monthly_budget=payload.monthly_budget,
            status=payload.status,
            scope=payload.scope,
            repeat_monthly=payload.repeat_monthly,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/overall-target")
def save_overall_target(
    payload: OverallTargetSaveRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    today = uae_today()
    eff_month = payload.month_key or f"{today.year:04d}-{today.month:02d}"
    svc = BudgetsRemindersService(db=db, user_id=current_user.id)
    return svc.save_overall_target(
        month_key=eff_month,
        amount_aed=payload.amount_aed,
        status=payload.status,
        scope=payload.scope,
    )


@router.post("/copy-last-month")
def copy_last_month_budgets(
    payload: CopyLastMonthRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc = BudgetsRemindersService(db=db, user_id=current_user.id)
    return svc.copy_last_month_budgets(target_month_key=payload.month_key)


@router.put("/preferences")
def update_budget_preferences(
    payload: BudgetPreferencesUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc = BudgetsRemindersService(db=db, user_id=current_user.id)
    prefs = svc.get_or_create_prefs()
    if payload.budget_alerts_enabled is not None:
        prefs.budget_alerts_enabled = bool(payload.budget_alerts_enabled)
    if payload.alert_thresholds is not None:
        cleaned = sorted({max(10, min(300, int(x))) for x in payload.alert_thresholds})
        if cleaned:
            prefs.alert_thresholds_json = json.dumps(cleaned)
    if payload.daily_allowance_enabled is not None:
        prefs.daily_allowance_enabled = bool(payload.daily_allowance_enabled)
    if payload.reminders_master_enabled is not None:
        prefs.reminders_master_enabled = bool(payload.reminders_master_enabled)
    if payload.reminder_days_list is not None:
        days_clean = sorted({max(1, min(30, int(d))) for d in payload.reminder_days_list})
        if days_clean:
            prefs.reminder_days_list_json = json.dumps(days_clean)
            # Keep User.reminder_days_before synced to the earliest/largest lead day
            current_user.reminder_days_before = max(days_clean)
    prefs.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(prefs)
    return {
        "status": "success",
        "budget_alerts_enabled": prefs.budget_alerts_enabled,
        "alert_thresholds": json.loads(prefs.alert_thresholds_json or "[80, 100]"),
        "daily_allowance_enabled": prefs.daily_allowance_enabled,
        "reminders_master_enabled": prefs.reminders_master_enabled,
        "reminder_days_list": json.loads(prefs.reminder_days_list_json or "[7]"),
        "reminder_days_before": current_user.reminder_days_before,
    }


@router.get("/suggest")
def suggest_budgets(
    mode: str = Query("reduce_10"),  # maintain | reduce_5 | reduce_10 | reduce_20 | custom_target
    custom_savings_target_aed: Optional[float] = Query(None, ge=0),
    as_of: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc = BudgetsRemindersService(db=db, user_id=current_user.id, as_of=as_of)
    return svc.suggest_budget(mode=mode, custom_savings_target_aed=custom_savings_target_aed)


@router.post("/apply-suggestions")
def apply_budget_suggestions(
    payload: SuggestApplyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    today = uae_today()
    eff_month = payload.month_key or f"{today.year:04d}-{today.month:02d}"
    svc = BudgetsRemindersService(db=db, user_id=current_user.id)
    applied = 0
    for item in payload.items:
        try:
            svc.save_category_budget(
                category_id=item.category_id,
                month_key=eff_month,
                monthly_budget=item.monthly_budget,
                status="active" if item.monthly_budget > 0 else "intentional_zero",
                scope=payload.scope,
                repeat_monthly=True,
            )
            applied += 1
        except ValueError:
            continue
    return {"status": "success", "applied_count": applied, "month_key": eff_month}


@router.get("/remembered-merchants")
def get_remembered_merchants(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc = BudgetsRemindersService(db=db, user_id=current_user.id)
    return svc.remembered_merchants_overview()


@router.post("/remembered-merchants/merge")
def merge_remembered_merchants(
    payload: MergeRulesRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc = BudgetsRemindersService(db=db, user_id=current_user.id)
    try:
        return svc.merge_rules(
            primary_rule_id=payload.primary_rule_id,
            merge_rule_ids=payload.merge_rule_ids,
            target_category_id=payload.target_category_id,
            friendly_name=payload.friendly_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/annual-plans")
def get_annual_plans(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    svc = BudgetsRemindersService(db=db, user_id=current_user.id)
    return {
        "categories": ANNUAL_PLAN_CATEGORIES,
        "plans": svc.list_annual_plans(),
        "disclaimer": (
            "Planning guide only: CardWise does not transfer, hold, or debit funds from your accounts. "
            "Amounts tracked here are never counted twice alongside your card transactions."
        ),
    }


@router.post("/annual-plans")
def create_annual_plan(
    payload: AnnualPlanCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = AnnualExpensePlan(
        user_id=current_user.id,
        title=payload.title.strip(),
        category_name=(payload.category_name or "Other Annual Expense").strip(),
        expected_amount_aed=round(float(payload.expected_amount_aed), 2),
        expected_date=payload.expected_date,
        amount_set_aside_aed=round(float(payload.amount_set_aside_aed or 0.0), 2),
        notes=payload.notes,
    )
    db.add(plan)
    db.commit()
    db.refresh(plan)
    svc = BudgetsRemindersService(db=db, user_id=current_user.id)
    return {"status": "success", "id": plan.id, "plans": svc.list_annual_plans()}


@router.put("/annual-plans/{plan_id}")
def update_annual_plan(
    plan_id: int,
    payload: AnnualPlanUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = (
        db.query(AnnualExpensePlan)
        .filter(AnnualExpensePlan.id == plan_id, AnnualExpensePlan.user_id == current_user.id)
        .first()
    )
    if not plan:
        raise HTTPException(status_code=404, detail="Annual expense plan not found")
    data = payload.dict(exclude_unset=True)
    for k, v in data.items():
        if v is not None:
            setattr(plan, k, v.strip() if isinstance(v, str) else v)
    plan.updated_at = datetime.utcnow()
    db.commit()
    svc = BudgetsRemindersService(db=db, user_id=current_user.id)
    return {"status": "success", "plans": svc.list_annual_plans()}


@router.delete("/annual-plans/{plan_id}")
def delete_annual_plan(
    plan_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = (
        db.query(AnnualExpensePlan)
        .filter(AnnualExpensePlan.id == plan_id, AnnualExpensePlan.user_id == current_user.id)
        .first()
    )
    if not plan:
        raise HTTPException(status_code=404, detail="Annual expense plan not found")
    db.delete(plan)
    db.commit()
    return {"status": "success", "message": "Annual expense plan deleted"}
