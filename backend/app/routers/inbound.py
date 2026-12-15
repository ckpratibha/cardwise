"""
CardWise SaaS Phase 2 — Inbound Email-Forwarding Webhook & Private Calendar Feed.

Allows any SaaS user (Gmail, Outlook, iCloud, Yahoo) to auto-forward bank e-statements
to their unique address `u-<forwarding_token>@import.cardwise.ae` with ZERO Google CASA
audit requirements.

Supported inbound webhook payload formats on POST /api/inbound/email:
  1. Postmark Inbound JSON (`ToFull`/`To`, `From`, `Subject`, `Date`, `MessageID`, `Attachments` base64)
  2. Cloudflare Email Workers / generic JSON (`to`, `from`, `subject`, `date`, `message_id`, `attachments`)
  3. Multipart form-data (Mailgun / SendGrid Inbound Parse)

Also exposes:
  - GET  /api/inbound/status          User's forwarding address, Gmail filter query & stats
  - POST /api/inbound/rotate-address  Rotate private forwarding token (invalidates old address)
  - POST /api/inbound/test-forward    Test full inbound ingestion locally with an uploaded PDF/CSV
  - GET  /api/calendar/{token}.ics    Private subscribeable .ics calendar feed (7-day due reminders)
"""

import base64
import hashlib
import hmac
import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile, status
from sqlalchemy.orm import Session

from .. import config
from ..auth import get_current_user
from ..config import (
    INBOUND_WEBHOOK_SECRET,
    MAX_INBOUND_ATTACHMENT_BYTES,
)
from ..database import get_db
from ..mailer import send_forwarding_verification_email
from ..models import CreditCard, PendingStatement, User
from ..routers.cards import compute_next_due_date
from ..routers.statements import (
    PENDING_DIR,
    auto_match_card,
    build_preview_response,
    enrich_pending_response,
)
from ..security import generate_forwarding_token

router = APIRouter(tags=["Inbound Email & Calendar"])

# Non-credit-card statement noise filter (keeps loans, tax invoices, insurance out of the queue)
EXCLUDE_SUBJECT_PATTERNS = [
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
    r"\bstatement\s+of\s+a/c\b",
]

# Ready-to-copy Gmail filter covering all major UAE credit card issuers
UAE_GMAIL_FILTER_QUERY = (
    "from:(estatement@adcb.com OR email.hsbc.ae OR estatement@bankfab.com "
    "OR estatement@emiratesislamic.ae OR eStatement.UAE@sc.com OR mashreq.com "
    "OR ajmanbank.ae OR emiratesnbd.com OR dib.ae OR cbdstatement OR rakbank.ae) "
    "has:attachment filename:pdf"
)

FORWARDING_TOKEN_RE = re.compile(r"(?:^|[\s<+])u-([a-f0-9]{8,64})(?:@|$|\s|>)", re.IGNORECASE)
GMAIL_VERIFY_URL_RE = re.compile(r"https://mail-settings\.google\.com/mail/vf-[^\s\"'<>]+", re.IGNORECASE)
CONFIRMATION_CODE_RE = re.compile(r"confirmation\s+code\s*[:#-]?\s*(\d{6,12})", re.IGNORECASE)


def _format_forwarding_address(token: Optional[str]) -> Optional[str]:
    if not token:
        return None
    prefix = (config.INBOUND_EMAIL_PREFIX or "").strip()
    domain = (config.INBOUND_EMAIL_DOMAIN or "import.cardwise.ae").strip().lower()
    if prefix:
        return f"{prefix}+u-{token}@{domain}"
    return f"u-{token}@{domain}"


def _resolve_public_base_url(request: Request) -> str:
    app_base = (config.APP_BASE_URL or "").strip().rstrip("/")
    if app_base and not app_base.startswith("http://127.0.0.1") and not app_base.startswith("http://localhost"):
        return app_base
    return str(request.base_url).rstrip("/")


def _derive_calendar_token(user: User) -> str:
    """Derive a distinct, opaque calendar feed token from the user's forwarding token."""
    seed = f"cardwise-cal-v1:{user.id}:{user.forwarding_token or ''}".encode("utf-8")
    return hashlib.sha256(seed).hexdigest()[:24]


def _verify_webhook_secret(request: Request) -> None:
    if not INBOUND_WEBHOOK_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Inbound webhook is not configured on this server.",
        )
    provided = (
        request.headers.get("X-CardWise-Webhook-Secret")
        or request.headers.get("X-Webhook-Secret")
        or request.query_params.get("secret")
        or ""
    ).strip()
    if not provided or not hmac.compare_digest(provided, INBOUND_WEBHOOK_SECRET):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid inbound webhook secret.",
        )


def _extract_token_from_recipients(recipients_text: str) -> Optional[str]:
    if not recipients_text:
        return None
    m = FORWARDING_TOKEN_RE.search(recipients_text)
    return m.group(1).lower() if m else None


def _should_skip_non_card_attachment(sender: str, subject: str, filename: str) -> Tuple[bool, Optional[str]]:
    sender_low = (sender or "").lower()
    subject_norm = re.sub(r"[_\-]+", " ", (subject or "").lower())
    fn_norm = re.sub(r"[_\-]+", " ", (filename or "").lower())

    for pat in EXCLUDE_SUBJECT_PATTERNS:
        if re.search(pat, subject_norm) or re.search(pat, fn_norm):
            return True, f"Filtered non-statement attachment ({pat})"

    if (
        "adcb.com" in sender_low
        and "credit" not in subject_norm
        and "card" not in subject_norm
        and "card" not in fn_norm
    ):
        return True, "Filtered ADCB bank account statement (not credit card)"

    return False, None


def _validate_statement_bytes(filename: str, content: bytes) -> Optional[str]:
    """Validate file size and basic magic bytes for PDF/CSV/XLSX attachments."""
    if not content:
        return "Empty attachment"
    if len(content) > MAX_INBOUND_ATTACHMENT_BYTES:
        return f"Attachment exceeds {MAX_INBOUND_ATTACHMENT_BYTES // (1024 * 1024)} MB limit"
    ext = os.path.splitext(filename.lower())[1]
    if ext not in {".pdf", ".csv", ".xlsx", ".xls"}:
        return f"Unsupported attachment extension '{ext}'"
    if ext == ".pdf" and not content.lstrip().startswith(b"%PDF-"):
        return "Invalid PDF file header"
    return None


def _stage_attachment_for_user(
    db: Session,
    user: User,
    filename: str,
    content_bytes: bytes,
    sender: str,
    subject: str,
    email_date: str,
    message_id: Optional[str],
    source: str = "email_forward",
    explicit_card_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Core tenant-isolated staging logic shared by inbound webhook and test-forward."""
    err = _validate_statement_bytes(filename, content_bytes)
    if err:
        return {"filename": filename, "action": "rejected", "reason": err}

    source_msg_id = f"fwd:{message_id}:{filename}" if message_id else None
    if source_msg_id:
        existing = (
            db.query(PendingStatement)
            .filter(
                PendingStatement.user_id == user.id,
                PendingStatement.source_message_id == source_msg_id,
            )
            .first()
        )
        if existing:
            return {
                "filename": filename,
                "action": "duplicate",
                "pending_id": existing.id,
                "status": existing.status,
            }

    card = None
    if explicit_card_id:
        card = (
            db.query(CreditCard)
            .filter(CreditCard.id == explicit_card_id, CreditCard.user_id == user.id)
            .first()
        )
    if not card:
        card = auto_match_card(db, sender, subject, filename, user_id=user.id)

    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", filename or "statement.pdf")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
    saved_path = os.path.join(PENDING_DIR, f"u{user.id}_{stamp}_{safe_name}")
    with open(saved_path, "wb") as f:
        f.write(content_bytes)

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
                filename=filename or safe_name,
                content_bytes=content_bytes,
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
        except HTTPException as he:
            detail_s = str(he.detail or "")
            if he.status_code == 401 or "PASSWORD" in detail_s:
                pending_status = "needs_password"
                err_msg = "Password required to unlock this PDF (will auto-save once entered)."
            else:
                pending_status = "ready"
                err_msg = detail_s

    pending = PendingStatement(
        user_id=user.id,
        card_id=card.id if card else None,
        source=source,
        source_message_id=source_msg_id,
        email_subject=(subject or "")[:300],
        email_sender=(sender or "")[:200],
        email_date=(email_date or "")[:60],
        filename=filename or safe_name,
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

    return {
        "filename": filename,
        "action": "staged",
        "pending_id": pending.id,
        "status": pending.status,
        "card_id": pending.card_id,
        "card_name": card.name if card else None,
        "total_parsed": pending.total_parsed,
        "statement_due_date": pending.statement_due_date.isoformat() if pending.statement_due_date else None,
        "statement_total_due": pending.statement_total_due,
    }


async def _parse_inbound_request(
    request: Request,
) -> Tuple[str, str, str, str, Optional[str], List[Tuple[str, bytes]], str]:
    """Normalize Postmark JSON, Cloudflare JSON, or Mailgun/SendGrid multipart payloads."""
    content_type = (request.headers.get("content-type") or "").lower()
    attachments: List[Tuple[str, bytes]] = []

    if "application/json" in content_type:
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="Invalid JSON payload")

        # Postmark uses PascalCase (and sets MailboxHash for `+` addressing); Cloudflare/custom uses lowercase
        to_parts = []
        for k in ("OriginalRecipient", "To", "to", "recipient", "DeliveredTo", "MailboxHash", "mailbox_hash"):
            if body.get(k):
                to_parts.append(str(body[k]))
        for list_key in ("ToFull", "CcFull"):
            for item in body.get(list_key) or []:
                if isinstance(item, dict):
                    if item.get("Email"):
                        to_parts.append(str(item["Email"]))
                    if item.get("MailboxHash"):
                        to_parts.append(str(item["MailboxHash"]))
        recipients = " ".join(to_parts)

        sender = str(body.get("From") or body.get("from") or body.get("sender") or "")
        subject = str(body.get("Subject") or body.get("subject") or "")
        email_date = str(body.get("Date") or body.get("date") or datetime.now(timezone.utc).strftime("%d %b %Y"))
        message_id = body.get("MessageID") or body.get("message_id") or body.get("Message-Id")
        text_body = str(
            body.get("TextBody")
            or body.get("StrippedTextReply")
            or body.get("text")
            or body.get("body_plain")
            or body.get("HtmlBody")
            or body.get("html")
            or ""
        )

        raw_atts = body.get("Attachments") or body.get("attachments") or []
        for att in raw_atts:
            if not isinstance(att, dict):
                continue
            fname = str(att.get("Name") or att.get("filename") or att.get("name") or "").strip()
            b64 = att.get("Content") or att.get("content_base64") or att.get("content") or ""
            if not fname or not b64:
                continue
            try:
                raw_bytes = base64.b64decode(b64, validate=False)
            except Exception:
                continue
            attachments.append((fname, raw_bytes))

        return recipients, sender, subject, email_date, str(message_id) if message_id else None, attachments, text_body

    if "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:
        form = await request.form()
        recipients = " ".join(
            str(form.get(k) or "") for k in ("recipient", "to", "To", "envelope")
        )
        sender = str(form.get("sender") or form.get("from") or form.get("From") or "")
        subject = str(form.get("subject") or form.get("Subject") or "")
        email_date = str(form.get("Date") or form.get("date") or datetime.now(timezone.utc).strftime("%d %b %Y"))
        message_id = form.get("Message-Id") or form.get("message_id") or form.get("MessageID")
        text_body = str(form.get("body-plain") or form.get("text") or form.get("html") or "")

        for _field_name, value in form.multi_items():
            if hasattr(value, "filename") and hasattr(value, "read") and value.filename:
                data = await value.read()
                attachments.append((str(value.filename), data))

        return recipients, sender, subject, email_date, str(message_id) if message_id else None, attachments, text_body

    raise HTTPException(status_code=415, detail="Unsupported Content-Type for inbound email webhook.")


def _maybe_relay_forwarding_verification(
    user: User, sender: str, subject: str, text_body: str
) -> Optional[Dict[str, Any]]:
    """
    Detect Gmail / Outlook auto-forwarding verification emails (sent with no PDF attachments)
    and automatically relay the confirmation code & link to the user's CardWise email.
    """
    sender_low = (sender or "").lower()
    subj_low = (subject or "").lower()
    body_str = text_body or ""

    verify_url_match = GMAIL_VERIFY_URL_RE.search(body_str)
    code_match = CONFIRMATION_CODE_RE.search(body_str)

    is_verification_email = bool(verify_url_match) or (
        "forwarding-noreply@google.com" in sender_low
        or ("forwarding" in subj_low and ("confirm" in subj_low or "verif" in subj_low))
    )
    if not is_verification_email:
        return None

    verify_url = verify_url_match.group(0).rstrip(".,;)]") if verify_url_match else ""
    confirm_code = code_match.group(1) if code_match else ""
    excerpt = body_str.strip()[:600]

    delivered, provider = send_forwarding_verification_email(
        to_email=user.email,
        full_name=user.full_name or "",
        original_subject=subject or "Forwarding Confirmation",
        verification_url=verify_url,
        confirmation_code=confirm_code,
        raw_excerpt=excerpt,
    )
    return {
        "action": "forwarding_verification_relayed",
        "delivered": delivered,
        "provider": provider,
        "has_verification_url": bool(verify_url),
        "has_confirmation_code": bool(confirm_code),
    }


@router.post("/api/inbound/email")
async def receive_inbound_email(
    request: Request,
    db: Session = Depends(get_db),
):
    """Receive forwarded bank statement emails from Postmark / Cloudflare Email Workers / Mailgun."""
    _verify_webhook_secret(request)
    recipients, sender, subject, email_date, message_id, attachments, text_body = await _parse_inbound_request(request)

    token = _extract_token_from_recipients(recipients)
    if not token:
        raise HTTPException(status_code=404, detail="No valid CardWise forwarding recipient found.")

    user = (
        db.query(User)
        .filter(User.forwarding_token == token, User.is_active == True)
        .first()
    )
    if not user:
        raise HTTPException(status_code=404, detail="Unknown forwarding recipient.")

    if not attachments:
        relayed = _maybe_relay_forwarding_verification(user, sender, subject, text_body)
        if relayed:
            return {
                "status": "ok",
                "attachments_received": 0,
                "staged_count": 0,
                "verification_relay": relayed,
                "results": [],
            }

    results: List[Dict[str, Any]] = []
    for fname, raw_bytes in attachments:
        skip, reason = _should_skip_non_card_attachment(sender, subject, fname)
        if skip:
            results.append({"filename": fname, "action": "filtered", "reason": reason})
            continue

        res = _stage_attachment_for_user(
            db=db,
            user=user,
            filename=fname,
            content_bytes=raw_bytes,
            sender=sender,
            subject=subject,
            email_date=email_date,
            message_id=message_id,
            source="email_forward",
        )
        results.append(res)

    staged_count = sum(1 for r in results if r.get("action") == "staged")
    return {
        "status": "ok",
        "attachments_received": len(attachments),
        "staged_count": staged_count,
        "results": results,
    }


@router.get("/api/inbound/status")
def get_inbound_status(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the user's private forwarding email, ready-to-copy Gmail filter, calendar feed URL & stats."""
    if not current_user.forwarding_token:
        current_user.forwarding_token = generate_forwarding_token()
        db.commit()
        db.refresh(current_user)

    base_url = _resolve_public_base_url(request)
    cal_token = _derive_calendar_token(current_user)
    cal_url = f"{base_url}/api/calendar/{cal_token}.ics"

    pending_rows = (
        db.query(PendingStatement)
        .filter(PendingStatement.user_id == current_user.id)
        .all()
    )
    waiting = [p for p in pending_rows if p.status in {"ready", "needs_password", "needs_card"}]
    forwarded_total = sum(1 for p in pending_rows if p.source == "email_forward")

    return {
        "forwarding_address": _format_forwarding_address(current_user.forwarding_token),
        "inbound_domain": config.INBOUND_EMAIL_DOMAIN,
        "gmail_filter_query": UAE_GMAIL_FILTER_QUERY,
        "calendar_feed_url": cal_url,
        "waiting_count": len(waiting),
        "forwarded_total": forwarded_total,
        "webhook_configured": bool(INBOUND_WEBHOOK_SECRET),
    }


@router.post("/api/inbound/rotate-address")
def rotate_forwarding_address(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Rotate the user's private forwarding token (immediately invalidates the old forwarding & calendar URLs)."""
    current_user.forwarding_token = generate_forwarding_token()
    db.commit()
    db.refresh(current_user)

    base_url = _resolve_public_base_url(request)
    cal_token = _derive_calendar_token(current_user)
    return {
        "status": "success",
        "forwarding_address": _format_forwarding_address(current_user.forwarding_token),
        "calendar_feed_url": f"{base_url}/api/calendar/{cal_token}.ics",
    }


@router.post("/api/inbound/test-forward")
async def test_inbound_forward(
    file: UploadFile = File(...),
    email_sender: str = Form("estatement@bank.example"),
    email_subject: str = Form("Forwarded Credit Card e-Statement"),
    card_id: Optional[int] = Form(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Let a signed-in user test the exact inbound email-forwarding pipeline locally with any statement file."""
    content_bytes = await file.read()
    res = _stage_attachment_for_user(
        db=db,
        user=current_user,
        filename=file.filename or "statement.pdf",
        content_bytes=content_bytes,
        sender=email_sender,
        subject=email_subject,
        email_date=datetime.now(timezone.utc).strftime("%d %b %Y"),
        message_id=None,
        source="email_forward",
        explicit_card_id=card_id,
    )
    if res.get("action") == "rejected":
        raise HTTPException(status_code=400, detail=res.get("reason", "Attachment rejected"))

    pending = (
        db.query(PendingStatement)
        .filter(
            PendingStatement.id == res["pending_id"],
            PendingStatement.user_id == current_user.id,
        )
        .first()
    )
    return enrich_pending_response(pending)


def _ics_escape(text: str) -> str:
    return (
        str(text or "")
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


@router.get("/api/calendar/{cal_token}.ics")
def get_private_calendar_feed(cal_token: str, db: Session = Depends(get_db)):
    """
    Private subscribeable iCalendar (.ics) feed for a user's credit card due dates.
    Works in Google Calendar, Apple Calendar, and Outlook with ZERO Calendar OAuth.
    Creates a 7-day advance reminder event for every active card owned by that user.
    """
    users = db.query(User).filter(User.is_active == True, User.forwarding_token.isnot(None)).all()
    matched_user: Optional[User] = None
    for u in users:
        if hmac.compare_digest(_derive_calendar_token(u), cal_token):
            matched_user = u
            break

    if not matched_user:
        raise HTTPException(status_code=404, detail="Calendar feed not found.")

    cards = (
        db.query(CreditCard)
        .filter(CreditCard.user_id == matched_user.id, CreditCard.is_active == True)
        .order_by(CreditCard.id.asc())
        .all()
    )

    now_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//CardWise//Payment Due Reminders//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:CardWise Payment Reminders",
        "X-WR-TIMEZONE:Asia/Dubai",
    ]

    reminder_days = max(1, min(30, int(matched_user.reminder_days_before or 7)))
    for c in cards:
        due_dt: date = c.statement_due_date or compute_next_due_date(c.payment_due_day)
        reminder_dt = due_dt - timedelta(days=reminder_days)
        amt = c.statement_total_due if c.statement_total_due is not None else c.statement_current_balance
        amt_str = f" - AED {amt:,.2f}" if amt is not None and amt > 0 else ""
        summary = f"{c.name} Payment{amt_str}"
        day_label = "1-day" if reminder_days == 1 else f"{reminder_days}-day"
        desc = (
            f"CardWise {day_label} advance reminder for {c.name} ({c.bank} *{c.last4}). "
            f"Payment Due Date: {due_dt.isoformat()}."
        )
        if c.statement_total_due is not None:
            desc += f" Total Payment Due: AED {c.statement_total_due:,.2f}."
        if c.statement_min_due is not None:
            desc += f" Minimum Due: AED {c.statement_min_due:,.2f}."

        uid = f"cardwise-u{matched_user.id}-c{c.id}-{due_dt.strftime('%Y%m%d')}@cardwise.ae"
        lines.extend([
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{now_stamp}",
            f"DTSTART;VALUE=DATE:{reminder_dt.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{(reminder_dt + timedelta(days=1)).strftime('%Y%m%d')}",
            f"SUMMARY:{_ics_escape(summary)}",
            f"DESCRIPTION:{_ics_escape(desc)}",
            "BEGIN:VALARM",
            "TRIGGER:-PT0M",
            "ACTION:DISPLAY",
            f"DESCRIPTION:{_ics_escape(summary)}",
            "END:VALARM",
            "END:VEVENT",
        ])

    lines.append("END:VCALENDAR")
    ics_body = "\r\n".join(lines) + "\r\n"

    return Response(
        content=ics_body,
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": 'inline; filename="cardwise-reminders.ics"',
            "Cache-Control": "private, max-age=300",
        },
    )
