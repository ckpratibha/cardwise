import csv
import io
from datetime import date
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session
from sqlalchemy import or_
from ..auth import get_current_user
from ..database import get_db
from ..models import Transaction, CreditCard, Category, StatementImport, User
from ..schemas import (
    TransactionCreate,
    TransactionUpdate,
    TransactionResponse,
    TransactionBulkUpdate,
    TransactionBulkDelete,
)
from ..categorization.engine import CategorizationEngine

router = APIRouter(prefix="/api/transactions", tags=["Transactions"])


def enrich_transaction_response(tx: Transaction) -> TransactionResponse:
    res = TransactionResponse.from_orm(tx)
    if tx.card:
        res.card_name = tx.card.name
        res.card_last4 = tx.card.last4
        res.card_color = tx.card.color
    if tx.category:
        res.category_name = tx.category.name
        res.category_color = tx.category.color
        res.category_icon = tx.category.icon
    return res


@router.get("", response_model=List[TransactionResponse])
def get_transactions(
    card_id: Optional[int] = Query(None),
    category_id: Optional[int] = Query(None),
    transaction_type: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    is_reviewed: Optional[bool] = Query(None),
    limit: int = Query(200, le=1000),
    offset: int = Query(0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Transaction).filter(Transaction.user_id == current_user.id)

    if card_id:
        query = query.filter(Transaction.card_id == card_id)
    if category_id:
        query = query.filter(Transaction.category_id == category_id)
    if transaction_type:
        query = query.filter(Transaction.transaction_type == transaction_type)
    if start_date:
        query = query.filter(Transaction.date >= start_date)
    if end_date:
        query = query.filter(Transaction.date <= end_date)
    if is_reviewed is not None:
        query = query.filter(Transaction.is_reviewed == is_reviewed)
    if search:
        search_filter = f"%{search}%"
        query = query.filter(
            or_(
                Transaction.description.ilike(search_filter),
                Transaction.notes.ilike(search_filter),
            )
        )

    txs = query.order_by(Transaction.date.desc(), Transaction.id.desc()).offset(offset).limit(limit).all()
    return [enrich_transaction_response(tx) for tx in txs]


@router.put("/{tx_id}", response_model=TransactionResponse)
def update_transaction(
    tx_id: int,
    tx_in: TransactionUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tx = (
        db.query(Transaction)
        .filter(Transaction.id == tx_id, Transaction.user_id == current_user.id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found")

    if tx_in.category_id is not None:
        cat = (
            db.query(Category)
            .filter(
                Category.id == tx_in.category_id,
                or_(Category.user_id.is_(None), Category.user_id == current_user.id),
            )
            .first()
        )
        if not cat:
            raise HTTPException(status_code=400, detail="Target category does not exist")
        tx.category_id = tx_in.category_id
        tx.category_source = "user_manual"

        # If user checked "remember merchant rule"
        if tx_in.create_rule:
            engine = CategorizationEngine(db, user_id=current_user.id)
            rule = engine.auto_learn(tx.description, tx_in.category_id)
            if rule and len(rule.pattern) >= 4:
                # Also update other matching transactions across this user's cards
                matching_txs = (
                    db.query(Transaction)
                    .filter(
                        Transaction.user_id == current_user.id,
                        Transaction.id != tx.id,
                        Transaction.description.ilike(f"%{rule.pattern}%"),
                    )
                    .all()
                )
                for other_tx in matching_txs:
                    other_tx.category_id = tx_in.category_id
                    other_tx.category_source = "custom_rule"

    if tx_in.description is not None:
        tx.description = tx_in.description
    if tx_in.notes is not None:
        tx.notes = tx_in.notes
    if tx_in.is_reviewed is not None:
        tx.is_reviewed = tx_in.is_reviewed

    db.commit()
    db.refresh(tx)
    return enrich_transaction_response(tx)


@router.post("/bulk-update")
def bulk_update_transactions(
    payload: TransactionBulkUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not payload.transaction_ids:
        return {"status": "success", "updated_count": 0}

    cat = (
        db.query(Category)
        .filter(
            Category.id == payload.category_id,
            or_(Category.user_id.is_(None), Category.user_id == current_user.id),
        )
        .first()
    )
    if not cat:
        raise HTTPException(status_code=400, detail="Target category does not exist")

    txs = (
        db.query(Transaction)
        .filter(
            Transaction.user_id == current_user.id,
            Transaction.id.in_(payload.transaction_ids),
        )
        .all()
    )
    engine = CategorizationEngine(db, user_id=current_user.id) if payload.create_rule else None

    updated = 0
    learned_patterns = set()
    for tx in txs:
        tx.category_id = payload.category_id
        tx.category_source = "user_manual"
        updated += 1
        if engine and payload.create_rule:
            rule = engine.auto_learn(tx.description, payload.category_id)
            if rule and len(rule.pattern) >= 4 and rule.pattern not in learned_patterns:
                learned_patterns.add(rule.pattern)
                matching_txs = (
                    db.query(Transaction)
                    .filter(
                        Transaction.user_id == current_user.id,
                        Transaction.id.notin_(payload.transaction_ids),
                        Transaction.description.ilike(f"%{rule.pattern}%"),
                    )
                    .all()
                )
                for other_tx in matching_txs:
                    other_tx.category_id = payload.category_id
                    other_tx.category_source = "custom_rule"

    db.commit()
    return {"status": "success", "updated_count": updated}


@router.post("/bulk-delete")
def bulk_delete_transactions(
    payload: TransactionBulkDelete,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not payload.transaction_ids:
        return {"status": "success", "deleted_count": 0}

    deleted_count = (
        db.query(Transaction)
        .filter(
            Transaction.user_id == current_user.id,
            Transaction.id.in_(payload.transaction_ids),
        )
        .delete(synchronize_session=False)
    )
    db.commit()
    return {"status": "success", "deleted_count": deleted_count}


@router.delete("/clear/all")
def clear_all_transactions(
    card_id: Optional[int] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tx_query = db.query(Transaction).filter(Transaction.user_id == current_user.id)
    stmt_query = db.query(StatementImport).filter(StatementImport.user_id == current_user.id)

    if card_id:
        tx_query = tx_query.filter(Transaction.card_id == card_id)
        stmt_query = stmt_query.filter(StatementImport.card_id == card_id)

    deleted_txs = tx_query.delete(synchronize_session=False)
    deleted_stmts = stmt_query.delete(synchronize_session=False)
    db.commit()

    return {
        "status": "success",
        "deleted_transactions": deleted_txs,
        "deleted_statements": deleted_stmts,
    }


@router.delete("/{tx_id}")
def delete_transaction(
    tx_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tx = (
        db.query(Transaction)
        .filter(Transaction.id == tx_id, Transaction.user_id == current_user.id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found")
    db.delete(tx)
    db.commit()
    return {"status": "success", "message": "Transaction deleted"}


@router.get("/export/csv")
def export_csv(
    card_id: Optional[int] = Query(None),
    category_id: Optional[int] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Transaction).filter(Transaction.user_id == current_user.id)
    if card_id:
        query = query.filter(Transaction.card_id == card_id)
    if category_id:
        query = query.filter(Transaction.category_id == category_id)

    txs = query.order_by(Transaction.date.desc()).all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Card", "Description", "Category", "Amount", "Type", "Notes"])

    for tx in txs:
        writer.writerow([
            tx.date.isoformat(),
            f"{tx.card.name} (*{tx.card.last4})" if tx.card else "Unknown",
            tx.description,
            tx.category.name if tx.category else "Other",
            f"{tx.amount:.2f}",
            tx.transaction_type,
            tx.notes or "",
        ])

    csv_data = output.getvalue()
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=credit_card_transactions.csv"}
    )
