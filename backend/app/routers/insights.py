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

import re
from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import CreditCard, SubscriptionOverride, User, UserSavingsTarget
from ..services.insights_engine import SavingsInsightsEngine, normalize_merchant_key

router = APIRouter(prefix="/api/insights", tags=["Savings & Insights"])

MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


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
