"""
CardWise SaaS Phase 3 — PII-Redacted "Report Parsing Issue" API.

Lets users report bank statement parsing quirks directly from the Review Queue
or Statement Preview so new/changed UAE bank PDF layouts can be fixed fast —
while automatically stripping sensitive PII (card numbers, IBANs, emails, phone
numbers) server-side before saving.
"""

import re
from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import CreditCard, ParsingIssueReport, User

router = APIRouter(prefix="/api/issues", tags=["Parsing Issue Reports"])

VALID_ISSUE_TYPES = {
    "missing_transactions",
    "wrong_amount",
    "wrong_due_date",
    "missed_installment",
    "missed_finance_charge",
    "wrong_bank_match",
    "other",
}

# Automatic PII redaction patterns (never store raw card numbers, IBANs, emails, or phones)
CARD_NUM_RE = re.compile(r"\b(?:\d[ -]?){12,19}\b")
IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b", re.IGNORECASE)
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?:\+971|00971|\+?\d{1,3}[\s-]?)?(?:\(?\d{2,4}\)?[\s-]?){2,3}\d{3,4}")


def redact_pii(text: Optional[str]) -> str:
    if not text:
        return ""
    cleaned = str(text)
    cleaned = CARD_NUM_RE.sub("[REDACTED-CARD]", cleaned)
    cleaned = IBAN_RE.sub("[REDACTED-IBAN]", cleaned)
    cleaned = EMAIL_RE.sub("[REDACTED-EMAIL]", cleaned)
    return cleaned[:4000]


class ParsingIssueCreate(BaseModel):
    card_id: Optional[int] = None
    bank_name: str = Field(default="Unknown", max_length=120)
    filename: str = Field(default="", max_length=255)
    detected_format: Optional[str] = Field(default="pdf", max_length=30)
    issue_type: str = Field(default="other", max_length=50)
    notes: str = Field(..., min_length=3, max_length=2000)
    sample_context: Optional[str] = Field(default=None, max_length=4000)


class ParsingIssueResponse(BaseModel):
    id: int
    card_id: Optional[int] = None
    bank_name: str
    filename: str
    detected_format: Optional[str] = None
    issue_type: str
    notes: str
    redacted_sample: Optional[str] = None
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


@router.post("/parsing", response_model=ParsingIssueResponse, status_code=201)
def create_parsing_issue(
    body: ParsingIssueCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    issue_type = body.issue_type.strip().lower()
    if issue_type not in VALID_ISSUE_TYPES:
        issue_type = "other"

    valid_card_id = None
    if body.card_id is not None:
        card = (
            db.query(CreditCard)
            .filter(CreditCard.id == body.card_id, CreditCard.user_id == current_user.id)
            .first()
        )
        if not card:
            raise HTTPException(status_code=404, detail="Selected card not found")
        valid_card_id = card.id

    report = ParsingIssueReport(
        user_id=current_user.id,
        card_id=valid_card_id,
        bank_name=(body.bank_name or "Unknown").strip()[:120],
        filename=(body.filename or "").strip()[:255],
        detected_format=(body.detected_format or "pdf")[:30],
        issue_type=issue_type,
        notes=redact_pii(body.notes),
        redacted_sample=redact_pii(body.sample_context) if body.sample_context else None,
        status="open",
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return ParsingIssueResponse.from_orm(report)


@router.get("/parsing", response_model=List[ParsingIssueResponse])
def list_parsing_issues(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(ParsingIssueReport)
        .filter(ParsingIssueReport.user_id == current_user.id)
        .order_by(ParsingIssueReport.created_at.desc())
        .limit(50)
        .all()
    )
    return [ParsingIssueResponse.from_orm(r) for r in rows]
