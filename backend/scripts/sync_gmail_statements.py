"""
CardWise — Gmail Credit Card e-Statement Sync -> Pending Review Queue

Uses the official Antigravity `gmail` CLI (readonly) to find recent credit card
PDF e-statements in Gmail, downloads them locally, matches them to active cards
in CardWise (`backend/creditcard.db`), auto-unlocks with saved card passwords,
and stages them into the `pending_statements` Review Queue for 1-click approval.

Usage:
    python backend/scripts/sync_gmail_statements.py --days 45 --dry-run
    python backend/scripts/sync_gmail_statements.py --days 45
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(SCRIPT_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.config import DEFAULT_OWNER_EMAIL
from app.database import Base, engine, SessionLocal
from app.models import CreditCard, PendingStatement, User
from app.routers.statements import (
    PENDING_DIR,
    auto_match_card,
    build_preview_response,
)

# Senders / subjects that are NOT credit card monthly statements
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
    r"\bconsolidated\s+statement\b",
    r"\bstatement\s+of\s+a/c\b",
    r"\bairrewards\b",
]

# Positive signals that an email is a credit card e-statement
INCLUDE_SUBJECT_PATTERNS = [
    r"credit\s*card",
    r"card\s+ending",
    r"card\s+statement",
    r"card\s+e-?statement",
    r"\bestatement\b",
    r"\be-statement\b",
    r"\bstatement\s+of\s+your\b",
]

# Known UAE bank e-statement sender domains (exclude plain bank account statements when distinguishable)
KNOWN_CARD_DOMAINS = [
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


def run_gmail_cli(args: List[str]) -> str:
    """Invoke the bare `gmail` CLI binary (preserving lowercase command name for sandbox shim)."""
    proc = subprocess.run(
        ["gmail"] + args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"gmail CLI failed (exit {proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}"
        )
    return proc.stdout


def extract_headers(payload: dict) -> Dict[str, str]:
    headers = {}
    for h in payload.get("headers", []) or []:
        name = (h.get("name") or "").lower()
        if name in {"from", "subject", "date", "to"}:
            headers[name] = h.get("value") or ""
    return headers


def extract_pdf_attachments(part: dict, out: List[Tuple[str, str, int]]) -> None:
    """Recursively collect (filename, attachmentId, size) for all PDF attachments."""
    if not isinstance(part, dict):
        return
    filename = (part.get("filename") or "").strip()
    body = part.get("body") or {}
    att_id = body.get("attachmentId")
    size = int(body.get("size") or 0)
    if filename and att_id and filename.lower().endswith(".pdf"):
        out.append((filename, att_id, size))
    for sub in part.get("parts") or []:
        extract_pdf_attachments(sub, out)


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


def is_credit_card_statement(sender: str, subject: str, filename: str) -> Tuple[bool, str]:
    """Filter out non-credit-card emails (loans, tax invoices, bank accounts, marketing)."""
    sender_low = (sender or "").lower()
    subject_low = (subject or "").lower()
    fn_low = (filename or "").lower()

    is_known_domain = any(dom in sender_low for dom in KNOWN_CARD_DOMAINS)
    is_forwarded_bank = (
        any(b in subject_low or b in fn_low for b in KNOWN_BANK_NAMES_FOR_FWD)
        and ("statement" in subject_low or "statement" in fn_low)
    )
    if not is_known_domain and not is_forwarded_bank:
        return False, "sender not a known bank domain"

    for pat in EXCLUDE_SUBJECT_PATTERNS:
        if re.search(pat, subject_low) or re.search(pat, fn_low):
            return False, f"excluded by pattern '{pat}'"

    # ADCB sends both "ADCB Credit card e-Statement" and plain "ADCB e-Statement" (savings/current account)
    if "adcb.com" in sender_low and "credit" not in subject_low and "card" not in subject_low and "card" not in fn_low:
        return False, "ADCB bank account statement (not credit card)"

    if any(re.search(pat, subject_low) for pat in INCLUDE_SUBJECT_PATTERNS):
        return True, "matched credit card statement subject"

    if "statement" in fn_low and ("card" in fn_low or "visa" in fn_low or "master" in fn_low):
        return True, "matched credit card statement filename"

    return False, "subject/filename did not match credit card statement patterns"


def sync_gmail(
    days: int = 45,
    max_results: int = 40,
    dry_run: bool = False,
    include_unmatched: bool = False,
    skip_already_imported: bool = False,
    user_email: str = DEFAULT_OWNER_EMAIL,
) -> dict:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()

    owner = db.query(User).filter(User.email == user_email.strip().lower()).first()
    if not owner:
        db.close()
        raise RuntimeError(
            f"CardWise user '{user_email}' not found. Run migrate_local_to_multitenant.py or register first."
        )
    owner_id = owner.id

    # No double quotes inside query for Windows .cmd compatibility
    query = (
        f"has:attachment filename:pdf newer_than:{days}d "
        "(bankfab OR ajmanbank OR emiratesislamic OR mashreq OR adcb OR hsbc "
        "OR cbdstatement OR sc.com OR emiratesnbd OR dib OR rakbank)"
    )

    raw_search = run_gmail_cli(["readonly", "search", query, "--max", str(max_results), "--json"])
    messages = json.loads(raw_search) if raw_search.strip() else []
    if not isinstance(messages, list):
        messages = []

    summary = {
        "searched_messages": len(messages),
        "staged": [],
        "already_staged": [],
        "already_imported_skipped": [],
        "unmatched_bank_statements": [],
        "filtered_out": [],
        "errors": [],
    }

    try:
        with tempfile.TemporaryDirectory(prefix="cardwise_gmail_") as tmpdir:
            for m in messages:
                msg_id = m.get("id")
                if not msg_id:
                    continue

                try:
                    raw_msg = run_gmail_cli(["readonly", "get", msg_id, "--json"])
                    msg_data = json.loads(raw_msg)
                except Exception as exc:
                    summary["errors"].append({"message_id": msg_id, "error": str(exc)})
                    continue

                payload = msg_data.get("payload") or {}
                headers = extract_headers(payload)
                sender = headers.get("from", "")
                subject = headers.get("subject", "")
                email_date = headers.get("date", "")

                pdfs: List[Tuple[str, str, int]] = []
                extract_pdf_attachments(payload, pdfs)
                if not pdfs:
                    continue

                for filename, att_id, _size in pdfs:
                    ok, reason = is_credit_card_statement(sender, subject, filename)
                    if not ok:
                        summary["filtered_out"].append({
                            "message_id": msg_id,
                            "sender": sender,
                            "subject": subject,
                            "filename": filename,
                            "reason": reason,
                        })
                        continue

                    source_msg_id = f"{msg_id}:{filename}"
                    existing = (
                        db.query(PendingStatement)
                        .filter(
                            PendingStatement.user_id == owner_id,
                            PendingStatement.source_message_id == source_msg_id,
                        )
                        .first()
                    )
                    if existing:
                        summary["already_staged"].append({
                            "pending_id": existing.id,
                            "filename": filename,
                            "subject": subject,
                            "status": existing.status,
                            "card_id": existing.card_id,
                        })
                        continue

                    card = auto_match_card(db, sender, subject, filename, user_id=owner_id)
                    if not card and not include_unmatched:
                        summary["unmatched_bank_statements"].append({
                            "message_id": msg_id,
                            "sender": sender,
                            "subject": subject,
                            "date": email_date,
                            "filename": filename,
                        })
                        continue

                    if dry_run:
                        summary["staged"].append({
                            "dry_run": True,
                            "message_id": msg_id,
                            "sender": sender,
                            "subject": subject,
                            "date": email_date,
                            "filename": filename,
                            "matched_card": f"#{card.id} {card.name} (*{card.last4})" if card else None,
                            "has_saved_password": bool(card and card.statement_password),
                        })
                        continue

                    # Download PDF attachment via gmail CLI
                    safe_tmp = re.sub(r"[^A-Za-z0-9._-]", "_", filename)
                    tmp_path = os.path.join(tmpdir, f"{msg_id}_{safe_tmp}")
                    run_gmail_cli(["readonly", "download-attachment", msg_id, att_id, tmp_path])

                    with open(tmp_path, "rb") as f:
                        content_bytes = f.read()

                    if not content_bytes:
                        summary["errors"].append({
                            "message_id": msg_id,
                            "filename": filename,
                            "error": "Downloaded PDF attachment was empty",
                        })
                        continue

                    # Try parsing / auto-unlocking before saving to pending_uploads
                    status = "needs_card"
                    total_parsed = 0
                    total_debits = 0.0
                    total_credits = 0.0
                    new_count = 0
                    dup_count = 0
                    due_date = None
                    total_due = None
                    cur_bal = None
                    err_msg = None

                    if card:
                        try:
                            preview = build_preview_response(
                                card=card,
                                filename=filename,
                                content_bytes=content_bytes,
                                db=db,
                                password=None,
                                save_password=False,
                            )
                            status = "ready"
                            total_parsed = preview.total_parsed
                            total_debits = preview.total_debits
                            total_credits = preview.total_credits
                            new_count = preview.new_count
                            dup_count = preview.duplicate_count
                            due_date = preview.statement_due_date
                            total_due = preview.statement_total_due
                            cur_bal = preview.statement_current_balance

                            if skip_already_imported and total_parsed > 0 and new_count == 0:
                                summary["already_imported_skipped"].append({
                                    "message_id": msg_id,
                                    "filename": filename,
                                    "card": f"{card.name} (*{card.last4})",
                                    "total_parsed": total_parsed,
                                })
                                continue
                        except HTTPException as he:
                            detail_s = str(he.detail or "")
                            if he.status_code == 401 or "PASSWORD" in detail_s:
                                status = "needs_password"
                                err_msg = "Password required to unlock this PDF (will auto-save once entered)."
                            else:
                                status = "ready"
                                err_msg = detail_s

                    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
                    saved_path = os.path.join(PENDING_DIR, f"{stamp}_{safe_tmp}")
                    with open(saved_path, "wb") as f:
                        f.write(content_bytes)

                    pending = PendingStatement(
                        user_id=owner_id,
                        card_id=card.id if card else None,
                        source="gmail",
                        source_message_id=source_msg_id,
                        email_subject=subject,
                        email_sender=sender,
                        email_date=email_date,
                        filename=filename,
                        file_path=saved_path,
                        status=status,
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

                    summary["staged"].append({
                        "pending_id": pending.id,
                        "message_id": msg_id,
                        "sender": sender,
                        "subject": subject,
                        "date": email_date,
                        "filename": filename,
                        "matched_card": f"#{card.id} {card.name} (*{card.last4})" if card else None,
                        "status": status,
                        "total_parsed": total_parsed,
                        "new_count": new_count,
                        "duplicate_count": dup_count,
                        "total_debits": total_debits,
                        "statement_due_date": due_date,
                        "statement_total_due": total_due,
                        "error_message": err_msg,
                    })
    finally:
        db.close()

    return summary


def main():
    parser = argparse.ArgumentParser(description="Sync Gmail credit card PDF statements into CardWise Review Queue")
    parser.add_argument("--days", type=int, default=35, help="Look back N days in Gmail (default: 35)")
    parser.add_argument("--max", type=int, default=40, help="Max Gmail messages to scan (default: 40)")
    parser.add_argument("--dry-run", action="store_true", help="Inspect matches without downloading or staging")
    parser.add_argument("--include-unmatched", action="store_true", help="Also stage statements for banks not yet added in CardWise")
    parser.add_argument("--skip-already-imported", action="store_true", help="Skip statements whose transactions are all already in CardWise")
    parser.add_argument("--user-email", default=DEFAULT_OWNER_EMAIL, help="CardWise account email to stage statements under")
    args = parser.parse_args()

    result = sync_gmail(
        days=args.days,
        max_results=args.max,
        dry_run=args.dry_run,
        include_unmatched=args.include_unmatched,
        skip_already_imported=args.skip_already_imported,
        user_email=args.user_email,
    )
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
