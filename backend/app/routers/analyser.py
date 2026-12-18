"""
CardWise — Public Free Tool API: Bank Statement Expense Analyser (/api/tools/analyser).

Privacy & Security Architecture (same guarantees as Prompt 15A):
  - Works completely without login, registration, email, phone, or bank credentials.
  - Strictly in-memory ephemeral processing — zero permanent storage of guest statements,
    transactions, category overrides, reports, or PDF passwords.
  - Strict Guest Session Isolation bound to the `httpOnly`, `SameSite=Strict` `cw_conv_sid`
    cookie shared under `/api/tools` so guests can seamlessly hand off from the PDF-to-Excel
    converter into Expense Analyser WITHOUT re-uploading (only on explicit user action!).
  - Supports PDF (including password-protected), Excel (.xlsx), and CSV uploads.
  - Instant purge via `DELETE /api/tools/analyser/session/{session_id}` ("Clear My Data"),
    short configurable TTL, `Cache-Control: no-store`, and `X-Robots-Tag: noindex, nofollow`.
"""

from __future__ import annotations

import copy
import hashlib
import secrets
import threading
import time
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from dataclasses import dataclass, field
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
from ..routers.converter import get_verified_converter_result
from ..routers.telemetry import record_conversion_event
from ..services.excel_exporter import generate_excel_bytes
from ..services.pdf_report_exporter import generate_spending_report_pdf
from ..services.sample_statements_builder import build_text_pdf, get_sample_pdf_bytes
from ..services.statement_analyser import (
    ANALYSER_SPENDING_CATEGORIES,
    ConverterColumnMappingRequired,
    build_analysis_report,
    ingest_any_statement,
)
from ..services.statement_converter import (
    ConversionResult,
    ConverterError,
    ConverterInvalidPassword,
    ConverterPasswordRequired,
    ConverterScannedPDFError,
    convert_pdf_statement,
)

router = APIRouter(prefix="/api/tools/analyser", tags=["Free Tools - Expense Analyser"])


@dataclass
class _AnalyserSession:
    session_id: str
    owner_hash: str
    created_at: float
    expires_at: float
    conversion: ConversionResult
    category_overrides: Dict[int, str] = field(default_factory=dict)


@dataclass
class _PendingAnalyserUnlock:
    unlock_id: str
    owner_hash: str
    created_at: float
    expires_at: float
    encrypted_pdf_bytes: bytes
    filename: str
    attempts: int = 0


@dataclass
class _PendingColumnMapping:
    mapping_id: str
    owner_hash: str
    created_at: float
    expires_at: float
    raw_file_bytes: bytes
    filename: str
    bank_override: Optional[str] = None
    statement_type_override: Optional[str] = None


_lock = threading.Lock()
_analyser_sessions: Dict[str, _AnalyserSession] = {}
_analyser_unlocks: Dict[str, _PendingAnalyserUnlock] = {}
_analyser_mappings: Dict[str, _PendingColumnMapping] = {}
_rate_buckets: Dict[str, Deque[float]] = defaultdict(deque)
_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="cw_analyser")

_MAX_PASSWORD_ATTEMPTS = 5


def reset_analyser_state() -> None:
    """Test helper to clear all in-memory analyser sessions, unlock slots, mappings, and rate limits."""
    with _lock:
        _analyser_sessions.clear()
        _analyser_unlocks.clear()
        _analyser_mappings.clear()
        _rate_buckets.clear()


def _hash_owner(secret_val: str) -> str:
    return hashlib.sha256(secret_val.encode("utf-8")).hexdigest()


def _sweep_locked(now: float) -> None:
    for k in [k for k, v in _analyser_sessions.items() if v.expires_at <= now]:
        _analyser_sessions.pop(k, None)
    for k in [k for k, v in _analyser_unlocks.items() if v.expires_at <= now]:
        u = _analyser_unlocks.pop(k, None)
        if u:
            u.encrypted_pdf_bytes = b""
    for k in [k for k, v in _analyser_mappings.items() if v.expires_at <= now]:
        m = _analyser_mappings.pop(k, None)
        if m:
            m.raw_file_bytes = b""


def _sweep() -> None:
    with _lock:
        _sweep_locked(time.time())


_analyser_sweeper_started = False


def _start_analyser_sweeper() -> None:
    """
    Daemon sweeper that actively purges expired guest analysis sessions, unlock slots,
    and pending column-mapping buffers every 30 seconds even when the server is idle.
    """
    global _analyser_sweeper_started
    if _analyser_sweeper_started:
        return
    _analyser_sweeper_started = True

    def _loop() -> None:
        while True:
            time.sleep(30.0)
            try:
                _sweep()
            except Exception:
                pass

    t = threading.Thread(target=_loop, name="cw_analyser_ttl_sweeper", daemon=True)
    t.start()


_start_analyser_sweeper()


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


def _check_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    with _lock:
        bucket = _rate_buckets[client_ip]
        cutoff = now - CONVERTER_RATE_LIMIT_WINDOW_SECONDS
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= CONVERTER_RATE_LIMIT_MAX:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="You have reached the temporary analysis limit. Please try again in a few minutes.",
            )
        bucket.append(now)


def _get_verified_session(session_id: str, request: Request) -> _AnalyserSession:
    _sweep()
    owner_cookie = (request.cookies.get(CONVERTER_COOKIE_NAME) or "").strip()
    if not owner_cookie:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your analysis session has expired or belongs to another browser session.",
        )
    owner_hash = _hash_owner(owner_cookie)
    with _lock:
        sess = _analyser_sessions.get(session_id)
        if not sess:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="This temporary analysis has expired or been cleared. Please upload your statement again.",
            )
        if not secrets.compare_digest(sess.owner_hash, owner_hash):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this analysis session.",
            )
        return sess


def _run_ingest_with_timeout(**kwargs) -> ConversionResult:
    future = _executor.submit(ingest_any_statement, **kwargs)
    try:
        return future.result(timeout=CONVERTER_PARSE_TIMEOUT_SECONDS)
    except FuturesTimeoutError:
        future.cancel()
        raise ConverterError(
            "parse_timeout",
            "This statement took too long to process. Please upload a single statement file.",
            408,
        )


def _serialize_session(sess: _AnalyserSession) -> Dict[str, Any]:
    report = build_analysis_report(sess.conversion, category_overrides=sess.category_overrides)
    return {
        "status": "analysed",
        "session_id": sess.session_id,
        "expires_in_seconds": max(0, int(sess.expires_at - time.time())),
        "report": report,
    }


def _build_rich_uae_card_sample_pdf() -> bytes:
    """
    100% fictional UAE credit card sample showcasing rich spending categories,
    Talabat/Noon/Amazon/Carrefour/ADNOC/Netflix/Salik/DEWA, foreign purchase + FX fee,
    EMI plan, refund, bank charges, and exact balance reconciliation.
      Previous Balance: AED 4,500.00
      Posted Debits:    AED 4,948.20
      Posted Credits:   AED 4,705.00 (Payment 4,500.00 + Refund 165.00 + Cashback 40.00)
      Closing Balance:  AED 4,743.20
    """
    p1 = [
        "EMIRATES NBD CREDIT CARD STATEMENT",
        "Cardholder: SAMPLE CUSTOMER (FICTIONAL DATA)",
        "Card Number: XXXX XXXX XXXX 4829",
        "Statement Period: 01/11/2026 to 30/11/2026",
        "Statement Issue Date: 01/12/2026",
        "Payment Due Date: 26/12/2026",
        "Previous Balance: AED 4,500.00",
        "New Balance: AED 4,743.20",
        "Total Amount Due: AED 4,743.20",
        "Minimum Amount Due: AED 237.16",
        "Transaction Date Posting Date Description Amount",
        "02/11/2026 03/11/2026 CARREFOUR HYPERMARKET DUBAI AE 465.40",
        "03/11/2026 04/11/2026 TALABAT FOOD DELIVERY DUBAI AE 84.50",
        "05/11/2026 06/11/2026 ADNOC DISTRIBUTION FUEL ABU DHABI AE 175.00",
        "07/11/2026 08/11/2026 AMAZON.AE MARKETPLACE DUBAI AE 390.00",
        "08/11/2026 09/11/2026 TALABAT FOOD DELIVERY DUBAI AE 76.00",
        "10/11/2026 10/11/2026 PAYMENT RECEIVED THANK YOU 4,500.00 CR",
        "11/11/2026 12/11/2026 NOON.COM ECOM DUBAI AE 245.00",
        "13/11/2026 14/11/2026 ZOMATO DINING MARINA DUBAI AE 215.00",
        "14/11/2026 15/11/2026 SALIK TOLL RECHARGE DUBAI AE 100.00",
        "15/11/2026 16/11/2026 PERSONAL PAYMENT PLAN ELECTRONICS (05/12) 850.00",
        "17/11/2026 18/11/2026 LULU HYPERMARKET DUBAI AE 312.80",
        "18/11/2026 19/11/2026 TALABAT FOOD DELIVERY DUBAI AE 92.50",
        "19/11/2026 20/11/2026 NETFLIX.COM SUBSCRIPTION 71.00",
        "20/11/2026 21/11/2026 REFUND AMAZON.AE MARKETPLACE 165.00 CR",
        "21/11/2026 22/11/2026 SPOTIFY PREMIUM UAE 23.99",
        "22/11/2026 23/11/2026 AMAZON.COM SEATTLE USD 100.00 368.50",
        "22/11/2026 23/11/2026 FOREIGN TRANSACTION FEE 11.06",
        "24/11/2026 25/11/2026 DEWA ELECTRICITY WATER BILL 610.00",
        "25/11/2026 26/11/2026 ETISALAT HOME BILL DUBAI AE 399.00",
        "26/11/2026 27/11/2026 PIERCHIC DINING DUBAI AE 385.00",
        "27/11/2026 27/11/2026 CASHBACK CREDIT REWARD 40.00 CR",
        "28/11/2026 28/11/2026 CREDIT SHIELD PLUS INSURANCE 69.90",
        "28/11/2026 28/11/2026 VAT ON FEES 3.55",
        "End of Statement",
    ]
    return build_text_pdf([p1])


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/analyze")
async def analyze_statement_endpoint(
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    password: Optional[str] = Form(None),
    bank_override: Optional[str] = Form(None),
    statement_type_override: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """Upload PDF, Excel (.xlsx), or CSV statement for free guest expense analysis."""
    _apply_private_headers(response)
    _check_rate_limit(request)
    _sweep()
    owner_secret = _ensure_owner_cookie(request, response)
    owner_hash = _hash_owner(owner_secret)

    try:
        raw_bytes = await file.read(CONVERTER_MAX_FILE_BYTES + 1)
    finally:
        try:
            await file.close()
        except Exception:
            pass
    if len(raw_bytes) > CONVERTER_MAX_FILE_BYTES:
        mb = CONVERTER_MAX_FILE_BYTES // (1024 * 1024)
        record_conversion_event(db, "analyser_failed", source="analyser_tool", commit=True)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"This file is larger than the {mb} MB limit. Please upload a single statement file.",
        )

    filename = (file.filename or "statement.pdf").strip()
    record_conversion_event(db, "analyser_started", source="analyser_tool", commit=True)

    try:
        conv = _run_ingest_with_timeout(
            file_bytes=raw_bytes,
            filename=filename,
            password=password or None,
            bank_override=bank_override or None,
            statement_type_override=statement_type_override or None,
        )
    except ConverterPasswordRequired:
        unlock_id = secrets.token_urlsafe(24)
        now = time.time()
        with _lock:
            _analyser_unlocks[unlock_id] = _PendingAnalyserUnlock(
                unlock_id=unlock_id,
                owner_hash=owner_hash,
                created_at=now,
                expires_at=now + CONVERTER_UNLOCK_TTL_SECONDS,
                encrypted_pdf_bytes=raw_bytes,
                filename=filename,
            )
        resp = JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "status": "password_required",
                "unlock_id": unlock_id,
                "message": "Your statement is password protected. Enter the PDF password provided by your bank.",
            },
        )
        _apply_private_headers(resp)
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
    except ConverterColumnMappingRequired as map_exc:
        mapping_id = secrets.token_urlsafe(24)
        now = time.time()
        with _lock:
            _analyser_mappings[mapping_id] = _PendingColumnMapping(
                mapping_id=mapping_id,
                owner_hash=owner_hash,
                created_at=now,
                expires_at=now + CONVERTER_UNLOCK_TTL_SECONDS,
                raw_file_bytes=raw_bytes,
                filename=filename,
                bank_override=bank_override or None,
                statement_type_override=statement_type_override or None,
            )
        resp = JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "status": "needs_column_mapping",
                "mapping_id": mapping_id,
                "message": map_exc.user_message,
                "sheet_names": map_exc.sheet_names,
                "selected_sheet": map_exc.selected_sheet,
                "headers": map_exc.headers,
                "sample_rows": map_exc.sample_rows,
                "suggested_mapping": map_exc.suggested_mapping,
            },
        )
        _apply_private_headers(resp)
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
    except (ConverterInvalidPassword, ConverterScannedPDFError, ConverterError) as exc:
        record_conversion_event(db, "analyser_failed", source="analyser_tool", commit=True)
        raise HTTPException(status_code=exc.status_code, detail=exc.user_message)
    except Exception:
        record_conversion_event(db, "analyser_failed", source="analyser_tool", commit=True)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="We couldn't recognise this statement format. Please upload a PDF, Excel (.xlsx), or CSV statement.",
        )

    session_id = secrets.token_urlsafe(24)
    now = time.time()
    sess = _AnalyserSession(
        session_id=session_id,
        owner_hash=owner_hash,
        created_at=now,
        expires_at=now + CONVERTER_SESSION_TTL_SECONDS,
        conversion=conv,
    )
    with _lock:
        _analyser_sessions[session_id] = sess

    record_conversion_event(db, "analyser_succeeded", source="analyser_tool", commit=True)
    return _serialize_session(sess)


class AnalyserColumnMappingRequest(BaseModel):
    mapping_id: str = Field(..., min_length=12, max_length=64)
    sheet_name: Optional[str] = Field(default=None, max_length=120)
    date_col: int = Field(..., ge=0, le=50)
    description_col: int = Field(..., ge=0, le=50)
    debit_col: Optional[int] = Field(default=None, ge=0, le=50)
    credit_col: Optional[int] = Field(default=None, ge=0, le=50)
    amount_col: Optional[int] = Field(default=None, ge=0, le=50)
    balance_col: Optional[int] = Field(default=None, ge=0, le=50)
    statement_type_override: Optional[str] = Field(default=None, pattern=r"^(bank_account|credit_card)$")


@router.post("/map-columns")
def apply_analyser_column_mapping(
    body: AnalyserColumnMappingRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Apply customer-selected column mapping for a CSV/Excel upload and wipe raw bytes immediately."""
    _apply_private_headers(response)
    _sweep()
    owner_cookie = (request.cookies.get(CONVERTER_COOKIE_NAME) or "").strip()
    if not owner_cookie:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your upload session expired. Please select your statement again.",
        )
    owner_hash = _hash_owner(owner_cookie)

    with _lock:
        slot = _analyser_mappings.get(body.mapping_id)
        if not slot or not secrets.compare_digest(slot.owner_hash, owner_hash):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Your temporary column-mapping session expired. Please upload your file again.",
            )
        raw_bytes = slot.raw_file_bytes
        fname = slot.filename
        bank_ov = slot.bank_override
        type_ov = body.statement_type_override or slot.statement_type_override

    if body.debit_col is None and body.credit_col is None and body.amount_col is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please choose either an Amount column or Debit and Credit columns.",
        )

    col_overrides: Dict[str, Optional[int]] = {
        "date": body.date_col,
        "description": body.description_col,
        "debit": body.debit_col,
        "credit": body.credit_col,
        "amount": body.amount_col,
        "balance": body.balance_col,
    }

    try:
        conv = _run_ingest_with_timeout(
            file_bytes=raw_bytes,
            filename=fname,
            bank_override=bank_ov,
            statement_type_override=type_ov,
            sheet_name=body.sheet_name,
            column_overrides=col_overrides,
            allow_manual_mapping=False,
        )
    except ConverterError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.user_message)

    with _lock:
        slot = _analyser_mappings.pop(body.mapping_id, None)
        if slot:
            slot.raw_file_bytes = b""

    session_id = secrets.token_urlsafe(24)
    now = time.time()
    sess = _AnalyserSession(
        session_id=session_id,
        owner_hash=owner_hash,
        created_at=now,
        expires_at=now + CONVERTER_SESSION_TTL_SECONDS,
        conversion=conv,
    )
    with _lock:
        _analyser_sessions[session_id] = sess

    record_conversion_event(db, "analyser_succeeded", source="analyser_tool", commit=True)
    return _serialize_session(sess)


class AnalyserUnlockRequest(BaseModel):
    unlock_id: str = Field(..., min_length=12, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


@router.post("/unlock")
def unlock_analyser_statement(
    body: AnalyserUnlockRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Unlock an encrypted PDF for analysis without re-upload; wipes encrypted bytes immediately."""
    _apply_private_headers(response)
    _sweep()
    owner_cookie = (request.cookies.get(CONVERTER_COOKIE_NAME) or "").strip()
    if not owner_cookie:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your upload session expired. Please select your statement again.",
        )
    owner_hash = _hash_owner(owner_cookie)

    with _lock:
        slot = _analyser_unlocks.get(body.unlock_id)
        if not slot or not secrets.compare_digest(slot.owner_hash, owner_hash):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Your upload session expired. Please select your statement again.",
            )
        pdf_bytes = slot.encrypted_pdf_bytes
        fname = slot.filename

    try:
        conv = _run_ingest_with_timeout(file_bytes=pdf_bytes, filename=fname, password=body.password)
    except ConverterInvalidPassword as exc:
        with _lock:
            slot = _analyser_unlocks.get(body.unlock_id)
            if slot:
                slot.attempts += 1
                if slot.attempts >= _MAX_PASSWORD_ATTEMPTS:
                    slot.encrypted_pdf_bytes = b""
                    _analyser_unlocks.pop(body.unlock_id, None)
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Too many incorrect password attempts. Please select your PDF again.",
                    )
        raise HTTPException(status_code=exc.status_code, detail=exc.user_message)
    except ConverterError as exc:
        with _lock:
            slot = _analyser_unlocks.pop(body.unlock_id, None)
            if slot:
                slot.encrypted_pdf_bytes = b""
        record_conversion_event(db, "analyser_failed", source="analyser_tool", commit=True)
        raise HTTPException(status_code=exc.status_code, detail=exc.user_message)

    with _lock:
        slot = _analyser_unlocks.pop(body.unlock_id, None)
        if slot:
            slot.encrypted_pdf_bytes = b""

    session_id = secrets.token_urlsafe(24)
    now = time.time()
    sess = _AnalyserSession(
        session_id=session_id,
        owner_hash=owner_hash,
        created_at=now,
        expires_at=now + CONVERTER_SESSION_TTL_SECONDS,
        conversion=conv,
    )
    with _lock:
        _analyser_sessions[session_id] = sess

    record_conversion_event(db, "analyser_succeeded", source="analyser_tool", commit=True)
    return _serialize_session(sess)


class AnalyserColumnMappingRequest(BaseModel):
    mapping_id: str = Field(..., min_length=12, max_length=64)
    sheet_name: Optional[str] = Field(default=None, max_length=120)
    date_col: int = Field(..., ge=0, le=50)
    description_col: int = Field(..., ge=0, le=50)
    debit_col: Optional[int] = Field(default=None, ge=0, le=50)
    credit_col: Optional[int] = Field(default=None, ge=0, le=50)
    amount_col: Optional[int] = Field(default=None, ge=0, le=50)
    balance_col: Optional[int] = Field(default=None, ge=0, le=50)
    statement_type_override: Optional[str] = Field(default=None, pattern=r"^(bank_account|credit_card)$")


@router.post("/map-columns")
def apply_analyser_column_mapping(
    body: AnalyserColumnMappingRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Apply customer-selected column mapping for a CSV/Excel upload and wipe raw bytes immediately."""
    _apply_private_headers(response)
    _sweep()
    owner_cookie = (request.cookies.get(CONVERTER_COOKIE_NAME) or "").strip()
    if not owner_cookie:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your upload session expired. Please select your statement again.",
        )
    owner_hash = _hash_owner(owner_cookie)

    with _lock:
        slot = _analyser_mappings.get(body.mapping_id)
        if not slot or not secrets.compare_digest(slot.owner_hash, owner_hash):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Your temporary column-mapping session expired. Please upload your file again.",
            )
        raw_bytes = slot.raw_file_bytes
        fname = slot.filename
        bank_ov = slot.bank_override
        type_ov = body.statement_type_override or slot.statement_type_override

    if body.debit_col is None and body.credit_col is None and body.amount_col is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please choose either an Amount column or Debit and Credit columns.",
        )

    col_overrides: Dict[str, Optional[int]] = {
        "date": body.date_col,
        "description": body.description_col,
        "debit": body.debit_col,
        "credit": body.credit_col,
        "amount": body.amount_col,
        "balance": body.balance_col,
    }

    try:
        conv = _run_ingest_with_timeout(
            file_bytes=raw_bytes,
            filename=fname,
            bank_override=bank_ov,
            statement_type_override=type_ov,
            sheet_name=body.sheet_name,
            column_overrides=col_overrides,
            allow_manual_mapping=False,
        )
    except ConverterError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.user_message)

    with _lock:
        slot = _analyser_mappings.pop(body.mapping_id, None)
        if slot:
            slot.raw_file_bytes = b""

    session_id = secrets.token_urlsafe(24)
    now = time.time()
    sess = _AnalyserSession(
        session_id=session_id,
        owner_hash=owner_hash,
        created_at=now,
        expires_at=now + CONVERTER_SESSION_TTL_SECONDS,
        conversion=conv,
    )
    with _lock:
        _analyser_sessions[session_id] = sess

    record_conversion_event(db, "analyser_succeeded", source="analyser_tool", commit=True)
    return _serialize_session(sess)


class FromConverterRequest(BaseModel):
    converter_session_id: str = Field(..., min_length=12, max_length=64)


@router.post("/from-converter")
def analyze_from_converter_session(
    body: FromConverterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """
    Explicit-action handoff from Prompt 15A (PDF-to-Excel Converter) into the Expense Analyser.
    Reuses the already-extracted ConversionResult bound to the SAME httpOnly guest cookie
    without requiring the customer to upload the PDF again!
    """
    _apply_private_headers(response)
    _sweep()
    owner_cookie = (request.cookies.get(CONVERTER_COOKIE_NAME) or "").strip()
    if not owner_cookie:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your converter session has expired. Please upload your statement to analyse it.",
        )

    conv_result = get_verified_converter_result(body.converter_session_id, owner_cookie)
    if not conv_result:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Your temporary converter session expired or was cleared. Please upload your statement again.",
        )

    session_id = secrets.token_urlsafe(24)
    now = time.time()
    sess = _AnalyserSession(
        session_id=session_id,
        owner_hash=_hash_owner(owner_cookie),
        created_at=now,
        expires_at=now + CONVERTER_SESSION_TTL_SECONDS,
        conversion=copy.deepcopy(conv_result),
    )
    with _lock:
        _analyser_sessions[session_id] = sess

    record_conversion_event(db, "analyser_from_converter", source="converter_post_download", commit=True)
    return _serialize_session(sess)


class AnalyserSampleRequest(BaseModel):
    sample_id: str = Field(default="uae_card", pattern=r"^(uae_card|enbd_account|adcb_card)$")


@router.post("/sample")
def analyze_sample_statement(
    body: AnalyserSampleRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Run full expense analysis on a 100% fictional UAE sample statement."""
    _apply_private_headers(response)
    _sweep()
    owner_secret = _ensure_owner_cookie(request, response)
    owner_hash = _hash_owner(owner_secret)

    if body.sample_id == "uae_card":
        pdf_bytes = _build_rich_uae_card_sample_pdf()
    else:
        pdf_bytes = get_sample_pdf_bytes(body.sample_id)

    conv = convert_pdf_statement(file_bytes=pdf_bytes, include_categories=True, is_sample=True)
    session_id = secrets.token_urlsafe(24)
    now = time.time()
    sess = _AnalyserSession(
        session_id=session_id,
        owner_hash=owner_hash,
        created_at=now,
        expires_at=now + CONVERTER_SESSION_TTL_SECONDS,
        conversion=conv,
    )
    with _lock:
        _analyser_sessions[session_id] = sess

    record_conversion_event(db, "analyser_sample_used", source="analyser_tool", commit=True)
    return _serialize_session(sess)


class CategoryOverrideRequest(BaseModel):
    session_id: str = Field(..., min_length=12, max_length=64)
    transaction_indices: List[int] = Field(..., min_length=1, max_length=200)
    category: str = Field(..., min_length=2, max_length=60)


@router.post("/override-category")
def override_guest_category(
    body: CategoryOverrideRequest,
    request: Request,
    response: Response,
):
    """
    Apply a temporary in-memory category correction during the guest session and immediately
    recalculate all report figures, charts, facts, and savings scenarios. Never persisted!
    """
    _apply_private_headers(response)
    if body.category not in ANALYSER_SPENDING_CATEGORIES:
        raise HTTPException(status_code=400, detail="Selected category is not recognised.")
    sess = _get_verified_session(body.session_id, request)
    max_idx = len(sess.conversion.transactions) - 1
    for idx in body.transaction_indices:
        if 0 <= idx <= max_idx:
            sess.category_overrides[idx] = body.category
    return _serialize_session(sess)


class PDFReportDownloadRequest(BaseModel):
    savings_selections: Optional[Dict[str, float]] = None


@router.post("/download/{session_id}/pdf")
def download_pdf_report_post(
    session_id: str,
    body: PDFReportDownloadRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Download a branded, printable CardWise PDF Spending Report (honouring chosen savings percentages)."""
    sess = _get_verified_session(session_id, request)
    report = build_analysis_report(sess.conversion, category_overrides=sess.category_overrides)
    pdf_bytes = generate_spending_report_pdf(report, savings_selections=body.savings_selections)

    safe_bank = "".join(ch if ch.isalnum() else "_" for ch in (sess.conversion.bank_name or "Statement")).strip("_")[:24] or "Statement"
    filename = f"CardWise_{safe_bank}_Spending_Report.pdf"

    record_conversion_event(db, "analyser_pdf_downloaded", source="analyser_tool", commit=True)
    resp = Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
    _apply_private_headers(resp)
    return resp


@router.get("/download/{session_id}/pdf")
def download_pdf_report_get(
    session_id: str,
    request: Request,
    db: Session = Depends(get_db),
):
    return download_pdf_report_post(session_id, PDFReportDownloadRequest(), request, db)


@router.get("/download/{session_id}/excel")
def download_analyser_excel(
    session_id: str,
    request: Request,
    mode: str = Query("detailed", pattern=r"^(standard|detailed)$"),
    db: Session = Depends(get_db),
):
    """Reuse Prompt 15A's genuine Excel exporter directly from the Expense Analyser session."""
    sess = _get_verified_session(session_id, request)
    # Reflect any temporary category overrides into a shallow copy before Excel export
    conv_copy = copy.deepcopy(sess.conversion)
    for idx, cat in sess.category_overrides.items():
        if 0 <= idx < len(conv_copy.transactions):
            conv_copy.transactions[idx].suggested_category = cat

    xlsx_bytes = generate_excel_bytes(conv_copy, mode=mode)
    safe_bank = "".join(ch if ch.isalnum() else "_" for ch in (conv_copy.bank_name or "Statement")).strip("_")[:24] or "Statement"
    filename = f"CardWise_{safe_bank}_{'Standard' if mode == 'standard' else 'Detailed'}.xlsx"

    record_conversion_event(db, "analyser_excel_downloaded", source="analyser_tool", commit=True)
    resp = Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
    _apply_private_headers(resp)
    return resp


@router.delete("/session/{session_id}")
def clear_analyser_session(
    session_id: str,
    request: Request,
    response: Response,
):
    """Immediately purge all temporary analyser data from memory ('Clear My Data')."""
    _apply_private_headers(response)
    owner_cookie = (request.cookies.get(CONVERTER_COOKIE_NAME) or "").strip()
    owner_hash = _hash_owner(owner_cookie) if owner_cookie else ""

    cleared = False
    with _lock:
        _sweep_locked(time.time())
        sess = _analyser_sessions.get(session_id)
        if sess and owner_hash and secrets.compare_digest(sess.owner_hash, owner_hash):
            _analyser_sessions.pop(session_id, None)
            cleared = True
        slot = _analyser_unlocks.get(session_id)
        if slot and owner_hash and secrets.compare_digest(slot.owner_hash, owner_hash):
            slot.encrypted_pdf_bytes = b""
            _analyser_unlocks.pop(session_id, None)
            cleared = True
        mslot = _analyser_mappings.get(session_id)
        if mslot and owner_hash and secrets.compare_digest(mslot.owner_hash, owner_hash):
            mslot.raw_file_bytes = b""
            _analyser_mappings.pop(session_id, None)
            cleared = True
        if owner_hash:
            for uk in [k for k, v in _analyser_unlocks.items() if secrets.compare_digest(v.owner_hash, owner_hash)]:
                u = _analyser_unlocks.pop(uk, None)
                if u:
                    u.encrypted_pdf_bytes = b""
                    cleared = True
            for mk in [k for k, v in _analyser_mappings.items() if secrets.compare_digest(v.owner_hash, owner_hash)]:
                m = _analyser_mappings.pop(mk, None)
                if m:
                    m.raw_file_bytes = b""
                    cleared = True

    return {"status": "cleared", "cleared": cleared}


class AnalyserImportRequest(BaseModel):
    session_id: str = Field(..., min_length=12, max_length=64)
    card_id: int
    consent_confirmed: bool


@router.post("/import-to-account")
def import_analysed_to_account(
    body: AnalyserImportRequest,
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Optional, explicit-consent import of analysed transactions into a logged-in user's card."""
    _apply_private_headers(response)
    if not body.consent_confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation is required before saving analysed transactions to your account.",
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
        filename=f"analyser_{sess.conversion.bank_name.lower().replace(' ', '_')}.pdf",
        file_format="pdf",
        date_range_start=sess.conversion.statement_start_date,
        date_range_end=sess.conversion.statement_end_date,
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
    for tx in sess.conversion.transactions:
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

    with _lock:
        _analyser_sessions.pop(body.session_id, None)

    return {"status": "imported", "imported_count": imported, "skipped_count": skipped, "card_id": card.id}
