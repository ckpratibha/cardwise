import calendar
from datetime import date
from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func
from ..auth import get_current_user
from ..database import get_db
from ..models import CreditCard, Transaction, User
from ..schemas import CardCreate, CardUpdate, CardResponse
from ..security import encrypt_secret
from .billing import check_card_limit

router = APIRouter(prefix="/api/cards", tags=["Cards"])

def compute_next_due_date(payment_due_day: int) -> date:
    """Compute the next upcoming payment due date from a card's monthly payment_due_day."""
    today = date.today()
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
    return res

def calculate_card_metrics(card: CreditCard, db: Session) -> dict:
    today = date.today()
    first_of_month = date(today.year, today.month, 1)

    # All debits (expenses)
    total_debits = db.query(func.coalesce(func.sum(Transaction.amount), 0.0))\
        .filter(Transaction.card_id == card.id, Transaction.transaction_type == "debit")\
        .scalar()

    # All credits (payments/refunds)
    total_credits = db.query(func.coalesce(func.sum(Transaction.amount), 0.0))\
        .filter(Transaction.card_id == card.id, Transaction.transaction_type == "credit")\
        .scalar()

    # Current outstanding balance:
    # Prefer the bank statement's actual Current Balance (which includes previous balance & installment principal),
    # then statement Total Payment Due, and fall back to (all debits - all credits) if no statement summary is saved.
    if card.statement_current_balance is not None:
        current_balance = max(0.0, float(card.statement_current_balance))
    elif card.statement_total_due is not None:
        current_balance = max(0.0, float(card.statement_total_due))
    else:
        current_balance = max(0.0, float(total_debits - total_credits))

    # Calculate this month's spend.
    # If the card has no transactions in the current calendar month (e.g. past/statement period),
    # calculate the spend for the latest active month present in the card's data!
    has_this_month = db.query(Transaction.id).filter(
        Transaction.card_id == card.id,
        Transaction.transaction_type == "debit",
        Transaction.date >= first_of_month
    ).first()

    if has_this_month:
        spent_month = db.query(func.coalesce(func.sum(Transaction.amount), 0.0))\
            .filter(
                Transaction.card_id == card.id,
                Transaction.transaction_type == "debit",
                Transaction.date >= first_of_month
            ).scalar()
    else:
        # Fallback to the latest month present in the transactions
        latest_date = db.query(func.max(Transaction.date))\
            .filter(Transaction.card_id == card.id, Transaction.transaction_type == "debit")\
            .scalar()
        if latest_date:
            start_d = date(latest_date.year, latest_date.month, 1)
            spent_month = db.query(func.coalesce(func.sum(Transaction.amount), 0.0))\
                .filter(
                    Transaction.card_id == card.id,
                    Transaction.transaction_type == "debit",
                    Transaction.date >= start_d
                ).scalar()
        else:
            spent_month = 0.0

    tx_count = db.query(func.count(Transaction.id)).filter(Transaction.card_id == card.id).scalar()

    utilization = round((current_balance / card.credit_limit * 100), 1) if card.credit_limit > 0 else 0.0

    return {
        "current_balance": round(current_balance, 2),
        "total_spent_this_month": round(float(spent_month), 2),
        "utilization_percentage": utilization,
        "transaction_count": tx_count or 0,
    }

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
    data["user_id"] = current_user.id
    card = CreditCard(**data)
    db.add(card)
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
    for field, val in update_data.items():
        setattr(card, field, val)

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
