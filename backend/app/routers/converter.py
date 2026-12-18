"""
CardWise — Public Free Tool API: PDF Bank Statement to Excel / CSV Converter.

Architecture & Security Guarantees:
  - Works completely independently of customer authentication (no signup/login/email required).
  - Strictly in-memory ephemeral processing — NEVER writes guest PDFs, passwords,
    transactions, or generated workbooks to disk or to the permanent database.
  - Strict Guest Session Isolation: every ephemeral session and pending password-unlock
    slot is bound to a cryptographically random `session_id` AND a matching `httpOnly`,
    `SameSite=Strict` guest owner cookie (`cw_conv_sid`). Another browser or caller
    cannot access, download, or delete another guest's session even with a guessed ID.
  - Short configurable TTL (`CONVERTER_SESSION_TTL_SECONDS`, default 10 minutes;
    encrypted PDF unlock slot `CONVERTER_UNLOCK_TTL_SECONDS`, default 3 minutes),
    swept automatically on every request and immediately wiped on:
      - `DELETE /api/tools/converter/session/{session_id}` ("Clear My Data")
      - Successful password unlock (raw PDF bytes & password discarded immediately)
      - Failed conversion or 5 failed password attempts
      - Session expiration
  - Strict `Cache-Control: no-store` and `X-Robots-Tag: noindex, nofollow, noarchive`
    headers prevent intermediary caching and search-engine indexing of results.
  - Zero logging of filenames, passwords, account/card numbers, or transaction contents.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Deque, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..categorization.engine import CategorizationEngine
from ..config import (
    CONVERTER_COOKIE_NAME,
    CONVERTER_MAX_FILE_BYTES,
    CONVERTER_MAX_PAGES,
    CONVERTER_PARSE_TIMEOUT_SECONDS,
    CONVERTER_RATE_LIMIT_MAX,
    CONVERTER_RATE_LIMIT_WINDOW_SECONDS,
    CONVERTER_SESSION_TTL_SECONDS,
    CONVERTER_UNLOCK_TTL_SECONDS,
    COOKIE_SECURE,
)
from ..database import get_db
from ..models import CreditCard, StatementImport, Transaction, User
from ..parsers.base import compute_transaction_fingerprint
from ..routers.telemetry import record_conversion_event
from ..services.excel_exporter import generate_csv_bytes, generate_excel_bytes
from ..services.sample_statements_builder import SAMPLE_CATALOG, get_sample_pdf_bytes
from ..services.statement_converter import (
    BANK_DROPDOWN_OPTIONS,
    SUPPORTED_BANKS_MATRIX,
    ConversionResult,
    ConverterError,
    ConverterInvalidPassword,
    ConverterPasswordRequired,
    ConverterScannedPDFError,
    categorize_guest_transaction,
    convert_pdf_statement,
    money_float,
)

router = APIRouter(prefix="/api/tools/converter", tags=["Free Tools - PDF Converter"])

# ---------------------------------------------------------------------------
# Ephemeral In-Memory Guest Session Store (Zero Disk Persistence)
# ---------------------------------------------------------------------------

@dataclass
class _ConverterSession:
    session_id: str
    owner_hash: str
    created_at: float
    expires_at: float
    result: ConversionResult
    # Keep raw PDF bytes ONLY if user explicitly wants to re-run bank/type override during same session,
    # and NEVER keep any password! Wiped on Clear My Data or TTL expiry.
    raw_pdf_bytes: Optional[bytes] = None
    was_encrypted: bool = False


@dataclass
class _PendingUnlockSlot:
    unlock_id: str
    owner_hash: str
    created_at: float
    expires_at: float
    encrypted_pdf_bytes: bytes
    include_categories: bool = True
    bank_override: Optional[str] = None
    statement_type_override: Optional[str] = None
    attempts: int = 0


_store_lock = threading.Lock()
_sessions: Dict[str, _ConverterSession] = {}
_pending_unlocks: Dict[str, _PendingUnlockSlot] = {}
_rate_buckets: Dict[str, Deque[float]] = defaultdict(deque)
_parse_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="cw_pdf_conv")

_MAX_PASSWORD_ATTEMPTS = 5


def reset_converter_state() -> None:
    """Test helper to clear ephemeral converter sessions, unlock slots, and rate limits."""
    with _store_lock:
        _sessions.clear()
        _pending_unlocks.clear()
        _rate_buckets.clear()


def _hash_owner_secret(secret_val: str) -> str:
    return hashlib.sha256(secret_val.encode("utf-8")).hexdigest()


def _sweep_expired_locked(now: float) -> None:
    expired_s = [k for k, v in _sessions.items() if v.expires_at <= now]
    for k in expired_s:
        s = _sessions.pop(k, None)
        if s:
            s.raw_pdf_bytes = None

    expired_u = [k for k, v in _pending_unlocks.items() if v.expires_at <= now]
    for k in expired_u:
        u = _pending_unlocks.pop(k, None)
        if u:
            u.encrypted_pdf_bytes = b""


def _sweep_expired() -> None:
    with _store_lock:
        _sweep_expired_locked(time.time())


_sweeper_started = False


def _start_background_sweeper() -> None:
    """
    Daemon sweeper that actively purges expired guest sessions and unlock slots
    every 30 seconds so abandoned sessions never linger in RAM during idle periods.
    """
    global _sweeper_started
    if _sweeper_started:
        return
    _sweeper_started = True

    def _loop() -> None:
        while True:
            time.sleep(30.0)
            try:
                _sweep_expired()
            except Exception:
                pass

    t = threading.Thread(target=_loop, name="cw_conv_ttl_sweeper", daemon=True)
    t.start()


_start_background_sweeper()


def _check_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    with _store_lock:
        bucket = _rate_buckets[client_ip]
        cutoff = now - CONVERTER_RATE_LIMIT_WINDOW_SECONDS
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= CONVERTER_RATE_LIMIT_MAX:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="You have reached the temporary conversion limit. Please try again in a few minutes.",
            )
        bucket.append(now)


def _apply_private_headers(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"


def _ensure_owner_cookie(request: Request, response: Response) -> str:
    existing = (request.cookies.get(CONVERTER_COOKIE_NAME) or "").strip()
    if existing and len(existing) >= 24:
        return existing
    new_secret = secrets.token_urlsafe(32)
    response.set_cookie(
        key=CONVERTER_COOKIE_NAME,
        value=new_secret,
        max_age=max(CONVERTER_SESSION_TTL_SECONDS, CONVERTER_UNLOCK_TTL_SECONDS) + 60,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="strict",
        path="/api/tools",
    )
    return new_secret


def get_verified_converter_result(session_id: str, owner_cookie: str) -> Optional[ConversionResult]:
    """
    Internal cross-tool helper for Free Tools (e.g. Expense Analyser) sharing the same
    httpOnly guest owner cookie (`cw_conv_sid`). Strictly validates ownership and TTL.
    """
    _sweep_expired()
    if not owner_cookie:
        return None
    owner_hash = _hash_owner_secret(owner_cookie)
    with _store_lock:
        sess = _sessions.get(session_id)
        if not sess:
            return None
        if not secrets.compare_digest(sess.owner_hash, owner_hash):
            return None
        return sess.result


def _get_verified_session(session_id: str, request: Request) -> _ConverterSession:
    _sweep_expired()
    owner_cookie = (request.cookies.get(CONVERTER_COOKIE_NAME) or "").strip()
    if not owner_cookie:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your conversion session has expired or belongs to another browser session.",
        )
    owner_hash = _hash_owner_secret(owner_cookie)
    with _store_lock:
        sess = _sessions.get(session_id)
        if not sess:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="This temporary conversion has expired or been cleared. Please upload your statement again.",
            )
        if not secrets.compare_digest(sess.owner_hash, owner_hash):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this conversion session.",
            )
        return sess


def _run_parse_with_timeout(**kwargs) -> ConversionResult:
    future = _parse_executor.submit(convert_pdf_statement, **kwargs)
    try:
        return future.result(timeout=CONVERTER_PARSE_TIMEOUT_SECONDS)
    except FuturesTimeoutError:
        future.cancel()
        raise ConverterError(
            "parse_timeout",
            "This PDF took too long to process. Please try a single monthly statement PDF.",
            408,
        )


def _format_period_label(start_d: Optional[date], end_d: Optional[date]) -> str:
    if start_d and end_d:
        if start_d.year == end_d.year and start_d.month == end_d.month:
            return end_d.strftime("%B %Y")
        return f"{start_d.strftime('%d %b %Y')} – {end_d.strftime('%d %b %Y')}"
    if end_d:
        return end_d.strftime("%B %Y")
    if start_d:
        return start_d.strftime("%B %Y")
    return "Period not detected"


def _serialize_session_response(sess: _ConverterSession) -> Dict[str, Any]:
    r = sess.result
    preview_rows = [t.to_preview_dict(r.statement_type) for t in r.transactions[:5]]
    ttl_remaining = max(0, int(sess.expires_at - time.time()))
    return {
        "status": "converted",
        "session_id": sess.session_id,
        "expires_in_seconds": ttl_remaining,
        "is_sample": r.is_sample,
        "bank_name": r.bank_name,
        "bank_confidence": r.bank_confidence,
        "statement_type": r.statement_type,
        "statement_type_label": "Bank Account" if r.statement_type == "bank_account" else "Credit Card",
        "statement_type_confidence": r.statement_type_confidence,
        "needs_bank_confirmation": r.bank_confidence == "uncertain",
        "needs_type_confirmation": r.statement_type_confidence == "uncertain",
        "currency": r.currency,
        "masked_identifier": r.masked_identifier,
        "period_label": _format_period_label(r.statement_start_date, r.statement_end_date),
        "statement_start_date": r.statement_start_date.isoformat() if r.statement_start_date else None,
        "statement_end_date": r.statement_end_date.isoformat() if r.statement_end_date else None,
        "statement_issue_date": r.statement_issue_date.isoformat() if r.statement_issue_date else None,
        "payment_due_date": r.payment_due_date.isoformat() if r.payment_due_date else None,
        "transaction_count": len(r.transactions),
        "total_pages": r.total_pages,
        "pages_processed": r.pages_processed,
        "duplicate_pages_skipped": r.duplicate_pages_skipped,
        "include_categories": r.include_categories,
        "reconciliation": {
            "status": r.reconciliation_status,
            "label": r.reconciliation_label,
            "notes": r.reconciliation_notes,
            "variance": money_float(r.reconciliation_variance),
            "extracted_opening_balance": money_float(r.extracted_opening_balance),
            "extracted_closing_balance": money_float(r.extracted_closing_balance),
            "calculated_total_debits": money_float(r.calculated_total_debits),
            "calculated_total_credits": money_float(r.calculated_total_credits),
        },
        "review_required_count": len(r.review_items),
        "warnings": r.warnings,
        "preview_transactions": preview_rows,
        "bank_options": BANK_DROPDOWN_OPTIONS,
    }


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/supported-banks")
def get_supported_banks(response: Response):
    """Public metadata: verified UAE bank & format matrix, limits, and privacy facts."""
    return {
        "banks": SUPPORTED_BANKS_MATRIX,
        "bank_options": BANK_DROPDOWN_OPTIONS,
        "samples": list(SAMPLE_CATALOG.values()),
        "limits": {
            "max_file_mb": CONVERTER_MAX_FILE_BYTES // (1024 * 1024),
            "max_pages": CONVERTER_MAX_PAGES,
            "session_ttl_minutes": max(1, CONVERTER_SESSION_TTL_SECONDS // 60),
        },
        "privacy": {
            "processing_mode": "ephemeral_server_memory",
            "permanent_storage": False,
            "passwords_saved": False,
            "ocr_enabled": False,
            "disclosure": (
                "Your PDF is processed securely over HTTPS in temporary server memory to build your "
                "Excel or CSV file. Neither your PDF, password, nor transactions are saved to our database "
                "or disk. Temporary download data is automatically purged after "
                f"{max(1, CONVERTER_SESSION_TTL_SECONDS // 60)} minutes or immediately when you click Clear My Data."
            ),
        },
    }


@router.post("/convert")
async def convert_statement_endpoint(
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    password: Optional[str] = Form(None),
    bank_override: Optional[str] = Form(None),
    statement_type_override: Optional[str] = Form(None),
    include_categories: bool = Form(True),
    db: Session = Depends(get_db),
):
    """
    Convert an uploaded PDF bank or credit card statement in memory.
    If encrypted without a password, stages an isolated short-lived in-memory unlock slot
    so the guest can enter the password without re-uploading.
    """
    _apply_private_headers(response)
    _check_rate_limit(request)
    _sweep_expired()
    owner_secret = _ensure_owner_cookie(request, response)
    owner_hash = _hash_owner_secret(owner_secret)

    # Read up to max_file_bytes + 1 and immediately close UploadFile to unlink any spooled temp handle
    try:
        raw_bytes = await file.read(CONVERTER_MAX_FILE_BYTES + 1)
    finally:
        try:
            await file.close()
        except Exception:
            pass
    if len(raw_bytes) > CONVERTER_MAX_FILE_BYTES:
        mb = CONVERTER_MAX_FILE_BYTES // (1024 * 1024)
        record_conversion_event(db, "converter_failed", source="converter_tool", commit=True)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"This PDF is larger than the {mb} MB limit. Please upload a single statement PDF.",
        )

    record_conversion_event(db, "converter_started", source="converter_tool", commit=True)

    try:
        conv_result = _run_parse_with_timeout(
            file_bytes=raw_bytes,
            password=password or None,
            bank_override=bank_override or None,
            statement_type_override=statement_type_override or None,
            include_categories=bool(include_categories),
            is_sample=False,
        )
    except ConverterPasswordRequired:
        # Hold encrypted bytes ONLY in memory for 3 minutes bound strictly to this guest cookie
        unlock_id = secrets.token_urlsafe(24)
        now = time.time()
        with _store_lock:
            _pending_unlocks[unlock_id] = _PendingUnlockSlot(
                unlock_id=unlock_id,
                owner_hash=owner_hash,
                created_at=now,
                expires_at=now + CONVERTER_UNLOCK_TTL_SECONDS,
                encrypted_pdf_bytes=raw_bytes,
                include_categories=bool(include_categories),
                bank_override=bank_override or None,
                statement_type_override=statement_type_override or None,
            )
        payload = {
            "status": "password_required",
            "unlock_id": unlock_id,
            "message": "Your statement is password protected. Enter the PDF password provided by your bank.",
        }
        resp = JSONResponse(status_code=status.HTTP_200_OK, content=payload)
        _apply_private_headers(resp)
        # Ensure cookie is copied onto explicit JSONResponse
        if not request.cookies.get(CONVERTER_COOKIE_NAME):
            resp.set_cookie(
                key=CONVERTER_COOKIE_NAME,
                value=owner_secret,
                max_age=max(CONVERTER_SESSION_TTL_SECONDS, CONVERTER_UNLOCK_TTL_SECONDS) + 60,
                httponly=True,
                secure=COOKIE_SECURE,
                samesite="strict",
                path="/api/tools",
            )
        return resp
    except ConverterInvalidPassword as exc:
        record_conversion_event(db, "converter_failed", source="converter_tool", commit=True)
        raise HTTPException(status_code=exc.status_code, detail=exc.user_message)
    except ConverterScannedPDFError as exc:
        record_conversion_event(db, "converter_failed", source="converter_tool", commit=True)
        raise HTTPException(status_code=exc.status_code, detail=exc.user_message)
    except ConverterError as exc:
        record_conversion_event(db, "converter_failed", source="converter_tool", commit=True)
        raise HTTPException(status_code=exc.status_code, detail=exc.user_message)
    except Exception:
        record_conversion_event(db, "converter_failed", source="converter_tool", commit=True)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="We couldn't recognise this statement format.",
        )

    session_id = secrets.token_urlsafe(24)
    now = time.time()
    # Never keep encrypted bytes or passwords after unlock!
    keep_bytes = None if password else raw_bytes
    sess = _ConverterSession(
        session_id=session_id,
        owner_hash=owner_hash,
        created_at=now,
        expires_at=now + CONVERTER_SESSION_TTL_SECONDS,
        result=conv_result,
        raw_pdf_bytes=keep_bytes,
        was_encrypted=bool(password),
    )
    with _store_lock:
        _sessions[session_id] = sess

    record_conversion_event(db, "converter_succeeded", source="converter_tool", commit=True)
    return _serialize_session_response(sess)


class UnlockRequest(BaseModel):
    unlock_id: str = Field(..., min_length=12, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


@router.post("/unlock")
def unlock_statement_endpoint(
    body: UnlockRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """
    Unlock a previously uploaded encrypted PDF using the customer-provided password
    without requiring re-upload. Immediately wipes the encrypted PDF & password from memory
    upon successful unlock or after max failed attempts.
    """
    _apply_private_headers(response)
    _sweep_expired()
    owner_cookie = (request.cookies.get(CONVERTER_COOKIE_NAME) or "").strip()
    if not owner_cookie:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your upload session expired. Please select your PDF again.",
        )
    owner_hash = _hash_owner_secret(owner_cookie)

    with _store_lock:
        slot = _pending_unlocks.get(body.unlock_id)
        if not slot or not secrets.compare_digest(slot.owner_hash, owner_hash):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Your upload session expired. Please select your PDF again.",
            )
        pdf_bytes = slot.encrypted_pdf_bytes
        include_cats = slot.include_categories
        bank_ov = slot.bank_override
        type_ov = slot.statement_type_override

    try:
        conv_result = _run_parse_with_timeout(
            file_bytes=pdf_bytes,
            password=body.password,
            bank_override=bank_ov,
            statement_type_override=type_ov,
            include_categories=include_cats,
            is_sample=False,
        )
    except ConverterInvalidPassword as exc:
        with _store_lock:
            slot = _pending_unlocks.get(body.unlock_id)
            if slot:
                slot.attempts += 1
                remaining = _MAX_PASSWORD_ATTEMPTS - slot.attempts
                if remaining <= 0:
                    slot.encrypted_pdf_bytes = b""
                    _pending_unlocks.pop(body.unlock_id, None)
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Too many incorrect password attempts. Please select your PDF again.",
                    )
        raise HTTPException(status_code=exc.status_code, detail=exc.user_message)
    except ConverterError as exc:
        with _store_lock:
            slot = _pending_unlocks.pop(body.unlock_id, None)
            if slot:
                slot.encrypted_pdf_bytes = b""
        record_conversion_event(db, "converter_failed", source="converter_tool", commit=True)
        raise HTTPException(status_code=exc.status_code, detail=exc.user_message)

    # Immediately wipe encrypted PDF bytes from the unlock slot (password is never stored!)
    with _store_lock:
        slot = _pending_unlocks.pop(body.unlock_id, None)
        if slot:
            slot.encrypted_pdf_bytes = b""

    session_id = secrets.token_urlsafe(24)
    now = time.time()
    sess = _ConverterSession(
        session_id=session_id,
        owner_hash=owner_hash,
        created_at=now,
        expires_at=now + CONVERTER_SESSION_TTL_SECONDS,
        result=conv_result,
        raw_pdf_bytes=None,  # Encrypted PDFs are NEVER retained after unlock
        was_encrypted=True,
    )
    with _store_lock:
        _sessions[session_id] = sess

    record_conversion_event(db, "converter_succeeded", source="converter_tool", commit=True)
    return _serialize_session_response(sess)


class ReconfigureRequest(BaseModel):
    session_id: str = Field(..., min_length=12, max_length=64)
    bank_override: Optional[str] = Field(default=None, max_length=80)
    statement_type_override: Optional[str] = Field(default=None, pattern=r"^(bank_account|credit_card)$")
    include_categories: Optional[bool] = None


@router.post("/reconfigure")
def reconfigure_session_endpoint(
    body: ReconfigureRequest,
    request: Request,
    response: Response,
):
    """
    Allow the guest to confirm an uncertain bank name, switch Bank Account vs Credit Card
    (when raw unencrypted bytes are still in the ephemeral session), or toggle automatic
    categorisation without re-uploading the PDF.
    """
    _apply_private_headers(response)
    sess = _get_verified_session(body.session_id, request)

    new_include_cats = (
        bool(body.include_categories)
        if body.include_categories is not None
        else sess.result.include_categories
    )

    # If statement_type changed and unencrypted PDF bytes are available, re-parse cleanly!
    if (
        body.statement_type_override
        and body.statement_type_override != sess.result.statement_type
        and sess.raw_pdf_bytes
    ):
        try:
            new_res = _run_parse_with_timeout(
                file_bytes=sess.raw_pdf_bytes,
                password=None,
                bank_override=body.bank_override or (sess.result.bank_name if sess.result.bank_confidence == "high" else None),
                statement_type_override=body.statement_type_override,
                include_categories=new_include_cats,
                is_sample=sess.result.is_sample,
            )
            sess.result = new_res
            return _serialize_session_response(sess)
        except ConverterError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.user_message)

    # In-place update of bank name and/or automatic categorisation toggle
    if body.bank_override and body.bank_override.strip():
        sess.result.bank_name = body.bank_override.strip()
        sess.result.bank_confidence = "high"
        for tx in sess.result.transactions:
            tx.bank = sess.result.bank_name

    if body.statement_type_override:
        sess.result.statement_type = body.statement_type_override
        sess.result.statement_type_confidence = "high"

    if body.include_categories is not None:
        sess.result.include_categories = new_include_cats
        for tx in sess.result.transactions:
            tx.suggested_category = categorize_guest_transaction(
                tx.original_description,
                tx.direction,
                sess.result.statement_type,
                tx_type_label=tx.transaction_type,
                include_categories=new_include_cats,
            )

    return _serialize_session_response(sess)


class SampleRequest(BaseModel):
    sample_id: str = Field(default="enbd_account", pattern=r"^(enbd_account|adcb_card)$")
    include_categories: bool = True


@router.post("/sample")
def convert_sample_endpoint(
    body: SampleRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Run a genuine end-to-end PDF conversion on a 100% fictional UAE sample statement."""
    _apply_private_headers(response)
    _sweep_expired()
    owner_secret = _ensure_owner_cookie(request, response)
    owner_hash = _hash_owner_secret(owner_secret)

    pdf_bytes = get_sample_pdf_bytes(body.sample_id)
    conv_result = _run_parse_with_timeout(
        file_bytes=pdf_bytes,
        include_categories=bool(body.include_categories),
        is_sample=True,
    )

    session_id = secrets.token_urlsafe(24)
    now = time.time()
    sess = _ConverterSession(
        session_id=session_id,
        owner_hash=owner_hash,
        created_at=now,
        expires_at=now + CONVERTER_SESSION_TTL_SECONDS,
        result=conv_result,
        raw_pdf_bytes=pdf_bytes,
        was_encrypted=False,
    )
    with _store_lock:
        _sessions[session_id] = sess

    record_conversion_event(db, "converter_sample_used", source="converter_tool", commit=True)
    return _serialize_session_response(sess)


@router.get("/download/{session_id}/excel")
def download_excel_endpoint(
    session_id: str,
    request: Request,
    mode: str = Query("detailed", pattern=r"^(standard|detailed)$"),
    db: Session = Depends(get_db),
):
    """Download genuine .xlsx workbook for the verified ephemeral guest session."""
    sess = _get_verified_session(session_id, request)
    xlsx_bytes = generate_excel_bytes(sess.result, mode=mode)

    safe_bank = "".join(ch if ch.isalnum() else "_" for ch in (sess.result.bank_name or "Statement")).strip("_")[:24] or "Statement"
    suffix = "Standard" if mode == "standard" else "Detailed"
    filename = f"CardWise_{safe_bank}_{suffix}.xlsx"

    record_conversion_event(db, "converter_excel_downloaded", source="converter_tool", commit=True)

    resp = Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )
    _apply_private_headers(resp)
    return resp


@router.get("/download/{session_id}/csv")
def download_csv_endpoint(
    session_id: str,
    request: Request,
    db: Session = Depends(get_db),
):
    """Download Excel-compatible UTF-8 BOM CSV for the verified ephemeral guest session."""
    sess = _get_verified_session(session_id, request)
    csv_bytes = generate_csv_bytes(sess.result)

    safe_bank = "".join(ch if ch.isalnum() else "_" for ch in (sess.result.bank_name or "Statement")).strip("_")[:24] or "Statement"
    filename = f"CardWise_{safe_bank}_Transactions.csv"

    record_conversion_event(db, "converter_csv_downloaded", source="converter_tool", commit=True)

    resp = Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )
    _apply_private_headers(resp)
    return resp


@router.delete("/session/{session_id}")
def clear_converter_session(
    session_id: str,
    request: Request,
    response: Response,
):
    """Immediately purge all temporary session data and PDF bytes from server memory ('Clear My Data')."""
    _apply_private_headers(response)
    owner_cookie = (request.cookies.get(CONVERTER_COOKIE_NAME) or "").strip()
    owner_hash = _hash_owner_secret(owner_cookie) if owner_cookie else ""

    cleared = False
    with _store_lock:
        _sweep_expired_locked(time.time())
        sess = _sessions.get(session_id)
        if sess and owner_hash and secrets.compare_digest(sess.owner_hash, owner_hash):
            sess.raw_pdf_bytes = None
            _sessions.pop(session_id, None)
            cleared = True
        slot = _pending_unlocks.get(session_id)
        if slot and owner_hash and secrets.compare_digest(slot.owner_hash, owner_hash):
            slot.encrypted_pdf_bytes = b""
            _pending_unlocks.pop(session_id, None)
            cleared = True
        # Also clear any stale pending unlock slots belonging to this same guest browser cookie
        if owner_hash:
            for uk in [k for k, v in _pending_unlocks.items() if secrets.compare_digest(v.owner_hash, owner_hash)]:
                u = _pending_unlocks.pop(uk, None)
                if u:
                    u.encrypted_pdf_bytes = b""
                    cleared = True

    return {"status": "cleared", "cleared": cleared}


class ImportToAccountRequest(BaseModel):
    session_id: str = Field(..., min_length=12, max_length=64)
    card_id: int
    consent_confirmed: bool = Field(..., description="Explicit user consent to import converted transactions.")


@router.post("/import-to-account")
def import_converted_session_to_account(
    body: ImportToAccountRequest,
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Optional, explicit-consent endpoint allowing a signed-in user who just used the free
    converter to save those already-extracted transactions into one of their own CardWise cards
    without re-uploading the PDF. NEVER triggered automatically!
    """
    _apply_private_headers(response)
    if not body.consent_confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation is required before saving converted transactions to your account.",
        )

    sess = _get_verified_session(body.session_id, request)
    card = (
        db.query(CreditCard)
        .filter(CreditCard.id == body.card_id, CreditCard.user_id == current_user.id)
        .first()
    )
    if not card:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Selected card not found.")

    engine = CategorizationEngine(db, user_id=current_user.id)
    stmt_import = StatementImport(
        user_id=current_user.id,
        card_id=card.id,
        filename=f"converter_{sess.result.bank_name.lower().replace(' ', '_')}.pdf",
        file_format="pdf",
        date_range_start=sess.result.statement_start_date,
        date_range_end=sess.result.statement_end_date,
    )
    db.add(stmt_import)
    db.flush()

    existing_hashes = {
        h[0]
        for h in db.query(Transaction.hash_fingerprint)
        .filter(Transaction.user_id == current_user.id, Transaction.card_id == card.id)
        .all()
    }

    imported = 0
    skipped = 0
    for tx in sess.result.transactions:
        amt = float(tx.debit if tx.debit is not None else (tx.credit or 0))
        if amt <= 0:
            continue
        fp = compute_transaction_fingerprint(card.id, tx.transaction_date, amt, tx.original_description)
        if fp in existing_hashes:
            skipped += 1
            continue
        existing_hashes.add(fp)
        cat_id, _, _, cat_src, matched_rule = engine.categorize(tx.original_description, tx.direction)
        db.add(
            Transaction(
                user_id=current_user.id,
                card_id=card.id,
                date=tx.transaction_date,
                posting_date=tx.posting_date,
                description=tx.original_description,
                original_description=tx.original_description,
                amount=amt,
                transaction_type=tx.direction,
                category_id=cat_id,
                category_source=cat_src,
                matched_rule_label=matched_rule,
                statement_id=stmt_import.id,
                hash_fingerprint=fp,
            )
        )
        imported += 1

    stmt_import.imported_count = imported
    stmt_import.skipped_count = skipped
    db.commit()

    # Clear the temporary guest session right after explicit import
    with _store_lock:
        s = _sessions.pop(body.session_id, None)
        if s:
            s.raw_pdf_bytes = None

    return {
        "status": "imported",
        "imported_count": imported,
        "skipped_count": skipped,
        "card_id": card.id,
    }
