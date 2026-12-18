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
from ..mailer import (
    is_email_delivery_configured,
    send_forwarding_verification_email,
    send_payment_reminder_email,
)
from ..models import CreditCard, PaymentReminderLog, PendingStatement, User
from ..routers.cards import compute_next_due_date
from ..services.financial_aggregation import FinancialAggregationService, uae_today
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
    db: Session, user: User, sender: str, subject: str, text_body: str
) -> Optional[Dict[str, Any]]:
    """
    Detect Gmail / Outlook auto-forwarding verification emails (sent with no PDF attachments),
    store verification details strictly for `user.id`, and relay the confirmation link/code
    to the user's registered CardWise email. Never approves forwarding automatically.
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

    # Persist verification state strictly scoped to this user (never visible to other accounts)
    user.forwarding_verification_status = "verification_received"
    user.forwarding_verification_code = confirm_code or None
    user.forwarding_verification_url = verify_url or None
    user.forwarding_verification_received_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()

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
        "verification_status": "verification_received",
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
        relayed = _maybe_relay_forwarding_verification(db, user, sender, subject, text_body)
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


def _has_setup_video() -> bool:
    project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    video_candidates = [
        os.path.join(project_root, "frontend", "public", "tutorials", "gmail-autoforward-setup.webm"),
        os.path.join(project_root, "frontend", "dist", "tutorials", "gmail-autoforward-setup.webm"),
    ]
    return any(os.path.isfile(p) for p in video_candidates)


@router.get("/api/inbound/status")
def get_inbound_status(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the user's private forwarding email, honest verification state, calendar link & stats."""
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
    ver_status = getattr(current_user, "forwarding_verification_status", None) or "not_started"
    setup_mode = getattr(current_user, "forwarding_setup_mode", None) or "none"

    return {
        "forwarding_address": _format_forwarding_address(current_user.forwarding_token),
        "inbound_domain": config.INBOUND_EMAIL_DOMAIN,
        "gmail_filter_query": UAE_GMAIL_FILTER_QUERY,
        "calendar_feed_url": cal_url,
        "waiting_count": len(waiting),
        "forwarded_total": forwarded_total,
        "has_received_real_forward": forwarded_total > 0,
        "webhook_configured": bool(INBOUND_WEBHOOK_SECRET),
        "inbound_operational": bool(INBOUND_WEBHOOK_SECRET),
        "email_delivery_configured": is_email_delivery_configured(),
        "direct_oauth_available": {"gmail": False, "outlook": False},
        "verification_status": ver_status,
        "verification_code": (
            current_user.forwarding_verification_code
            if ver_status == "verification_received"
            else None
        ),
        "verification_url": (
            current_user.forwarding_verification_url
            if ver_status == "verification_received"
            else None
        ),
        "verification_received_at": (
            current_user.forwarding_verification_received_at.isoformat()
            if getattr(current_user, "forwarding_verification_received_at", None)
            else None
        ),
        "verified_at": (
            current_user.forwarding_verified_at.isoformat()
            if getattr(current_user, "forwarding_verified_at", None)
            else None
        ),
        "setup_mode": setup_mode,
        "has_setup_video": _has_setup_video(),
    }


@router.post("/api/inbound/verification/start")
def start_forwarding_verification(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Record that the user initiated automatic forwarding setup (Waiting for verification — NEVER auto-verifies)."""
    current_status = getattr(current_user, "forwarding_verification_status", "not_started") or "not_started"
    if current_status == "not_started":
        current_user.forwarding_verification_status = "waiting"
    current_user.forwarding_setup_mode = "automatic"
    db.commit()
    return {
        "status": "ok",
        "verification_status": current_user.forwarding_verification_status,
        "setup_mode": current_user.forwarding_setup_mode,
    }


@router.post("/api/inbound/verification/confirm")
def confirm_forwarding_verification(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Confirm address verification ONLY after a genuine provider verification email has been received.
    Prevents falsely marking an address verified before verification arrives.
    """
    current_status = getattr(current_user, "forwarding_verification_status", "not_started") or "not_started"
    if current_status == "verified":
        return {"status": "ok", "verification_status": "verified"}
    if current_status != "verification_received":
        raise HTTPException(
            status_code=400,
            detail="Waiting for verification: we have not received a forwarding verification email from your provider yet.",
        )
    current_user.forwarding_verification_status = "verified"
    current_user.forwarding_verified_at = datetime.now(timezone.utc).replace(tzinfo=None)
    current_user.forwarding_verification_code = None
    current_user.forwarding_verification_url = None
    db.commit()
    return {
        "status": "ok",
        "verification_status": "verified",
        "verified_at": current_user.forwarding_verified_at.isoformat(),
    }


@router.get("/api/inbound/vcard")
def download_cardwise_vcard(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Download a compatible RFC 6350 vCard (.vcf) contact for the user's private CardWise forwarding address."""
    if not current_user.forwarding_token:
        current_user.forwarding_token = generate_forwarding_token()
        db.commit()
        db.refresh(current_user)

    fwd_addr = _format_forwarding_address(current_user.forwarding_token)
    vcf = "\r\n".join([
        "BEGIN:VCARD",
        "VERSION:3.0",
        "N:Statements;CardWise;;;",
        "FN:CardWise Statements",
        "ORG:CardWise",
        f"EMAIL;TYPE=INTERNET:{fwd_addr}",
        "NOTE:Forward your UAE bank credit card statement emails here to review and import them in CardWise.",
        "END:VCARD",
        "",
    ])
    return Response(
        content=vcf,
        media_type="text/vcard; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="CardWise_Statements.vcf"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/api/inbound/rotate-address")
def rotate_forwarding_address(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Rotate the user's private forwarding token (immediately invalidates old forwarding & calendar URLs and resets verification)."""
    current_user.forwarding_token = generate_forwarding_token()
    current_user.forwarding_verification_status = "not_started"
    current_user.forwarding_verification_code = None
    current_user.forwarding_verification_url = None
    current_user.forwarding_verification_received_at = None
    current_user.forwarding_verified_at = None
    current_user.forwarding_setup_mode = "none"
    db.commit()
    db.refresh(current_user)

    base_url = _resolve_public_base_url(request)
    cal_token = _derive_calendar_token(current_user)
    return {
        "status": "success",
        "forwarding_address": _format_forwarding_address(current_user.forwarding_token),
        "calendar_feed_url": f"{base_url}/api/calendar/{cal_token}.ics",
        "verification_status": "not_started",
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


def _card_minimal_label(card: CreditCard) -> str:
    bank = (card.bank or "").strip()
    name = (card.name or "").strip()
    if bank and name and bank.lower() not in name.lower():
        return f"{bank} {name}"
    return name or bank or "Credit Card"


@router.get("/api/calendar/{cal_token}.ics")
def get_private_calendar_feed(cal_token: str, db: Session = Depends(get_db)):
    """
    Private subscribeable iCalendar (.ics) feed for a user's active credit card payment due dates.
    Privacy-safe by default: emits only CardWise Payment Reminder, card nickname/last 4, and due date
    (no financial amounts or personal info). Automatically omits settled / fully paid obligations.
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
    # Reuse shared payment reconciliation engine so settled obligations are automatically omitted
    agg = FinancialAggregationService(db=db, user_id=matched_user.id, as_of=uae_today())
    obs_by_card = {
        o["card_id"]: o for o in agg.payment_obligations().get("obligations", [])
    }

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
        ob = obs_by_card.get(c.id)
        if ob and ob.get("status") in {"fully_paid", "no_balance_due"}:
            # Stop reminders for settled obligations
            continue

        due_dt: date = c.statement_due_date or compute_next_due_date(c.payment_due_day)
        reminder_dt = due_dt - timedelta(days=reminder_days)
        card_lbl = _card_minimal_label(c)
        summary = f"CardWise Payment Reminder - {card_lbl} (ending {c.last4})"
        day_label = "1-day" if reminder_days == 1 else f"{reminder_days}-day"
        desc = (
            f"CardWise {day_label} advance reminder for {card_lbl} (ending {c.last4}). "
            f"Payment Due Date: {due_dt.isoformat()} (UAE time). "
            f"Open CardWise to review your remaining payment due."
        )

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


@router.get("/api/calendar/card/{card_id}.ics")
def download_single_payment_ics(
    card_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Download a single-payment .ics calendar event for one card (minimal privacy-safe info)."""
    card = (
        db.query(CreditCard)
        .filter(CreditCard.id == card_id, CreditCard.user_id == current_user.id)
        .first()
    )
    if not card:
        raise HTTPException(status_code=404, detail="Card not found.")

    reminder_days = max(1, min(30, int(current_user.reminder_days_before or 7)))
    due_dt: date = card.statement_due_date or compute_next_due_date(card.payment_due_day)
    reminder_dt = due_dt - timedelta(days=reminder_days)
    card_lbl = _card_minimal_label(card)
    summary = f"CardWise Payment Reminder - {card_lbl} (ending {card.last4})"
    desc = (
        f"CardWise payment reminder for {card_lbl} (ending {card.last4}). "
        f"Payment Due Date: {due_dt.isoformat()} (UAE time). "
        f"Note: individual calendar events do not update automatically when your next statement arrives."
    )
    now_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    uid = f"cardwise-single-u{current_user.id}-c{card.id}-{due_dt.strftime('%Y%m%d')}@cardwise.ae"

    ics_body = "\r\n".join([
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//CardWise//Single Payment Reminder//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-TIMEZONE:Asia/Dubai",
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
        "END:VCALENDAR",
        "",
    ])
    safe_fn = re.sub(r"[^A-Za-z0-9_-]", "_", f"cardwise_payment_{card.last4}_{due_dt.isoformat()}")
    return Response(
        content=ics_body,
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_fn}.ics"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/api/reminders/status")
def get_reminders_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return payment reminder settings, next scheduled reminder preview, upcoming obligations & delivery readiness."""
    from ..services.budgets_service import BudgetsRemindersService, mask_email_address

    today_uae = uae_today()
    agg = FinancialAggregationService(db=db, user_id=current_user.id, as_of=today_uae)
    obligations = agg.payment_obligations().get("obligations", [])
    lead_days = max(1, min(30, int(current_user.reminder_days_before or 7)))

    b_svc = BudgetsRemindersService(db=db, user_id=current_user.id, as_of=today_uae)
    b_prefs = b_svc.get_or_create_prefs()
    reminders_master = bool(getattr(b_prefs, "reminders_master_enabled", True))
    try:
        days_list = sorted({max(1, min(30, int(d))) for d in json.loads(b_prefs.reminder_days_list_json or f"[{lead_days}]")})
    except Exception:
        days_list = [lead_days]
    if not days_list:
        days_list = [lead_days]
    max_lead = max(days_list)

    in_app_on = bool(getattr(current_user, "in_app_reminders_enabled", True))
    email_on = bool(getattr(current_user, "email_reminders_enabled", False))
    cal_on = bool(getattr(current_user, "calendar_reminders_enabled", False))
    active_channels = []
    if reminders_master:
        if in_app_on:
            active_channels.append("In-app")
        if email_on:
            active_channels.append("Email")
        if cal_on:
            active_channels.append("Calendar")

    upcoming_unpaid = []
    next_preview = None
    for ob in obligations:
        if ob.get("status") in {"fully_paid", "no_balance_due"}:
            continue
        due_iso = ob["statement_due_date"]
        rem_date_iso = None
        if due_iso:
            try:
                due_d = date.fromisoformat(due_iso)
                rem_date_iso = (due_d - timedelta(days=lead_days)).isoformat()
            except ValueError:
                pass
        entry = {
            "card_id": ob["card_id"],
            "card_name": ob["card_name"],
            "bank": ob["bank"],
            "last4": ob["last4"],
            "statement_due_date": due_iso,
            "reminder_date": rem_date_iso,
            "days_until_due": ob["days_until_due"],
            "status": ob["status"],
            "status_label": ob["status_label"],
            "remaining_statement_due_aed": ob.get("remaining_statement_due_aed", 0.0),
            "needs_verification": ob["status"] == "past_due_unconfirmed",
            "within_reminder_window": (
                ob["days_until_due"] is not None and ob["days_until_due"] <= max_lead
            ),
        }
        upcoming_unpaid.append(entry)
        if next_preview is None and reminders_master:
            next_preview = {
                "card_label": f"{ob['bank']} {ob['card_name']}" if ob.get("bank") and ob["bank"].lower() not in (ob.get("card_name") or "").lower() else (ob.get("card_name") or "Credit Card"),
                "masked_last4": f"•••• {ob['last4']}",
                "due_date": due_iso,
                "reminder_date": rem_date_iso,
                "status": ob["status"],
                "status_label": ob["status_label"],
                "needs_verification": ob["status"] == "past_due_unconfirmed",
                "channels": active_channels,
                "note": (
                    "Payment due date has passed — please confirm whether this statement was paid instead of treating it as a confirmed overdue balance."
                    if ob["status"] == "past_due_unconfirmed"
                    else "Reminder stops automatically once payment is reconciled or confirmed."
                ),
            }

    return {
        "as_of_date": today_uae.isoformat(),
        "timezone": "Asia/Dubai",
        "reminders_master_enabled": reminders_master,
        "reminder_days_before": lead_days,
        "reminder_days_list": days_list,
        "in_app_reminders_enabled": in_app_on,
        "email_reminders_enabled": email_on,
        "calendar_reminders_enabled": cal_on,
        "preferred_calendar_provider": getattr(current_user, "preferred_calendar_provider", None),
        "masked_email": mask_email_address(current_user.email),
        "email_delivery_configured": is_email_delivery_configured(),
        "active_obligations_count": len(upcoming_unpaid),
        "next_scheduled_reminder": next_preview,
        "obligations": upcoming_unpaid,
    }


@router.post("/api/reminders/send-due")
def dispatch_due_email_reminders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Send due payment reminder emails for the current user's unsettled obligations within their
    configured lead window. Respects opt-in preference, stops for settled obligations, and
    prevents duplicate sends via PaymentReminderLog.
    """
    if not getattr(current_user, "email_reminders_enabled", False):
        return {
            "status": "skipped",
            "reason": "Email reminders are turned off in your preferences.",
            "sent_count": 0,
            "skipped_duplicate_count": 0,
            "skipped_settled_count": 0,
        }

    today_uae = uae_today()
    lead_days = max(1, min(30, int(current_user.reminder_days_before or 7)))
    agg = FinancialAggregationService(db=db, user_id=current_user.id, as_of=today_uae)
    obligations = agg.payment_obligations().get("obligations", [])

    sent_count = 0
    skipped_dup = 0
    skipped_settled = 0
    results = []

    for ob in obligations:
        if ob.get("status") in {"fully_paid", "no_balance_due"}:
            skipped_settled += 1
            continue
        due_str = ob.get("statement_due_date")
        days_until = ob.get("days_until_due")
        if not due_str or days_until is None or days_until > lead_days:
            continue

        due_dt = date.fromisoformat(due_str)
        existing_log = (
            db.query(PaymentReminderLog)
            .filter(
                PaymentReminderLog.user_id == current_user.id,
                PaymentReminderLog.card_id == ob["card_id"],
                PaymentReminderLog.statement_due_date == due_dt,
                PaymentReminderLog.channel == "email",
                PaymentReminderLog.reminder_days_before == lead_days,
            )
            .first()
        )
        if existing_log:
            skipped_dup += 1
            continue

        card_lbl = (
            f"{ob['bank']} {ob['card_name']}"
            if ob.get("bank") and ob["bank"].lower() not in (ob.get("card_name") or "").lower()
            else (ob.get("card_name") or ob.get("bank") or "Credit Card")
        )
        delivered, provider = send_payment_reminder_email(
            to_email=current_user.email,
            full_name=current_user.full_name or "",
            card_label=card_lbl,
            last4=ob.get("last4") or "0000",
            due_date_str=due_str,
            days_before=lead_days,
            status_label=ob.get("status_label") or "Payment due soon",
        )
        db.add(
            PaymentReminderLog(
                user_id=current_user.id,
                card_id=ob["card_id"],
                statement_due_date=due_dt,
                channel="email",
                reminder_days_before=lead_days,
                delivery_status="sent" if delivered else f"dev_logged:{provider}",
                sent_at=datetime.now(timezone.utc).replace(tzinfo=None),
            )
        )
        sent_count += 1
        results.append({
            "card_id": ob["card_id"],
            "due_date": due_str,
            "delivered": delivered,
            "provider": provider,
        })

    if sent_count:
        db.commit()

    return {
        "status": "ok",
        "email_delivery_configured": is_email_delivery_configured(),
        "sent_count": sent_count,
        "skipped_duplicate_count": skipped_dup,
        "skipped_settled_count": skipped_settled,
        "results": results,
    }
