"""
CardWise — Native Read-Only IMAP Email Statement Sync ("Sync Email Now").

Allows any CardWise user to connect Gmail (via App Password), Outlook, iCloud,
Yahoo, or custom IMAP directly inside the web app and trigger 1-click read-only
syncing of UAE credit card PDF statements into their Pending Review Queue.

Security Guarantees:
  - Always connects over TLS (`IMAP4_SSL`) with `select("INBOX", readonly=True)`
    and `BODY.PEEK[...]` — never marks unread emails read, modifies, or deletes mail.
  - App Password is encrypted at rest using Fernet (`enc:v1:`) via `security.py`
    and is NEVER returned in any API response.
  - Validates `%PDF-` magic bytes & 15 MB size limit before saving to `pending_uploads`.
  - Strictly scoped to `current_user.id`.
"""

import email
import hashlib
import imaplib
import io
import os
import re
from datetime import date, datetime, timedelta, timezone
from email.header import decode_header
from typing import Any, Dict, List, Optional, Tuple
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
import pdfplumber

from ..auth import get_current_user
from ..config import MAX_INBOUND_ATTACHMENT_BYTES
from ..database import get_db
from ..models import CreditCard, PendingStatement, User
from ..parsers.pdf_parser import decode_cid_text
from ..routers.statements import (
    PENDING_DIR,
    auto_match_card,
    build_preview_response,
)
from ..security import decrypt_secret, encrypt_secret

router = APIRouter(prefix="/api/email-sync", tags=["Email Sync (IMAP)"])

KNOWN_BANK_DOMAINS = [
    "bankfab.com",
    "ajmanbank.ae",
    "emiratesislamic.ae",
    "mashreq.com",
    "mashreqbank.com",
    "adcb.com",
    "hsbc.ae",
    "hsbc.com",
    "emiratesnbd.com",
    "dib.ae",
    "cbdstatement",
    "cbd.ae",
    "rakbank.ae",
    "sc.com",
]

KNOWN_BANK_NAMES_FOR_FWD = [
    "ajman bank",
    "ajmanbank",
    "bankfab",
    "fab card",
    "emirates islamic",
    "mashreq",
    "adcb",
    "hsbc",
    "standard chartered",
    "simplycash",
    "emirates nbd",
    "enbd",
    "dubai islamic",
    "cbd credit",
    "rakbank",
]

EXCLUDE_PATTERNS = [
    r"\bloan\b",
    r"\btax\s+invoice\b",
    r"\bvat\b",
    r"\bpayment[\s_]+advice\b",
    r"\bpayment\s+schedule\b",
    r"\baffordability\b",
    r"\binsurance\b",
    r"\bhospital",
    r"\bretention\s+statement\b",
    r"\bweekly\s+account\b",
    r"\bquarterly\s+equity\b",
    r"\bconsolidated\s+statement\b",
    r"\bstatement\s+of\s+a/c\b",
    r"\bairrewards\b",
]

INCLUDE_SUBJECT_PATTERNS = [
    r"credit\s*card",
    r"card\s+ending",
    r"card\s+statement",
    r"card\s+e-?statement",
    r"\bestatement\b",
    r"\be-statement\b",
    r"\bstatement\s+of\s+your\b",
    r"\bstatement\s+for\s+the\s+month\b",
]


class ImapConfigRequest(BaseModel):
    imap_host: str = Field(default="imap.gmail.com", min_length=3, max_length=150)
    imap_port: int = Field(default=993, ge=1, le=65535)
    imap_email: str = Field(..., min_length=3, max_length=255)
    imap_password: str = Field(..., min_length=4, max_length=255)


class ImapSyncRunRequest(BaseModel):
    days: int = Field(default=30, ge=1, le=120)
    skip_already_imported: bool = Field(default=True)
    include_unmatched: bool = Field(default=False)


def _decode_mime_header(raw_val: Optional[str]) -> str:
    if not raw_val:
        return ""
    parts = []
    for chunk, charset in decode_header(raw_val):
        if isinstance(chunk, bytes):
            parts.append(chunk.decode(charset or "utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return "".join(parts).strip()


def _is_candidate_statement_email(sender: str, subject: str) -> Tuple[bool, str]:
    sender_low = (sender or "").lower()
    subject_norm = re.sub(r"[_\-]+", " ", (subject or "").lower())

    is_known_domain = any(dom in sender_low for dom in KNOWN_BANK_DOMAINS)
    is_forwarded_bank = (
        any(b in subject_norm for b in KNOWN_BANK_NAMES_FOR_FWD)
        and "statement" in subject_norm
    )
    if not is_known_domain and not is_forwarded_bank:
        return False, "not a known bank statement email"

    for pat in EXCLUDE_PATTERNS:
        if re.search(pat, subject_norm):
            return False, f"excluded by pattern {pat}"

    if "adcb.com" in sender_low and "credit" not in subject_norm and "card" not in subject_norm:
        return False, "ADCB bank account statement"

    if any(re.search(pat, subject_norm) for pat in INCLUDE_SUBJECT_PATTERNS) or is_forwarded_bank:
        return True, "matched credit card statement"

    return False, "subject did not match credit card statement pattern"


def _is_valid_statement_pdf(filename: str, sender: str, subject: str, content: bytes) -> Tuple[bool, Optional[str]]:
    if not filename or not filename.lower().endswith(".pdf"):
        return False, "not a PDF attachment"
    fn_norm = re.sub(r"[_\-]+", " ", filename.lower())
    for pat in EXCLUDE_PATTERNS:
        if re.search(pat, fn_norm):
            return False, f"excluded filename ({pat})"
    if not content:
        return False, "empty PDF attachment"
    if len(content) > MAX_INBOUND_ATTACHMENT_BYTES:
        return False, "PDF exceeds 15 MB limit"
    if not content.lstrip().startswith(b"%PDF-"):
        return False, "invalid PDF header"
    return True, None


def _refine_card_match_from_pdf(
    db: Session,
    user_id: int,
    initial_card: Optional[CreditCard],
    content_bytes: bytes,
) -> Optional[CreditCard]:
    """
    When a user owns multiple cards from the same bank (e.g. ADCB *5322 & *3885, or HSBC *6800 & *4392),
    inspect Page 1 of the unlocked PDF for any owned card's last4 digits so it links to the exact card.
    """
    if not initial_card:
        return None
    pw = decrypt_secret(initial_card.statement_password) if initial_card.statement_password else None
    try:
        with pdfplumber.open(io.BytesIO(content_bytes), password=pw) as pdf:
            if not pdf.pages:
                return initial_card
            first_text = decode_cid_text(pdf.pages[0].extract_text() or "")[:2000]
    except Exception:
        return initial_card

    user_cards = (
        db.query(CreditCard)
        .filter(CreditCard.user_id == user_id, CreditCard.is_active == True)
        .all()
    )
    # Look for masked/unmasked card number patterns ending in a user's card last4
    for c in user_cards:
        if c.last4 and re.search(rf"(?:X{{4,}}|\*{{4,}}|\d{{4}}[-\s])\s*{re.escape(c.last4)}\b", first_text, re.IGNORECASE):
            return c
    return initial_card


def _test_imap_login(host: str, port: int, email_addr: str, password: str) -> None:
    """Verify SSL/TLS IMAP login and read-only INBOX selection before persisting credentials."""
    try:
        conn = imaplib.IMAP4_SSL(host, port, timeout=15)
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Could not connect to IMAP server {host}:{port}: {exc}",
        )
    try:
        conn.login(email_addr, password)
        typ, _ = conn.select("INBOX", readonly=True)
        if typ != "OK":
            raise HTTPException(status_code=400, detail="Connected to IMAP server, but could not open INBOX.")
    except HTTPException:
        raise
    except imaplib.IMAP4.error as exc:
        raise HTTPException(
            status_code=401,
            detail=(
                f"IMAP login failed ({exc}). For Gmail, make sure 2-Step Verification is on "
                "and use a 16-character Google App Password (without spaces) rather than your normal password."
            ),
        )
    finally:
        try:
            conn.logout()
        except Exception:
            pass


@router.get("/config")
def get_imap_config(current_user: User = Depends(get_current_user)):
    """Return IMAP sync connection status (NEVER returns the password)."""
    return {
        "connected": bool(current_user.imap_email and current_user.imap_password_enc),
        "imap_host": current_user.imap_host or "imap.gmail.com",
        "imap_port": current_user.imap_port or 993,
        "imap_email": current_user.imap_email or current_user.email,
        "last_sync_at": (
            current_user.imap_last_sync_at.isoformat() + "Z"
            if current_user.imap_last_sync_at
            else None
        ),
    }


@router.post("/config")
def save_imap_config(
    body: ImapConfigRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Test read-only IMAP login, then encrypt & store App Password per user."""
    host = body.imap_host.strip().lower()
    email_addr = body.imap_email.strip()
    # Gmail App Passwords are often copied with spaces ("abcd efgh ijkl mnop") — strip spaces for gmail
    raw_pw = body.imap_password.replace(" ", "") if "gmail.com" in host else body.imap_password

    _test_imap_login(host, body.imap_port, email_addr, raw_pw)

    current_user.imap_host = host
    current_user.imap_port = body.imap_port
    current_user.imap_email = email_addr
    current_user.imap_password_enc = encrypt_secret(raw_pw)
    db.commit()
    db.refresh(current_user)

    return {
        "status": "connected",
        "connected": True,
        "imap_host": current_user.imap_host,
        "imap_port": current_user.imap_port,
        "imap_email": current_user.imap_email,
        "last_sync_at": (
            current_user.imap_last_sync_at.isoformat() + "Z"
            if current_user.imap_last_sync_at
            else None
        ),
    }


@router.delete("/config")
def disconnect_imap_config(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Disconnect IMAP sync and permanently erase saved encrypted email credentials."""
    current_user.imap_email = None
    current_user.imap_password_enc = None
    current_user.imap_host = None
    current_user.imap_port = 993
    db.commit()
    return {"status": "disconnected", "connected": False}


@router.post("/run")
def run_imap_sync(
    body: ImapSyncRunRequest = ImapSyncRunRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Connect read-only to user's IMAP INBOX, fetch new UAE bank statement PDFs, and stage into Review Queue."""
    if not current_user.imap_email or not current_user.imap_password_enc:
        raise HTTPException(
            status_code=400,
            detail="Email sync is not connected yet. Connect your Gmail/IMAP App Password first.",
        )

    imap_password = decrypt_secret(current_user.imap_password_enc)
    if not imap_password:
        raise HTTPException(
            status_code=400,
            detail="Could not decrypt saved IMAP credentials. Please reconnect your email.",
        )

    host = current_user.imap_host or "imap.gmail.com"
    port = current_user.imap_port or 993
    since_str = (date.today() - timedelta(days=body.days)).strftime("%d-%b-%Y")

    try:
        conn = imaplib.IMAP4_SSL(host, port, timeout=25)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not connect to {host}:{port}: {exc}")

    scanned_headers = 0
    matched_emails = 0
    staged_items: List[Dict[str, Any]] = []
    already_staged_count = 0
    already_imported_skipped = 0
    unmatched_count = 0
    errors: List[str] = []

    try:
        try:
            conn.login(current_user.imap_email, imap_password)
        except imaplib.IMAP4.error as exc:
            raise HTTPException(status_code=401, detail=f"IMAP authentication failed: {exc}")

        typ, _ = conn.select("INBOX", readonly=True)
        if typ != "OK":
            raise HTTPException(status_code=502, detail="Could not open INBOX in read-only mode.")

        typ, data = conn.search(None, "SINCE", since_str)
        if typ != "OK" or not data or not data[0]:
            msg_ids: List[bytes] = []
        else:
            # Newest messages first, cap at 250 recent emails for snappy browser response
            msg_ids = list(reversed(data[0].split()))[:250]

        for uid in msg_ids:
            scanned_headers += 1
            try:
                t_hdr, hdr_data = conn.fetch(
                    uid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID)])"
                )
                if t_hdr != "OK" or not hdr_data:
                    continue
                raw_hdr_bytes = b""
                for part in hdr_data:
                    if isinstance(part, tuple) and len(part) >= 2 and isinstance(part[1], (bytes, bytearray)):
                        raw_hdr_bytes += bytes(part[1])
                hdr_msg = email.message_from_bytes(raw_hdr_bytes)
                sender = _decode_mime_header(hdr_msg.get("From"))
                subject = _decode_mime_header(hdr_msg.get("Subject"))
                email_date = _decode_mime_header(hdr_msg.get("Date"))
                raw_msg_id = _decode_mime_header(hdr_msg.get("Message-ID")) or uid.decode("ascii", errors="ignore")

                ok, _reason = _is_candidate_statement_email(sender, subject)
                if not ok:
                    continue

                matched_emails += 1
                # Fetch full message with BODY.PEEK[] (strictly read-only — never marks as Seen)
                t_full, full_data = conn.fetch(uid, "(BODY.PEEK[])")
                if t_full != "OK" or not full_data:
                    continue
                raw_email_bytes = b""
                for part in full_data:
                    if isinstance(part, tuple) and len(part) >= 2 and isinstance(part[1], (bytes, bytearray)):
                        raw_email_bytes += bytes(part[1])
                full_msg = email.message_from_bytes(raw_email_bytes)

                msg_id_hash = hashlib.sha256(raw_msg_id.encode("utf-8", errors="ignore")).hexdigest()[:24]

                for mime_part in full_msg.walk():
                    if mime_part.get_content_maintype() == "multipart":
                        continue
                    raw_fn = mime_part.get_filename()
                    if not raw_fn:
                        continue
                    filename = _decode_mime_header(raw_fn)
                    payload_bytes = mime_part.get_payload(decode=True) or b""
                    pdf_ok, _pdf_err = _is_valid_statement_pdf(filename, sender, subject, payload_bytes)
                    if not pdf_ok:
                        continue

                    source_msg_id = f"imap:{msg_id_hash}:{filename}"
                    existing = (
                        db.query(PendingStatement)
                        .filter(
                            PendingStatement.user_id == current_user.id,
                            PendingStatement.source_message_id == source_msg_id,
                        )
                        .first()
                    )
                    if existing:
                        already_staged_count += 1
                        continue

                    card = auto_match_card(db, sender, subject, filename, user_id=current_user.id)
                    if card:
                        card = _refine_card_match_from_pdf(db, current_user.id, card, payload_bytes)
                    elif not body.include_unmatched:
                        unmatched_count += 1
                        continue

                    pending_status = "needs_card"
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
                                filename=filename,
                                content_bytes=payload_bytes,
                                db=db,
                                password=None,
                                save_password=False,
                            )
                            pending_status = "ready"
                            total_parsed = preview.total_parsed
                            total_debits = preview.total_debits
                            total_credits = preview.total_credits
                            due_date = preview.statement_due_date
                            total_due = preview.statement_total_due
                            cur_bal = preview.statement_current_balance

                            if body.skip_already_imported and total_parsed > 0 and preview.new_count == 0:
                                already_imported_skipped += 1
                                continue
                        except HTTPException as he:
                            detail_s = str(he.detail or "")
                            if he.status_code == 401 or "PASSWORD" in detail_s:
                                pending_status = "needs_password"
                                err_msg = "Password required to unlock this PDF (will auto-save once entered)."
                            else:
                                pending_status = "ready"
                                err_msg = detail_s

                    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", filename)
                    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
                    saved_path = os.path.join(PENDING_DIR, f"u{current_user.id}_{stamp}_{safe_name}")
                    with open(saved_path, "wb") as f:
                        f.write(payload_bytes)

                    pending = PendingStatement(
                        user_id=current_user.id,
                        card_id=card.id if card else None,
                        source="imap_sync",
                        source_message_id=source_msg_id,
                        email_subject=subject[:300],
                        email_sender=sender[:200],
                        email_date=email_date[:60],
                        filename=filename,
                        file_path=saved_path,
                        status=pending_status,
                        total_parsed=total_parsed,
                        total_debits=total_debits,
                        total_credits=total_credits,
                        statement_due_date=due_date,
                        statement_total_due=total_due,
                        statement_current_balance=cur_bal,
                        error_message=err_msg,
                        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
                    )
                    db.add(pending)
                    db.commit()
                    db.refresh(pending)

                    staged_items.append({
                        "pending_id": pending.id,
                        "filename": filename,
                        "card_name": f"{card.name} (*{card.last4})" if card else None,
                        "status": pending_status,
                        "total_parsed": total_parsed,
                        "statement_due_date": due_date.isoformat() if due_date else None,
                        "statement_total_due": total_due,
                    })
            except Exception as exc:
                errors.append(str(exc))

        current_user.imap_last_sync_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db.commit()
    finally:
        try:
            conn.logout()
        except Exception:
            pass

    return {
        "status": "success",
        "scanned_emails": scanned_headers,
        "matched_bank_emails": matched_emails,
        "staged_count": len(staged_items),
        "already_staged_count": already_staged_count,
        "already_imported_skipped": already_imported_skipped,
        "unmatched_count": unmatched_count,
        "staged_items": staged_items,
        "last_sync_at": current_user.imap_last_sync_at.isoformat() + "Z",
        "errors": errors,
    }
