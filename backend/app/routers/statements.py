import os
import re
from datetime import datetime, date, timedelta
from decimal import Decimal, ROUND_HALF_UP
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
from ..services.charge_taxonomy import classify_charge_detail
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

def _extract_last4_candidates(text: str) -> List[str]:
    """Extract candidate masked card last-4 digit groups from filenames or statement text."""
    if not text:
        return []
    patterns = [
        r"(?:\*{2,}|x{2,}|ending\s+(?:in\s+)?|card\s*(?:no\.?|number)?\s*[:#-]?\s*[\d\*xX\-\s]{4,})\s*(\d{4})\b",
        r"\b\d{4}[\-\s]?[\*xX]{4,8}[\-\s]?(\d{4})\b",
    ]
    found: List[str] = []
    for pat in patterns:
        for m in re.finditer(pat, text, re.IGNORECASE):
            d4 = m.group(1)
            if d4 and d4 not in found and not (1990 <= int(d4) <= 2035):
                found.append(d4)
    return found


def _match_card_with_confidence(
    cards: List[CreditCard],
    filename: str = "",
    detected_bank: Optional[str] = None,
    detected_last4_list: Optional[List[str]] = None,
) -> tuple:
    """
    Match a statement to one of the user's active cards with explicit confidence.
    Returns `(matched_card_or_None, confidence, reason, detected_last4)`.
    Never guesses silently when multiple cards from the same bank exist.
    """
    active_cards = [c for c in cards if (getattr(c, "card_status", "active") or "active") == "active" and c.is_active]
    if not active_cards:
        return None, "unmatched", "Add a credit card first so we know where to save your transactions.", None

    fn_low = (filename or "").lower()
    cand_last4s = list(detected_last4_list or [])
    for c in active_cards:
        if c.last4 and c.last4 in fn_low and c.last4 not in cand_last4s:
            cand_last4s.append(c.last4)

    # 1. Exact last-4 digits match (highest confidence)
    last4_matches = [c for c in active_cards if c.last4 and c.last4 in cand_last4s]
    if len(last4_matches) == 1:
        c = last4_matches[0]
        return (
            c,
            "high",
            f"Matched automatically using card ending {c.last4}.",
            c.last4,
        )
    if len(last4_matches) > 1:
        return (
            None,
            "needs_confirmation",
            f"More than one card matched digits ending {last4_matches[0].last4}. Please select the right card.",
            last4_matches[0].last4,
        )

    # 2. Match by detected bank or filename bank hints
    bank_text = f"{detected_bank or ''} {fn_low}".lower()
    bank_matches: List[CreditCard] = []
    for key, hints in BANK_DOMAIN_HINTS:
        if key in bank_text or any(h in bank_text for h in hints):
            for c in active_cards:
                c_txt = f"{c.bank or ''} {c.name or ''} {getattr(c, 'official_product_name', '') or ''}".lower()
                if key in c_txt or any(h in c_txt for h in hints):
                    if c not in bank_matches:
                        bank_matches.append(c)

    # Also try direct bank name inclusion if not found via aliases
    if not bank_matches and detected_bank:
        db_low = detected_bank.lower().strip()
        for c in active_cards:
            if db_low in (c.bank or "").lower() or (c.bank or "").lower() in db_low:
                bank_matches.append(c)

    if len(bank_matches) == 1:
        c = bank_matches[0]
        return (
            c,
            "high",
            f"Matched automatically to your {c.bank} card ({c.name} ending {c.last4}).",
            cand_last4s[0] if cand_last4s else None,
        )
    if len(bank_matches) > 1:
        bank_lbl = detected_bank or bank_matches[0].bank
        return (
            None,
            "needs_confirmation",
            f"We detected a {bank_lbl} statement, and you have {len(bank_matches)} {bank_lbl} cards. Please choose which card it belongs to.",
            cand_last4s[0] if cand_last4s else None,
        )

    # 3. Single card account? Still ask confirmation unless bank matched
    return (
        None,
        "unmatched",
        "We couldn't identify the card automatically. Please select your card below before importing.",
        cand_last4s[0] if cand_last4s else None,
    )


def build_preview_response(
    card: Optional[CreditCard],
    filename: str,
    content_bytes: bytes,
    db: Session,
    password: Optional[str] = None,
    save_password: bool = False,
    user_id: Optional[int] = None,
    card_match_confidence: str = "confirmed",
    card_match_reason: Optional[str] = None,
    detected_last4: Optional[str] = None,
) -> StatementPreviewResponse:
    """Shared statement decryption, parsing, categorization, and duplicate-detection helper."""
    eff_user_id = card.user_id if card else user_id
    used_saved_password = False
    password_saved = False
    saved_plain = decrypt_secret(card.statement_password) if (card and card.statement_password) else None
    if password:
        effective_password = password
    elif saved_plain:
        effective_password = saved_plain
        used_saved_password = True
    else:
        effective_password = None

    try:
        parsed_txs, meta = parse_statement(
            content_bytes,
            filename,
            card.id if card else 0,
            password=effective_password,
        )
        if card and password and save_password:
            if saved_plain != password or not (card.statement_password or "").startswith("enc:v1:"):
                card.statement_password = encrypt_secret(password)
                db.commit()
            password_saved = True
    except PasswordRequiredError:
        raise HTTPException(
            status_code=401,
            detail="PASSWORD_REQUIRED: Enter the statement password provided by your bank."
        )
    except InvalidPasswordError:
        if used_saved_password:
            raise HTTPException(
                status_code=401,
                detail="PASSWORD_REQUIRED: Your saved password did not open this statement. Please enter the password provided by your bank."
            )
        raise HTTPException(
            status_code=401,
            detail="INVALID_PASSWORD: That password didn't open this statement. Please double-check and try again."
        )
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=f"We couldn't read this statement file ({str(e)}). Please check that it is an original PDF, Excel, or CSV bank statement."
        )

    if not parsed_txs:
        raise HTTPException(
            status_code=400,
            detail="We couldn't find any transactions in this file. Please try uploading the original PDF, Excel, or CSV statement from your bank."
        )

    # If card was not pre-selected, try matching now using parsed detected_bank + masked digits
    if card is None and eff_user_id is not None:
        user_cards = db.query(CreditCard).filter(CreditCard.user_id == eff_user_id).all()
        text_probe = " ".join(
            [filename or ""]
            + [str(h) for h in (meta.get("headers") or [])]
            + [" ".join(str(x) for x in r) for r in (meta.get("raw_rows") or [])[:15]]
        )
        last4_cands = _extract_last4_candidates(text_probe)
        matched_c, match_conf, match_reason, det_l4 = _match_card_with_confidence(
            user_cards,
            filename=filename,
            detected_bank=meta.get("detected_bank"),
            detected_last4_list=last4_cands,
        )
        card = matched_c
        card_match_confidence = match_conf
        card_match_reason = match_reason
        detected_last4 = det_l4
        if card is not None:
            # Re-compute fingerprints with the real card_id so duplicate detection is exact
            for tx in parsed_txs:
                if tx.parsed_date:
                    tx.hash_fingerprint = compute_transaction_fingerprint(
                        card.id, tx.parsed_date, tx.amount, tx.cleaned_description
                    )
            if password and save_password:
                existing_saved = decrypt_secret(card.statement_password) if card.statement_password else None
                if existing_saved != password or not (card.statement_password or "").startswith("enc:v1:"):
                    card.statement_password = encrypt_secret(password)
                    db.commit()
                password_saved = True

    engine = CategorizationEngine(db, user_id=eff_user_id)
    existing_fingerprints = set()
    if card is not None and eff_user_id is not None:
        existing_fingerprints = set(
            f[0] for f in db.query(Transaction.hash_fingerprint).filter(
                Transaction.user_id == eff_user_id,
                Transaction.card_id == card.id,
            ).all()
        )

    preview_rows: List[StatementPreviewRow] = []
    total_debits = Decimal("0.00")
    total_credits = Decimal("0.00")
    purchases_total = Decimal("0.00")
    payments_total = Decimal("0.00")
    bank_charges_total = Decimal("0.00")
    duplicate_count = 0
    valid_dates: List[date] = []

    for tx in parsed_txs:
        cat_id, cat_name, confidence, source, matched_rule = engine.categorize(
            tx.cleaned_description, tx.transaction_type
        )
        is_dup = tx.hash_fingerprint in existing_fingerprints
        if is_dup:
            duplicate_count += 1
        amt_d = Decimal(str(round(float(tx.amount or 0), 2)))
        if tx.parsed_date:
            valid_dates.append(tx.parsed_date)

        if tx.transaction_type == "credit":
            total_credits += amt_d
            payments_total += amt_d
        else:
            total_debits += amt_d
            ch_cls = classify_charge_detail(
                tx.cleaned_description,
                "debit",
                bank_name=(card.bank if card else meta.get("detected_bank")),
                category_name=cat_name or "",
            )
            if ch_cls.is_charge or (cat_name or "").lower() in {"financial & fees", "financial charges"}:
                bank_charges_total += amt_d
            else:
                purchases_total += amt_d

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
    detected_bank = meta.get("detected_bank")
    verified_banks = {
        "ADCB", "HSBC UAE", "FAB", "Emirates Islamic", "Standard Chartered",
        "Mashreq", "Ajman Bank", "Emirates NBD", "Dubai Islamic Bank",
        "Commercial Bank of Dubai", "RAKBANK",
    }
    bank_support_tier = (
        "verified_uae_parser"
        if (detected_bank and detected_bank in verified_banks)
        else "generic_import"
    )

    stmt_period_start = min(valid_dates) if valid_dates else None
    stmt_period_end = max(valid_dates) if valid_dates else None
    stmt_date = stmt_summary.get("statement_date") or stmt_period_end

    if duplicate_count == len(parsed_txs) and len(parsed_txs) > 0:
        dup_status = "all_duplicates"
    elif duplicate_count > 0:
        dup_status = "partial"
    else:
        dup_status = "none"

    # Statement reconciliation check when bank statement summary reports total due or current balance
    reconciliation_status = "not_available"
    reconciliation_note = None
    reconciliation_delta_aed = None
    summary_target = stmt_summary.get("total_due") if stmt_summary.get("total_due") is not None else stmt_summary.get("current_balance")
    if summary_target is not None:
        target_dec = Decimal(str(round(float(summary_target), 2)))
        delta_vs_debits = (total_debits - target_dec).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        net_delta = ((total_debits - total_credits) - target_dec).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        best_delta = delta_vs_debits if abs(delta_vs_debits) <= abs(net_delta) else net_delta
        reconciliation_delta_aed = float(best_delta)
        if abs(best_delta) <= Decimal("0.05"):
            reconciliation_status = "matched"
            reconciliation_note = f"Transactions match your statement total of AED {float(target_dec):,.2f}."
        else:
            reconciliation_status = "variance"
            reconciliation_note = (
                f"Transactions differ from the statement summary (AED {float(target_dec):,.2f}) by "
                f"AED {abs(float(best_delta)):,.2f} — usually because of an opening balance or ongoing instalments."
            )
    else:
        reconciliation_note = (
            f"Found {len(parsed_txs)} transactions. Please review them below before confirming."
        )

    fmt = meta.get("format", "unknown")
    needs_col_map = bool(
        fmt != "pdf"
        and bank_support_tier == "generic_import"
        and len(meta.get("headers") or []) >= 3
    )

    return StatementPreviewResponse(
        card_id=card.id if card else None,
        card_name=card.name if card else None,
        card_bank=card.bank if card else None,
        card_last4=card.last4 if card else None,
        detected_last4=detected_last4 or (card.last4 if card else None),
        card_match_confidence=card_match_confidence,
        card_match_reason=card_match_reason,
        filename=filename,
        detected_format=fmt,
        detected_bank=detected_bank,
        total_parsed=len(parsed_txs),
        total_debits=float(total_debits.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        total_credits=float(total_credits.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        purchases_total_aed=float(purchases_total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        payments_total_aed=float(payments_total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        bank_charges_total_aed=float(bank_charges_total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        duplicate_count=duplicate_count,
        new_count=len(parsed_txs) - duplicate_count,
        duplicate_status=dup_status,
        columns_detected=meta.get("column_mapping", {}),
        raw_headers=[str(h).replace("\n", " ").strip() for h in meta.get("headers", [])],
        raw_rows=meta.get("raw_rows", []),
        preview_rows=preview_rows,
        unlocked_with_saved_password=bool(used_saved_password and meta.get("was_encrypted", False)),
        password_saved=password_saved,
        statement_period_start=stmt_period_start,
        statement_period_end=stmt_period_end,
        statement_date=stmt_date,
        statement_due_date=stmt_summary.get("payment_due_date"),
        statement_total_due=stmt_summary.get("total_due"),
        statement_min_due=stmt_summary.get("min_due"),
        statement_current_balance=stmt_summary.get("current_balance"),
        bank_support_tier=bank_support_tier,
        reconciliation_status=reconciliation_status,
        reconciliation_note=reconciliation_note,
        reconciliation_delta_aed=reconciliation_delta_aed,
        needs_column_mapping=needs_col_map,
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
    card_id: Optional[int] = Form(None),
    password: str = Form(None),
    save_password: bool = Form(False),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    content_bytes = await file.read()
    if not content_bytes:
        raise HTTPException(status_code=400, detail="The uploaded file is empty. Please choose a valid statement.")

    card: Optional[CreditCard] = None
    match_conf = "confirmed"
    match_reason = None
    det_last4 = None

    if card_id is not None:
        card = db.query(CreditCard).filter(
            CreditCard.id == card_id,
            CreditCard.user_id == current_user.id,
        ).first()
        if not card:
            raise HTTPException(status_code=404, detail="Selected card not found")
    else:
        # Try filename-based pre-match ONLY if high confidence (so saved password for THAT intended card works)
        user_cards = db.query(CreditCard).filter(CreditCard.user_id == current_user.id).all()
        pre_card, pre_conf, pre_reason, pre_l4 = _match_card_with_confidence(
            user_cards,
            filename=file.filename or "",
        )
        if pre_card is not None and pre_conf == "high":
            card = pre_card
            match_conf = pre_conf
            match_reason = pre_reason
            det_last4 = pre_l4

    return build_preview_response(
        card=card,
        filename=file.filename or "statement.pdf",
        content_bytes=content_bytes,
        db=db,
        password=password,
        save_password=save_password,
        user_id=current_user.id,
        card_match_confidence=match_conf,
        card_match_reason=match_reason,
        detected_last4=det_last4,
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
                err_msg = "Password required to unlock this PDF (entered password is only saved if you explicitly opt in)."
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
    save_password: bool = Form(False),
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

def cleanup_abandoned_pending_statements(db: Session, max_age_days: int = 7, user_id: Optional[int] = None) -> int:
    """Shred and expire abandoned staged statement PDFs older than `max_age_days`."""
    cutoff = datetime.utcnow() - timedelta(days=max(1, int(max_age_days)))
    q = db.query(PendingStatement).filter(
        PendingStatement.status.in_(["ready", "needs_password", "needs_card"]),
        PendingStatement.created_at < cutoff,
    )
    if user_id is not None:
        q = q.filter(PendingStatement.user_id == user_id)
    stale = q.all()
    cleaned = 0
    for p in stale:
        if p.file_path:
            shred_file(p.file_path)
            p.file_path = ""
        p.status = "expired"
        p.error_message = f"Automatically shredded after {max_age_days} days without review."
        cleaned += 1
    if cleaned:
        db.commit()
    return cleaned


@router.post("/pending/cleanup")
def cleanup_user_abandoned_pending(
    max_age_days: int = Query(7, ge=1, le=90),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Shred any abandoned staged PDFs in the current user's queue older than `max_age_days`."""
    cleaned = cleanup_abandoned_pending_statements(db, max_age_days=max_age_days, user_id=current_user.id)
    return {"status": "success", "shredded_count": cleaned, "retention_days": max_age_days}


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

    # Fetch existing fingerprints to avoid committing duplicates from prior imports
    pre_existing_fingerprints = set(
        f[0] for f in db.query(Transaction.hash_fingerprint).filter(
            Transaction.user_id == current_user.id,
            Transaction.card_id == request.card_id,
        ).all()
    )
    batch_fp_counts = {}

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
        base_fp = compute_transaction_fingerprint(request.card_id, item.date, item.amount, item.description)
        occ = batch_fp_counts.get(base_fp, 0) + 1
        batch_fp_counts[base_fp] = occ
        # Preserve legitimate identical repeated transactions within the SAME statement (occ >= 2)
        # while still deduplicating across repeated / overlapping statement uploads!
        fp = (
            base_fp
            if occ == 1
            else compute_transaction_fingerprint(
                request.card_id, item.date, item.amount, f"{item.description}#{occ}"
            )
        )
        if fp in pre_existing_fingerprints or (occ == 1 and item.hash_fingerprint in pre_existing_fingerprints):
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
        pre_existing_fingerprints.add(fp)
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
        card.statement_period_start = min(dates)
        card.statement_period_end = max(dates)
        card.billing_cycle_day = max(dates).day
        card.billing_cycle_day_verified = True

    # Update card's payment due date, total payment due, and actual current balance from the latest statement
    if request.statement_due_date is not None:
        card.statement_due_date = request.statement_due_date
        card.payment_due_day = request.statement_due_date.day
    if request.statement_total_due is not None or request.statement_current_balance is not None:
        card.balance_source = "statement"
        card.balance_updated_at = datetime.utcnow()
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
            item.card_bank = imp.card.bank
            item.card_last4 = imp.card.last4

        # Derive honest import status
        if imp.imported_count == 0 and imp.skipped_duplicates > 0:
            item.import_status = "duplicate"
        elif imp.imported_count == 0 and imp.total_rows == 0:
            item.import_status = "incomplete"
        else:
            item.import_status = "imported"

        # Detect overlapping statement date coverage on the same card (e.g., 9 Sep-10 Oct & 9 Oct-10 Nov)
        if imp.date_range_start and imp.date_range_end:
            overlaps = []
            overlap_days_max = 0
            overlap_span_label = None
            for other in imports:
                if other.id == imp.id or other.card_id != imp.card_id:
                    continue
                if not other.date_range_start or not other.date_range_end:
                    continue
                ov_start = max(imp.date_range_start, other.date_range_start)
                ov_end = min(imp.date_range_end, other.date_range_end)
                if ov_start <= ov_end:
                    overlaps.append(other.id)
                    days = (ov_end - ov_start).days + 1
                    if days > overlap_days_max:
                        overlap_days_max = days
                        if ov_start == ov_end:
                            overlap_span_label = ov_start.strftime("%d %b %Y").lstrip("0")
                        else:
                            overlap_span_label = (
                                f"{ov_start.strftime('%d %b').lstrip('0')} – "
                                f"{ov_end.strftime('%d %b %Y').lstrip('0')}"
                            )
            if overlaps:
                item.overlapping_import_ids = overlaps
                day_word = "day" if overlap_days_max == 1 else "days"
                item.overlap_warning = (
                    f"Date range overlaps {overlap_days_max} {day_word} ({overlap_span_label}) with another "
                    f"statement on this card. Matching transactions were automatically deduplicated."
                )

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
