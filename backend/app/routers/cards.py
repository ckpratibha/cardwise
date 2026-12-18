import calendar
from datetime import date, datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import func
from ..auth import get_current_user
from ..database import get_db
from ..models import CardPaymentConfirmation, CreditCard, StatementImport, Transaction, User
from ..schemas import CardCreate, CardUpdate, CardResponse, PaymentConfirmationRequest
from ..security import encrypt_secret
from ..services.financial_aggregation import FinancialAggregationService, uae_today
from ..services.my_cards_service import MyCardsService
from .billing import check_card_limit

router = APIRouter(prefix="/api/cards", tags=["Cards"])


class CardStatusRequest(BaseModel):
    card_status: str = Field(..., description="active | archived | closed")


class RepaymentSimulationRequest(BaseModel):
    payment_amount_aed: float = Field(..., ge=0)

def compute_next_due_date(payment_due_day: int) -> date:
    """Compute the next upcoming payment due date from a card's monthly payment_due_day (UAE time)."""
    today = uae_today()
    due_day = max(1, min(31, int(payment_due_day or 25)))
    last_day_this_month = calendar.monthrange(today.year, today.month)[1]
    candidate = date(today.year, today.month, min(due_day, last_day_this_month))
    if candidate < today:
        next_m = today.month + 1 if today.month < 12 else 1
        next_y = today.year if today.month < 12 else today.year + 1
        last_day_next = calendar.monthrange(next_y, next_m)[1]
        candidate = date(next_y, next_m, min(due_day, last_day_next))
    return candidate

def build_card_response(card: CreditCard, db: Session) -> CardResponse:
    metrics = calculate_card_metrics(card, db)
    res = CardResponse.from_orm(card)
    res.current_balance = metrics["current_balance"]
    res.total_spent_this_month = metrics["total_spent_this_month"]
    res.utilization_percentage = metrics["utilization_percentage"]
    res.transaction_count = metrics["transaction_count"]
    res.has_saved_password = bool(card.statement_password)
    res.next_due_date = card.statement_due_date or compute_next_due_date(card.payment_due_day)
    if card.statement_total_due is not None:
        res.amount_due_to_avoid_interest = round(float(card.statement_total_due), 2)
        res.due_source = "statement"
    else:
        res.amount_due_to_avoid_interest = metrics["current_balance"]
        res.due_source = "statement" if card.statement_due_date else "estimated"
    res.last_import_at = metrics.get("last_import_at")
    res.last_statement_filename = metrics.get("last_statement_filename")
    res.last_transaction_date = metrics.get("last_transaction_date")
    return res

def calculate_card_metrics(card: CreditCard, db: Session) -> dict:
    svc = FinancialAggregationService(db=db, user_id=card.user_id, card_id=card.id)
    window = svc.resolve_window(preset="this_month")
    card_rows = svc.card_balances_and_freshness(window=window)
    row = card_rows[0] if card_rows else None

    latest_imp = (
        db.query(StatementImport)
        .filter(StatementImport.user_id == card.user_id, StatementImport.card_id == card.id)
        .order_by(StatementImport.import_timestamp.desc())
        .first()
    )
    last_tx_date = (
        db.query(func.max(Transaction.date))
        .filter(Transaction.user_id == card.user_id, Transaction.card_id == card.id)
        .scalar()
    )
    tx_count = (
        db.query(func.count(Transaction.id))
        .filter(Transaction.user_id == card.user_id, Transaction.card_id == card.id)
        .scalar()
    )

    return {
        "current_balance": row["current_balance"] if row else 0.0,
        "total_spent_this_month": row["total_spent_current_month"] if row else 0.0,
        "utilization_percentage": row["utilization_percentage"] if row else 0.0,
        "transaction_count": tx_count or 0,
        "last_import_at": latest_imp.import_timestamp if latest_imp else None,
        "last_statement_filename": latest_imp.filename if latest_imp else None,
        "last_transaction_date": last_tx_date,
    }

@router.get("/portfolio")
def get_my_cards_portfolio(
    coverage_months: int = Query(6, ge=6, le=12),
    as_of: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Unified My Cards digital wallet payload + 6/12-month Statement Coverage Matrix."""
    svc = MyCardsService(db=db, user_id=current_user.id, as_of=as_of)
    return svc.build_portfolio(coverage_months=coverage_months)


@router.get("", response_model=List[CardResponse])
def get_cards(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cards = (
        db.query(CreditCard)
        .filter(CreditCard.user_id == current_user.id)
        .order_by(CreditCard.id.asc())
        .all()
    )
    return [build_card_response(card, db) for card in cards]

@router.post("", response_model=CardResponse)
def create_card(
    card_in: CardCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    check_card_limit(current_user, db)
    data = card_in.dict()
    if data.get("statement_password") == "":
        data["statement_password"] = None
    elif data.get("statement_password"):
        data["statement_password"] = encrypt_secret(data["statement_password"])
    if data.get("statement_current_balance") is not None or data.get("statement_total_due") is not None:
        data["balance_source"] = data.get("balance_source") or "manual"
        data["balance_updated_at"] = datetime.utcnow()
    else:
        data["balance_source"] = "unknown"
    status_val = (data.get("card_status") or "active").strip().lower()
    if status_val not in ("active", "archived", "closed"):
        status_val = "active"
    data["card_status"] = status_val
    data["is_active"] = status_val == "active"
    data["user_id"] = current_user.id
    card = CreditCard(**data)
    db.add(card)
    db.commit()
    db.refresh(card)
    return build_card_response(card, db)

@router.get("/{card_id}/details")
def get_card_details(
    card_id: int,
    as_of: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """5-tab Card Details payload (Overview, Statements, Instalments, Benefits, Settings)."""
    svc = MyCardsService(db=db, user_id=current_user.id, as_of=as_of)
    details = svc.get_card_details(card_id=card_id)
    if not details:
        raise HTTPException(status_code=404, detail="Card not found")
    return details


@router.post("/{card_id}/simulate-repayment")
def simulate_card_repayment(
    card_id: int,
    payload: RepaymentSimulationRequest,
    as_of: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Read-only Repayment Utilisation Simulator (never modifies stored financial data)."""
    svc = MyCardsService(db=db, user_id=current_user.id, as_of=as_of)
    res = svc.simulate_repayment_utilization(card_id=card_id, payment_amount_aed=payload.payment_amount_aed)
    if not res:
        raise HTTPException(status_code=404, detail="Card not found")
    return res


@router.get("/{card_id}/purchase-timing")
def get_card_purchase_timing(
    card_id: int,
    purchase_date: Optional[date] = Query(None),
    as_of: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Estimate statement & payment due dates for a hypothetical new purchase."""
    svc = MyCardsService(db=db, user_id=current_user.id, as_of=as_of)
    res = svc.estimate_purchase_timing(card_id=card_id, purchase_date=purchase_date)
    if not res:
        raise HTTPException(status_code=404, detail="Card not found")
    return res


@router.post("/{card_id}/status", response_model=CardResponse)
def update_card_status(
    card_id: int,
    payload: CardStatusRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Archive, close, or restore a card while preserving all historical transactions & obligations."""
    st = (payload.card_status or "").strip().lower()
    if st not in ("active", "archived", "closed"):
        raise HTTPException(status_code=400, detail="card_status must be active, archived, or closed")
    card = db.query(CreditCard).filter(
        CreditCard.id == card_id,
        CreditCard.user_id == current_user.id,
    ).first()
    if not card:
        raise HTTPException(status_code=404, detail="Card not found")
    card.card_status = st
    card.is_active = st == "active"
    db.commit()
    db.refresh(card)
    return build_card_response(card, db)


@router.get("/{card_id}", response_model=CardResponse)
def get_card(
    card_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    card = db.query(CreditCard).filter(
        CreditCard.id == card_id,
        CreditCard.user_id == current_user.id,
    ).first()
    if not card:
        raise HTTPException(status_code=404, detail="Card not found")
    return build_card_response(card, db)

@router.put("/{card_id}", response_model=CardResponse)
def update_card(
    card_id: int,
    card_in: CardUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    card = db.query(CreditCard).filter(
        CreditCard.id == card_id,
        CreditCard.user_id == current_user.id,
    ).first()
    if not card:
        raise HTTPException(status_code=404, detail="Card not found")

    update_data = card_in.dict(exclude_unset=True)
    if "statement_password" in update_data:
        if update_data["statement_password"] == "":
            update_data["statement_password"] = None
        elif update_data["statement_password"]:
            update_data["statement_password"] = encrypt_secret(update_data["statement_password"])
    if "statement_current_balance" in update_data or "statement_total_due" in update_data:
        if update_data.get("statement_current_balance") is not None or update_data.get("statement_total_due") is not None:
            update_data.setdefault("balance_source", "manual")
            card.balance_updated_at = datetime.utcnow()
    if "card_status" in update_data and update_data["card_status"] in ("active", "archived", "closed"):
        update_data["is_active"] = update_data["card_status"] == "active"
    elif "is_active" in update_data and "card_status" not in update_data:
        update_data["card_status"] = "active" if update_data["is_active"] else "archived"

    for field, val in update_data.items():
        setattr(card, field, val)

    db.commit()
    db.refresh(card)
    return build_card_response(card, db)

@router.delete("/{card_id}/saved-password", response_model=CardResponse)
def clear_saved_card_password(
    card_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Explicitly remove any previously saved encrypted PDF password for this card."""
    card = db.query(CreditCard).filter(
        CreditCard.id == card_id,
        CreditCard.user_id == current_user.id,
    ).first()
    if not card:
        raise HTTPException(status_code=404, detail="Card not found")
    card.statement_password = None
    db.commit()
    db.refresh(card)
    return build_card_response(card, db)


@router.delete("/{card_id}")
def delete_card(
    card_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    card = db.query(CreditCard).filter(
        CreditCard.id == card_id,
        CreditCard.user_id == current_user.id,
    ).first()
    if not card:
        raise HTTPException(status_code=404, detail="Card not found")
    db.delete(card)
    db.commit()
    return {"status": "success", "message": f"Card {card.name} deleted"}


@router.post("/{card_id}/payment-confirmations")
def upsert_payment_confirmation(
    card_id: int,
    payload: PaymentConfirmationRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Manually confirm a card payment (fully_paid, minimum_paid, partially_paid, or confirmed_overdue)
    for a statement due date without creating duplicate financial transactions.
    """
    card = db.query(CreditCard).filter(
        CreditCard.id == card_id,
        CreditCard.user_id == current_user.id,
    ).first()
    if not card:
        raise HTTPException(status_code=404, detail="Card not found")

    allowed = {"fully_paid", "minimum_paid", "partially_paid", "confirmed_overdue"}
    if payload.status not in allowed:
        raise HTTPException(status_code=400, detail=f"Invalid status. Must be one of: {', '.join(sorted(allowed))}")

    existing = (
        db.query(CardPaymentConfirmation)
        .filter(
            CardPaymentConfirmation.user_id == current_user.id,
            CardPaymentConfirmation.card_id == card_id,
            CardPaymentConfirmation.statement_due_date == payload.statement_due_date,
        )
        .first()
    )
    if existing:
        existing.status = payload.status
        existing.confirmed_amount_aed = payload.confirmed_amount_aed
        existing.note = payload.note
        conf = existing
    else:
        conf = CardPaymentConfirmation(
            user_id=current_user.id,
            card_id=card_id,
            statement_due_date=payload.statement_due_date,
            confirmed_amount_aed=payload.confirmed_amount_aed,
            status=payload.status,
            note=payload.note,
        )
        db.add(conf)

    db.commit()
    db.refresh(conf)
    return {
        "status": "success",
        "id": conf.id,
        "card_id": conf.card_id,
        "statement_due_date": conf.statement_due_date.isoformat(),
        "confirmation_status": conf.status,
        "confirmed_amount_aed": conf.confirmed_amount_aed,
        "note": conf.note,
    }


@router.delete("/{card_id}/payment-confirmations/{due_date}")
def undo_payment_confirmation(
    card_id: int,
    due_date: date,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Undo a manual payment confirmation for a card's statement due date."""
    conf = (
        db.query(CardPaymentConfirmation)
        .filter(
            CardPaymentConfirmation.user_id == current_user.id,
            CardPaymentConfirmation.card_id == card_id,
            CardPaymentConfirmation.statement_due_date == due_date,
        )
        .first()
    )
    if not conf:
        raise HTTPException(status_code=404, detail="Payment confirmation not found")
    db.delete(conf)
    db.commit()
    return {"status": "success", "message": "Manual payment confirmation removed"}
