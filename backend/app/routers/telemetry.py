"""
CardWise — Privacy-Conscious Conversion Analytics Router.

Tracks strictly allowlisted product funnel milestones:
  - demo_opened
  - registration_started
  - registration_completed
  - first_statement_import
  - pricing_viewed
  - pro_upgrade_completed

Privacy by design:
  - Strict Pydantic schema (`extra="forbid"`) rejects any unexpected field so
    transaction details, filenames, PDF passwords, emails, or financial amounts
    can never be accepted or stored.
  - Zero third-party scripts, zero advertising pixels, zero IP or user_id storage.
"""

import hashlib
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta
from typing import Deque, Dict, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..auth import get_current_user, require_admin
from ..database import get_db
from ..models import ConversionEvent, User

router = APIRouter(prefix="/api/telemetry", tags=["Privacy Telemetry"])

AllowedEventName = Literal[
    "demo_opened",
    "registration_started",
    "registration_completed",
    "first_statement_import",
    "pricing_viewed",
    "pro_upgrade_completed",
    "converter_page_visited",
    "converter_started",
    "converter_succeeded",
    "converter_failed",
    "converter_excel_downloaded",
    "converter_csv_downloaded",
    "converter_sample_used",
    "converter_signup_clicked",
    "analyser_page_visited",
    "analyser_started",
    "analyser_succeeded",
    "analyser_failed",
    "analyser_sample_used",
    "analyser_from_converter",
    "analyser_pdf_downloaded",
    "analyser_excel_downloaded",
    "analyser_share_downloaded",
    "analyser_signup_clicked",
    "salary_calc_page_visited",
    "salary_calc_sample_used",
    "salary_calc_pdf_downloaded",
    "salary_calc_excel_downloaded",
    "salary_calc_share_downloaded",
    "salary_calc_signup_clicked",
]

AllowedSource = Literal[
    "web",
    "landing_hero",
    "landing_nav",
    "landing_mobile_nav",
    "landing_how_it_works",
    "landing_pricing",
    "landing_footer",
    "demo_banner",
    "demo_cta",
    "pricing_modal",
    "auth_form",
    "server_register",
    "server_import",
    "server_billing",
    "converter_tool",
    "converter_post_download",
    "analyser_tool",
    "analyser_post_report",
    "salary_calculator",
    "free_tools_hub",
    "import_page_link",
    "free_tools_nav",
]

AllowedPlanInterval = Literal["free", "monthly", "yearly"]
AllowedViewportBucket = Literal["mobile", "tablet", "desktop"]

ALLOWED_EVENT_NAMES = {
    "demo_opened",
    "registration_started",
    "registration_completed",
    "first_statement_import",
    "pricing_viewed",
    "pro_upgrade_completed",
    "converter_page_visited",
    "converter_started",
    "converter_succeeded",
    "converter_failed",
    "converter_excel_downloaded",
    "converter_csv_downloaded",
    "converter_sample_used",
    "converter_signup_clicked",
    "analyser_page_visited",
    "analyser_started",
    "analyser_succeeded",
    "analyser_failed",
    "analyser_sample_used",
    "analyser_from_converter",
    "analyser_pdf_downloaded",
    "analyser_excel_downloaded",
    "analyser_share_downloaded",
    "analyser_signup_clicked",
    "salary_calc_page_visited",
    "salary_calc_sample_used",
    "salary_calc_pdf_downloaded",
    "salary_calc_excel_downloaded",
    "salary_calc_share_downloaded",
    "salary_calc_signup_clicked",
}

ALLOWED_SOURCES = {
    "web",
    "landing_hero",
    "landing_nav",
    "landing_mobile_nav",
    "landing_how_it_works",
    "landing_pricing",
    "landing_footer",
    "demo_banner",
    "demo_cta",
    "pricing_modal",
    "auth_form",
    "server_register",
    "server_import",
    "server_billing",
    "converter_tool",
    "converter_post_download",
    "analyser_tool",
    "analyser_post_report",
    "salary_calculator",
    "free_tools_hub",
    "import_page_link",
    "free_tools_nav",
}

ALLOWED_INTERVALS = {"free", "monthly", "yearly"}
ALLOWED_VIEWPORTS = {"mobile", "tablet", "desktop"}

_TELEMETRY_WINDOW_SECONDS = 300
_TELEMETRY_MAX_EVENTS_PER_WINDOW = 60
_telemetry_buckets: Dict[str, Deque[float]] = defaultdict(deque)


def reset_telemetry_rate_limits() -> None:
    """Test helper to clear in-memory telemetry rate limits."""
    _telemetry_buckets.clear()


def _check_telemetry_rate_limit(client_key: str) -> None:
    now = time.time()
    bucket = _telemetry_buckets[client_key]
    cutoff = now - _TELEMETRY_WINDOW_SECONDS
    while bucket and bucket[0] < cutoff:
        bucket.popleft()
    if len(bucket) >= _TELEMETRY_MAX_EVENTS_PER_WINDOW:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Telemetry rate limit exceeded.",
        )
    bucket.append(now)


def _hash_ephemeral_session(session_id: Optional[str]) -> Optional[str]:
    if not session_id:
        return None
    cleaned = session_id.strip()
    if not cleaned:
        return None
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:32]


class ConversionEventCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_name: AllowedEventName
    source: AllowedSource = "web"
    plan_interval: Optional[AllowedPlanInterval] = None
    viewport_bucket: Optional[AllowedViewportBucket] = None
    session_id: Optional[str] = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_-]{8,64}$")


def record_conversion_event(
    db: Session,
    event_name: str,
    source: str = "web",
    plan_interval: Optional[str] = None,
    viewport_bucket: Optional[str] = None,
    session_id: Optional[str] = None,
    commit: bool = False,
) -> Optional[ConversionEvent]:
    """Safely record an allowlisted, zero-PII conversion milestone."""
    if event_name not in ALLOWED_EVENT_NAMES:
        return None
    safe_source = source if source in ALLOWED_SOURCES else "web"
    safe_interval = plan_interval if plan_interval in ALLOWED_INTERVALS else None
    safe_viewport = viewport_bucket if viewport_bucket in ALLOWED_VIEWPORTS else None

    event = ConversionEvent(
        event_name=event_name,
        source=safe_source,
        plan_interval=safe_interval,
        viewport_bucket=safe_viewport,
        session_hash=_hash_ephemeral_session(session_id),
        created_at=datetime.utcnow(),
    )
    db.add(event)
    if commit:
        db.commit()
    return event


@router.post("/event", status_code=status.HTTP_202_ACCEPTED)
def ingest_conversion_event(
    body: ConversionEventCreate,
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Record an anonymized frontend conversion funnel event.
    Rejects any payload containing extra/unrecognized fields (422).
    """
    client_ip = request.client.host if request.client else "unknown"
    _check_telemetry_rate_limit(client_ip)

    record_conversion_event(
        db=db,
        event_name=body.event_name,
        source=body.source,
        plan_interval=body.plan_interval,
        viewport_bucket=body.viewport_bucket,
        session_id=body.session_id,
        commit=True,
    )
    return {"status": "recorded", "event_name": body.event_name}


@router.get("/summary")
def get_conversion_summary(
    days: int = 30,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return aggregate conversion funnel counts (zero PII, authenticated)."""
    clamped_days = max(1, min(365, int(days or 30)))
    since = datetime.utcnow() - timedelta(days=clamped_days)

    rows = (
        db.query(ConversionEvent.event_name, func.count(ConversionEvent.id))
        .filter(ConversionEvent.created_at >= since)
        .group_by(ConversionEvent.event_name)
        .all()
    )
    counts = {name: 0 for name in sorted(ALLOWED_EVENT_NAMES)}
    for name, count in rows:
        counts[name] = int(count)

    return {
        "window_days": clamped_days,
        "events": counts,
    }


@router.get("/admin/summary")
def get_admin_converter_and_funnel_summary(
    days: int = 30,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Admin-only aggregated statistics across the full product & Free Tools funnel (zero PII)."""
    clamped_days = max(1, min(365, int(days or 30)))
    since = datetime.utcnow() - timedelta(days=clamped_days)

    rows = (
        db.query(ConversionEvent.event_name, func.count(ConversionEvent.id))
        .filter(ConversionEvent.created_at >= since)
        .group_by(ConversionEvent.event_name)
        .all()
    )
    by_source_rows = (
        db.query(ConversionEvent.source, func.count(ConversionEvent.id))
        .filter(ConversionEvent.created_at >= since)
        .group_by(ConversionEvent.source)
        .all()
    )
    counts = {name: 0 for name in sorted(ALLOWED_EVENT_NAMES)}
    for name, count in rows:
        counts[name] = int(count)

    converter_keys = [k for k in sorted(ALLOWED_EVENT_NAMES) if k.startswith("converter_")]
    return {
        "window_days": clamped_days,
        "events": counts,
        "converter_funnel": {k: counts[k] for k in converter_keys},
        "by_source": {src or "web": int(cnt) for src, cnt in by_source_rows},
    }
