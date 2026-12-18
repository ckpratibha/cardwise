"""
CardWise Phase 2 — Savings & Insights Authenticated API Router.

Strictly tenant-isolated (`Depends(get_current_user)` on every route):
  - GET    /api/insights/overview
  - PUT    /api/insights/subscriptions
  - DELETE /api/insights/subscriptions/{merchant_key}
  - GET    /api/insights/savings-target
  - PUT    /api/insights/savings-target
  - DELETE /api/insights/savings-target
"""

import json
import re
from datetime import datetime
from typing import Any, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import (
    CreditCard,
    InsightAlertDismissal,
    SubscriptionOverride,
    Transaction,
    TransactionClassification,
    User,
    UserSavingsPlan,
    UserSavingsTarget,
)
from ..services.insights_engine import SavingsInsightsEngine, normalize_merchant_key

router = APIRouter(prefix="/api/insights", tags=["Savings & Insights"])

MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")

VALID_TX_CLASSIFICATIONS = Literal[
    "regular",
    "one_time",
    "annual_insurance",
    "medical",
    "education",
    "travel",
    "business",
    "reimbursable",
]


class TransactionClassificationRequest(BaseModel):
    classification: VALID_TX_CLASSIFICATIONS = "one_time"
    exclude_from_recurring: Optional[bool] = None
    notes: Optional[str] = Field(default=None, max_length=300)


class AlertDismissalRequest(BaseModel):
    alert_key: str = Field(..., min_length=1, max_length=200)
    alert_type: Literal["duplicate", "unusual", "unexpected_charge", "missing_statement", "general"] = "general"
    resolution: Literal["dismissed", "both_correct", "expected"] = "dismissed"


class SavingsPlanItemInput(BaseModel):
    id: str = Field(..., min_length=1, max_length=120)
    kind: Literal["avoidable_charge", "discretionary_reduction", "subscription", "custom"] = "discretionary_reduction"
    label: str = Field(..., min_length=1, max_length=180)
    category_name: Optional[str] = Field(default=None, max_length=100)
    reduction_pct: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    base_amount_aed: float = Field(default=0.0, ge=0.0, le=10_000_000)
    planned_monthly_aed: float = Field(..., ge=0.0, le=10_000_000)
    is_one_time: bool = False


class SavingsPlanRequest(BaseModel):
    monthly_target_aed: float = Field(default=0.0, ge=0.0, le=1_000_000)
    selected_items: List[SavingsPlanItemInput] = Field(default_factory=list)
    excluded_categories: List[str] = Field(default_factory=list)
    notes: Optional[str] = Field(default=None, max_length=500)
    sync_target_baseline_aed: Optional[float] = Field(default=None, gt=0, le=10_000_000)
    start_month: Optional[str] = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


class SubscriptionOverrideRequest(BaseModel):
    merchant_key: str = Field(..., min_length=1, max_length=120)
    status: Literal["confirmed", "dismissed"] = "confirmed"
    display_name: Optional[str] = Field(default=None, max_length=180)
    cadence: Optional[Literal["monthly", "quarterly", "annual"]] = None
    expected_amount: Optional[float] = Field(default=None, gt=0, le=1_000_000)
    category_name: Optional[str] = Field(default=None, max_length=100)
    notes: Optional[str] = Field(default=None, max_length=500)


class SavingsTargetRequest(BaseModel):
    monthly_target_aed: float = Field(..., gt=0, le=1_000_000)
    baseline_monthly_spend_aed: float = Field(..., gt=0, le=10_000_000)
    start_month: str = Field(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    notes: Optional[str] = Field(default=None, max_length=500)


@router.get("/overview")
def get_savings_insights_overview(
    card_id: Optional[int] = Query(None),
    months: int = Query(6, description="Trend & breakdown window: 3, 6, or 12"),
    month: Optional[str] = Query(None, description="Optional YYYY-MM reporting month"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if card_id is not None:
        owned_card = (
            db.query(CreditCard)
            .filter(CreditCard.id == card_id, CreditCard.user_id == current_user.id)
            .first()
        )
        if not owned_card:
            raise HTTPException(status_code=404, detail="Selected card not found.")

    if month is not None and not MONTH_RE.match(month):
        raise HTTPException(status_code=400, detail="Invalid month format. Expected YYYY-MM.")

    window = months if months in (3, 6, 12) else 6
    engine = SavingsInsightsEngine(db=db, user_id=current_user.id, card_id=card_id)
    return engine.build_report(months_window=window, requested_month=month)


@router.put("/subscriptions")
def upsert_subscription_override(
    body: SubscriptionOverrideRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Confirm, dismiss, or correct a detected recurring subscription for the signed-in user."""
    mkey = normalize_merchant_key(body.merchant_key)
    existing = (
        db.query(SubscriptionOverride)
        .filter(
            SubscriptionOverride.user_id == current_user.id,
            SubscriptionOverride.merchant_key == mkey,
        )
        .first()
    )

    if existing:
        existing.status = body.status
        if body.display_name is not None:
            existing.display_name = body.display_name.strip() or None
        if body.cadence is not None:
            existing.cadence = body.cadence
        if body.expected_amount is not None:
            existing.expected_amount = round(float(body.expected_amount), 2)
        if body.category_name is not None:
            existing.category_name = body.category_name.strip() or None
        if body.notes is not None:
            existing.notes = body.notes.strip() or None
        existing.updated_at = datetime.utcnow()
        record = existing
    else:
        record = SubscriptionOverride(
            user_id=current_user.id,
            merchant_key=mkey,
            display_name=(body.display_name or "").strip() or None,
            status=body.status,
            cadence=body.cadence,
            expected_amount=round(float(body.expected_amount), 2) if body.expected_amount is not None else None,
            category_name=(body.category_name or "").strip() or None,
            notes=(body.notes or "").strip() or None,
            updated_at=datetime.utcnow(),
        )
        db.add(record)

    db.commit()
    db.refresh(record)
    return {
        "status": "saved",
        "merchant_key": record.merchant_key,
        "override_status": record.status,
        "display_name": record.display_name,
        "cadence": record.cadence,
        "expected_amount": record.expected_amount,
    }


@router.delete("/subscriptions/{merchant_key:path}")
def reset_subscription_override(
    merchant_key: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Reset a subscription override back to automatic detection."""
    mkey = normalize_merchant_key(merchant_key)
    deleted = (
        db.query(SubscriptionOverride)
        .filter(
            SubscriptionOverride.user_id == current_user.id,
            SubscriptionOverride.merchant_key == mkey,
        )
        .delete(synchronize_session=False)
    )
    db.commit()
    return {"status": "reset", "deleted": int(deleted), "merchant_key": mkey}


@router.get("/savings-target")
def get_savings_target(
    card_id: Optional[int] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    engine = SavingsInsightsEngine(db=db, user_id=current_user.id, card_id=card_id)
    report = engine.build_report(months_window=6)
    return report["savings_target"]


@router.put("/savings-target")
def upsert_savings_target(
    body: SavingsTargetRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Set or update the user's monthly AED savings target and baseline spend."""
    existing = (
        db.query(UserSavingsTarget)
        .filter(UserSavingsTarget.user_id == current_user.id)
        .first()
    )
    if existing:
        existing.monthly_target_aed = round(float(body.monthly_target_aed), 2)
        existing.baseline_monthly_spend_aed = round(float(body.baseline_monthly_spend_aed), 2)
        existing.start_month = body.start_month
        existing.notes = (body.notes or "").strip() or None
        existing.updated_at = datetime.utcnow()
        record = existing
    else:
        record = UserSavingsTarget(
            user_id=current_user.id,
            monthly_target_aed=round(float(body.monthly_target_aed), 2),
            baseline_monthly_spend_aed=round(float(body.baseline_monthly_spend_aed), 2),
            start_month=body.start_month,
            notes=(body.notes or "").strip() or None,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        db.add(record)

    db.commit()
    db.refresh(record)
    engine = SavingsInsightsEngine(db=db, user_id=current_user.id)
    return engine.build_report(months_window=6)["savings_target"]


@router.delete("/savings-target")
def delete_savings_target(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.query(UserSavingsTarget).filter(UserSavingsTarget.user_id == current_user.id).delete(
        synchronize_session=False
    )
    db.commit()
    return {"status": "deleted"}


# --- Transaction Classifications (One-Time / Irregular Expense Tagging) ---


@router.put("/transactions/{tx_id}/classification")
def upsert_transaction_classification(
    tx_id: int,
    body: TransactionClassificationRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Classify a transaction as regular, one-time, annual insurance, medical, education, travel, business, or reimbursable."""
    tx = (
        db.query(Transaction)
        .filter(Transaction.id == tx_id, Transaction.user_id == current_user.id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found.")

    exclude_flag = (
        body.exclude_from_recurring
        if body.exclude_from_recurring is not None
        else (body.classification != "regular")
    )

    existing = (
        db.query(TransactionClassification)
        .filter(
            TransactionClassification.user_id == current_user.id,
            TransactionClassification.transaction_id == tx_id,
        )
        .first()
    )
    if existing:
        existing.classification = body.classification
        existing.exclude_from_recurring = bool(exclude_flag)
        if body.notes is not None:
            existing.notes = body.notes.strip() or None
        existing.updated_at = datetime.utcnow()
        rec = existing
    else:
        rec = TransactionClassification(
            user_id=current_user.id,
            transaction_id=tx_id,
            classification=body.classification,
            exclude_from_recurring=bool(exclude_flag),
            notes=(body.notes or "").strip() or None,
            updated_at=datetime.utcnow(),
        )
        db.add(rec)

    db.commit()
    db.refresh(rec)
    return {
        "status": "saved",
        "transaction_id": rec.transaction_id,
        "classification": rec.classification,
        "exclude_from_recurring": rec.exclude_from_recurring,
        "notes": rec.notes,
    }


@router.delete("/transactions/{tx_id}/classification")
def delete_transaction_classification(
    tx_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    deleted = (
        db.query(TransactionClassification)
        .filter(
            TransactionClassification.user_id == current_user.id,
            TransactionClassification.transaction_id == tx_id,
        )
        .delete(synchronize_session=False)
    )
    db.commit()
    return {"status": "reset", "deleted": int(deleted), "transaction_id": tx_id}


# --- Alert Dismissals / Confirmations (Both Correct, Expected, Dismissed) ---


@router.put("/alerts/dismiss")
def dismiss_insight_alert(
    body: AlertDismissalRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    key = body.alert_key.strip()
    existing = (
        db.query(InsightAlertDismissal)
        .filter(
            InsightAlertDismissal.user_id == current_user.id,
            InsightAlertDismissal.alert_key == key,
        )
        .first()
    )
    if existing:
        existing.alert_type = body.alert_type
        existing.resolution = body.resolution
        rec = existing
    else:
        rec = InsightAlertDismissal(
            user_id=current_user.id,
            alert_key=key,
            alert_type=body.alert_type,
            resolution=body.resolution,
            created_at=datetime.utcnow(),
        )
        db.add(rec)
    db.commit()
    db.refresh(rec)
    return {
        "status": "saved",
        "alert_key": rec.alert_key,
        "alert_type": rec.alert_type,
        "resolution": rec.resolution,
    }


@router.delete("/alerts/dismiss/{alert_key:path}")
def restore_insight_alert(
    alert_key: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    deleted = (
        db.query(InsightAlertDismissal)
        .filter(
            InsightAlertDismissal.user_id == current_user.id,
            InsightAlertDismissal.alert_key == alert_key.strip(),
        )
        .delete(synchronize_session=False)
    )
    db.commit()
    return {"status": "restored", "deleted": int(deleted), "alert_key": alert_key.strip()}


# --- Interactive Savings Plan Simulator ---


@router.get("/savings-plan")
def get_savings_plan(
    card_id: Optional[int] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    engine = SavingsInsightsEngine(db=db, user_id=current_user.id, card_id=card_id)
    return engine.build_report(months_window=6)["savings_plan"]


@router.put("/savings-plan")
def upsert_savings_plan(
    body: SavingsPlanRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Prevent duplicate item IDs from double-counting inside the user's saved plan
    deduped_items = {}
    for item in body.selected_items:
        deduped_items[item.id] = {
            "id": item.id,
            "kind": item.kind,
            "label": item.label.strip(),
            "category_name": item.category_name,
            "reduction_pct": round(float(item.reduction_pct), 2) if item.reduction_pct is not None else None,
            "base_amount_aed": round(float(item.base_amount_aed), 2),
            "planned_monthly_aed": round(float(item.planned_monthly_aed), 2),
            "is_one_time": bool(item.is_one_time),
        }

    cleaned_excluded = sorted({c.strip() for c in body.excluded_categories if c and c.strip()})
    now = datetime.utcnow()

    existing = (
        db.query(UserSavingsPlan)
        .filter(UserSavingsPlan.user_id == current_user.id)
        .first()
    )
    if existing:
        existing.monthly_target_aed = round(float(body.monthly_target_aed), 2)
        existing.selected_items_json = json.dumps(list(deduped_items.values()))
        existing.excluded_categories_json = json.dumps(cleaned_excluded)
        existing.notes = (body.notes or "").strip() or None
        existing.updated_at = now
    else:
        db.add(
            UserSavingsPlan(
                user_id=current_user.id,
                monthly_target_aed=round(float(body.monthly_target_aed), 2),
                selected_items_json=json.dumps(list(deduped_items.values())),
                excluded_categories_json=json.dumps(cleaned_excluded),
                notes=(body.notes or "").strip() or None,
                created_at=now,
                updated_at=now,
            )
        )

    # Also keep UserSavingsTarget synced when target > 0 and baseline provided (preserving existing tracking!)
    if body.monthly_target_aed > 0 and body.sync_target_baseline_aed:
        start_mk = body.start_month or now.strftime("%Y-%m")
        existing_tgt = (
            db.query(UserSavingsTarget)
            .filter(UserSavingsTarget.user_id == current_user.id)
            .first()
        )
        if existing_tgt:
            existing_tgt.monthly_target_aed = round(float(body.monthly_target_aed), 2)
            existing_tgt.baseline_monthly_spend_aed = round(float(body.sync_target_baseline_aed), 2)
            existing_tgt.start_month = start_mk
            existing_tgt.notes = (body.notes or "").strip() or existing_tgt.notes
            existing_tgt.updated_at = now
        else:
            db.add(
                UserSavingsTarget(
                    user_id=current_user.id,
                    monthly_target_aed=round(float(body.monthly_target_aed), 2),
                    baseline_monthly_spend_aed=round(float(body.sync_target_baseline_aed), 2),
                    start_month=start_mk,
                    notes=(body.notes or "").strip() or None,
                    created_at=now,
                    updated_at=now,
                )
            )

    db.commit()
    engine = SavingsInsightsEngine(db=db, user_id=current_user.id)
    return engine.build_report(months_window=6)["savings_plan"]


@router.delete("/savings-plan")
def delete_savings_plan(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.query(UserSavingsPlan).filter(UserSavingsPlan.user_id == current_user.id).delete(
        synchronize_session=False
    )
    db.commit()
    return {"status": "deleted"}
