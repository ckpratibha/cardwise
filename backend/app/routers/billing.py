"""
CardWise SaaS Phase 4 — Free vs. Pro Subscription Plans & Stripe Billing Router.

Uses `httpx` directly against Stripe's REST API (zero extra Stripe SDK install
required) and implements RFC-compliant `Stripe-Signature` HMAC-SHA256 webhook
verification (`t=<ts>,v1=<hex>`).

Plan Tiers (AED):
  - Free (`free`): AED 0/month  — up to 5 cards, manual PDF/CSV/XLSX import,
                                  dashboard, transactions, analytics & budgets.
  - Pro  (`pro`):  AED 15/month or AED 100/year — unlimited cards, auto-forward
                                  & IMAP email sync, customizable private .ics
                                  calendar feed, Finance & Charges + EMI tracking,
                                  priority UAE bank parser support.
"""

import hashlib
import hmac
import json
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import config
from ..auth import get_current_user
from ..database import get_db
from ..models import CreditCard, User
from .telemetry import record_conversion_event

router = APIRouter(prefix="/api/billing", tags=["Billing & Plans"])

PLAN_CATALOG = [
    {
        "id": "free",
        "name": "Free",
        "price_monthly_aed": 0,
        "price_yearly_aed": 0,
        "max_cards": config.FREE_PLAN_MAX_CARDS,
        "features": [
            f"Up to {config.FREE_PLAN_MAX_CARDS} active credit cards",
            "Manual PDF, CSV & Excel statement import (11 UAE banks)",
            "Dashboard, categories, custom rules & All-Time analytics",
            "Fernet-encrypted PDF passwords & automatic PDF shredding",
        ],
    },
    {
        "id": "pro",
        "name": "CardWise Pro",
        "price_monthly_aed": 15,
        "price_yearly_aed": 100,
        "yearly_savings_pct": 44,
        "max_cards": None,
        "features": [
            "Unlimited UAE & international credit cards",
            "Automatic email forwarding inbox (u-...@import.cardwise.ae)",
            "1-click Manual IMAP Inbox Sync (Gmail, Outlook, iCloud)",
            "Private 7-day Calendar Reminder Feed (.ics — zero OAuth)",
            "Full Installment Plans (EMI/CIP/EPP/PPP) & Finance Charges tracker",
            "Cashback Optimiser (UAE card reward rules, cap & min-spend tracker)",
            "1-click full JSON & CSV export + priority bank parser fixes",
        ],
    },
]


class CheckoutRequest(BaseModel):
    interval: str = Field(default="yearly", pattern="^(monthly|yearly)$")


def is_user_pro(user: User) -> bool:
    return (user.plan_tier or "free").lower() == "pro" and (user.subscription_status or "active") in {
        "active",
        "trialing",
    }


def check_pro_entitlement(user: User, feature_name: str = "Cashback Optimiser") -> None:
    """Enforce CardWise Pro entitlement for premium features when BILLING_ENFORCE_LIMITS is enabled."""
    if not config.BILLING_ENFORCE_LIMITS:
        return
    if is_user_pro(user):
        return
    raise HTTPException(
        status_code=status.HTTP_402_PAYMENT_REQUIRED,
        detail=(
            f"{feature_name} is a CardWise Pro feature. "
            "Upgrade to CardWise Pro (AED 15/month or AED 100/year) to unlock full cashback optimisation."
        ),
    )


def check_card_limit(user: User, db: Session) -> None:
    """Enforce Free-plan active card limit when BILLING_ENFORCE_LIMITS is enabled."""
    if not config.BILLING_ENFORCE_LIMITS:
        return
    if is_user_pro(user):
        return
    active_count = (
        db.query(CreditCard)
        .filter(CreditCard.user_id == user.id, CreditCard.is_active == True)
        .count()
    )
    if active_count >= config.FREE_PLAN_MAX_CARDS:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                f"Free plan supports up to {config.FREE_PLAN_MAX_CARDS} active cards. "
                "Upgrade to CardWise Pro for unlimited cards and automatic email syncing."
            ),
        )


def verify_stripe_signature(payload_bytes: bytes, sig_header: str, webhook_secret: str, tolerance_sec: int = 300) -> bool:
    """Verify Stripe `Stripe-Signature` header (t=<unix>,v1=<hmac_sha256_hex>)."""
    if not sig_header or not webhook_secret:
        return False
    parts: Dict[str, list] = {}
    for item in sig_header.split(","):
        if "=" in item:
            k, v = item.strip().split("=", 1)
            parts.setdefault(k, []).append(v)
    timestamps = parts.get("t") or []
    v1_sigs = parts.get("v1") or []
    if not timestamps or not v1_sigs:
        return False
    try:
        ts = int(timestamps[0])
    except ValueError:
        return False
    if abs(int(time.time()) - ts) > tolerance_sec:
        return False

    signed_payload = f"{ts}.".encode("utf-8") + payload_bytes
    expected = hmac.new(webhook_secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, candidate) for candidate in v1_sigs)


@router.get("/plans")
def list_plans():
    """Public AED pricing catalog for Free vs. CardWise Pro."""
    return {
        "currency": "AED",
        "enforce_limits": config.BILLING_ENFORCE_LIMITS,
        "stripe_configured": bool(config.STRIPE_SECRET_KEY and (config.STRIPE_PRICE_ID_MONTHLY or config.STRIPE_PRICE_ID_YEARLY)),
        "plans": PLAN_CATALOG,
    }


@router.get("/status")
def get_billing_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the signed-in user's plan tier, active card usage, and entitlements."""
    card_count = (
        db.query(CreditCard)
        .filter(CreditCard.user_id == current_user.id, CreditCard.is_active == True)
        .count()
    )
    pro = is_user_pro(current_user)
    return {
        "plan_tier": "pro" if pro else "free",
        "subscription_status": current_user.subscription_status or "active",
        "is_pro": pro,
        "enforce_limits": config.BILLING_ENFORCE_LIMITS,
        "active_cards": card_count,
        "max_cards": None if pro else config.FREE_PLAN_MAX_CARDS,
        "stripe_configured": bool(
            config.STRIPE_SECRET_KEY and (config.STRIPE_PRICE_ID_MONTHLY or config.STRIPE_PRICE_ID_YEARLY)
        ),
        "has_billing_portal": bool(config.STRIPE_SECRET_KEY and current_user.stripe_customer_id),
        "plan_expires_at": (
            current_user.plan_expires_at.isoformat() + "Z" if current_user.plan_expires_at else None
        ),
    }


@router.post("/checkout")
def create_checkout_session(
    body: CheckoutRequest,
    current_user: User = Depends(get_current_user),
):
    """Create a Stripe Checkout Session for CardWise Pro (monthly or yearly AED)."""
    price_id = (
        config.STRIPE_PRICE_ID_YEARLY
        if body.interval == "yearly"
        else config.STRIPE_PRICE_ID_MONTHLY
    )
    if not config.STRIPE_SECRET_KEY or not price_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Stripe checkout is not configured yet on this server. "
                "Set STRIPE_SECRET_KEY and STRIPE_PRICE_ID_MONTHLY / STRIPE_PRICE_ID_YEARLY in your environment."
            ),
        )

    form_data = {
        "mode": "subscription",
        "success_url": f"{config.APP_BASE_URL}/?billing=success",
        "cancel_url": f"{config.APP_BASE_URL}/?billing=canceled",
        "client_reference_id": str(current_user.id),
        "customer_email": current_user.email,
        "line_items[0][price]": price_id,
        "line_items[0][quantity]": "1",
        "metadata[user_id]": str(current_user.id),
    }
    if current_user.stripe_customer_id:
        form_data.pop("customer_email", None)
        form_data["customer"] = current_user.stripe_customer_id

    try:
        resp = httpx.post(
            "https://api.stripe.com/v1/checkout/sessions",
            data=form_data,
            auth=(config.STRIPE_SECRET_KEY, ""),
            timeout=15.0,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not reach Stripe API: {exc}")

    if resp.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"Stripe error: {resp.text[:300]}")

    session = resp.json()
    return {"checkout_url": session.get("url"), "session_id": session.get("id")}


@router.post("/portal")
def create_billing_portal_session(current_user: User = Depends(get_current_user)):
    """Create a Stripe Customer Billing Portal session so Pro users can manage or cancel anytime."""
    if not config.STRIPE_SECRET_KEY or not current_user.stripe_customer_id:
        raise HTTPException(
            status_code=400,
            detail="No active Stripe billing profile found for this account.",
        )

    try:
        resp = httpx.post(
            "https://api.stripe.com/v1/billing_portal/sessions",
            data={
                "customer": current_user.stripe_customer_id,
                "return_url": f"{config.APP_BASE_URL}/",
            },
            auth=(config.STRIPE_SECRET_KEY, ""),
            timeout=15.0,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not reach Stripe Billing Portal: {exc}")

    if resp.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"Stripe portal error: {resp.text[:300]}")

    return {"portal_url": resp.json().get("url")}


@router.post("/webhook")
async def stripe_webhook(request: Request, db: Session = Depends(get_db)):
    """Verified Stripe webhook handler that keeps User.plan_tier & subscription_status synced."""
    if not config.STRIPE_WEBHOOK_SECRET:
        raise HTTPException(status_code=503, detail="Stripe webhook secret is not configured.")

    payload_bytes = await request.body()
    sig_header = request.headers.get("Stripe-Signature", "")
    if not verify_stripe_signature(payload_bytes, sig_header, config.STRIPE_WEBHOOK_SECRET):
        raise HTTPException(status_code=400, detail="Invalid Stripe webhook signature.")

    try:
        event = json.loads(payload_bytes.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Stripe JSON payload.")

    event_type = event.get("type", "")
    obj: Dict[str, Any] = (event.get("data") or {}).get("object") or {}

    if event_type == "checkout.session.completed":
        user_id_raw = obj.get("client_reference_id") or (obj.get("metadata") or {}).get("user_id")
        if user_id_raw:
            user = db.get(User, int(user_id_raw))
            if user:
                was_pro = is_user_pro(user)
                user.plan_tier = "pro"
                user.subscription_status = "active"
                if obj.get("customer"):
                    user.stripe_customer_id = str(obj["customer"])
                if obj.get("subscription"):
                    user.stripe_subscription_id = str(obj["subscription"])
                if not was_pro:
                    record_conversion_event(db, "pro_upgrade_completed", source="server_billing")
                db.commit()
                return {"received": True, "action": "upgraded", "user_id": user.id}

    elif event_type in {"customer.subscription.updated", "customer.subscription.deleted"}:
        sub_id = str(obj.get("id") or "")
        cust_id = str(obj.get("customer") or "")
        user = None
        if sub_id:
            user = db.query(User).filter(User.stripe_subscription_id == sub_id).first()
        if not user and cust_id:
            user = db.query(User).filter(User.stripe_customer_id == cust_id).first()
        if user:
            sub_status = str(obj.get("status") or ("canceled" if event_type.endswith("deleted") else "active"))
            user.subscription_status = sub_status
            if event_type == "customer.subscription.deleted" or sub_status in {"canceled", "unpaid", "incomplete_expired"}:
                user.plan_tier = "free"
            elif sub_status in {"active", "trialing"}:
                user.plan_tier = "pro"
            period_end = obj.get("current_period_end")
            if period_end:
                user.plan_expires_at = datetime.fromtimestamp(int(period_end), tz=timezone.utc).replace(tzinfo=None)
            db.commit()
            return {"received": True, "action": "updated", "user_id": user.id, "plan_tier": user.plan_tier}

    return {"received": True, "action": "ignored", "event_type": event_type}
