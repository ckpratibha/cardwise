import os
import re
from datetime import datetime, date
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from ..auth import get_current_user
from ..database import get_db
from ..models import CreditCard, StatementImport, Transaction, Category, PendingStatement, User
from ..schemas import (
    StatementPreviewResponse,
    StatementPreviewRow,
    StatementCommitRequest,
    StatementImportResponse,
    PendingStatementResponse,
)
from ..parsers import parse_statement, PasswordRequiredError, InvalidPasswordError
from ..parsers.base import compute_transaction_fingerprint
from ..categorization.engine import CategorizationEngine
from ..security import encrypt_secret, decrypt_secret, shred_file
from .telemetry import record_conversion_event

router = APIRouter(prefix="/api/statements", tags=["Statements"])

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PENDING_DIR = os.path.join(BACKEND_DIR, "pending_uploads")
os.makedirs(PENDING_DIR, exist_ok=True)

BANK_DOMAIN_HINTS = [
    ("fab", ["bankfab", "firstabudhabi", "fab"]),
    ("ajman", ["ajmanbank", "ajman"]),
    ("emirates islamic", ["emiratesislamic", "ei-", "rta"]),
    ("mashreq", ["mashreq"]),
    ("hsbc", ["hsbc"]),
    ("adcb", ["adcb"]),
    ("enbd", ["emiratesnbd", "emirates nbd", "enbd", "liv."]),
    ("dib", ["dib.ae", "dubaiislamic", "dubai islamic"]),
    ("cbd", ["cbd.ae", "cbdstatement", "commercial bank of dubai"]),
    ("rakbank", ["rakbank", "rak bank"]),
    ("standard chartered", ["sc.com", "standard chartered", "simplycash", "scb"]),
]

def auto_match_card(
    db: Session,
    sender: str = "",
    subject: str = "",
    filename: str = "",
    user_id: Optional[int] = None,
) -> Optional[CreditCard]:
    """Match an incoming emailed statement to an active credit card owned by `user_id`."""
    q = db.query(CreditCard).filter(CreditCard.is_active == True)
    if user_id is not None:
        q = q.filter(CreditCard.user_id == user_id)
    cards = q.all()
    if not cards:
        return None
    haystack = f"{sender or ''} {subject or ''} {filename or ''}".lower()

    # 1. Exact last-4 digits match (strongest signal)
    for c in cards:
        if c.last4 and c.last4 in haystack:
            return c

    # 2. Direct card name or bank name match
    for c in cards:
        name_low = (c.name or "").lower().strip()
        bank_low = (c.bank or "").lower().strip()
        if len(name_low) >= 3 and name_low in haystack:
            return c
        if len(bank_low) >= 3 and bank_low not in {"bank", "chase"} and bank_low in haystack:
            return c

    # 3. Known UAE bank domain/alias hints
    for key, hints in BANK_DOMAIN_HINTS:
        if any(h in haystack for h in hints):
            for c in cards:
                card_text = f"{c.name or ''} {c.bank or ''}".lower()
                if key in card_text or any(h in card_text for h in hints):
                    return c

    return None

def build_preview_response(
    card: CreditCard,
    filename: str,
    content_bytes: bytes,
    db: Session,
    password: Optional[str] = None,
    save_password: bool = True,
) -> StatementPreviewResponse:
    """Shared statement decryption, parsing, categorization, and duplicate-detection helper."""
    used_saved_password = False
    password_saved = False
    saved_plain = decrypt_secret(card.statement_password) if card.statement_password else None
    if password:
        effective_password = password
    elif saved_plain:
        effective_password = saved_plain
        used_saved_password = True
    else:
        effective_password = None

    try:
        parsed_txs, meta = parse_statement(content_bytes, filename, card.id, password=effective_password)
        if password and save_password:
            if saved_plain != password or not (card.statement_password or "").startswith("enc:v1:"):
                card.statement_password = encrypt_secret(password)
                db.commit()
            password_saved = True
    except PasswordRequiredError:
        raise HTTPException(
            status_code=401,
            detail="PASSWORD_REQUIRED: This statement is password-protected. Please enter the password to open it."
        )
    except InvalidPasswordError:
        if used_saved_password:
            raise HTTPException(
                status_code=401,
                detail="PASSWORD_REQUIRED: The saved password for this card did not unlock this file. Please enter the correct password to update it."
            )
        raise HTTPException(
            status_code=401,
            detail="INVALID_PASSWORD: The password provided is incorrect. Please try again."
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse file: {str(e)}")

    if not parsed_txs:
        raise HTTPException(
            status_code=400,
            detail="No valid transactions could be extracted from this statement. Please check the file format."
        )

    engine = CategorizationEngine(db, user_id=card.user_id)
    existing_fingerprints = set(
        f[0] for f in db.query(Transaction.hash_fingerprint).filter(
            Transaction.user_id == card.user_id,
            Transaction.card_id == card.id,
        ).all()
    )

    preview_rows: List[StatementPreviewRow] = []
    total_debits = 0.0
    total_credits = 0.0
    duplicate_count = 0

    for tx in parsed_txs:
        cat_id, cat_name, confidence, source, matched_rule = engine.categorize(
            tx.cleaned_description, tx.transaction_type
        )
        is_dup = tx.hash_fingerprint in existing_fingerprints
        if is_dup:
            duplicate_count += 1
        if tx.transaction_type == "credit":
            total_credits += tx.amount
        else:
            total_debits += tx.amount

        preview_rows.append(StatementPreviewRow(
            raw_date=tx.raw_date,
            parsed_date=tx.parsed_date,
            raw_description=tx.raw_description,
            cleaned_description=tx.cleaned_description,
            raw_amount=f"AED {tx.amount:.2f}",
            parsed_amount=tx.amount,
            transaction_type=tx.transaction_type,
            suggested_category_id=cat_id,
            suggested_category_name=cat_name,
            confidence=round(confidence, 2),
            matched_rule=matched_rule,
            is_duplicate=is_dup,
            hash_fingerprint=tx.hash_fingerprint,
        ))

    stmt_summary = meta.get("statement_summary", {}) or {}
    return StatementPreviewResponse(
        card_id=card.id,
        card_name=card.name,
        filename=filename,
        detected_format=meta.get("format", "unknown"),
        detected_bank=meta.get("detected_bank"),
        total_parsed=len(parsed_txs),
        total_debits=round(total_debits, 2),
        total_credits=round(total_credits, 2),
        duplicate_count=duplicate_count,
        new_count=len(parsed_txs) - duplicate_count,
        columns_detected=meta.get("column_mapping", {}),
        raw_headers=[str(h).replace("\n", " ").strip() for h in meta.get("headers", [])],
        raw_rows=meta.get("raw_rows", []),
        preview_rows=preview_rows,
        unlocked_with_saved_password=bool(used_saved_password and meta.get("was_encrypted", False)),
        password_saved=password_saved,
        statement_due_date=stmt_summary.get("payment_due_date"),
        statement_total_due=stmt_summary.get("total_due"),
        statement_min_due=stmt_summary.get("min_due"),
        statement_current_balance=stmt_summary.get("current_balance"),
    )

def enrich_pending_response(item: PendingStatement) -> PendingStatementResponse:
    res = PendingStatementResponse.from_orm(item)
    if item.card:
        res.card_name = item.card.name
        res.card_bank = item.card.bank
        res.card_last4 = item.card.last4
    return res

@router.post("/preview", response_model=StatementPreviewResponse)
async def preview_statement(
    card_id: int = Form(...),
    password: str = Form(None),
    save_password: bool = Form(True),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    card = db.query(CreditCard).filter(
        CreditCard.id == card_id,
        CreditCard.user_id == current_user.id,
    ).first()
    if not card:
        raise HTTPException(status_code=404, detail="Selected card not found")

    content_bytes = await file.read()
    if not content_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    return build_preview_response(
        card=card,
        filename=file.filename,
        content_bytes=content_bytes,
        db=db,
        password=password,
        save_password=save_password,
    )

@router.get("/pending", response_model=List[PendingStatementResponse])
def list_pending_statements(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    items = (
        db.query(PendingStatement)
        .filter(
            PendingStatement.user_id == current_user.id,
            PendingStatement.status.in_(["ready", "needs_password", "needs_card"]),
        )
        .order_by(PendingStatement.created_at.desc())
        .all()
    )
    return [enrich_pending_response(i) for i in items]

@router.post("/pending/stage", response_model=PendingStatementResponse)
async def stage_pending_statement(
    file: UploadFile = File(...),
    card_id: Optional[int] = Form(None),
    source: str = Form("gmail"),
    source_message_id: Optional[str] = Form(None),
    email_subject: Optional[str] = Form(None),
    email_sender: Optional[str] = Form(None),
    email_date: Optional[str] = Form(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Stage an emailed or local statement into the Review Queue (deduplicated per user)."""
    if source_message_id:
        existing = db.query(PendingStatement).filter(
            PendingStatement.user_id == current_user.id,
            PendingStatement.source_message_id == source_message_id,
        ).first()
        if existing:
            return enrich_pending_response(existing)

    content_bytes = await file.read()
    if not content_bytes:
        raise HTTPException(status_code=400, detail="Statement attachment is empty")

    # Match card explicitly or auto-detect from sender/subject/filename within this user's cards
    card = (
        db.query(CreditCard)
        .filter(CreditCard.id == card_id, CreditCard.user_id == current_user.id)
        .first()
        if card_id
        else None
    )
    if not card:
        card = auto_match_card(
            db, email_sender or "", email_subject or "", file.filename or "", user_id=current_user.id
        )

    safe_name = re.sub(r'[^A-Za-z0-9._-]', '_', file.filename or 'statement.pdf')
    stamp = datetime.utcnow().strftime("%Y%m%d%H%M%S%f")
    saved_path = os.path.join(PENDING_DIR, f"u{current_user.id}_{stamp}_{safe_name}")
    with open(saved_path, "wb") as f:
        f.write(content_bytes)

    status = "needs_card"
    total_parsed = 0
    total_debits = 0.0
    total_credits = 0.0
    due_date = None
    total_due = None
    cur_bal = None
    err_msg = None

    if card:
        try:
            preview = build_preview_response(
                card=card,
                filename=file.filename or safe_name,
                content_bytes=content_bytes,
                db=db,
                password=None,
                save_password=False,
            )
            status = "ready"
            total_parsed = preview.total_parsed
            total_debits = preview.total_debits
            total_credits = preview.total_credits
            due_date = preview.statement_due_date
            total_due = preview.statement_total_due
            cur_bal = preview.statement_current_balance
        except HTTPException as he:
            detail_s = str(he.detail or "")
            if he.status_code == 401 or "PASSWORD" in detail_s:
                status = "needs_password"
                err_msg = "Password required to unlock this PDF (will auto-save once entered)."
            else:
                status = "ready"
                err_msg = detail_s

    pending = PendingStatement(
        user_id=current_user.id,
        card_id=card.id if card else None,
        source=source,
        source_message_id=source_message_id,
        email_subject=email_subject,
        email_sender=email_sender,
        email_date=email_date,
        filename=file.filename or safe_name,
        file_path=saved_path,
        status=status,
        total_parsed=total_parsed,
        total_debits=total_debits,
        total_credits=total_credits,
        statement_due_date=due_date,
        statement_total_due=total_due,
        statement_current_balance=cur_bal,
        error_message=err_msg,
        created_at=datetime.utcnow(),
    )
    db.add(pending)
    db.commit()
    db.refresh(pending)
    return enrich_pending_response(pending)

@router.post("/pending/{pending_id}/preview", response_model=StatementPreviewResponse)
def preview_pending_statement(
    pending_id: int,
    card_id: Optional[int] = Form(None),
    password: Optional[str] = Form(None),
    save_password: bool = Form(True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pending = db.query(PendingStatement).filter(
        PendingStatement.id == pending_id,
        PendingStatement.user_id == current_user.id,
    ).first()
    if not pending:
        raise HTTPException(status_code=404, detail="Pending statement not found")

    if not os.path.isfile(pending.file_path):
        raise HTTPException(status_code=404, detail="Staged statement file no longer exists on disk")

    target_card_id = card_id or pending.card_id
    if not target_card_id:
        raise HTTPException(status_code=400, detail="Please select which card this statement belongs to.")

    card = db.query(CreditCard).filter(
        CreditCard.id == target_card_id,
        CreditCard.user_id == current_user.id,
    ).first()
    if not card:
        raise HTTPException(status_code=404, detail="Selected card not found")

    with open(pending.file_path, "rb") as f:
        content_bytes = f.read()

    preview = build_preview_response(
        card=card,
        filename=pending.filename,
        content_bytes=content_bytes,
        db=db,
        password=password,
        save_password=save_password,
    )

    # Update pending record metadata now that it's unlocked/matched
    pending.card_id = card.id
    pending.status = "ready"
    pending.total_parsed = preview.total_parsed
    pending.total_debits = preview.total_debits
    pending.total_credits = preview.total_credits
    pending.statement_due_date = preview.statement_due_date
    pending.statement_total_due = preview.statement_total_due
    pending.statement_current_balance = preview.statement_current_balance
    pending.error_message = None
    db.commit()

    return preview

@router.delete("/pending/{pending_id}")
def dismiss_pending_statement(
    pending_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pending = db.query(PendingStatement).filter(
        PendingStatement.id == pending_id,
        PendingStatement.user_id == current_user.id,
    ).first()
    if not pending:
        raise HTTPException(status_code=404, detail="Pending statement not found")

    pending.status = "dismissed"
    shred_file(pending.file_path)
    pending.file_path = ""
    db.commit()
    return {"status": "success", "message": f"Dismissed '{pending.filename}' from review queue."}

@router.post("/commit", response_model=StatementImportResponse)
def commit_statement(
    request: StatementCommitRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    card = db.query(CreditCard).filter(
        CreditCard.id == request.card_id,
        CreditCard.user_id == current_user.id,
    ).first()
    if not card:
        raise HTTPException(status_code=404, detail="Card not found")

    if not request.transactions:
        raise HTTPException(status_code=400, detail="No transactions to import")

    had_prior_import = (
        db.query(StatementImport.id)
        .filter(
            StatementImport.user_id == current_user.id,
            StatementImport.imported_count > 0,
        )
        .first()
        is not None
    )

    # Fetch existing fingerprints to avoid committing duplicates
    existing_fingerprints = set(
        f[0] for f in db.query(Transaction.hash_fingerprint).filter(
            Transaction.user_id == current_user.id,
            Transaction.card_id == request.card_id,
        ).all()
    )

    imported_count = 0
    skipped_count = 0
    total_debits = 0.0
    total_credits = 0.0
    dates = []

    # Create the import record
    import_record = StatementImport(
        user_id=current_user.id,
        card_id=request.card_id,
        filename=request.filename,
        file_format=request.file_format,
        total_rows=len(request.transactions),
        imported_count=0,
        skipped_duplicates=0,
        total_debits=0.0,
        total_credits=0.0,
        import_timestamp=datetime.utcnow(),
    )
    db.add(import_record)
    db.flush()

    engine = CategorizationEngine(db, user_id=current_user.id)
    learned_patterns = set()

    for item in request.transactions:
        fp = compute_transaction_fingerprint(request.card_id, item.date, item.amount, item.description)
        if fp in existing_fingerprints or item.hash_fingerprint in existing_fingerprints:
            skipped_count += 1
            continue

        tx = Transaction(
            user_id=current_user.id,
            card_id=request.card_id,
            date=item.date,
            description=item.description,
            original_description=item.original_description or item.description,
            amount=item.amount,
            transaction_type=item.transaction_type,
            category_id=item.category_id,
            category_source=item.category_source,
            statement_id=import_record.id,
            hash_fingerprint=fp,
            notes=item.notes,
            is_reviewed=False,
            created_at=datetime.utcnow(),
        )
        db.add(tx)
        existing_fingerprints.add(fp)
        imported_count += 1
        dates.append(item.date)

        # Auto-learn merchant rule whenever user manually changed a row's category during import review
        if item.category_source == "user_manual" and item.category_id:
            desc_key = (item.description or "").strip().upper()
            if desc_key and desc_key not in learned_patterns:
                engine.auto_learn(item.description, item.category_id)
                learned_patterns.add(desc_key)

        if item.transaction_type == "credit":
            total_credits += item.amount
        else:
            total_debits += item.amount

    import_record.imported_count = imported_count
    import_record.skipped_duplicates = skipped_count
    import_record.total_debits = round(total_debits, 2)
    import_record.total_credits = round(total_credits, 2)
    if dates:
        import_record.date_range_start = min(dates)
        import_record.date_range_end = max(dates)

    # Update card's payment due date, total payment due, and actual current balance from the latest statement
    if request.statement_due_date is not None:
        card.statement_due_date = request.statement_due_date
        card.payment_due_day = request.statement_due_date.day
    if request.statement_total_due is not None:
        card.statement_total_due = round(float(request.statement_total_due), 2)
    if request.statement_min_due is not None:
        card.statement_min_due = round(float(request.statement_min_due), 2)
    if request.statement_current_balance is not None:
        card.statement_current_balance = round(float(request.statement_current_balance), 2)

    # If this commit came from the Pending Review Queue, mark it approved and shred staged file
    if request.pending_statement_id:
        pending = db.query(PendingStatement).filter(
            PendingStatement.id == request.pending_statement_id,
            PendingStatement.user_id == current_user.id,
        ).first()
        if pending:
            pending.status = "approved"
            shred_file(pending.file_path)
            pending.file_path = ""

    db.commit()
    db.refresh(import_record)

    if not had_prior_import and imported_count > 0:
        record_conversion_event(db, "first_statement_import", source="server_import", commit=True)

    res = StatementImportResponse.from_orm(import_record)
    res.card_name = card.name
    return res

@router.get("", response_model=List[StatementImportResponse])
def list_statements(
    card_id: int = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = (
        db.query(StatementImport)
        .filter(StatementImport.user_id == current_user.id)
        .order_by(StatementImport.import_timestamp.desc())
    )
    if card_id:
        query = query.filter(StatementImport.card_id == card_id)

    imports = query.all()
    results = []
    for imp in imports:
        item = StatementImportResponse.from_orm(imp)
        if imp.card:
            item.card_name = imp.card.name
        results.append(item)
    return results

@router.delete("/{statement_id}")
def delete_statement(
    statement_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    imp = db.query(StatementImport).filter(
        StatementImport.id == statement_id,
        StatementImport.user_id == current_user.id,
    ).first()
    if not imp:
        raise HTTPException(status_code=404, detail="Statement import record not found")

    # Delete all transactions imported with this statement
    tx_count = (
        db.query(Transaction)
        .filter(
            Transaction.user_id == current_user.id,
            Transaction.statement_id == statement_id,
        )
        .delete()
    )
    db.delete(imp)
    db.commit()

    return {
        "status": "success",
        "message": f"Deleted statement '{imp.filename}' and rolled back {tx_count} transactions.",
    }
