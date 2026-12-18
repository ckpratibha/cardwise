import csv
import io
import json
import uuid
from datetime import date, datetime
from decimal import Decimal
from collections import defaultdict
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session
from sqlalchemy import or_

from ..auth import get_current_user
from ..database import get_db
from ..models import (
    Category,
    CreditCard,
    StatementImport,
    Transaction,
    TransactionAuditLog,
    TransactionSplit,
    User,
)
from ..schemas import (
    CategorizationReviewApplyRequest,
    RecategorizePreviewRequest,
    TransactionBulkDelete,
    TransactionBulkUpdate,
    TransactionResponse,
    TransactionSplitsRequest,
    TransactionUpdate,
)
from ..categorization.engine import (
    CategorizationEngine,
    extract_merchant_pattern,
    normalize_display_merchant,
)
from ..services.financial_aggregation import FinancialAggregationService
from ..services.insights_engine import D, ZERO, money_float, q2
from ..services.transactions_service import TransactionsService

router = APIRouter(prefix="/api/transactions", tags=["Transactions"])

VALID_SPENDING_ATTRIBUTES = {"regular", "one_time", "annual", "recurring", "business", "reimbursable"}


def _snapshot_tx(tx: Transaction) -> dict:
    return {
        "category_id": tx.category_id,
        "category_source": tx.category_source,
        "notes": tx.notes,
        "is_reviewed": bool(tx.is_reviewed),
        "exclude_from_analysis": bool(getattr(tx, "exclude_from_analysis", False)),
        "exclude_from_forecasts": bool(getattr(tx, "exclude_from_forecasts", False)),
        "spending_attribute": getattr(tx, "spending_attribute", "regular") or "regular",
    }


def _record_audit(
    db: Session,
    user_id: int,
    tx_id: int,
    action: str,
    prev_state: dict,
    new_state: dict,
    batch_id: Optional[str] = None,
) -> TransactionAuditLog:
    log = TransactionAuditLog(
        user_id=user_id,
        transaction_id=tx_id,
        batch_id=batch_id,
        action=action,
        previous_state_json=json.dumps(prev_state),
        new_state_json=json.dumps(new_state),
        created_at=datetime.utcnow(),
    )
    db.add(log)
    return log


def enrich_transaction_response(tx: Transaction) -> TransactionResponse:
    res = TransactionResponse.from_orm(tx)
    res.normalized_merchant = normalize_display_merchant(tx.description or tx.original_description or "")
    if tx.card:
        res.card_name = tx.card.name
        res.card_bank = tx.card.bank
        res.card_last4 = tx.card.last4
        res.card_color = tx.card.color
    if tx.category:
        res.category_name = tx.category.name
        res.category_color = tx.category.color
        res.category_icon = tx.category.icon
    if getattr(tx, "splits", None):
        res.splits = [
            {
                "id": sp.id,
                "category_id": sp.category_id,
                "category_name": sp.category.name if sp.category else "Uncategorised",
                "amount_aed": money_float(abs(D(sp.amount))),
                "notes": sp.notes,
            }
            for sp in tx.splits
        ]
    return res


@router.get("/ledger")
def get_transactions_ledger(
    preset: str = Query("all_time"),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    card_id: Optional[int] = Query(None),
    bank: Optional[str] = Query(None),
    category_id: Optional[int] = Query(None),
    quick_filter: str = Query("all"),
    search: Optional[str] = Query(None),
    merchant: Optional[str] = Query(None),
    min_amount: Optional[float] = Query(None),
    max_amount: Optional[float] = Query(None),
    transaction_type: Optional[str] = Query(None),
    statement_id: Optional[int] = Query(None),
    only_uncategorised: bool = Query(False),
    only_possible_duplicates: bool = Query(False),
    spending_attribute: Optional[str] = Query(None),
    sort_by: str = Query("date_desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=10, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Unified customer-facing Transactions ledger with dynamic financial summary, smart search chips & pagination."""
    svc = TransactionsService(db=db, user_id=current_user.id)
    return svc.query_ledger(
        preset=preset,
        start_date=start_date,
        end_date=end_date,
        card_id=card_id,
        bank=bank,
        category_id=category_id,
        quick_filter=quick_filter,
        search=search,
        merchant=merchant,
        min_amount=min_amount,
        max_amount=max_amount,
        transaction_type=transaction_type,
        statement_id=statement_id,
        only_uncategorised=only_uncategorised,
        only_possible_duplicates=only_possible_duplicates,
        spending_attribute=spending_attribute,
        sort_by=sort_by,
        page=page,
        page_size=page_size,
    )


@router.get("/merchant-history")
def get_merchant_history(
    merchant_pattern: str = Query(..., min_length=2),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return full spending history, monthly trend, refunds & cards used for one normalised merchant."""
    svc = TransactionsService(db=db, user_id=current_user.id)
    return svc.get_merchant_history(merchant_pattern)


@router.post("/recategorize/preview")
def preview_recategorization(
    payload: RecategorizePreviewRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Preview how many historical automatically-classified transactions will be updated
    before applying a category correction. NEVER counts or overwrites `user_manual` rows
    outside `transaction_ids`.
    """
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

    explicit_ids = list(dict.fromkeys(payload.transaction_ids or []))
    explicit_txs = (
        db.query(Transaction)
        .filter(Transaction.user_id == current_user.id, Transaction.id.in_(explicit_ids))
        .all()
        if explicit_ids
        else []
    )
    pattern = (payload.merchant_pattern or "").strip().upper()
    if not pattern and explicit_txs:
        pattern = extract_merchant_pattern(explicit_txs[0].description or explicit_txs[0].original_description or "")

    matching_auto_ids = []
    protected_manual_count = 0
    if payload.scope in ("matching_past", "matching_past_and_future") and pattern and len(pattern) >= 3:
        all_user_debits = (
            db.query(Transaction)
            .filter(Transaction.user_id == current_user.id, Transaction.transaction_type == "debit")
            .all()
        )
        for tx in all_user_debits:
            if tx.id in explicit_ids:
                continue
            tx_pat = extract_merchant_pattern(tx.description or tx.original_description or "")
            if tx_pat != pattern:
                continue
            if (tx.category_source or "").lower() == "user_manual":
                protected_manual_count += 1
            else:
                matching_auto_ids.append(tx.id)

    return {
        "category_id": cat.id,
        "category_name": cat.name,
        "merchant_pattern": pattern,
        "scope": payload.scope,
        "explicit_count": len(explicit_txs),
        "matching_historical_count": len(matching_auto_ids),
        "total_affected_count": len(explicit_txs) + len(matching_auto_ids),
        "protected_manual_count": protected_manual_count,
        "will_create_future_rule": payload.scope == "matching_past_and_future",
    }


@router.get("/categorization-review")
def get_categorization_review(
    card_id: Optional[int] = Query(None),
    preset: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Smart Categorisation Assistant (Needs Review):
    Groups uncategorised / low-confidence debit transactions by exact normalised merchant
    (never merging distinct merchants behind a shared gateway prefix).
    """
    svc = FinancialAggregationService(db=db, user_id=current_user.id, card_id=card_id)
    excluded_contra_ids = {e.tx.id for e in svc.entries if e.is_offsetting_contra}
    window = (
        svc.resolve_window(preset=preset, start_date=start_date, end_date=end_date)
        if (preset or start_date or end_date)
        else None
    )

    query = db.query(Transaction).filter(
        Transaction.user_id == current_user.id,
        Transaction.transaction_type == "debit",
    )
    if excluded_contra_ids:
        query = query.filter(Transaction.id.notin_(excluded_contra_ids))
    if card_id:
        query = query.filter(Transaction.card_id == card_id)
    if window and window.effective_start and window.preset != "all_time":
        query = query.filter(Transaction.date >= window.effective_start)
    if window and window.effective_end and window.preset != "all_time":
        query = query.filter(Transaction.date <= window.effective_end)

    txs = query.order_by(Transaction.date.desc(), Transaction.id.desc()).all()
    engine = CategorizationEngine(db, user_id=current_user.id)

    grouped = defaultdict(list)
    total_value = ZERO
    total_count = 0

    for tx in txs:
        cat_name = (tx.category.name if tx.category else "").strip().lower()
        source = (tx.category_source or "unassigned").strip().lower()
        needs_review = (
            tx.category_id is None
            or source == "unassigned"
            or (cat_name == "other" and source != "user_manual")
        )
        if not needs_review:
            continue
        pattern = extract_merchant_pattern(tx.description or tx.original_description or "")
        grouped[pattern].append(tx)
        total_value += abs(D(tx.amount))
        total_count += 1

    groups_out = []
    for pattern, group_txs in grouped.items():
        sample_tx = group_txs[0]
        raw_desc = sample_tx.original_description or sample_tx.description or ""
        s_cat_id, s_cat_name, s_conf, s_source, s_rule = engine.categorize(raw_desc, "debit")
        if s_cat_name.lower() == "other":
            s_cat_id = None
            s_cat_name = None
            s_conf = 0.0
            conf_reason = "New or unfamiliar merchant — choose a category to teach CardWise."
        elif s_source == "verified_merchant":
            conf_reason = f"High-confidence merchant match ({s_rule})."
        elif s_source == "keyword_rule":
            conf_reason = f"Whole-word keyword match ({s_rule}) — please confirm."
        else:
            conf_reason = "Suggested based on merchant details — please confirm."

        grp_amt = sum((abs(D(t.amount)) for t in group_txs), ZERO)
        sample_originals = []
        for t in group_txs:
            orig = t.original_description or t.description or ""
            if orig and orig not in sample_originals:
                sample_originals.append(orig)
            if len(sample_originals) >= 3:
                break

        groups_out.append({
            "merchant_pattern": pattern,
            "normalized_merchant": normalize_display_merchant(raw_desc),
            "sample_original_descriptions": sample_originals,
            "transaction_count": len(group_txs),
            "total_amount_aed": money_float(grp_amt),
            "suggested_category_id": s_cat_id,
            "suggested_category_name": s_cat_name,
            "suggestion_confidence": round(float(s_conf), 2),
            "confidence_explanation": conf_reason,
            "matched_rule": s_rule,
            "transaction_ids": [t.id for t in group_txs],
            "latest_date": max(t.date for t in group_txs).isoformat(),
        })

    groups_out.sort(key=lambda g: g["total_amount_aed"], reverse=True)
    return {
        "transactions_needing_review_count": total_count,
        "total_value_needing_review_aed": money_float(total_value),
        "merchant_groups_count": len(groups_out),
        "groups": groups_out,
    }


@router.post("/categorization-review/apply")
def apply_categorization_review(
    payload: CategorizationReviewApplyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Confirm or change category for a merchant group from the Smart Categorisation Assistant.
    - NEVER silently overwrites manually categorised (`category_source == 'user_manual'`) transactions
      outside the explicit `transaction_ids`.
    - Records an undoable `batch_id` in `TransactionAuditLog`.
    """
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

    batch_id = uuid.uuid4().hex[:16]
    explicit_ids = list(dict.fromkeys(payload.transaction_ids or []))
    updated_explicit = 0
    updated_matching = 0
    rule_pattern = (payload.merchant_pattern or "").strip().upper() or None

    explicit_txs = []
    if explicit_ids:
        explicit_txs = (
            db.query(Transaction)
            .filter(
                Transaction.user_id == current_user.id,
                Transaction.id.in_(explicit_ids),
            )
            .all()
        )
        for tx in explicit_txs:
            prev = _snapshot_tx(tx)
            tx.category_id = cat.id
            tx.category_source = "user_manual"
            tx.is_reviewed = True
            _record_audit(db, current_user.id, tx.id, "bulk_recategorize", prev, _snapshot_tx(tx), batch_id=batch_id)
            updated_explicit += 1
        if not rule_pattern and explicit_txs:
            rule_pattern = extract_merchant_pattern(explicit_txs[0].description or "")

    created_rule = None
    if payload.apply_to_future and rule_pattern and len(rule_pattern) >= 3:
        engine = CategorizationEngine(db, user_id=current_user.id)
        created_rule = engine.auto_learn(rule_pattern, cat.id)

    if payload.bulk_apply_matching and rule_pattern and len(rule_pattern) >= 3:
        other_candidates = (
            db.query(Transaction)
            .filter(
                Transaction.user_id == current_user.id,
                Transaction.transaction_type == "debit",
                Transaction.category_source != "user_manual",
            )
            .all()
        )
        for other_tx in other_candidates:
            if other_tx.id in explicit_ids:
                continue
            if extract_merchant_pattern(other_tx.description or other_tx.original_description or "") != rule_pattern:
                continue
            prev = _snapshot_tx(other_tx)
            other_tx.category_id = cat.id
            other_tx.category_source = "custom_rule" if payload.apply_to_future else "user_manual"
            other_tx.is_reviewed = True
            _record_audit(db, current_user.id, other_tx.id, "bulk_recategorize", prev, _snapshot_tx(other_tx), batch_id=batch_id)
            updated_matching += 1

    db.commit()
    return {
        "status": "success",
        "batch_id": batch_id,
        "category_id": cat.id,
        "category_name": cat.name,
        "updated_count": updated_explicit + updated_matching,
        "updated_explicit_count": updated_explicit,
        "updated_matching_count": updated_matching,
        "rule_pattern": created_rule.pattern if created_rule else rule_pattern,
        "rule_saved": bool(created_rule),
    }


@router.post("/audit/undo-batch/{batch_id}")
def undo_audit_batch(
    batch_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Restore every transaction touched by a bulk/recategorisation `batch_id` back to its prior state."""
    logs = (
        db.query(TransactionAuditLog)
        .filter(
            TransactionAuditLog.user_id == current_user.id,
            TransactionAuditLog.batch_id == batch_id,
        )
        .order_by(TransactionAuditLog.id.desc())
        .all()
    )
    if not logs:
        raise HTTPException(status_code=404, detail="Undo batch not found")

    restored = 0
    for lg in logs:
        tx = (
            db.query(Transaction)
            .filter(Transaction.id == lg.transaction_id, Transaction.user_id == current_user.id)
            .first()
        )
        if not tx or not lg.previous_state_json:
            continue
        prev = json.loads(lg.previous_state_json)
        tx.category_id = prev.get("category_id")
        tx.category_source = prev.get("category_source", "unassigned")
        tx.notes = prev.get("notes")
        tx.is_reviewed = bool(prev.get("is_reviewed", False))
        tx.exclude_from_analysis = bool(prev.get("exclude_from_analysis", False))
        tx.exclude_from_forecasts = bool(prev.get("exclude_from_forecasts", False))
        tx.spending_attribute = prev.get("spending_attribute", "regular")
        db.delete(lg)
        restored += 1

    db.commit()
    return {"status": "success", "restored_count": restored}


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
    svc = FinancialAggregationService(db=db, user_id=current_user.id, card_id=card_id)
    excluded_contra_ids = {e.tx.id for e in svc.entries if e.is_offsetting_contra}

    query = db.query(Transaction).filter(Transaction.user_id == current_user.id)
    if excluded_contra_ids:
        query = query.filter(Transaction.id.notin_(excluded_contra_ids))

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
                Transaction.original_description.ilike(search_filter),
                Transaction.notes.ilike(search_filter),
            )
        )

    txs = query.order_by(Transaction.date.desc(), Transaction.id.desc()).offset(offset).limit(limit).all()
    return [enrich_transaction_response(tx) for tx in txs]


@router.get("/{tx_id}/detail")
def get_transaction_detail(
    tx_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return full transaction details including 'Why this category?', linked refund, splits & audit history."""
    svc = TransactionsService(db=db, user_id=current_user.id)
    detail = svc.get_transaction_detail(tx_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return detail


@router.post("/{tx_id}/undo")
def undo_transaction_last_change(
    tx_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Undo the most recent logged edit on a single transaction."""
    tx = (
        db.query(Transaction)
        .filter(Transaction.id == tx_id, Transaction.user_id == current_user.id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found")

    last_log = (
        db.query(TransactionAuditLog)
        .filter(
            TransactionAuditLog.user_id == current_user.id,
            TransactionAuditLog.transaction_id == tx_id,
        )
        .order_by(TransactionAuditLog.id.desc())
        .first()
    )
    if not last_log or not last_log.previous_state_json:
        raise HTTPException(status_code=400, detail="No recent change available to undo.")

    prev = json.loads(last_log.previous_state_json)
    if "splits" in prev:
        db.query(TransactionSplit).filter(
            TransactionSplit.user_id == current_user.id,
            TransactionSplit.transaction_id == tx_id,
        ).delete(synchronize_session=False)
        for sp in prev["splits"]:
            db.add(
                TransactionSplit(
                    user_id=current_user.id,
                    transaction_id=tx_id,
                    category_id=sp.get("category_id"),
                    amount=float(sp.get("amount", 0)),
                    notes=sp.get("notes"),
                )
            )
    else:
        tx.category_id = prev.get("category_id")
        tx.category_source = prev.get("category_source", "unassigned")
        tx.notes = prev.get("notes")
        tx.is_reviewed = bool(prev.get("is_reviewed", False))
        tx.exclude_from_analysis = bool(prev.get("exclude_from_analysis", False))
        tx.exclude_from_forecasts = bool(prev.get("exclude_from_forecasts", False))
        tx.spending_attribute = prev.get("spending_attribute", "regular")

    db.delete(last_log)
    db.commit()
    svc = TransactionsService(db=db, user_id=current_user.id)
    return svc.get_transaction_detail(tx_id)


@router.put("/{tx_id}/splits")
def set_transaction_splits(
    tx_id: int,
    payload: TransactionSplitsRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Split an eligible purchase across multiple spending categories.
    Enforces exact decimal reconciliation (`sum(splits) == transaction.amount`) and preserves the parent record.
    """
    tx = (
        db.query(Transaction)
        .filter(Transaction.id == tx_id, Transaction.user_id == current_user.id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found")
    if (tx.transaction_type or "debit").lower() != "debit":
        raise HTTPException(status_code=400, detail="Only purchase/debit transactions can be split across categories.")
    if len(payload.splits) < 2:
        raise HTTPException(status_code=400, detail="Please enter at least 2 category allocations to split a transaction.")

    tx_amount = q2(abs(D(tx.amount)))
    alloc_sum = ZERO
    valid_cat_ids = {
        c.id
        for c in db.query(Category)
        .filter(or_(Category.user_id.is_(None), Category.user_id == current_user.id))
        .all()
    }
    for sp in payload.splits:
        if sp.category_id not in valid_cat_ids:
            raise HTTPException(status_code=400, detail=f"Category {sp.category_id} not found.")
        alloc_sum += q2(D(sp.amount))

    if alloc_sum != tx_amount:
        raise HTTPException(
            status_code=400,
            detail=f"Split amounts (AED {money_float(alloc_sum):,.2f}) must equal the transaction total (AED {money_float(tx_amount):,.2f}) exactly.",
        )

    existing_splits = (
        db.query(TransactionSplit)
        .filter(TransactionSplit.user_id == current_user.id, TransactionSplit.transaction_id == tx_id)
        .all()
    )
    prev_splits = [
        {"category_id": s.category_id, "amount": s.amount, "notes": s.notes}
        for s in existing_splits
    ]

    db.query(TransactionSplit).filter(
        TransactionSplit.user_id == current_user.id,
        TransactionSplit.transaction_id == tx_id,
    ).delete(synchronize_session=False)

    new_splits_snap = []
    for sp in payload.splits:
        amt_f = money_float(q2(D(sp.amount)))
        db.add(
            TransactionSplit(
                user_id=current_user.id,
                transaction_id=tx_id,
                category_id=sp.category_id,
                amount=amt_f,
                notes=(sp.notes or "").strip() or None,
                created_at=datetime.utcnow(),
            )
        )
        new_splits_snap.append({"category_id": sp.category_id, "amount": amt_f, "notes": sp.notes})

    _record_audit(
        db,
        current_user.id,
        tx_id,
        "split_update",
        {"splits": prev_splits},
        {"splits": new_splits_snap},
    )
    db.commit()
    svc = TransactionsService(db=db, user_id=current_user.id)
    return svc.get_transaction_detail(tx_id)


@router.delete("/{tx_id}/splits")
def remove_transaction_splits(
    tx_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Remove split allocations and restore single-category reporting for `tx_id`."""
    tx = (
        db.query(Transaction)
        .filter(Transaction.id == tx_id, Transaction.user_id == current_user.id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found")

    existing = (
        db.query(TransactionSplit)
        .filter(TransactionSplit.user_id == current_user.id, TransactionSplit.transaction_id == tx_id)
        .all()
    )
    prev_splits = [{"category_id": s.category_id, "amount": s.amount, "notes": s.notes} for s in existing]
    db.query(TransactionSplit).filter(
        TransactionSplit.user_id == current_user.id,
        TransactionSplit.transaction_id == tx_id,
    ).delete(synchronize_session=False)
    if prev_splits:
        _record_audit(db, current_user.id, tx_id, "split_update", {"splits": prev_splits}, {"splits": []})
    db.commit()
    svc = TransactionsService(db=db, user_id=current_user.id)
    return svc.get_transaction_detail(tx_id)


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

    prev_snap = _snapshot_tx(tx)
    action_type = "note_update"
    batch_id = uuid.uuid4().hex[:16]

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
        tx.is_reviewed = True
        action_type = "category_change"

        scope = tx_in.apply_scope or ("matching_past_and_future" if tx_in.create_rule else "this_only")
        pattern = extract_merchant_pattern(tx.description or tx.original_description or "")

        if scope == "matching_past_and_future" and pattern and len(pattern) >= 3:
            engine = CategorizationEngine(db, user_id=current_user.id)
            engine.auto_learn(tx.description or tx.original_description or "", tx_in.category_id)

        if scope in ("matching_past", "matching_past_and_future") and pattern and len(pattern) >= 3:
            # Update ONLY non-manually-confirmed matching merchant rows (never overwrite user_manual!)
            matching_candidates = (
                db.query(Transaction)
                .filter(
                    Transaction.user_id == current_user.id,
                    Transaction.id != tx.id,
                    Transaction.category_source != "user_manual",
                )
                .all()
            )
            for other_tx in matching_candidates:
                if extract_merchant_pattern(other_tx.description or other_tx.original_description or "") != pattern:
                    continue
                other_prev = _snapshot_tx(other_tx)
                other_tx.category_id = tx_in.category_id
                other_tx.category_source = "custom_rule" if scope == "matching_past_and_future" else "user_manual"
                other_tx.is_reviewed = True
                _record_audit(
                    db,
                    current_user.id,
                    other_tx.id,
                    "bulk_recategorize",
                    other_prev,
                    _snapshot_tx(other_tx),
                    batch_id=batch_id,
                )

    if tx_in.description is not None:
        tx.description = tx_in.description
    if tx_in.notes is not None:
        tx.notes = tx_in.notes
    if tx_in.is_reviewed is not None:
        tx.is_reviewed = tx_in.is_reviewed
    if tx_in.exclude_from_analysis is not None:
        tx.exclude_from_analysis = bool(tx_in.exclude_from_analysis)
        action_type = "exclusion_change"
    if tx_in.exclude_from_forecasts is not None:
        tx.exclude_from_forecasts = bool(tx_in.exclude_from_forecasts)
        action_type = "exclusion_change"
    if tx_in.spending_attribute is not None:
        attr = tx_in.spending_attribute.strip().lower()
        if attr not in VALID_SPENDING_ATTRIBUTES:
            raise HTTPException(status_code=400, detail="Invalid spending attribute.")
        tx.spending_attribute = attr
        action_type = "attribute_change"

    new_snap = _snapshot_tx(tx)
    if new_snap != prev_snap:
        _record_audit(db, current_user.id, tx.id, action_type, prev_snap, new_snap, batch_id=batch_id)

    db.commit()
    db.refresh(tx)
    return enrich_transaction_response(tx)


@router.post("/bulk-update")
def bulk_update_transactions(
    payload: TransactionBulkUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    unique_ids = list(dict.fromkeys(int(i) for i in payload.transaction_ids))
    if not unique_ids:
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

    owned_card_ids = {
        row[0]
        for row in db.query(CreditCard.id)
        .filter(CreditCard.user_id == current_user.id)
        .all()
    }
    txs = (
        db.query(Transaction)
        .filter(
            Transaction.user_id == current_user.id,
            Transaction.id.in_(unique_ids),
        )
        .all()
    )
    # Strict server-side ownership & eligibility validation: reject if any ID is unowned/missing
    if len(txs) != len(unique_ids):
        raise HTTPException(
            status_code=403,
            detail="One or more selected transactions do not belong to your account or no longer exist.",
        )
    if any(tx.card_id not in owned_card_ids for tx in txs):
        raise HTTPException(
            status_code=403,
            detail="One or more selected transactions reference an ineligible card.",
        )
    svc_check = FinancialAggregationService(db=db, user_id=current_user.id)
    excluded_contra_ids = {e.tx.id for e in svc_check.entries if e.is_offsetting_contra}
    if any(tx.id in excluded_contra_ids for tx in txs):
        raise HTTPException(
            status_code=400,
            detail="Offsetting contra entries are excluded from spending and cannot be recategorised.",
        )
    engine = CategorizationEngine(db, user_id=current_user.id) if payload.create_rule else None
    batch_id = uuid.uuid4().hex[:16]

    updated = 0
    learned_patterns = set()
    for tx in txs:
        prev = _snapshot_tx(tx)
        tx.category_id = payload.category_id
        tx.category_source = "user_manual"
        tx.is_reviewed = True
        _record_audit(db, current_user.id, tx.id, "bulk_recategorize", prev, _snapshot_tx(tx), batch_id=batch_id)
        updated += 1
        if engine and payload.create_rule:
            rule = engine.auto_learn(tx.description or tx.original_description or "", payload.category_id)
            if rule and len(rule.pattern) >= 3 and rule.pattern not in learned_patterns:
                learned_patterns.add(rule.pattern)
                other_candidates = (
                    db.query(Transaction)
                    .filter(
                        Transaction.user_id == current_user.id,
                        Transaction.id.notin_(payload.transaction_ids),
                        Transaction.category_source != "user_manual",
                    )
                    .all()
                )
                for other_tx in other_candidates:
                    if extract_merchant_pattern(other_tx.description or other_tx.original_description or "") != rule.pattern:
                        continue
                    oprev = _snapshot_tx(other_tx)
                    other_tx.category_id = payload.category_id
                    other_tx.category_source = "custom_rule"
                    other_tx.is_reviewed = True
                    _record_audit(
                        db,
                        current_user.id,
                        other_tx.id,
                        "bulk_recategorize",
                        oprev,
                        _snapshot_tx(other_tx),
                        batch_id=batch_id,
                    )

    db.commit()
    return {"status": "success", "updated_count": updated, "batch_id": batch_id}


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
    preset: str = Query("all_time"),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    card_id: Optional[int] = Query(None),
    bank: Optional[str] = Query(None),
    category_id: Optional[int] = Query(None),
    quick_filter: str = Query("all"),
    search: Optional[str] = Query(None),
    merchant: Optional[str] = Query(None),
    min_amount: Optional[float] = Query(None),
    max_amount: Optional[float] = Query(None),
    only_uncategorised: bool = Query(False),
    spending_attribute: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Export filtered transactions cleanly as CSV respecting ALL active filters & tenant isolation."""
    svc = TransactionsService(db=db, user_id=current_user.id)
    res = svc.query_ledger(
        preset=preset,
        start_date=start_date,
        end_date=end_date,
        card_id=card_id,
        bank=bank,
        category_id=category_id,
        quick_filter=quick_filter,
        search=search,
        merchant=merchant,
        min_amount=min_amount,
        max_amount=max_amount,
        only_uncategorised=only_uncategorised,
        spending_attribute=spending_attribute,
        page=1,
        page_size=200,
    )
    # Fetch all pages if > 200 matching rows
    all_rows = list(res["transactions"])
    total_pages = res["pagination"]["total_pages"]
    for p in range(2, total_pages + 1):
        nxt = svc.query_ledger(
            preset=preset,
            start_date=start_date,
            end_date=end_date,
            card_id=card_id,
            bank=bank,
            category_id=category_id,
            quick_filter=quick_filter,
            search=search,
            merchant=merchant,
            min_amount=min_amount,
            max_amount=max_amount,
            only_uncategorised=only_uncategorised,
            spending_attribute=spending_attribute,
            page=p,
            page_size=200,
        )
        all_rows.extend(nxt["transactions"])

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Date",
        "Card",
        "Merchant",
        "Original Bank Description",
        "Category",
        "Financial Type",
        "Amount (AED)",
        "Attribute",
        "Excluded From Analysis",
        "Notes",
    ])

    for it in all_rows:
        writer.writerow([
            it["date"],
            f"{it['card_bank']} {it['card_name']} (*{it['card_last4']})".strip(),
            it["display_merchant"],
            it["original_description"],
            it["category_name"],
            it["financial_type_label"],
            f"{it['display_sign']}{it['amount']:.2f}",
            it["spending_attribute"],
            "Yes" if it["exclude_from_analysis"] else "No",
            it["notes"] or "",
        ])

    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=cardwise_transactions.csv"},
    )
