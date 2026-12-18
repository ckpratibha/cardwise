"""
CardWise — Balances & Bank Charges Router (`/api/finance/*`).
Strictly tenant-scoped via `get_current_user`.
"""

from datetime import date, datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import (
    CardFinancingTerms,
    CreditCard,
    FeeReversalTracker,
    ParsingIssueReport,
    Transaction,
    User,
)
from ..routers.issues import redact_pii
from ..services.balances_charges_service import BalancesChargesService

router = APIRouter(prefix="/api/finance", tags=["Balances & Bank Charges"])

ALLOWED_REVERSAL_STATUSES = {
    "original_charge",
    "reversal_requested",
    "awaiting_credit",
    "partially_reversed",
    "fully_reversed",
    "rejected",
}

ALLOWED_PRODUCT_STRUCTURES = {
    "conventional_revolving",
    "islamic_murabaha",
    "fixed_instalment",
}


class FeeReversalUpdateRequest(BaseModel):
    status: str = Field(..., description="original_charge | reversal_requested | awaiting_credit | partially_reversed | fully_reversed | rejected")
    request_date: Optional[date] = None
    reversed_amount_aed: Optional[float] = Field(default=None, ge=0)
    customer_notes: Optional[str] = Field(default=None, max_length=1000)


class CardFinancingTermsRequest(BaseModel):
    product_structure: str = "conventional_revolving"
    monthly_rate_pct: Optional[float] = Field(default=None, ge=0, le=20)
    min_payment_pct: float = Field(default=5.0, ge=0, le=100)
    min_payment_floor_aed: float = Field(default=100.0, ge=0)
    promo_rate_pct: Optional[float] = Field(default=None, ge=0, le=20)
    promo_until_date: Optional[date] = None
    early_settlement_fee_pct: Optional[float] = Field(default=None, ge=0, le=20)
    early_settlement_allowed: bool = True
    fixed_monthly_emi_aed: Optional[float] = Field(default=None, ge=0)
    notes: Optional[str] = Field(default=None, max_length=1000)


class DebtPlanSimulateRequest(BaseModel):
    monthly_budget_aed: float = Field(..., ge=0)
    card_overrides: Optional[List[Dict[str, Any]]] = None
    custom_allocations: Optional[Dict[int, float]] = None
    assume_no_new_purchases: bool = True


class ClassificationReportRequest(BaseModel):
    expected_classification: str = Field(..., min_length=2, max_length=100)
    notes: Optional[str] = Field(default=None, max_length=1000)


@router.get("/overview")
def get_balances_and_charges_overview(
    card_id: Optional[int] = Query(None),
    preset: Optional[str] = Query(None),
    month: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    as_of: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Unified 3-tab payload for Balances & Bank Charges."""
    svc = BalancesChargesService(
        db=db,
        user_id=current_user.id,
        card_id=card_id,
        as_of=as_of,
    )
    return svc.build_overview(
        preset=preset,
        start_date=start_date,
        end_date=end_date,
        month=month,
    )


@router.put("/reversals/{tx_id}")
def upsert_fee_reversal_tracker(
    tx_id: int,
    payload: FeeReversalUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create or update fee reversal / waiver request tracking on a bank charge transaction."""
    if payload.status not in ALLOWED_REVERSAL_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status. Must be one of: {', '.join(sorted(ALLOWED_REVERSAL_STATUSES))}",
        )
    tx = (
        db.query(Transaction)
        .filter(Transaction.id == tx_id, Transaction.user_id == current_user.id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found")

    existing = (
        db.query(FeeReversalTracker)
        .filter(
            FeeReversalTracker.user_id == current_user.id,
            FeeReversalTracker.transaction_id == tx_id,
        )
        .first()
    )
    if existing:
        existing.status = payload.status
        existing.request_date = payload.request_date
        existing.reversed_amount_aed = payload.reversed_amount_aed
        existing.customer_notes = payload.customer_notes
        existing.updated_at = datetime.utcnow()
        tracker = existing
    else:
        tracker = FeeReversalTracker(
            user_id=current_user.id,
            transaction_id=tx.id,
            card_id=tx.card_id,
            status=payload.status,
            request_date=payload.request_date,
            reversed_amount_aed=payload.reversed_amount_aed,
            customer_notes=payload.customer_notes,
        )
        db.add(tracker)

    db.commit()
    db.refresh(tracker)
    return {
        "status": "success",
        "transaction_id": tracker.transaction_id,
        "reversal_status": tracker.status,
        "request_date": tracker.request_date.isoformat() if tracker.request_date else None,
        "reversed_amount_aed": tracker.reversed_amount_aed,
        "customer_notes": tracker.customer_notes,
    }


@router.put("/cards/{card_id}/terms")
def upsert_card_financing_terms(
    card_id: int,
    payload: CardFinancingTermsRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Save customer-confirmed financing terms (interest/profit rate, min payment, promo, early settlement)."""
    if payload.product_structure not in ALLOWED_PRODUCT_STRUCTURES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid product_structure. Must be one of: {', '.join(sorted(ALLOWED_PRODUCT_STRUCTURES))}",
        )
    card = (
        db.query(CreditCard)
        .filter(CreditCard.id == card_id, CreditCard.user_id == current_user.id)
        .first()
    )
    if not card:
        raise HTTPException(status_code=404, detail="Card not found")

    existing = (
        db.query(CardFinancingTerms)
        .filter(
            CardFinancingTerms.user_id == current_user.id,
            CardFinancingTerms.card_id == card_id,
        )
        .first()
    )
    if existing:
        existing.product_structure = payload.product_structure
        existing.monthly_rate_pct = payload.monthly_rate_pct
        existing.min_payment_pct = payload.min_payment_pct
        existing.min_payment_floor_aed = payload.min_payment_floor_aed
        existing.promo_rate_pct = payload.promo_rate_pct
        existing.promo_until_date = payload.promo_until_date
        existing.early_settlement_fee_pct = payload.early_settlement_fee_pct
        existing.early_settlement_allowed = payload.early_settlement_allowed
        existing.fixed_monthly_emi_aed = payload.fixed_monthly_emi_aed
        existing.notes = payload.notes
        existing.updated_at = datetime.utcnow()
        terms = existing
    else:
        terms = CardFinancingTerms(
            user_id=current_user.id,
            card_id=card.id,
            product_structure=payload.product_structure,
            monthly_rate_pct=payload.monthly_rate_pct,
            min_payment_pct=payload.min_payment_pct,
            min_payment_floor_aed=payload.min_payment_floor_aed,
            promo_rate_pct=payload.promo_rate_pct,
            promo_until_date=payload.promo_until_date,
            early_settlement_fee_pct=payload.early_settlement_fee_pct,
            early_settlement_allowed=payload.early_settlement_allowed,
            fixed_monthly_emi_aed=payload.fixed_monthly_emi_aed,
            notes=payload.notes,
        )
        db.add(terms)

    db.commit()
    db.refresh(terms)
    return {
        "status": "success",
        "card_id": terms.card_id,
        "product_structure": terms.product_structure,
        "monthly_rate_pct": terms.monthly_rate_pct,
        "min_payment_pct": terms.min_payment_pct,
        "min_payment_floor_aed": terms.min_payment_floor_aed,
        "promo_rate_pct": terms.promo_rate_pct,
        "promo_until_date": terms.promo_until_date.isoformat() if terms.promo_until_date else None,
        "early_settlement_fee_pct": terms.early_settlement_fee_pct,
        "early_settlement_allowed": terms.early_settlement_allowed,
        "fixed_monthly_emi_aed": terms.fixed_monthly_emi_aed,
        "notes": terms.notes,
    }


@router.post("/debt-plan/simulate")
def simulate_debt_plan(
    payload: DebtPlanSimulateRequest,
    card_id: Optional[int] = Query(None),
    as_of: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Run Decimal-exact Debt Planner strategy comparison using customer-confirmed rates."""
    svc = BalancesChargesService(
        db=db,
        user_id=current_user.id,
        card_id=card_id,
        as_of=as_of,
    )
    return svc.simulate_debt_plan(
        monthly_budget_aed=payload.monthly_budget_aed,
        card_overrides=payload.card_overrides,
        custom_allocations=payload.custom_allocations,
        assume_no_new_purchases=payload.assume_no_new_purchases,
    )


@router.post("/transactions/{tx_id}/report-classification")
def report_charge_classification_error(
    tx_id: int,
    payload: ClassificationReportRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Log a customer-reported charge classification issue with server-side PII redaction."""
    tx = (
        db.query(Transaction)
        .filter(Transaction.id == tx_id, Transaction.user_id == current_user.id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found")

    card = db.query(CreditCard).filter(CreditCard.id == tx.card_id, CreditCard.user_id == current_user.id).first()
    sample = redact_pii(
        f"TX#{tx.id} | {tx.date.isoformat()} | {tx.transaction_type} | "
        f"{tx.original_description or tx.description} | Expected: {payload.expected_classification}"
    )
    report = ParsingIssueReport(
        user_id=current_user.id,
        card_id=tx.card_id,
        bank_name=card.bank if card else "Unknown",
        issue_type="charge_classification_error",
        notes=redact_pii(
            f"Expected classification: {payload.expected_classification}. {payload.notes or ''}".strip()
        ),
        redacted_sample=sample,
        status="open",
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return {
        "status": "success",
        "report_id": report.id,
        "message": "Classification report saved (original statement description preserved).",
    }
