"""
CardWise — Cashback Optimiser API Router (User + Admin Reward Rules Management).

User endpoints (strictly authenticated & tenant-scoped):
  - GET  /api/cashback/catalog               Verified active UAE card reward catalog
  - PUT  /api/cashback/card-links/{card_id}  Link a user's owned card to a verified UAE product
  - GET  /api/cashback/overview              Full Cashback Optimiser report (Pro entitlement enforced in prod)
  - POST /api/cashback/recommend             "Which card should I use?" calculator (Pro entitlement enforced in prod)

Admin endpoints (`is_admin` or `config.ADMIN_EMAILS` required; 403 otherwise):
  - GET    /api/cashback/admin/products
  - POST   /api/cashback/admin/products
  - PUT    /api/cashback/admin/products/{product_id}
  - DELETE /api/cashback/admin/products/{product_id}
"""

import json
import re
from datetime import date, datetime
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from .. import config
from ..auth import get_current_user
from ..database import get_db
from ..models import CreditCard, UAERewardCategoryRule, UAERewardProduct, User
from ..routers.billing import check_pro_entitlement
from ..services.cashback_engine import (
    CashbackOptimiserEngine,
    is_product_verified_and_active,
    serialize_reward_product,
)
from ..services.credit_days_service import CreditDaysService

router = APIRouter(prefix="/api/cashback", tags=["Cashback Optimiser"])

MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    is_admin = bool(getattr(current_user, "is_admin", False)) or (
        (current_user.email or "").strip().lower() in config.ADMIN_EMAILS
    )
    if not is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator permission is required to manage UAE card reward rules.",
        )
    return current_user


class CardProductLinkRequest(BaseModel):
    reward_product_id: Optional[int] = None


class PurchaseRecommendationRequest(BaseModel):
    category_name: str = Field(..., min_length=1, max_length=100)
    amount_aed: float = Field(..., gt=0, le=10_000_000)
    spend_scope: Literal["domestic", "international"] = "domestic"
    merchant_name: Optional[str] = Field(default=None, max_length=180)
    explicit_mcc: Optional[str] = Field(default=None, pattern=r"^\d{4}$")
    consider_current_month_usage: bool = True
    month: Optional[str] = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


class CreditDaysRecommendationRequest(BaseModel):
    purchase_date: Optional[date] = None
    amount_aed: Optional[float] = Field(default=None, gt=0, le=10_000_000)


class CategoryRuleInput(BaseModel):
    category_name: str = Field(..., min_length=1, max_length=100)
    rate_pct: float = Field(..., ge=0.0, le=50.0)
    monthly_cap_aed: Optional[float] = Field(default=None, gt=0, le=1_000_000)
    spend_scope: Literal["both", "domestic", "international"] = "both"
    mcc_codes: List[str] = Field(default_factory=list)
    mcc_notes: Optional[str] = Field(default=None, max_length=500)
    merchant_keywords: List[str] = Field(default_factory=list)
    promo_valid_from: Optional[date] = None
    promo_valid_until: Optional[date] = None


class RewardProductUpsertRequest(BaseModel):
    slug: str = Field(..., min_length=3, max_length=120, pattern=r"^[a-z0-9-]+$")
    bank: str = Field(..., min_length=2, max_length=100)
    product_name: str = Field(..., min_length=2, max_length=180)
    reward_type: Literal["cashback", "points", "miles"] = "cashback"
    base_domestic_rate_pct: float = Field(default=0.0, ge=0.0, le=25.0)
    base_international_rate_pct: float = Field(default=0.0, ge=0.0, le=25.0)
    below_min_spend_rate_pct: float = Field(default=0.0, ge=0.0, le=25.0)
    min_monthly_spend_aed: float = Field(default=0.0, ge=0.0, le=1_000_000)
    monthly_cashback_cap_aed: Optional[float] = Field(default=None, gt=0, le=1_000_000)
    annual_fee_aed: float = Field(default=0.0, ge=0.0, le=100_000)
    annual_fee_waiver_note: Optional[str] = Field(default=None, max_length=500)
    merchant_exclusions: List[str] = Field(default_factory=list)
    domestic_conditions: Optional[str] = Field(default=None, max_length=1000)
    international_conditions: Optional[str] = Field(default=None, max_length=1000)
    promo_valid_from: Optional[date] = None
    promo_valid_until: Optional[date] = None
    official_source_url: Optional[str] = Field(default=None, max_length=500)
    last_verified_date: Optional[date] = None
    verification_status: Literal["verified", "draft", "archived"] = "draft"
    is_active: bool = False
    is_referral_partner: bool = False
    referral_url: Optional[str] = Field(default=None, max_length=500)
    referral_disclosure: Optional[str] = Field(default=None, max_length=500)
    notes: Optional[str] = Field(default=None, max_length=1000)
    category_rules: List[CategoryRuleInput] = Field(default_factory=list)


def _validate_activation_rules(body: RewardProductUpsertRequest) -> None:
    """Enforce strict rule governance: only verified products with official source URL & date can activate."""
    if body.promo_valid_from and body.promo_valid_until and body.promo_valid_until < body.promo_valid_from:
        raise HTTPException(
            status_code=400,
            detail="Promotional valid-until date cannot be earlier than valid-from date.",
        )
    if body.is_active:
        src = (body.official_source_url or "").strip()
        if body.verification_status != "verified":
            raise HTTPException(
                status_code=400,
                detail="Only verified products (verification_status='verified') may be activated.",
            )
        if not src.startswith("https://"):
            raise HTTPException(
                status_code=400,
                detail="An official https:// issuer source URL is required before activating a product rule.",
            )
        if body.last_verified_date is None:
            raise HTTPException(
                status_code=400,
                detail="A last_verified_date is required before activating a product rule.",
            )


# --- User Endpoints ---


@router.get("/catalog")
def list_verified_catalog(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return all currently verified & active UAE credit card reward products."""
    rows = (
        db.query(UAERewardProduct)
        .options(joinedload(UAERewardProduct.category_rules))
        .order_by(UAERewardProduct.bank.asc(), UAERewardProduct.product_name.asc())
        .all()
    )
    active = [serialize_reward_product(p) for p in rows if is_product_verified_and_active(p)]
    return {"products": active, "count": len(active)}


@router.put("/card-links/{card_id}")
def link_card_to_reward_product(
    card_id: int,
    body: CardProductLinkRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Link or unlink one of the user's own credit cards to an exact verified UAE reward product."""
    card = (
        db.query(CreditCard)
        .filter(CreditCard.id == card_id, CreditCard.user_id == current_user.id)
        .first()
    )
    if not card:
        raise HTTPException(status_code=404, detail="Card not found.")

    if body.reward_product_id is not None:
        prod = db.get(UAERewardProduct, body.reward_product_id)
        if not prod or not is_product_verified_and_active(prod):
            raise HTTPException(
                status_code=400,
                detail="Selected reward product is not verified and active.",
            )
        card.reward_product_id = prod.id
    else:
        card.reward_product_id = None

    db.commit()
    db.refresh(card)
    return {
        "status": "updated",
        "card_id": card.id,
        "reward_product_id": card.reward_product_id,
    }


@router.get("/overview")
def get_cashback_overview(
    month: Optional[str] = Query(None, description="Optional YYYY-MM reporting month"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return full Cashback Optimiser portfolio report (CardWise Pro feature)."""
    check_pro_entitlement(current_user, feature_name="Cashback Optimiser")
    if month is not None and not MONTH_RE.match(month):
        raise HTTPException(status_code=400, detail="Invalid month format. Expected YYYY-MM.")

    engine = CashbackOptimiserEngine(db=db, user_id=current_user.id)
    return engine.build_overview(requested_month=month)


@router.post("/recommend")
def recommend_best_card(
    body: PurchaseRecommendationRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """'Which card should I use?' interactive calculator prioritising cards the user already owns."""
    check_pro_entitlement(current_user, feature_name="Cashback Optimiser")
    engine = CashbackOptimiserEngine(db=db, user_id=current_user.id)
    return engine.recommend_for_purchase(
        category_name=body.category_name,
        amount_aed=body.amount_aed,
        spend_scope=body.spend_scope,
        merchant_name=body.merchant_name,
        explicit_mcc=body.explicit_mcc,
        consider_current_month_usage=body.consider_current_month_usage,
        month=body.month,
    )


@router.post("/recommend-credit-days")
def recommend_best_card_for_credit_days(
    body: CreditDaysRecommendationRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Lightweight 'Maximum Credit Days' card ranker inside 'Which Card Should I Use?'."""
    check_pro_entitlement(current_user, feature_name="Cashback Optimiser")
    svc = CreditDaysService(db=db, user_id=current_user.id)
    return svc.recommend_for_purchase_date(
        purchase_date=body.purchase_date,
        amount_aed=body.amount_aed,
    )


# --- Admin Reward Rules Management Endpoints ---


@router.get("/admin/products")
def admin_list_all_products(
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(UAERewardProduct)
        .options(joinedload(UAERewardProduct.category_rules))
        .order_by(UAERewardProduct.bank.asc(), UAERewardProduct.product_name.asc())
        .all()
    )
    return {
        "products": [serialize_reward_product(p, include_admin_fields=True) for p in rows],
        "count": len(rows),
    }


@router.post("/admin/products", status_code=status.HTTP_201_CREATED)
def admin_create_product(
    body: RewardProductUpsertRequest,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    _validate_activation_rules(body)
    existing = db.query(UAERewardProduct).filter(UAERewardProduct.slug == body.slug).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Product slug '{body.slug}' already exists.")

    now = datetime.utcnow()
    prod = UAERewardProduct(
        slug=body.slug,
        bank=body.bank.strip(),
        product_name=body.product_name.strip(),
        reward_type=body.reward_type,
        base_domestic_rate_pct=body.base_domestic_rate_pct,
        base_international_rate_pct=body.base_international_rate_pct,
        below_min_spend_rate_pct=body.below_min_spend_rate_pct,
        min_monthly_spend_aed=body.min_monthly_spend_aed,
        monthly_cashback_cap_aed=body.monthly_cashback_cap_aed,
        annual_fee_aed=body.annual_fee_aed,
        annual_fee_waiver_note=body.annual_fee_waiver_note,
        merchant_exclusions_json=json.dumps(body.merchant_exclusions),
        domestic_conditions=body.domestic_conditions,
        international_conditions=body.international_conditions,
        promo_valid_from=body.promo_valid_from,
        promo_valid_until=body.promo_valid_until,
        official_source_url=(body.official_source_url or "").strip() or None,
        last_verified_date=body.last_verified_date,
        verification_status=body.verification_status,
        is_active=body.is_active,
        is_referral_partner=body.is_referral_partner,
        referral_url=(body.referral_url or "").strip() or None,
        referral_disclosure=body.referral_disclosure,
        notes=body.notes,
        created_at=now,
        updated_at=now,
    )
    db.add(prod)
    db.flush()

    for r in body.category_rules:
        db.add(
            UAERewardCategoryRule(
                product_id=prod.id,
                category_name=r.category_name.strip(),
                rate_pct=r.rate_pct,
                monthly_cap_aed=r.monthly_cap_aed,
                spend_scope=r.spend_scope,
                mcc_codes_json=json.dumps(r.mcc_codes),
                mcc_notes=r.mcc_notes,
                merchant_keywords_json=json.dumps(r.merchant_keywords),
                promo_valid_from=r.promo_valid_from,
                promo_valid_until=r.promo_valid_until,
            )
        )

    db.commit()
    db.refresh(prod)
    return serialize_reward_product(prod, include_admin_fields=True)


@router.put("/admin/products/{product_id}")
def admin_update_product(
    product_id: int,
    body: RewardProductUpsertRequest,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    _validate_activation_rules(body)
    prod = (
        db.query(UAERewardProduct)
        .options(joinedload(UAERewardProduct.category_rules))
        .filter(UAERewardProduct.id == product_id)
        .first()
    )
    if not prod:
        raise HTTPException(status_code=404, detail="Reward product not found.")

    slug_conflict = (
        db.query(UAERewardProduct)
        .filter(UAERewardProduct.slug == body.slug, UAERewardProduct.id != product_id)
        .first()
    )
    if slug_conflict:
        raise HTTPException(status_code=409, detail=f"Product slug '{body.slug}' is already in use.")

    prod.slug = body.slug
    prod.bank = body.bank.strip()
    prod.product_name = body.product_name.strip()
    prod.reward_type = body.reward_type
    prod.base_domestic_rate_pct = body.base_domestic_rate_pct
    prod.base_international_rate_pct = body.base_international_rate_pct
    prod.below_min_spend_rate_pct = body.below_min_spend_rate_pct
    prod.min_monthly_spend_aed = body.min_monthly_spend_aed
    prod.monthly_cashback_cap_aed = body.monthly_cashback_cap_aed
    prod.annual_fee_aed = body.annual_fee_aed
    prod.annual_fee_waiver_note = body.annual_fee_waiver_note
    prod.merchant_exclusions_json = json.dumps(body.merchant_exclusions)
    prod.domestic_conditions = body.domestic_conditions
    prod.international_conditions = body.international_conditions
    prod.promo_valid_from = body.promo_valid_from
    prod.promo_valid_until = body.promo_valid_until
    prod.official_source_url = (body.official_source_url or "").strip() or None
    prod.last_verified_date = body.last_verified_date
    prod.verification_status = body.verification_status
    prod.is_active = body.is_active
    prod.is_referral_partner = body.is_referral_partner
    prod.referral_url = (body.referral_url or "").strip() or None
    prod.referral_disclosure = body.referral_disclosure
    prod.notes = body.notes
    prod.updated_at = datetime.utcnow()

    # Replace category rules cleanly via ORM relationship cascade
    prod.category_rules.clear()
    db.flush()
    for r in body.category_rules:
        prod.category_rules.append(
            UAERewardCategoryRule(
                category_name=r.category_name.strip(),
                rate_pct=r.rate_pct,
                monthly_cap_aed=r.monthly_cap_aed,
                spend_scope=r.spend_scope,
                mcc_codes_json=json.dumps(r.mcc_codes),
                mcc_notes=r.mcc_notes,
                merchant_keywords_json=json.dumps(r.merchant_keywords),
                promo_valid_from=r.promo_valid_from,
                promo_valid_until=r.promo_valid_until,
            )
        )

    db.commit()
    db.refresh(prod)
    return serialize_reward_product(prod, include_admin_fields=True)


@router.delete("/admin/products/{product_id}")
def admin_delete_product(
    product_id: int,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    prod = db.get(UAERewardProduct, product_id)
    if not prod:
        raise HTTPException(status_code=404, detail="Reward product not found.")
    # Unlink any cards referencing this product cleanly
    db.query(CreditCard).filter(CreditCard.reward_product_id == product_id).update(
        {"reward_product_id": None}, synchronize_session=False
    )
    db.delete(prod)
    db.commit()
    return {"status": "deleted", "product_id": product_id}
