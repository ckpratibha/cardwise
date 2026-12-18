"""
CardWise — Cashback Optimiser Calculation Engine (Audited & Plain-English Edition).

Design guarantees:
  1. Uses exact Decimal arithmetic (`Decimal`, quantized to 2dp `ROUND_HALF_UP`).
  2. Activates ONLY verified product rules (`is_active == True`,
     `verification_status == 'verified'`, `official_source_url` present,
     `last_verified_date` present, and within promotional validity dates if set).
  3. Models full interactions between minimum spending thresholds (including
     retrospective qualification and prior-calendar-month qualification),
     per-category monthly cashback caps, total monthly cashback caps,
     annual fee waiver thresholds, domestic/international spend scope,
     and merchant exclusions.
  4. Reuses `SavingsInsightsEngine` transaction classification so card repayments,
     merchant refunds, bank fees, EMIs, and overlapping statement duplicates are
     handled consistently without inflating rewards, while exposing excluded
     transactions with plain-English reasons.
  5. Prioritises cards the user ALREADY owns; commercial referral metadata
     (`is_referral_partner`, `referral_url`) is NEVER used in scoring or ranking.
  6. Explicitly communicates MCC uncertainty, statement-history completeness,
     and never presents missing statements as confirmed AED 0.00 spending.
"""

import calendar
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session, joinedload

from ..models import CreditCard, StatementImport, UAERewardCategoryRule, UAERewardProduct
from .financial_aggregation import uae_today
from .insights_engine import (
    ZERO,
    D,
    SavingsInsightsEngine,
    format_month_label,
    money_float,
    q2,
)

OFFICIAL_DISCLAIMER = (
    "All cashback and reward figures shown are estimates for guidance only, not issuer-confirmed payouts. "
    "Actual rewards, monthly caps, minimum spending eligibility, and exclusions depend strictly on your "
    "issuing bank's official terms and how each merchant's Merchant Category Code (MCC) is classified by "
    "Visa or Mastercard."
)

MCC_UNCERTAINTY_NOTICE = (
    "UAE bank statements rarely include 4-digit Merchant Category Codes (MCCs). "
    "Estimated rates are inferred from merchant descriptions and CardWise categories and may differ "
    "if a merchant is classified under a different MCC by the payment network."
)

# Consumer-friendly category tiles mapped cleanly to CardWise internal categories
USER_CATEGORY_TILES = [
    {"id": "Food & Dining", "label": "Dining", "backend_category": "Food & Dining"},
    {"id": "Groceries", "label": "Groceries", "backend_category": "Groceries"},
    {"id": "Fuel", "label": "Fuel", "backend_category": "Fuel"},
    {"id": "Shopping & Retail", "label": "Shopping", "backend_category": "Shopping & Retail"},
    {"id": "Travel & Lodging", "label": "Travel", "backend_category": "Travel & Lodging"},
    {"id": "Bills & Utilities", "label": "Utilities", "backend_category": "Bills & Utilities"},
    {"id": "Entertainment & Leisure", "label": "Entertainment", "backend_category": "Entertainment & Leisure"},
    {"id": "Online Shopping", "label": "Online Shopping", "backend_category": "Shopping & Retail"},
    {"id": "Other", "label": "Other", "backend_category": "Other"},
]

STANDARD_CATEGORIES = [
    "Food & Dining",
    "Groceries",
    "Fuel",
    "Shopping & Retail",
    "Travel & Lodging",
    "Bills & Utilities",
    "Subscriptions & Tech",
    "Entertainment & Leisure",
    "Transportation & Gas",
    "School Fees",
    "Health & Medical",
    "Other",
]

INTERNATIONAL_HINT_RE = re.compile(
    r"\b(USD|EUR|GBP|SGD|INR|CHF|JPY|AUD|CAD|SAR|QAR|OMR|BHD|KWD|LONDON|PARIS|NEW YORK|"
    r"USA|GBR|UK|SGP|IRL|NLD|LUX|FOREIGN|INTL|INTERNATIONAL)\b",
    re.IGNORECASE,
)

# Verified issuer qualification period & annual fee waiver metadata by verified slug.
# Only verified published issuer rules are listed here; unknown slugs default safely.
VERIFIED_PRODUCT_METADATA: Dict[str, Dict[str, Any]] = {
    "adcb-365-cashback": {
        "qualification_period_type": "calendar_month",
        "qualification_period_label": "Calendar month",
        "retrospective_qualification": True,
        "annual_fee_waiver_spend_aed": None,
        "redemption_value_note": "Cashback credited in AED (minimum redemption rules apply per ADCB terms).",
        "product_match_tokens": ["365"],
    },
    "hsbc-live-plus-uae": {
        "qualification_period_type": "statement_cycle",
        "qualification_period_label": "Statement cycle",
        "retrospective_qualification": True,
        "annual_fee_waiver_spend_aed": Decimal("12000.00"),
        "redemption_value_note": "Cashback credited automatically to your card account per HSBC UAE terms.",
        "product_match_tokens": ["live+", "live plus", "liveplus"],
    },
    "mashreq-cashback-uae": {
        "qualification_period_type": "statement_cycle",
        "qualification_period_label": "Statement cycle",
        "retrospective_qualification": True,
        "annual_fee_waiver_spend_aed": None,
        "redemption_value_note": "Redeemable once accumulated cashback reaches AED 100.",
        "product_match_tokens": ["cashback", "24x7", "24/7"],
    },
    "emirates-islamic-rta": {
        "qualification_period_type": "statement_cycle",
        "qualification_period_label": "Statement cycle",
        "retrospective_qualification": True,
        "annual_fee_waiver_spend_aed": None,
        "redemption_value_note": "Earned as RTA Cashback Points; minimum 300 points required for redemption.",
        "product_match_tokens": ["rta", "nol"],
    },
    "emirates-nbd-duo": {
        "qualification_period_type": "statement_cycle",
        "qualification_period_label": "Statement cycle",
        "retrospective_qualification": True,
        "annual_fee_waiver_spend_aed": None,
        "redemption_value_note": "Earned as Plus Points (estimated at 1 Plus Point = AED 1; cash redemption ratio may vary).",
        "product_match_tokens": ["duo"],
    },
    "fab-cashback-uae": {
        "qualification_period_type": "prior_calendar_month",
        "qualification_period_label": "Prior calendar month",
        "retrospective_qualification": False,
        "annual_fee_waiver_spend_aed": None,
        "redemption_value_note": "Awarded as FAB Rewards redeemable for cashback via FAB Mobile; requires AED 3,000 spend in the prior calendar month.",
        "product_match_tokens": ["cashback"],
    },
    "sc-simply-cash-uae": {
        "qualification_period_type": "statement_cycle",
        "qualification_period_label": "Statement cycle",
        "retrospective_qualification": True,
        "annual_fee_waiver_spend_aed": Decimal("9000.00"),
        "redemption_value_note": "Flat-rate uncapped cashback; annual fee waived in subsequent years at AED 9,000+ annual retail spend.",
        "product_match_tokens": ["simply cash", "simplycash"],
    },
    "ajman-bank-ultracash": {
        "qualification_period_type": "statement_cycle",
        "qualification_period_label": "Statement cycle",
        "retrospective_qualification": True,
        "annual_fee_waiver_spend_aed": Decimal("12000.00"),
        "redemption_value_note": "5% cashback applies to your 2 chosen categories (out of Fuel, Supermarkets, School Fees, Online Spends); all other retail earns 1%. Year 2+ annual fee waived at AED 12,000 annual spend.",
        "product_match_tokens": ["ultracash", "ultra cash"],
    },
    "adcb-essential-cashback": {
        "qualification_period_type": "calendar_month",
        "qualification_period_label": "Calendar month",
        "retrospective_qualification": True,
        "annual_fee_waiver_spend_aed": None,
        "redemption_value_note": "Free for life; earns 1% up to AED 5,000/month (up to 1.25% at AED 5,000+) and 0.75% on select categories once AED 1,000 monthly spend is met.",
        "product_match_tokens": ["essential"],
    },
    "adcb-touchpoints-titanium": {
        "qualification_period_type": "calendar_month",
        "qualification_period_label": "Calendar month",
        "retrospective_qualification": True,
        "annual_fee_waiver_spend_aed": None,
        "redemption_value_note": "0.5 TouchPoints per AED 1 valued at ADCB's published benchmark (100,000 TouchPoints ≈ AED 500, or ~0.25% equivalent); actual value varies by redemption partner.",
        "product_match_tokens": ["touchpoints titanium", "touchpoint titanium", "touchpoints", "touchpoint"],
    },
    "adcb-touchpoints-platinum": {
        "qualification_period_type": "calendar_month",
        "qualification_period_label": "Calendar month",
        "retrospective_qualification": True,
        "annual_fee_waiver_spend_aed": None,
        "redemption_value_note": "1 TouchPoint per AED 1 valued at ADCB's published benchmark (100,000 TouchPoints ≈ AED 500, or ~0.5% equivalent); actual value varies by redemption partner.",
        "product_match_tokens": ["touchpoints platinum", "touchpoint platinum"],
    },
}

BANK_SYNONYMS: Dict[str, List[str]] = {
    "adcb": ["adcb", "abu dhabi commercial"],
    "hsbc uae": ["hsbc"],
    "mashreq": ["mashreq"],
    "emirates islamic": ["emirates islamic", "ei ", "eib"],
    "emirates nbd": ["emirates nbd", "enbd", "liv"],
    "fab": ["fab", "first abu dhabi"],
    "standard chartered": ["standard chartered", "standard charterd", "scb", "sc.com"],
    "ajman bank": ["ajman bank", "ajman", "ajmn"],
}


def _safe_json_list(raw: Optional[str]) -> List[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        return [str(x) for x in parsed] if isinstance(parsed, list) else []
    except Exception:
        return []


def _product_meta(product: UAERewardProduct) -> Dict[str, Any]:
    if product.slug in VERIFIED_PRODUCT_METADATA:
        return VERIFIED_PRODUCT_METADATA[product.slug]
    # Infer period from verified domestic_conditions text when admin adds custom verified products
    cond = (product.domestic_conditions or "").lower()
    if "prior calendar month" in cond or "previous calendar month" in cond:
        ptype, plabel, retro = "prior_calendar_month", "Prior calendar month", False
    elif "statement cycle" in cond or "billing cycle" in cond:
        ptype, plabel, retro = "statement_cycle", "Statement cycle", True
    else:
        ptype, plabel, retro = "calendar_month", "Calendar month", True

    waiver_spend = None
    waiver_note = product.annual_fee_waiver_note or ""
    m = re.search(r"AED\s*([\d,]+(?:\.\d{1,2})?)\s*(?:annual|yearly|per\s+year)", waiver_note, re.IGNORECASE)
    if m:
        try:
            waiver_spend = D(m.group(1).replace(",", ""))
        except Exception:
            waiver_spend = None

    return {
        "qualification_period_type": ptype,
        "qualification_period_label": plabel,
        "retrospective_qualification": retro,
        "annual_fee_waiver_spend_aed": waiver_spend,
        "redemption_value_note": product.notes or "Subject to issuing bank redemption terms.",
        "product_match_tokens": [],
    }


def _normalize_category_input(category_name: str) -> str:
    clean = (category_name or "Other").strip()
    low = clean.lower()
    mapping = {
        "dining": "Food & Dining",
        "food & dining": "Food & Dining",
        "groceries": "Groceries",
        "fuel": "Fuel",
        "shopping": "Shopping & Retail",
        "shopping & retail": "Shopping & Retail",
        "online shopping": "Shopping & Retail",
        "travel": "Travel & Lodging",
        "travel & lodging": "Travel & Lodging",
        "utilities": "Bills & Utilities",
        "bills & utilities": "Bills & Utilities",
        "entertainment": "Entertainment & Leisure",
        "entertainment & leisure": "Entertainment & Leisure",
        "other": "Other",
    }
    return mapping.get(low, clean)


def _suggest_product_for_card(
    card: CreditCard,
    active_products: Dict[int, UAERewardProduct],
) -> Optional[Dict[str, Any]]:
    """
    Suggest a verified UAE reward product ONLY when BOTH bank identity AND a specific
    product-name signal match. NEVER match solely on bank name (e.g., 'ADCB Touchpoints'
    will NOT be matched to 'ADCB 365 Cashback').
    """
    haystack = f"{card.bank or ''} {card.name or ''}".lower().strip()
    if not haystack:
        return None

    best_match: Optional[Tuple[int, int, Dict[str, Any]]] = None

    for prod in active_products.values():
        p_bank_low = (prod.bank or "").lower().strip()
        bank_hints = BANK_SYNONYMS.get(p_bank_low, [p_bank_low])
        bank_matched = any(h and h in haystack for h in bank_hints)
        meta = _product_meta(prod)
        tokens = meta.get("product_match_tokens", [])
        if not tokens:
            # Derive specific non-generic product words from product_name
            stop = {"credit", "card", "uae", "bank", "islamic", "the", "and"}
            tokens = [
                w.lower()
                for w in re.findall(r"[A-Za-z0-9+]+", prod.product_name or "")
                if len(w) >= 3 and w.lower() not in stop and w.lower() not in p_bank_low
            ]

        matched_tokens = [t for t in tokens if t in haystack]
        if not matched_tokens:
            continue
        if not bank_matched:
            # Allow unique unmistakable UAE product names even if bank synonym wasn't typed
            if not any(len(t) >= 5 for t in matched_tokens):
                continue

        longest = max(matched_tokens, key=len)
        score = (1 if bank_matched else 0, len(longest))
        cand = {
            "product_id": prod.id,
            "bank": prod.bank,
            "product_name": prod.product_name,
            "confidence": "high" if bank_matched else "medium",
            "requires_confirmation": True,
            "reason": (
                f"Matched bank '{prod.bank}' and product name cue '{longest}'. "
                "Please confirm this matches your exact card."
            ),
        }
        if best_match is None or score > (best_match[0], best_match[1]):
            best_match = (score[0], score[1], cand)

    return best_match[2] if best_match else None


def is_product_verified_and_active(product: UAERewardProduct, on_date: Optional[date] = None) -> bool:
    """Only verified products with source URL, verification date, and active flag may run."""
    if not product or not product.is_active:
        return False
    if (product.verification_status or "").lower() != "verified":
        return False
    if not (product.official_source_url or "").strip():
        return False
    if product.last_verified_date is None:
        return False
    check_d = on_date or uae_today()
    if product.promo_valid_from and check_d < product.promo_valid_from:
        return False
    if product.promo_valid_until and check_d > product.promo_valid_until:
        return False
    return True


def is_rule_valid_on_date(rule: UAERewardCategoryRule, on_date: date) -> bool:
    if rule.promo_valid_from and on_date < rule.promo_valid_from:
        return False
    if rule.promo_valid_until and on_date > rule.promo_valid_until:
        return False
    return True


def serialize_reward_product(product: UAERewardProduct, include_admin_fields: bool = False) -> Dict[str, Any]:
    meta = _product_meta(product)
    out = {
        "id": product.id,
        "slug": product.slug,
        "bank": product.bank,
        "product_name": product.product_name,
        "reward_type": product.reward_type,
        "base_domestic_rate_pct": float(product.base_domestic_rate_pct or 0.0),
        "base_international_rate_pct": float(product.base_international_rate_pct or 0.0),
        "below_min_spend_rate_pct": float(product.below_min_spend_rate_pct or 0.0),
        "min_monthly_spend_aed": float(product.min_monthly_spend_aed or 0.0),
        "monthly_cashback_cap_aed": (
            float(product.monthly_cashback_cap_aed) if product.monthly_cashback_cap_aed is not None else None
        ),
        "annual_fee_aed": float(product.annual_fee_aed or 0.0),
        "annual_fee_waiver_note": product.annual_fee_waiver_note,
        "annual_fee_waiver_spend_aed": (
            money_float(meta["annual_fee_waiver_spend_aed"]) if meta.get("annual_fee_waiver_spend_aed") else None
        ),
        "qualification_period_type": meta["qualification_period_type"],
        "qualification_period_label": meta["qualification_period_label"],
        "retrospective_qualification": meta["retrospective_qualification"],
        "redemption_value_note": meta["redemption_value_note"],
        "merchant_exclusions": _safe_json_list(product.merchant_exclusions_json),
        "domestic_conditions": product.domestic_conditions,
        "international_conditions": product.international_conditions,
        "promo_valid_from": product.promo_valid_from.isoformat() if product.promo_valid_from else None,
        "promo_valid_until": product.promo_valid_until.isoformat() if product.promo_valid_until else None,
        "official_source_url": product.official_source_url,
        "last_verified_date": product.last_verified_date.isoformat() if product.last_verified_date else None,
        "verification_status": product.verification_status,
        "is_active": bool(product.is_active),
        "notes": product.notes,
        "commercial_info": {
            "is_referral_partner": bool(product.is_referral_partner),
            "referral_url": product.referral_url,
            "referral_disclosure": product.referral_disclosure,
            "ranking_influence": "None — commercial relationships are strictly excluded from all rankings.",
        },
        "category_rules": [
            {
                "id": r.id,
                "category_name": r.category_name,
                "rate_pct": float(r.rate_pct or 0.0),
                "monthly_cap_aed": float(r.monthly_cap_aed) if r.monthly_cap_aed is not None else None,
                "spend_scope": r.spend_scope or "both",
                "mcc_codes": _safe_json_list(r.mcc_codes_json),
                "mcc_notes": r.mcc_notes,
                "merchant_keywords": _safe_json_list(r.merchant_keywords_json),
                "promo_valid_from": r.promo_valid_from.isoformat() if r.promo_valid_from else None,
                "promo_valid_until": r.promo_valid_until.isoformat() if r.promo_valid_until else None,
            }
            for r in (product.category_rules or [])
        ],
    }
    if include_admin_fields:
        out["created_at"] = product.created_at.isoformat() if product.created_at else None
        out["updated_at"] = product.updated_at.isoformat() if product.updated_at else None
    return out


def infer_spend_scope(description: str) -> str:
    """Heuristically detect whether a statement description indicates non-AED international spend."""
    up = (description or "").upper()
    if any(tok in up for tok in (" DUBAI", " ABU DHABI", " SHARJAH", " AJMAN", " UAE", " ARE", " AE")):
        if not any(fx in up for fx in ("USD", "EUR", "GBP", "FOREIGN", "INTL")):
            return "domestic"
    if INTERNATIONAL_HINT_RE.search(up):
        return "international"
    return "domestic"


@dataclass
class SpendEvent:
    tx_id: Optional[int]
    card_id: Optional[int]
    date: date
    description: str
    category_name: str
    amount: Decimal
    spend_scope: str  # domestic | international
    explicit_mcc: Optional[str] = None


def resolve_rule_for_event(
    product: UAERewardProduct,
    event: SpendEvent,
) -> Dict[str, Any]:
    """
    Determine exact reward rate, matching category rule, exclusion status,
    and MCC confidence for a single purchase event on a verified product.
    """
    desc_up = (event.description or "").upper()
    norm_cat = _normalize_category_input(event.category_name)
    cat_low = norm_cat.strip().lower()
    exclusions = _safe_json_list(product.merchant_exclusions_json)

    # 1. Check merchant exclusions
    for ex in exclusions:
        ex_clean = re.sub(r"\(.*?\)", "", ex).strip().upper()
        if len(ex_clean) >= 4 and ex_clean in desc_up:
            return {
                "excluded": True,
                "exclusion_reason": ex,
                "rule_id": None,
                "rule_category": "Excluded",
                "rate_pct": ZERO,
                "monthly_cap_aed": None,
                "mcc_codes": [],
                "mcc_confidence": "excluded_keyword",
                "mcc_note": f"Excluded merchant category ({ex}) earns 0% cashback under issuer terms.",
            }

    valid_rules = [
        r
        for r in (product.category_rules or [])
        if is_rule_valid_on_date(r, event.date)
        and ((r.spend_scope or "both") == "both" or (r.spend_scope or "both") == event.spend_scope)
    ]

    # 2a. Explicit MCC match (highest certainty)
    if event.explicit_mcc:
        mcc_clean = event.explicit_mcc.strip()
        for r in valid_rules:
            mccs = _safe_json_list(r.mcc_codes_json)
            if mcc_clean in mccs:
                return {
                    "excluded": False,
                    "exclusion_reason": None,
                    "rule_id": r.id,
                    "rule_category": r.category_name,
                    "rate_pct": D(r.rate_pct),
                    "monthly_cap_aed": D(r.monthly_cap_aed) if r.monthly_cap_aed is not None else None,
                    "mcc_codes": mccs,
                    "mcc_confidence": "explicit_mcc",
                    "mcc_note": f"Matched verified MCC {mcc_clean} ({r.category_name}).",
                }

    # 2b. Merchant keyword match on a category rule (e.g., SALIK, RTA, NETFLIX)
    for r in valid_rules:
        kws = _safe_json_list(r.merchant_keywords_json)
        if any(kw.upper() in desc_up for kw in kws if kw.strip()):
            mccs = _safe_json_list(r.mcc_codes_json)
            return {
                "excluded": False,
                "exclusion_reason": None,
                "rule_id": r.id,
                "rule_category": r.category_name,
                "rate_pct": D(r.rate_pct),
                "monthly_cap_aed": D(r.monthly_cap_aed) if r.monthly_cap_aed is not None else None,
                "mcc_codes": mccs,
                "mcc_confidence": "inferred_from_merchant",
                "mcc_note": (
                    r.mcc_notes
                    or f"Matched merchant hint for {r.category_name}; actual reward depends on the merchant's registered MCC."
                ),
            }

    # 2c. Category name match
    for r in valid_rules:
        if (r.category_name or "").strip().lower() == cat_low:
            mccs = _safe_json_list(r.mcc_codes_json)
            return {
                "excluded": False,
                "exclusion_reason": None,
                "rule_id": r.id,
                "rule_category": r.category_name,
                "rate_pct": D(r.rate_pct),
                "monthly_cap_aed": D(r.monthly_cap_aed) if r.monthly_cap_aed is not None else None,
                "mcc_codes": mccs,
                "mcc_confidence": "inferred_from_category",
                "mcc_note": (
                    r.mcc_notes
                    or f"Estimated using the {r.category_name} category because the exact 4-digit MCC is not printed on the statement."
                ),
            }

    # 3. Base domestic vs international rate
    base_rate = (
        D(product.base_international_rate_pct)
        if event.spend_scope == "international"
        else D(product.base_domestic_rate_pct)
    )
    return {
        "excluded": False,
        "exclusion_reason": None,
        "rule_id": None,
        "rule_category": "Base International" if event.spend_scope == "international" else "Base Domestic",
        "rate_pct": base_rate,
        "monthly_cap_aed": None,
        "mcc_codes": [],
        "mcc_confidence": "inferred_from_category",
        "mcc_note": (
            f"Uses the card's standard {event.spend_scope} rate ({base_rate}%); select categories may earn less under issuer terms."
        ),
    }


def simulate_product_month(
    product: UAERewardProduct,
    events: List[SpendEvent],
    refunds_aed: Decimal = ZERO,
    as_of_date: Optional[date] = None,
    prior_period_qualified_spend_aed: Optional[Decimal] = None,
) -> Dict[str, Any]:
    """
    Exact Decimal simulation of one card product over a period's purchasing SpendEvents,
    modeling interactions between:
      - Minimum spend requirement (current-period retrospective OR prior-calendar-month qualification)
      - Category monthly cashback caps (`UAERewardCategoryRule.monthly_cap_aed`)
      - Total monthly cashback cap (`UAERewardProduct.monthly_cashback_cap_aed`)
      - Merchant exclusions & domestic/international scope
    """
    check_date = as_of_date or uae_today()
    meta = _product_meta(product)
    if not is_product_verified_and_active(product, on_date=check_date):
        return {
            "is_active": False,
            "qualified_spend_aed": ZERO,
            "min_spend_aed": D(product.min_monthly_spend_aed),
            "min_spend_met": False,
            "remaining_to_min_spend_aed": D(product.min_monthly_spend_aed),
            "total_earned_aed": ZERO,
            "potential_if_min_spend_met_aed": ZERO,
            "locked_cashback_aed": ZERO,
            "total_cap_aed": D(product.monthly_cashback_cap_aed) if product.monthly_cashback_cap_aed is not None else None,
            "total_cap_remaining_aed": D(product.monthly_cashback_cap_aed) if product.monthly_cashback_cap_aed is not None else None,
            "category_caps": [],
            "item_results": [],
            "qualification_period_type": meta["qualification_period_type"],
            "qualification_period_label": meta["qualification_period_label"],
            "retrospective_qualification": meta["retrospective_qualification"],
        }

    ordered_events = sorted(events, key=lambda e: (e.date, e.tx_id or 0))
    resolutions = [(ev, resolve_rule_for_event(product, ev)) for ev in ordered_events]

    gross_qualified = sum((ev.amount for ev, res in resolutions if not res["excluded"]), ZERO)
    current_qualified_spend = max(ZERO, q2(gross_qualified - refunds_aed))

    # For prior-calendar-month issuers (e.g. FAB Cashback), if prior-month spend is explicitly provided,
    # eligibility depends on prior calendar month spend rather than current-month spend.
    uses_prior_period = meta["qualification_period_type"] == "prior_calendar_month" and prior_period_qualified_spend_aed is not None
    qualifying_basis_spend = (
        max(ZERO, q2(prior_period_qualified_spend_aed))
        if uses_prior_period
        else current_qualified_spend
    )

    min_spend_aed = D(product.min_monthly_spend_aed)
    min_spend_met = (min_spend_aed <= ZERO) or (qualifying_basis_spend >= min_spend_aed)
    remaining_to_min = max(ZERO, q2(min_spend_aed - qualifying_basis_spend))
    below_rate = D(product.below_min_spend_rate_pct)
    total_cap_aed = D(product.monthly_cashback_cap_aed) if product.monthly_cashback_cap_aed is not None else None

    def _run_pass(treat_min_met: bool) -> Tuple[Decimal, Optional[Decimal], Dict[int, Decimal], List[Dict[str, Any]]]:
        total_rem = total_cap_aed
        cat_rem: Dict[int, Decimal] = {}
        cat_earned: Dict[int, Decimal] = defaultdict(lambda: ZERO)
        for r in (product.category_rules or []):
            if r.monthly_cap_aed is not None:
                cat_rem[r.id] = D(r.monthly_cap_aed)

        total_earned = ZERO
        items: List[Dict[str, Any]] = []

        for ev, res in resolutions:
            if res["excluded"]:
                items.append(
                    {
                        "tx_id": ev.tx_id,
                        "date": ev.date.isoformat(),
                        "description": ev.description,
                        "category_name": ev.category_name,
                        "amount_aed": money_float(ev.amount),
                        "spend_scope": ev.spend_scope,
                        "rule_category": "Excluded",
                        "applied_rate_pct": 0.0,
                        "max_possible_rate_pct": 0.0,
                        "raw_reward_aed": 0.0,
                        "final_reward_aed": 0.0,
                        "potential_higher_reward_aed": 0.0,
                        "capped_by_category": False,
                        "capped_by_total": False,
                        "mcc_confidence": res["mcc_confidence"],
                        "mcc_note": res["mcc_note"],
                        "calculation": f"Excluded merchant ({res['exclusion_reason']}) -> AED 0.00.",
                    }
                )
                continue

            base_resolved_rate = res["rate_pct"]
            eff_rate = base_resolved_rate if treat_min_met else min(base_resolved_rate, below_rate)
            raw_reward = q2((ev.amount * eff_rate) / Decimal("100"))
            max_raw_reward = q2((ev.amount * base_resolved_rate) / Decimal("100"))

            after_cat = raw_reward
            capped_cat = False
            rid = res["rule_id"]
            if rid is not None and rid in cat_rem:
                if after_cat > cat_rem[rid]:
                    after_cat = cat_rem[rid]
                    capped_cat = True

            final_reward = after_cat
            capped_total = False
            if total_rem is not None:
                if final_reward > total_rem:
                    final_reward = total_rem
                    capped_total = True

            if rid is not None and rid in cat_rem:
                cat_rem[rid] = max(ZERO, q2(cat_rem[rid] - final_reward))
                cat_earned[rid] = q2(cat_earned[rid] + final_reward)
            if total_rem is not None:
                total_rem = max(ZERO, q2(total_rem - final_reward))

            total_earned = q2(total_earned + final_reward)

            calc_parts = [f"AED {ev.amount} × {eff_rate}% = AED {raw_reward}"]
            if not treat_min_met and base_resolved_rate > eff_rate:
                calc_parts.append(
                    f"(min spend AED {min_spend_aed} not met; fallback {eff_rate}% instead of {base_resolved_rate}%)"
                )
            if capped_cat:
                calc_parts.append(f"trimmed to AED {after_cat} by {res['rule_category']} category cap")
            if capped_total:
                calc_parts.append(f"trimmed to AED {final_reward} by AED {total_cap_aed} monthly cap")

            items.append(
                {
                    "tx_id": ev.tx_id,
                    "date": ev.date.isoformat(),
                    "description": ev.description,
                    "category_name": ev.category_name,
                    "amount_aed": money_float(ev.amount),
                    "spend_scope": ev.spend_scope,
                    "rule_category": res["rule_category"],
                    "applied_rate_pct": float(eff_rate),
                    "max_possible_rate_pct": float(base_resolved_rate),
                    "raw_reward_aed": money_float(raw_reward),
                    "final_reward_aed": money_float(final_reward),
                    "potential_higher_reward_aed": money_float(max_raw_reward),
                    "capped_by_category": capped_cat,
                    "capped_by_total": capped_total,
                    "mcc_confidence": res["mcc_confidence"],
                    "mcc_note": res["mcc_note"],
                    "calculation": " ".join(calc_parts),
                }
            )

        return total_earned, total_rem, cat_earned, items

    actual_earned, actual_total_rem, actual_cat_earned, actual_items = _run_pass(treat_min_met=min_spend_met)
    if min_spend_met:
        potential_earned = actual_earned
    else:
        potential_earned, _, _, _ = _run_pass(treat_min_met=True)
    locked_cashback = max(ZERO, q2(potential_earned - actual_earned))

    category_caps = []
    for r in (product.category_rules or []):
        if r.monthly_cap_aed is None:
            continue
        cap_d = D(r.monthly_cap_aed)
        earned_d = actual_cat_earned.get(r.id, ZERO)
        rem_d = max(ZERO, q2(cap_d - earned_d))
        pct_u = float(min(Decimal("100"), (earned_d / cap_d) * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)) if cap_d > ZERO else 0.0
        category_caps.append(
            {
                "rule_id": r.id,
                "category_name": r.category_name,
                "rate_pct": float(r.rate_pct),
                "earned_aed": money_float(earned_d),
                "cap_aed": money_float(cap_d),
                "remaining_aed": money_float(rem_d),
                "pct_used": pct_u,
                "is_capped": rem_d <= ZERO,
            }
        )

    return {
        "is_active": True,
        "qualified_spend_aed": qualifying_basis_spend,
        "current_period_spend_aed": current_qualified_spend,
        "min_spend_aed": min_spend_aed,
        "min_spend_met": min_spend_met,
        "remaining_to_min_spend_aed": remaining_to_min,
        "total_earned_aed": actual_earned,
        "potential_if_min_spend_met_aed": potential_earned,
        "locked_cashback_aed": locked_cashback,
        "total_cap_aed": total_cap_aed,
        "total_cap_remaining_aed": actual_total_rem,
        "category_caps": category_caps,
        "item_results": actual_items,
        "qualification_period_type": meta["qualification_period_type"],
        "qualification_period_label": meta["qualification_period_label"],
        "retrospective_qualification": meta["retrospective_qualification"],
    }


def _statement_cycle_dates(billing_cycle_day: int, ref_date: date) -> Tuple[date, date]:
    """Compute statement cycle start and end dates containing `ref_date`."""
    day = max(1, min(28, int(billing_cycle_day or 1)))
    if ref_date.day >= day:
        start_d = date(ref_date.year, ref_date.month, day)
        next_m = ref_date.month + 1 if ref_date.month < 12 else 1
        next_y = ref_date.year if ref_date.month < 12 else ref_date.year + 1
        end_d = date(next_y, next_m, day) - timedelta(days=1)
    else:
        prev_m = ref_date.month - 1 if ref_date.month > 1 else 12
        prev_y = ref_date.year if ref_date.month > 1 else ref_date.year - 1
        start_d = date(prev_y, prev_m, day)
        end_d = date(ref_date.year, ref_date.month, day) - timedelta(days=1)
    return start_d, end_d


def _prev_month_key(mk: str) -> str:
    y, m = int(mk[:4]), int(mk[5:7])
    if m == 1:
        return f"{y - 1:04d}-12"
    return f"{y:04d}-{m - 1:02d}"


class CashbackOptimiserEngine:
    """Computes audited, plain-English Cashback Optimiser recommendations & comparisons."""

    def __init__(self, db: Session, user_id: int, as_of_date: Optional[date] = None):
        self.db = db
        self.user_id = user_id
        self.as_of_date = as_of_date or uae_today()

        all_products = (
            db.query(UAERewardProduct)
            .options(joinedload(UAERewardProduct.category_rules))
            .order_by(UAERewardProduct.bank.asc(), UAERewardProduct.product_name.asc())
            .all()
        )
        self.active_products: Dict[int, UAERewardProduct] = {
            p.id: p for p in all_products if is_product_verified_and_active(p, on_date=self.as_of_date)
        }

        self.user_cards: List[CreditCard] = (
            db.query(CreditCard)
            .filter(CreditCard.user_id == user_id, CreditCard.is_active == True)
            .order_by(CreditCard.id.asc())
            .all()
        )
        self.cards_by_id: Dict[int, CreditCard] = {c.id: c for c in self.user_cards}

        self.owned_linked: List[Tuple[CreditCard, UAERewardProduct]] = []
        for c in self.user_cards:
            if c.reward_product_id and c.reward_product_id in self.active_products:
                self.owned_linked.append((c, self.active_products[c.reward_product_id]))

        # Latest statement import freshness per card
        self.latest_import_by_card: Dict[int, StatementImport] = {}
        for imp in (
            db.query(StatementImport)
            .filter(StatementImport.user_id == user_id)
            .order_by(StatementImport.import_timestamp.desc())
            .all()
        ):
            if imp.card_id not in self.latest_import_by_card:
                self.latest_import_by_card[imp.card_id] = imp

        # Reuse Phase 2 SavingsInsightsEngine for exact deduplication & bucket classification
        self.insights = SavingsInsightsEngine(db=db, user_id=user_id, as_of_date=self.as_of_date)
        self.ledger = self.insights._compute_monthly_ledger()

    def _card_freshness(self, card: CreditCard, active_mk: Optional[str]) -> Dict[str, Any]:
        imp = self.latest_import_by_card.get(card.id)
        last_imp_at = imp.import_timestamp if imp else None
        days_since = (datetime.utcnow() - last_imp_at).days if last_imp_at else None
        card_events_in_month = 0
        if active_mk and active_mk in self.ledger:
            card_events_in_month = sum(
                1
                for tx in self.ledger[active_mk]["_purchase_and_refund_txs"]
                if tx.card_id == card.id and tx.bucket == "purchase"
            )

        if last_imp_at is None and card_events_in_month == 0:
            status = "missing"
            warning = (
                f"No statement records found for {card.bank} ending {card.last4}. "
                "Minimum spending progress cannot be confirmed until you import a statement."
            )
        elif days_since is not None and days_since > 35:
            status = "outdated"
            warning = (
                f"Last statement for {card.bank} ending {card.last4} was imported {days_since} days ago. "
                "Import a recent statement for accurate minimum spend and cap tracking."
            )
        elif card_events_in_month == 0:
            status = "incomplete"
            warning = (
                f"No eligible purchases were recorded for {card.bank} ending {card.last4} in the selected period."
            )
        else:
            status = "current"
            warning = None

        return {
            "status": status,
            "last_updated_at": last_imp_at.isoformat() if last_imp_at else None,
            "days_since_import": days_since,
            "has_records_in_period": card_events_in_month > 0,
            "warning": warning,
        }

    def _month_events_by_card(
        self, mk: Optional[str]
    ) -> Tuple[Dict[int, List[SpendEvent]], Dict[int, Decimal], List[SpendEvent], List[Dict[str, Any]]]:
        """Return purchasing events by card, refunds by card, all events, AND excluded transactions with reasons."""
        by_card: Dict[int, List[SpendEvent]] = defaultdict(list)
        refunds_by_card: Dict[int, Decimal] = defaultdict(lambda: ZERO)
        all_events: List[SpendEvent] = []
        excluded_rows: List[Dict[str, Any]] = []

        if not mk:
            return by_card, refunds_by_card, all_events, excluded_rows

        linked_card_ids = {c.id for c, _ in self.owned_linked}

        # Collect overlapping statement duplicates removed during Pass 1
        seen_excluded_ids = set()
        for dup in getattr(self.insights, "overlap_duplicates", []):
            txs = dup.get("transactions") or []
            if len(txs) >= 2:
                dup_tx = txs[1]
                dup_date = str(dup_tx.get("date") or "")
                if dup_date.startswith(mk):
                    tx_id = dup_tx.get("id")
                    if tx_id not in seen_excluded_ids:
                        seen_excluded_ids.add(tx_id)
                        c_obj = self.cards_by_id.get(dup_tx.get("card_id"))
                        card_lbl = f"{c_obj.bank} ending {c_obj.last4}" if c_obj else "Card"
                        excluded_rows.append(
                            {
                                "tx_id": tx_id,
                                "date": dup_date,
                                "description": dup_tx.get("description") or dup.get("merchant") or "Duplicate charge",
                                "amount_aed": float(dup_tx.get("amount") or dup.get("amount") or 0),
                                "card_label": card_lbl,
                                "reason": "Duplicate transaction from an overlapping statement import.",
                            }
                        )

        # Collect all active ledger transactions in this month to explain exclusions transparently
        for tx in self.insights.all_txs:
            if tx.month != mk:
                continue
            c_obj = self.cards_by_id.get(tx.card_id)
            card_lbl = f"{c_obj.bank} ending {c_obj.last4}" if c_obj else "Card"

            if tx.bucket == "overlap_duplicate":
                if tx.id not in seen_excluded_ids:
                    seen_excluded_ids.add(tx.id)
                    excluded_rows.append(
                        {
                            "tx_id": tx.id,
                            "date": tx.date.isoformat(),
                            "description": tx.description,
                            "amount_aed": money_float(tx.amount),
                            "card_label": card_lbl,
                            "reason": "Duplicate transaction from an overlapping statement import.",
                        }
                    )
                continue

            if tx.bucket in ("financed_original_purchase", "emi_conversion_credit"):
                excluded_rows.append(
                    {
                        "tx_id": tx.id,
                        "date": tx.date.isoformat(),
                        "description": tx.description,
                        "amount_aed": money_float(tx.amount),
                        "card_label": card_lbl,
                        "reason": "Original purchase converted to an EMI plan (excluded to prevent double counting).",
                    }
                )
                continue

            if tx.bucket == "repayment":
                excluded_rows.append(
                    {
                        "tx_id": tx.id,
                        "date": tx.date.isoformat(),
                        "description": tx.description,
                        "amount_aed": money_float(tx.amount),
                        "card_label": card_lbl,
                        "reason": "Credit card bill repayment (repayments do not earn cashback).",
                    }
                )
                continue

            if tx.bucket == "emi_principal":
                excluded_rows.append(
                    {
                        "tx_id": tx.id,
                        "date": tx.date.isoformat(),
                        "description": tx.description,
                        "amount_aed": money_float(tx.amount),
                        "card_label": card_lbl,
                        "reason": "EMI / instalment repayment (most UAE issuers exclude EMI plans from cashback).",
                    }
                )
                continue

            if tx.bucket in ("interest", "fee", "fee_reversal"):
                excluded_rows.append(
                    {
                        "tx_id": tx.id,
                        "date": tx.date.isoformat(),
                        "description": tx.description,
                        "amount_aed": money_float(tx.amount),
                        "card_label": card_lbl,
                        "reason": "Bank fee, interest, or fee waiver (non-retail charge).",
                    }
                )
                continue

            if tx.bucket == "merchant_refund":
                refunds_by_card[tx.card_id] = q2(refunds_by_card[tx.card_id] + tx.amount)
                excluded_rows.append(
                    {
                        "tx_id": tx.id,
                        "date": tx.date.isoformat(),
                        "description": tx.description,
                        "amount_aed": money_float(tx.amount),
                        "card_label": card_lbl,
                        "reason": "Merchant refund or reversal (deducted from eligible spending).",
                    }
                )
                continue

            if tx.bucket != "purchase":
                continue

            ev = SpendEvent(
                tx_id=tx.id,
                card_id=tx.card_id,
                date=tx.date,
                description=tx.description,
                category_name=tx.category_name,
                amount=tx.amount,
                spend_scope=infer_spend_scope(tx.description),
            )
            by_card[tx.card_id].append(ev)
            all_events.append(ev)

            if tx.card_id not in linked_card_ids:
                excluded_rows.append(
                    {
                        "tx_id": tx.id,
                        "date": tx.date.isoformat(),
                        "description": tx.description,
                        "amount_aed": money_float(tx.amount),
                        "card_label": card_lbl,
                        "reason": "Card is not yet connected to a verified UAE card product in My Cards.",
                    }
                )

        return by_card, refunds_by_card, all_events, excluded_rows

    def _prior_month_spend_for_card(self, card_id: int, active_mk: Optional[str]) -> Optional[Decimal]:
        if not active_mk:
            return None
        prev_mk = _prev_month_key(active_mk)
        if prev_mk not in self.ledger:
            return None
        by_card, refunds_by_card, _, _ = self._month_events_by_card(prev_mk)
        gross = sum((e.amount for e in by_card.get(card_id, [])), ZERO)
        return max(ZERO, q2(gross - refunds_by_card.get(card_id, ZERO)))

    def _active_reporting_month(self, requested_month: Optional[str] = None) -> Optional[str]:
        if requested_month:
            # Honor explicit user month selection even if it has zero transactions!
            return requested_month
        if not self.ledger:
            return None
        sorted_mks = sorted(self.ledger.keys())
        return sorted_mks[-1]

    # --- Tab 1: Which Card to Use? ---

    def recommend_for_purchase(
        self,
        category_name: str,
        amount_aed: float,
        spend_scope: str = "domestic",
        merchant_name: Optional[str] = None,
        explicit_mcc: Optional[str] = None,
        consider_current_month_usage: bool = True,
        month: Optional[str] = None,
    ) -> Dict[str, Any]:
        amt = D(amount_aed)
        norm_category = _normalize_category_input(category_name)
        active_mk = self._active_reporting_month(month)
        by_card, refunds_by_card, _, _ = (
            self._month_events_by_card(active_mk)
            if consider_current_month_usage
            else ({}, {}, [], [])
        )

        hypothetical = SpendEvent(
            tx_id=-1,
            card_id=None,
            date=self.as_of_date,
            description=merchant_name.strip() if merchant_name else category_name,
            category_name=norm_category,
            amount=amt,
            spend_scope="international" if spend_scope == "international" else "domestic",
            explicit_mcc=explicit_mcc.strip() if explicit_mcc else None,
        )

        owned_results = []
        data_warnings: List[str] = []

        for card, prod in self.owned_linked:
            meta = _product_meta(prod)
            freshness = self._card_freshness(card, active_mk)
            if freshness["warning"] and consider_current_month_usage:
                data_warnings.append(freshness["warning"])

            existing_events = by_card.get(card.id, []) if consider_current_month_usage else []
            existing_refunds = refunds_by_card.get(card.id, ZERO) if consider_current_month_usage else ZERO
            prior_spend = (
                self._prior_month_spend_for_card(card.id, active_mk)
                if (consider_current_month_usage and meta["qualification_period_type"] == "prior_calendar_month")
                else None
            )

            before = simulate_product_month(
                prod,
                existing_events,
                existing_refunds,
                as_of_date=self.as_of_date,
                prior_period_qualified_spend_aed=prior_spend,
            )
            after = simulate_product_month(
                prod,
                existing_events + [hypothetical],
                existing_refunds,
                as_of_date=self.as_of_date,
                prior_period_qualified_spend_aed=prior_spend,
            )

            marginal = max(ZERO, q2(after["total_earned_aed"] - before["total_earned_aed"]))
            hyp_item = next((i for i in after["item_results"] if i["tx_id"] == -1), None)
            direct_reward = D(hyp_item["final_reward_aed"]) if hyp_item else ZERO
            unlock_bonus = max(ZERO, q2(marginal - direct_reward))
            eff_rate = float(((marginal / amt) * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) if amt > ZERO else 0.0

            current_rate_pct = hyp_item["applied_rate_pct"] if hyp_item else 0.0
            max_possible_rate_pct = hyp_item["max_possible_rate_pct"] if hyp_item else 0.0
            potential_higher_reward = D(hyp_item["potential_higher_reward_aed"]) if hyp_item else ZERO

            # Plain-English explanation & neutral threshold copy (never nudging overspending)
            notes = []
            why_higher_may_not_apply = None
            if not consider_current_month_usage:
                plain_reason = (
                    f"Assumes minimum spending is already met and full monthly caps are available "
                    f"({current_rate_pct:g}% on {category_name.lower()})."
                )
            elif meta["qualification_period_type"] == "prior_calendar_month" and not after["min_spend_met"]:
                plain_reason = (
                    f"This card offers up to {max_possible_rate_pct:g}% on {category_name.lower()}, "
                    f"but requires AED {prod.min_monthly_spend_aed:,.0f} of eligible spending in the prior calendar month."
                )
                why_higher_may_not_apply = (
                    f"Based on your available prior-month records, eligible spending has not reached "
                    f"AED {prod.min_monthly_spend_aed:,.0f}."
                )
                notes.append(why_higher_may_not_apply)
            elif not before["min_spend_met"] and after["min_spend_met"]:
                if meta["retrospective_qualification"] and unlock_bonus > ZERO:
                    plain_reason = (
                        f"This purchase takes your eligible spending over AED {prod.min_monthly_spend_aed:,.0f}, "
                        f"qualifying this purchase at {current_rate_pct:g}% and retrospectively unlocking "
                        f"AED {money_float(unlock_bonus):,.2f} on earlier eligible purchases in this {meta['qualification_period_label'].lower()}."
                    )
                else:
                    plain_reason = (
                        f"This purchase brings your eligible spending to AED {money_float(after['qualified_spend_aed']):,.2f}, "
                        f"meeting the AED {prod.min_monthly_spend_aed:,.0f} threshold for {current_rate_pct:g}%."
                    )
                notes.append(plain_reason)
            elif not after["min_spend_met"]:
                plain_reason = (
                    f"This card offers up to {max_possible_rate_pct:g}% on {category_name.lower()}. "
                    f"Based on your available spending records, you have not yet reached the required "
                    f"eligible spending of AED {prod.min_monthly_spend_aed:,.0f}, so the {current_rate_pct:g}% rate applies."
                )
                why_higher_may_not_apply = (
                    f"Eligible spending in this {meta['qualification_period_label'].lower()} is currently "
                    f"AED {money_float(before['qualified_spend_aed']):,.2f} "
                    f"(AED {money_float(after['qualified_spend_aed']):,.2f} after this purchase), "
                    f"which is AED {money_float(after['remaining_to_min_spend_aed']):,.2f} below the "
                    f"AED {prod.min_monthly_spend_aed:,.0f} requirement."
                )
                notes.append(why_higher_may_not_apply)
            elif hyp_item and (hyp_item.get("capped_by_category") or hyp_item.get("capped_by_total")):
                cap_msg = (
                    "the monthly category cashback cap has been partially or fully used"
                    if hyp_item.get("capped_by_category")
                    else "the card's total monthly cashback cap has been partially or fully used"
                )
                plain_reason = (
                    f"This card normally earns {max_possible_rate_pct:g}% on {category_name.lower()}, "
                    f"but {cap_msg}, reducing the estimated reward on this purchase to AED {money_float(direct_reward):,.2f}."
                )
                why_higher_may_not_apply = f"Reward was trimmed because {cap_msg}."
                notes.append(why_higher_may_not_apply)
            elif direct_reward <= ZERO:
                plain_reason = (
                    f"This purchase is estimated to earn AED 0.00 on {prod.product_name} "
                    f"({hyp_item.get('mcc_note') if hyp_item else 'excluded or 0% rate'})."
                )
                why_higher_may_not_apply = plain_reason
            else:
                plain_reason = (
                    f"Earns an estimated {current_rate_pct:g}% on {category_name.lower()} "
                    f"(AED {money_float(direct_reward):,.2f} on AED {money_float(amt):,.2f})."
                )

            if freshness["status"] in ("missing", "outdated") and consider_current_month_usage and prod.min_monthly_spend_aed > 0:
                why_higher_may_not_apply = (
                    (why_higher_may_not_apply + " " if why_higher_may_not_apply else "")
                    + "Note: Statement records for this card are missing or outdated, so actual bank-tracked spending may be higher."
                )

            breakdown_rows = [
                {"label": "Purchase amount", "value": f"AED {money_float(amt):,.2f}"},
                {"label": "Applicable cashback rate", "value": f"{current_rate_pct:g}%"},
                {"label": "Estimated cashback on this purchase", "value": f"AED {money_float(direct_reward):,.2f}"},
            ]
            if unlock_bonus > ZERO:
                breakdown_rows.append(
                    {
                        "label": "Retrospective cashback unlocked on earlier spend",
                        "value": f"+AED {money_float(unlock_bonus):,.2f}",
                    }
                )
                breakdown_rows.append(
                    {
                        "label": "Total estimated impact",
                        "value": f"AED {money_float(marginal):,.2f}",
                    }
                )
            if potential_higher_reward > direct_reward:
                breakdown_rows.append(
                    {
                        "label": f"Potential higher reward (at {max_possible_rate_pct:g}%)",
                        "value": f"AED {money_float(potential_higher_reward):,.2f}",
                    }
                )

            cycle_start, cycle_end = _statement_cycle_dates(card.billing_cycle_day or 1, self.as_of_date)

            owned_results.append(
                {
                    "card_id": card.id,
                    "card_label": f"{card.bank} — {card.name} (*{card.last4})",
                    "display_name": f"{prod.product_name} ending {card.last4}",
                    "last4": card.last4,
                    "product_id": prod.id,
                    "bank": prod.bank,
                    "product_name": prod.product_name,
                    "reward_type": prod.reward_type,
                    "is_owned": True,
                    "marginal_cashback_aed": money_float(marginal),
                    "direct_transaction_cashback_aed": money_float(direct_reward),
                    "min_spend_unlock_bonus_aed": money_float(unlock_bonus),
                    "effective_rate_pct": eff_rate,
                    "headline_rule_rate_pct": current_rate_pct,
                    "current_rate_pct": current_rate_pct,
                    "max_possible_rate_pct": max_possible_rate_pct,
                    "potential_higher_reward_aed": money_float(potential_higher_reward),
                    "plain_english_reason": plain_reason,
                    "why_higher_rate_may_not_apply": why_higher_may_not_apply,
                    "calculation_breakdown": breakdown_rows,
                    "calculation": hyp_item["calculation"] if hyp_item else "",
                    "interaction_notes": notes,
                    "min_spend_status": {
                        "required_aed": float(prod.min_monthly_spend_aed or 0.0),
                        "current_eligible_spend_aed": money_float(before["qualified_spend_aed"]),
                        "eligible_spend_after_purchase_aed": money_float(after["qualified_spend_aed"]),
                        "remaining_before_aed": money_float(before["remaining_to_min_spend_aed"]),
                        "remaining_after_purchase_aed": money_float(after["remaining_to_min_spend_aed"]),
                        "is_met_before": before["min_spend_met"],
                        "is_met_after": after["min_spend_met"],
                        "qualification_period_type": meta["qualification_period_type"],
                        "qualification_period_label": meta["qualification_period_label"],
                        "retrospective_qualification": meta["retrospective_qualification"],
                        "cycle_window": (
                            f"{cycle_start.strftime('%d %b')} – {cycle_end.strftime('%d %b %Y')}"
                            if meta["qualification_period_type"] == "statement_cycle"
                            else format_month_label(active_mk) if active_mk else self.as_of_date.strftime("%B %Y")
                        ),
                    },
                    "data_freshness": freshness,
                    "mcc_confidence": hyp_item["mcc_confidence"] if hyp_item else "inferred_from_category",
                    "mcc_uncertain": (hyp_item["mcc_confidence"] != "explicit_mcc") if hyp_item else True,
                    "mcc_note": hyp_item.get("mcc_note") if hyp_item else MCC_UNCERTAINTY_NOTICE,
                    "official_source_url": prod.official_source_url,
                    "last_verified_date": prod.last_verified_date.isoformat() if prod.last_verified_date else None,
                }
            )

        owned_results.sort(
            key=lambda r: (
                -r["marginal_cashback_aed"],
                -r["direct_transaction_cashback_aed"],
                -r["max_possible_rate_pct"],
                r["card_id"],
            )
        )

        best = owned_results[0] if owned_results else None
        earns_any_cashback = bool(best and best["marginal_cashback_aed"] > 0)

        return {
            "query": {
                "category_name": category_name,
                "normalized_category": norm_category,
                "amount_aed": money_float(amt),
                "spend_scope": hypothetical.spend_scope,
                "location_label": (
                    "United Arab Emirates (Domestic AED)"
                    if hypothetical.spend_scope == "domestic"
                    else "International (Non-AED)"
                ),
                "merchant_name": merchant_name,
                "explicit_mcc": explicit_mcc,
                "considered_month": active_mk if consider_current_month_usage else None,
            },
            "has_owned_linked_cards": len(owned_results) > 0,
            "earns_any_cashback": earns_any_cashback,
            "no_cashback_message": (
                None
                if earns_any_cashback or not owned_results
                else "None of your connected cards currently earn estimated cashback on this purchase based on your available spending records and issuer terms."
            ),
            "recommended_card": best,
            "owned_card_rankings": owned_results,
            "data_warnings": list(dict.fromkeys(data_warnings)),
            "mcc_uncertainty_notice": None if explicit_mcc else MCC_UNCERTAINTY_NOTICE,
            "disclaimer": OFFICIAL_DISCLAIMER,
        }

    # --- Portfolio-Coherent Monthly Optimal Allocation (Respects Thresholds & Caps Together) ---

    def _optimize_owned_month_allocation(
        self,
        events: List[SpendEvent],
        refunds_total: Decimal,
        active_mk: Optional[str] = None,
    ) -> Tuple[Decimal, Dict[int, Tuple[int, Decimal, str, float]]]:
        """
        Compute the best achievable cashback across ONLY the user's owned linked cards
        respecting simultaneous minimum spending thresholds, per-category caps, and total caps
        (never independently maximising each transaction in a way that violates card rules).
        Returns (best_total_cashback_aed, {tx_id: (best_card_id, reward_aed, calculation, rate_pct)}).
        """
        if not self.owned_linked or not events:
            return ZERO, {}

        prior_by_card: Dict[int, Optional[Decimal]] = {}
        for card, prod in self.owned_linked:
            meta = _product_meta(prod)
            prior_by_card[card.id] = (
                self._prior_month_spend_for_card(card.id, active_mk)
                if meta["qualification_period_type"] == "prior_calendar_month"
                else None
            )

        # Candidate A: Single-card concentration for each owned card (catches threshold unlocks)
        best_total = Decimal("-1")
        best_assignment: Dict[int, Tuple[int, Decimal, str, float]] = {}

        for card, prod in self.owned_linked:
            sim = simulate_product_month(
                prod,
                events,
                refunds_total,
                as_of_date=self.as_of_date,
                prior_period_qualified_spend_aed=prior_by_card.get(card.id),
            )
            if sim["total_earned_aed"] > best_total:
                best_total = sim["total_earned_aed"]
                best_assignment = {
                    it["tx_id"]: (card.id, D(it["final_reward_aed"]), it["calculation"], it["applied_rate_pct"])
                    for it in sim["item_results"]
                    if it["tx_id"] is not None
                }

        # Candidate B: Multi-card greedy marginal allocation (if >= 2 linked cards)
        if len(self.owned_linked) >= 2:
            sorted_evs = sorted(events, key=lambda e: (-e.amount, e.date, e.tx_id or 0))
            assigned_by_card: Dict[int, List[SpendEvent]] = defaultdict(list)

            for ev in sorted_evs:
                best_cid = self.owned_linked[0][0].id
                best_delta = Decimal("-1")
                best_rate_tie = Decimal("-1")
                for card, prod in self.owned_linked:
                    cur_list = assigned_by_card[card.id]
                    before = simulate_product_month(
                        prod,
                        cur_list,
                        ZERO,
                        as_of_date=self.as_of_date,
                        prior_period_qualified_spend_aed=prior_by_card.get(card.id),
                    )
                    after = simulate_product_month(
                        prod,
                        cur_list + [ev],
                        ZERO,
                        as_of_date=self.as_of_date,
                        prior_period_qualified_spend_aed=prior_by_card.get(card.id),
                    )
                    delta = q2(after["total_earned_aed"] - before["total_earned_aed"])
                    res_rule = resolve_rule_for_event(prod, ev)
                    tie_rate = res_rule["rate_pct"]
                    if delta > best_delta or (delta == best_delta and tie_rate > best_rate_tie):
                        best_delta = delta
                        best_rate_tie = tie_rate
                        best_cid = card.id
                assigned_by_card[best_cid].append(ev)

            # Evaluate full greedy allocation with refunds proportionally applied to largest-spend card
            greedy_total = ZERO
            greedy_map: Dict[int, Tuple[int, Decimal, str, float]] = {}
            top_spend_cid = max(
                assigned_by_card.keys(),
                key=lambda cid: sum((e.amount for e in assigned_by_card[cid]), ZERO),
                default=None,
            )
            for card, prod in self.owned_linked:
                c_evs = assigned_by_card.get(card.id, [])
                if not c_evs:
                    continue
                c_ref = refunds_total if card.id == top_spend_cid else ZERO
                sim = simulate_product_month(
                    prod,
                    c_evs,
                    c_ref,
                    as_of_date=self.as_of_date,
                    prior_period_qualified_spend_aed=prior_by_card.get(card.id),
                )
                greedy_total = q2(greedy_total + sim["total_earned_aed"])
                for it in sim["item_results"]:
                    if it["tx_id"] is not None:
                        greedy_map[it["tx_id"]] = (
                            card.id,
                            D(it["final_reward_aed"]),
                            it["calculation"],
                            it["applied_rate_pct"],
                        )

            if greedy_total > best_total:
                best_total = greedy_total
                best_assignment = greedy_map

            # Candidate C: Threshold-aware seeding for each card with a minimum spend requirement
            # Catches cases where routing a neutral purchase to Card B unlocks Card B's higher category rate
            def _eval_assignment(amap: Dict[int, List[SpendEvent]]) -> Tuple[Decimal, Dict[int, Tuple[int, Decimal, str, float]]]:
                tot = ZERO
                out_map: Dict[int, Tuple[int, Decimal, str, float]] = {}
                top_cid = max(
                    (cid for cid, lst in amap.items() if lst),
                    key=lambda cid: sum((e.amount for e in amap[cid]), ZERO),
                    default=None,
                )
                for c_obj, p_obj in self.owned_linked:
                    c_list = amap.get(c_obj.id, [])
                    if not c_list:
                        continue
                    c_ref = refunds_total if c_obj.id == top_cid else ZERO
                    s = simulate_product_month(
                        p_obj,
                        c_list,
                        c_ref,
                        as_of_date=self.as_of_date,
                        prior_period_qualified_spend_aed=prior_by_card.get(c_obj.id),
                    )
                    tot = q2(tot + s["total_earned_aed"])
                    for it in s["item_results"]:
                        if it["tx_id"] is not None:
                            out_map[it["tx_id"]] = (
                                c_obj.id,
                                D(it["final_reward_aed"]),
                                it["calculation"],
                                it["applied_rate_pct"],
                            )
                return tot, out_map

            for seed_card, seed_prod in self.owned_linked:
                min_req = D(seed_prod.min_monthly_spend_aed)
                if min_req <= ZERO:
                    continue
                # Score each event by advantage on seed_prod vs best alternative card (rate pct)
                scored = []
                for ev in events:
                    r_seed = resolve_rule_for_event(seed_prod, ev)["rate_pct"]
                    r_other = max(
                        (
                            resolve_rule_for_event(p_o, ev)["rate_pct"]
                            for c_o, p_o in self.owned_linked
                            if c_o.id != seed_card.id
                        ),
                        default=ZERO,
                    )
                    scored.append((r_seed - r_other, r_seed, ev.amount, ev))
                scored.sort(key=lambda x: (-x[0], -x[1], -x[2]))

                seeded_map: Dict[int, List[SpendEvent]] = defaultdict(list)
                seed_spend = ZERO
                remaining_evs: List[SpendEvent] = []
                for adv, _rs, _amt, ev in scored:
                    if adv > ZERO or seed_spend < min_req:
                        seeded_map[seed_card.id].append(ev)
                        seed_spend = q2(seed_spend + ev.amount)
                    else:
                        remaining_evs.append(ev)

                # Greedily place remaining events on best card
                for ev in remaining_evs:
                    b_cid = self.owned_linked[0][0].id
                    b_delta = Decimal("-1")
                    for c_obj, p_obj in self.owned_linked:
                        cur_l = seeded_map[c_obj.id]
                        bef = simulate_product_month(
                            p_obj, cur_l, ZERO, as_of_date=self.as_of_date, prior_period_qualified_spend_aed=prior_by_card.get(c_obj.id)
                        )
                        aft = simulate_product_month(
                            p_obj, cur_l + [ev], ZERO, as_of_date=self.as_of_date, prior_period_qualified_spend_aed=prior_by_card.get(c_obj.id)
                        )
                        dl = q2(aft["total_earned_aed"] - bef["total_earned_aed"])
                        if dl > b_delta:
                            b_delta = dl
                            b_cid = c_obj.id
                    seeded_map[b_cid].append(ev)

                cand_total, cand_map = _eval_assignment(seeded_map)
                if cand_total > best_total:
                    best_total = cand_total
                    best_assignment = cand_map

        return max(ZERO, best_total), best_assignment

    # --- Complete Audited Portfolio Overview (Powers All 4 Tabs) ---

    def build_overview(self, requested_month: Optional[str] = None) -> Dict[str, Any]:
        active_mk = self._active_reporting_month(requested_month)
        by_card, refunds_by_card, all_events, excluded_txs = self._month_events_by_card(active_mk)
        active_month_meta = self.ledger.get(active_mk) if active_mk else None

        # Date range for reporting month
        reporting_date_range = None
        if active_mk and len(active_mk) == 7:
            ry, rm = int(active_mk[:4]), int(active_mk[5:7])
            last_day = calendar.monthrange(ry, rm)[1]
            reporting_date_range = {
                "start": date(ry, rm, 1).isoformat(),
                "end": date(ry, rm, last_day).isoformat(),
                "label": f"{date(ry, rm, 1).strftime('%d %b')} – {date(ry, rm, last_day).strftime('%d %b %Y')}",
            }

        # Run monthly simulation per owned linked card
        cap_tracking: List[Dict[str, Any]] = []
        min_spend_progress: List[Dict[str, Any]] = []
        sim_by_card: Dict[int, Dict[str, Any]] = {}
        actual_earned_total = ZERO
        actual_by_tx: Dict[int, Tuple[int, Decimal, str, float]] = {}

        for card, prod in self.owned_linked:
            meta = _product_meta(prod)
            c_evs = by_card.get(card.id, [])
            c_ref = refunds_by_card.get(card.id, ZERO)
            prior_spend = (
                self._prior_month_spend_for_card(card.id, active_mk)
                if meta["qualification_period_type"] == "prior_calendar_month"
                else None
            )
            sim = simulate_product_month(
                prod,
                c_evs,
                c_ref,
                as_of_date=self.as_of_date,
                prior_period_qualified_spend_aed=prior_spend,
            )
            sim_by_card[card.id] = sim
            actual_earned_total = q2(actual_earned_total + sim["total_earned_aed"])
            for it in sim["item_results"]:
                if it["tx_id"] is not None:
                    actual_by_tx[it["tx_id"]] = (
                        card.id,
                        D(it["final_reward_aed"]),
                        it["calculation"],
                        it["applied_rate_pct"],
                    )

            total_cap = sim["total_cap_aed"]
            total_pct = (
                float(min(Decimal("100"), (sim["total_earned_aed"] / total_cap) * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
                if total_cap and total_cap > ZERO
                else None
            )
            cap_tracking.append(
                {
                    "card_id": card.id,
                    "card_label": f"{card.bank} — {card.name} (*{card.last4})",
                    "product_name": prod.product_name,
                    "reward_type": prod.reward_type,
                    "earned_aed": money_float(sim["total_earned_aed"]),
                    "total_cap_aed": money_float(total_cap) if total_cap is not None else None,
                    "total_cap_remaining_aed": (
                        money_float(sim["total_cap_remaining_aed"])
                        if sim["total_cap_remaining_aed"] is not None
                        else None
                    ),
                    "total_cap_pct_used": total_pct,
                    "is_total_capped": bool(
                        sim["total_cap_remaining_aed"] is not None and sim["total_cap_remaining_aed"] <= ZERO
                    ),
                    "category_caps": sim["category_caps"],
                    "qualification_period_label": meta["qualification_period_label"],
                }
            )

            ms_req = sim["min_spend_aed"]
            ms_pct = (
                float(min(Decimal("100"), (sim["qualified_spend_aed"] / ms_req) * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
                if ms_req > ZERO
                else 100.0
            )
            min_spend_progress.append(
                {
                    "card_id": card.id,
                    "card_label": f"{card.bank} — {card.name} (*{card.last4})",
                    "product_name": prod.product_name,
                    "qualified_spend_aed": money_float(sim["qualified_spend_aed"]),
                    "min_monthly_spend_aed": money_float(ms_req),
                    "remaining_to_unlock_aed": money_float(sim["remaining_to_min_spend_aed"]),
                    "progress_pct": ms_pct,
                    "is_met": sim["min_spend_met"],
                    "current_estimated_cashback_aed": money_float(sim["total_earned_aed"]),
                    "potential_cashback_once_met_aed": money_float(sim["potential_if_min_spend_met_aed"]),
                    "locked_cashback_at_risk_aed": money_float(sim["locked_cashback_aed"]),
                    "below_min_spend_rate_pct": float(prod.below_min_spend_rate_pct or 0.0),
                    "qualification_period_label": meta["qualification_period_label"],
                }
            )

        # Tab 4 (My Cards): Enriched connected & unmatched cards with smart suggestions
        user_cards_summary = []
        for c in self.user_cards:
            prod = self.active_products.get(c.reward_product_id) if c.reward_product_id else None
            freshness = self._card_freshness(c, active_mk)
            cycle_s, cycle_e = _statement_cycle_dates(c.billing_cycle_day or 1, self.as_of_date)

            if prod:
                meta = _product_meta(prod)
                sim = sim_by_card.get(c.id, {})
                max_rates = [
                    {
                        "category_name": r.category_name,
                        "rate_pct": float(r.rate_pct or 0.0),
                        "monthly_cap_aed": float(r.monthly_cap_aed) if r.monthly_cap_aed is not None else None,
                    }
                    for r in (prod.category_rules or [])
                ]
                top_max_rate = max(
                    [r["rate_pct"] for r in max_rates] + [float(prod.base_domestic_rate_pct or 0.0)],
                    default=0.0,
                )
                current_top_rate = (
                    top_max_rate
                    if sim.get("min_spend_met", True)
                    else min(top_max_rate, float(prod.below_min_spend_rate_pct or 0.0))
                )
                user_cards_summary.append(
                    {
                        "card_id": c.id,
                        "name": c.name,
                        "bank": c.bank,
                        "last4": c.last4,
                        "reward_product_id": prod.id,
                        "reward_product_name": prod.product_name,
                        "reward_bank": prod.bank,
                        "reward_type": prod.reward_type,
                        "is_linked": True,
                        "suggested_product": None,
                        "current_eligible_spend_aed": money_float(sim.get("qualified_spend_aed", ZERO)),
                        "min_monthly_spend_aed": float(prod.min_monthly_spend_aed or 0.0),
                        "remaining_min_spend_aed": money_float(sim.get("remaining_to_min_spend_aed", ZERO)),
                        "min_spend_met": bool(sim.get("min_spend_met", True)),
                        "current_rate_pct": current_top_rate,
                        "max_rate_pct": top_max_rate,
                        "base_domestic_rate_pct": float(prod.base_domestic_rate_pct or 0.0),
                        "below_min_spend_rate_pct": float(prod.below_min_spend_rate_pct or 0.0),
                        "max_category_rates": max_rates,
                        "earned_this_period_aed": money_float(sim.get("total_earned_aed", ZERO)),
                        "total_cap_aed": money_float(sim["total_cap_aed"]) if sim.get("total_cap_aed") is not None else None,
                        "remaining_total_cap_aed": (
                            money_float(sim["total_cap_remaining_aed"])
                            if sim.get("total_cap_remaining_aed") is not None
                            else None
                        ),
                        "category_caps": sim.get("category_caps", []),
                        "qualification_period_type": meta["qualification_period_type"],
                        "qualification_period_label": meta["qualification_period_label"],
                        "statement_cycle_dates": f"{cycle_s.strftime('%d %b')} – {cycle_e.strftime('%d %b %Y')}",
                        "last_updated_at": freshness["last_updated_at"],
                        "data_freshness": freshness,
                        "annual_fee_aed": float(prod.annual_fee_aed or 0.0),
                        "annual_fee_waiver_note": prod.annual_fee_waiver_note,
                        "official_source_url": prod.official_source_url,
                        "last_verified_date": prod.last_verified_date.isoformat() if prod.last_verified_date else None,
                        "domestic_conditions": prod.domestic_conditions,
                        "international_conditions": prod.international_conditions,
                        "merchant_exclusions": _safe_json_list(prod.merchant_exclusions_json),
                    }
                )
            else:
                suggestion = _suggest_product_for_card(c, self.active_products)
                user_cards_summary.append(
                    {
                        "card_id": c.id,
                        "name": c.name,
                        "bank": c.bank,
                        "last4": c.last4,
                        "reward_product_id": None,
                        "reward_product_name": None,
                        "reward_bank": None,
                        "reward_type": None,
                        "is_linked": False,
                        "suggested_product": suggestion,
                        "last_updated_at": freshness["last_updated_at"],
                        "data_freshness": freshness,
                    }
                )

        # Tab 2 (My Cashback): Coherent Monthly Allocation + Category Table + Transaction Explanations
        linked_card_ids = {c.id for c, _ in self.owned_linked}
        eligible_events = [e for e in all_events if e.card_id in linked_card_ids]
        eligible_refunds = sum((refunds_by_card.get(cid, ZERO) for cid in linked_card_ids), ZERO)

        optimal_owned_total, optimal_by_tx = self._optimize_owned_month_allocation(
            eligible_events, eligible_refunds, active_mk=active_mk
        )
        missed_month_aed = max(ZERO, q2(optimal_owned_total - actual_earned_total))

        missed_opportunities: List[Dict[str, Any]] = []
        cat_agg: Dict[str, Dict[str, Any]] = {}

        for ev in eligible_events:
            act_cid, act_rew, act_calc, act_rate = actual_by_tx.get(
                ev.tx_id, (ev.card_id, ZERO, "Card unlinked or excluded", 0.0)
            )
            opt_cid, opt_rew, opt_calc, opt_rate = optimal_by_tx.get(
                ev.tx_id, (ev.card_id, act_rew, act_calc, act_rate)
            )
            diff = q2(opt_rew - act_rew)
            act_card = self.cards_by_id.get(act_cid)
            opt_card = self.cards_by_id.get(opt_cid)
            act_prod = self.active_products.get(act_card.reward_product_id) if (act_card and act_card.reward_product_id) else None
            opt_prod = self.active_products.get(opt_card.reward_product_id) if (opt_card and opt_card.reward_product_id) else None

            act_name = f"{act_prod.product_name} ending {act_card.last4}" if (act_prod and act_card) else (f"{act_card.bank} (*{act_card.last4})" if act_card else "Current card")
            opt_name = f"{opt_prod.product_name} ending {opt_card.last4}" if (opt_prod and opt_card) else (f"{opt_card.bank} (*{opt_card.last4})" if opt_card else act_name)

            if opt_cid != act_cid and diff > ZERO:
                reason = (
                    f"{opt_name} earns an estimated {opt_rate:g}% (AED {money_float(opt_rew):,.2f}) "
                    f"vs {act_rate:g}% (AED {money_float(act_rew):,.2f}) on {act_name} within monthly caps and thresholds."
                )
            elif opt_cid == act_cid:
                reason = f"Already on your best connected card for this purchase ({act_rate:g}%)."
            else:
                reason = "Switching cards would not increase total portfolio cashback after caps and minimum spending."

            tx_detail = {
                "tx_id": ev.tx_id,
                "date": ev.date.isoformat(),
                "merchant": ev.description,
                "category_name": ev.category_name,
                "amount_aed": money_float(ev.amount),
                "spend_scope": ev.spend_scope,
                "actual_card_label": act_name,
                "actual_cashback_aed": money_float(act_rew),
                "actual_rate_pct": act_rate,
                "recommended_card_label": opt_name,
                "recommended_cashback_aed": money_float(opt_rew),
                "recommended_rate_pct": opt_rate,
                "potential_difference_aed": money_float(max(ZERO, diff)),
                "reason": reason,
                "actual_calculation": act_calc,
                "optimal_calculation": opt_calc,
            }

            cat_key = ev.category_name or "Other"
            if cat_key not in cat_agg:
                cat_agg[cat_key] = {
                    "category_name": cat_key,
                    "total_spending_aed": ZERO,
                    "estimated_earned_aed": ZERO,
                    "best_achievable_aed": ZERO,
                    "transaction_count": 0,
                    "transactions": [],
                }
            cat_agg[cat_key]["total_spending_aed"] = q2(cat_agg[cat_key]["total_spending_aed"] + ev.amount)
            cat_agg[cat_key]["estimated_earned_aed"] = q2(cat_agg[cat_key]["estimated_earned_aed"] + act_rew)
            cat_agg[cat_key]["best_achievable_aed"] = q2(cat_agg[cat_key]["best_achievable_aed"] + opt_rew)
            cat_agg[cat_key]["transaction_count"] += 1
            cat_agg[cat_key]["transactions"].append(tx_detail)

            if opt_cid != act_cid and diff >= Decimal("0.50"):
                missed_opportunities.append(
                    {
                        "tx_id": ev.tx_id,
                        "date": ev.date.isoformat(),
                        "description": ev.description,
                        "category_name": ev.category_name,
                        "amount_aed": money_float(ev.amount),
                        "spend_scope": ev.spend_scope,
                        "actual_card_label": f"{act_card.bank} (*{act_card.last4})" if act_card else "Current card",
                        "recommended_card_label": f"{opt_card.bank} (*{opt_card.last4})" if opt_card else "Better owned card",
                        "actual_cashback_aed": money_float(act_rew),
                        "optimal_cashback_aed": money_float(opt_rew),
                        "missed_cashback_aed": money_float(diff),
                        "actual_calculation": act_calc,
                        "optimal_calculation": opt_calc,
                        "reason": reason,
                        "mcc_uncertain": True,
                    }
                )

        missed_opportunities.sort(key=lambda x: x["missed_cashback_aed"], reverse=True)

        category_comparison = []
        for cat_key, cdata in cat_agg.items():
            missed_cat = max(ZERO, q2(cdata["best_achievable_aed"] - cdata["estimated_earned_aed"]))
            cdata["transactions"].sort(key=lambda t: (-t["potential_difference_aed"], -t["amount_aed"]))
            category_comparison.append(
                {
                    "category_name": cat_key,
                    "total_spending_aed": money_float(cdata["total_spending_aed"]),
                    "estimated_earned_aed": money_float(cdata["estimated_earned_aed"]),
                    "best_achievable_aed": money_float(cdata["best_achievable_aed"]),
                    "missed_opportunity_aed": money_float(missed_cat),
                    "transaction_count": cdata["transaction_count"],
                    "transactions": cdata["transactions"],
                }
            )
        category_comparison.sort(key=lambda x: (-x["missed_opportunity_aed"], -x["total_spending_aed"]))

        # Tab 1 Cheat Sheet: Current Eligible Rates vs Maximum Possible Rates
        illustrative_amt = Decimal("500.00")
        cheat_sheet_rows = []
        category_recommendations: List[Dict[str, Any]] = []

        for tile in USER_CATEGORY_TILES:
            cat_name = tile["backend_category"]
            tile_label = tile["label"]
            sample_ev = SpendEvent(
                tx_id=-99,
                card_id=None,
                date=self.as_of_date,
                description=tile_label,
                category_name=cat_name,
                amount=illustrative_amt,
                spend_scope="domestic",
            )
            current_ranked = []
            max_ranked = []

            for card, prod in self.owned_linked:
                meta = _product_meta(prod)
                res = resolve_rule_for_event(prod, sample_ev)
                max_rate = float(res["rate_pct"])

                # Simulate current eligible marginal rate using actual period usage & caps
                existing_evs = by_card.get(card.id, [])
                existing_ref = refunds_by_card.get(card.id, ZERO)
                prior_spend = (
                    self._prior_month_spend_for_card(card.id, active_mk)
                    if meta["qualification_period_type"] == "prior_calendar_month"
                    else None
                )
                before_s = sim_by_card.get(card.id) or simulate_product_month(
                    prod, existing_evs, existing_ref, as_of_date=self.as_of_date, prior_period_qualified_spend_aed=prior_spend
                )
                after_s = simulate_product_month(
                    prod, existing_evs + [sample_ev], existing_ref, as_of_date=self.as_of_date, prior_period_qualified_spend_aed=prior_spend
                )
                hyp = next((i for i in after_s["item_results"] if i["tx_id"] == -99), None)
                curr_direct = D(hyp["final_reward_aed"]) if hyp else ZERO
                curr_eff_rate = float(((curr_direct / illustrative_amt) * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
                is_conditional = (curr_eff_rate < max_rate) and (
                    (not before_s["min_spend_met"]) or bool(hyp and (hyp["capped_by_category"] or hyp["capped_by_total"]))
                )
                condition_note = None
                if is_conditional and not before_s["min_spend_met"]:
                    condition_note = (
                        f"Requires AED {prod.min_monthly_spend_aed:,.0f} eligible spend per "
                        f"{meta['qualification_period_label'].lower()} (currently {curr_eff_rate:g}% vs up to {max_rate:g}%)."
                    )
                elif is_conditional and hyp and (hyp["capped_by_category"] or hyp["capped_by_total"]):
                    condition_note = f"Monthly cap limits this AED 500 illustrative purchase to {curr_eff_rate:g}%."

                entry_base = {
                    "card_id": card.id,
                    "card_label": f"{card.bank} — {card.name} (*{card.last4})",
                    "display_name": f"{prod.product_name} ending {card.last4}",
                    "product_name": prod.product_name,
                    "rate_pct": max_rate,
                    "current_rate_pct": curr_eff_rate,
                    "max_possible_rate_pct": max_rate,
                    "monthly_cap_aed": (
                        money_float(res["monthly_cap_aed"]) if res["monthly_cap_aed"] is not None else None
                    ),
                    "min_monthly_spend_aed": float(prod.min_monthly_spend_aed or 0.0),
                    "is_conditional": is_conditional,
                    "condition_note": condition_note,
                    "mcc_codes": res["mcc_codes"],
                    "mcc_note": res["mcc_note"],
                }
                current_ranked.append(entry_base)
                max_ranked.append(entry_base)

            current_ranked.sort(key=lambda x: (-x["current_rate_pct"], -x["max_possible_rate_pct"], x["min_monthly_spend_aed"]))
            max_ranked.sort(key=lambda x: (-x["max_possible_rate_pct"], x["min_monthly_spend_aed"]))

            if current_ranked:
                cheat_sheet_rows.append(
                    {
                        "category_id": tile["id"],
                        "category_label": tile_label,
                        "illustrative_amount_aed": money_float(illustrative_amt),
                        "best_current_card": current_ranked[0],
                        "best_max_card": max_ranked[0],
                    }
                )
                # Keep backward-compatible category_recommendations structure
                if tile["id"] != "Online Shopping":
                    category_recommendations.append(
                        {
                            "category_name": cat_name,
                            "best_owned_card": max_ranked[0],
                            "runner_up_owned_card": max_ranked[1] if len(max_ranked) > 1 else None,
                        }
                    )

        # Tab 3 (Compare Cards): Annual Estimated Reward Comparison on ONE shared eligible dataset
        # Use up to last 3 complete months when available; otherwise fall back to all available months with clear warning.
        complete_mks = [mk for mk in sorted(self.ledger.keys()) if self.ledger[mk]["is_complete"]]
        all_mks = sorted(self.ledger.keys())
        used_incomplete_months = False
        if complete_mks:
            sample_mks = complete_mks[-3:]
        else:
            sample_mks = all_mks[-3:]
            used_incomplete_months = len(sample_mks) > 0

        limited_history_warning = None
        if not sample_mks:
            limited_history_warning = "Import at least one credit card statement to estimate annual rewards from your real spending."
        elif len(sample_mks) < 3 or used_incomplete_months:
            limited_history_warning = (
                f"Limited history: Annual estimates are projected from {len(sample_mks)} "
                f"{'month' if len(sample_mks) == 1 else 'months'} of available spending"
                + (" (including an incomplete month)" if used_incomplete_months else "")
                + ". Projections are estimates, not guaranteed rewards, and improve as you import more statements."
            )

        # Preload the EXACT SAME shared eligible spending dataset for every compared card
        shared_month_datasets: List[Dict[str, Any]] = []
        total_shared_tx_count = 0
        total_shared_spend = ZERO
        for mk in sample_mks:
            _, m_ref_by_card, m_all_evs, _ = self._month_events_by_card(mk)
            m_ref = sum(m_ref_by_card.values(), ZERO)
            m_spend = max(ZERO, q2(sum((e.amount for e in m_all_evs), ZERO) - m_ref))
            total_shared_tx_count += len(m_all_evs)
            total_shared_spend = q2(total_shared_spend + m_spend)
            shared_month_datasets.append(
                {
                    "month": mk,
                    "label": self.ledger[mk]["label"],
                    "is_complete": self.ledger[mk]["is_complete"],
                    "events": m_all_evs,
                    "refunds": m_ref,
                    "eligible_spend_aed": money_float(m_spend),
                    "transaction_count": len(m_all_evs),
                }
            )

        num_sample_months = len(sample_mks)
        annual_scale = Decimal("12") / Decimal(str(max(1, num_sample_months))) if num_sample_months else ZERO
        projected_annual_spend = q2(total_shared_spend * annual_scale) if num_sample_months else ZERO

        owned_cards_by_product: Dict[int, List[str]] = defaultdict(list)
        for c, p in self.owned_linked:
            owned_cards_by_product[p.id].append(f"{c.bank} ending {c.last4}")

        owned_annual_rows = []
        catalog_annual_rows = []

        for prod in self.active_products.values():
            meta = _product_meta(prod)
            gross_window = ZERO
            cat_totals: Dict[str, Dict[str, Any]] = {}
            monthly_breakdown = []
            sample_tx_rows = []

            prev_sim_spend: Optional[Decimal] = None
            for ds in shared_month_datasets:
                prior_arg = prev_sim_spend if meta["qualification_period_type"] == "prior_calendar_month" else None
                sim = simulate_product_month(
                    prod,
                    ds["events"],
                    ds["refunds"],
                    as_of_date=self.as_of_date,
                    prior_period_qualified_spend_aed=prior_arg,
                )
                prev_sim_spend = sim["current_period_spend_aed"]
                m_earned = sim["total_earned_aed"]
                gross_window = q2(gross_window + m_earned)
                monthly_breakdown.append(
                    {
                        "month": ds["month"],
                        "label": ds["label"],
                        "is_complete": ds["is_complete"],
                        "eligible_spend_aed": ds["eligible_spend_aed"],
                        "transaction_count": ds["transaction_count"],
                        "estimated_cashback_aed": money_float(m_earned),
                        "min_spend_met": sim["min_spend_met"],
                    }
                )
                for it in sim["item_results"]:
                    ck = it["category_name"] or "Other"
                    if ck not in cat_totals:
                        cat_totals[ck] = {"category_name": ck, "spend_aed": ZERO, "reward_aed": ZERO, "tx_count": 0}
                    cat_totals[ck]["spend_aed"] = q2(cat_totals[ck]["spend_aed"] + D(it["amount_aed"]))
                    cat_totals[ck]["reward_aed"] = q2(cat_totals[ck]["reward_aed"] + D(it["final_reward_aed"]))
                    cat_totals[ck]["tx_count"] += 1
                    sample_tx_rows.append(
                        {
                            "date": it["date"],
                            "merchant": it["description"],
                            "category_name": ck,
                            "amount_aed": it["amount_aed"],
                            "applied_rate_pct": it["applied_rate_pct"],
                            "estimated_cashback_aed": it["final_reward_aed"],
                        }
                    )

            avg_monthly = q2(gross_window / Decimal(str(num_sample_months))) if num_sample_months else ZERO
            annual_gross = q2(avg_monthly * Decimal("12")) if num_sample_months else ZERO

            # Evaluate verified annual fee waiver conditions cleanly
            listed_fee = D(prod.annual_fee_aed)
            waiver_threshold = meta.get("annual_fee_waiver_spend_aed")
            fee_waived = bool(
                listed_fee > ZERO
                and waiver_threshold is not None
                and num_sample_months > 0
                and projected_annual_spend >= waiver_threshold
            )
            effective_annual_fee = ZERO if fee_waived else listed_fee
            net_annual = q2(annual_gross - effective_annual_fee)
            is_owned = prod.id in owned_cards_by_product

            cat_breakdown_list = sorted(
                [
                    {
                        "category_name": v["category_name"],
                        "spend_aed": money_float(v["spend_aed"]),
                        "estimated_cashback_aed": money_float(v["reward_aed"]),
                        "transaction_count": v["tx_count"],
                    }
                    for v in cat_totals.values()
                ],
                key=lambda x: (-x["estimated_cashback_aed"], -x["spend_aed"]),
            )
            sample_tx_rows.sort(key=lambda x: (-x["estimated_cashback_aed"], -x["amount_aed"]))

            # Plain-English step-by-step calculation breakdown
            explanation_steps = []
            if num_sample_months > 0:
                month_word = "month" if num_sample_months == 1 else "months"
                explanation_steps.append(
                    f"We analysed {num_sample_months} {month_word} of your eligible purchases ({total_shared_tx_count} transactions)."
                )
                explanation_steps.append(
                    f"Estimated cashback over {num_sample_months} {month_word}: AED {money_float(gross_window):,.2f}"
                )
                explanation_steps.append(
                    f"Average monthly cashback: AED {money_float(gross_window):,.2f} / {num_sample_months} = AED {money_float(avg_monthly):,.2f}"
                )
                explanation_steps.append(
                    f"Estimated annual cashback: AED {money_float(avg_monthly):,.2f} × 12 = AED {money_float(annual_gross):,.2f}"
                )
                if fee_waived:
                    explanation_steps.append(
                        f"Annual fee: AED 0.00 (listed AED {money_float(listed_fee):,.2f} waived because projected annual spend AED {money_float(projected_annual_spend):,.2f} exceeds AED {money_float(waiver_threshold):,.0f})"
                    )
                else:
                    explanation_steps.append(f"Annual fee: AED {money_float(effective_annual_fee):,.2f}")
                explanation_steps.append(f"Estimated net annual benefit: AED {money_float(net_annual):,.2f}")
            else:
                explanation_steps.append(
                    f"Upload at least one statement to estimate annual rewards. Listed annual fee: AED {money_float(listed_fee):,.2f}."
                )

            row = {
                "product_id": prod.id,
                "bank": prod.bank,
                "product_name": prod.product_name,
                "reward_type": prod.reward_type,
                "is_owned": is_owned,
                "owned_card_labels": owned_cards_by_product.get(prod.id, []),
                "months_analyzed": [
                    {"month": d["month"], "label": d["label"], "is_complete": d["is_complete"]}
                    for d in shared_month_datasets
                ],
                "eligible_transactions_count": total_shared_tx_count,
                "estimated_window_cashback_aed": money_float(gross_window),
                "estimated_monthly_cashback_aed": money_float(avg_monthly),
                "estimated_annual_gross_aed": money_float(annual_gross),
                "listed_annual_fee_aed": money_float(listed_fee),
                "annual_fee_waived": fee_waived,
                "annual_fee_aed": money_float(effective_annual_fee),
                "annual_fee_waiver_note": prod.annual_fee_waiver_note,
                "estimated_annual_net_aed": money_float(net_annual),
                "min_monthly_spend_aed": float(prod.min_monthly_spend_aed or 0.0),
                "monthly_cashback_cap_aed": (
                    float(prod.monthly_cashback_cap_aed) if prod.monthly_cashback_cap_aed is not None else None
                ),
                "qualification_period_label": meta["qualification_period_label"],
                "redemption_value_note": meta["redemption_value_note"],
                "official_source_url": prod.official_source_url,
                "last_verified_date": prod.last_verified_date.isoformat() if prod.last_verified_date else None,
                "explanation_steps": explanation_steps,
                "monthly_breakdown": monthly_breakdown,
                "category_breakdown": cat_breakdown_list,
                "sample_transactions": sample_tx_rows[:25],
                "calculation": " ".join(explanation_steps),
                "commercial_info": {
                    "is_referral_partner": bool(prod.is_referral_partner),
                    "referral_url": prod.referral_url,
                    "referral_disclosure": prod.referral_disclosure,
                },
            }
            if is_owned:
                owned_annual_rows.append(row)
            else:
                catalog_annual_rows.append(row)

        owned_annual_rows.sort(key=lambda r: (-r["estimated_annual_net_aed"], r["annual_fee_aed"]))
        catalog_annual_rows.sort(key=lambda r: (-r["estimated_annual_net_aed"], r["annual_fee_aed"]))
        all_annual_rows = sorted(
            owned_annual_rows + catalog_annual_rows,
            key=lambda r: (-r["estimated_annual_net_aed"], r["annual_fee_aed"]),
        )

        # Period distinction notice when monthly report has 0 eligible txns but annual simulation has history
        period_distinction_note = None
        if len(eligible_events) == 0 and total_shared_tx_count > 0:
            hist_labels = ", ".join(d["label"] for d in shared_month_datasets)
            period_distinction_note = (
                f"Your selected monthly report ({format_month_label(active_mk) if active_mk else 'current month'}) has "
                f"0 eligible transactions, while annual card comparisons below use {total_shared_tx_count} historical "
                f"eligible transactions from {hist_labels}."
            )

        return {
            "currency": "AED",
            "reporting_month": active_mk,
            "reporting_label": format_month_label(active_mk) if active_mk else None,
            "reporting_date_range": reporting_date_range,
            "is_complete_month": active_month_meta["is_complete"] if active_month_meta else False,
            "available_months": [
                {
                    "month": mk,
                    "label": self.ledger[mk]["label"],
                    "is_complete": self.ledger[mk]["is_complete"],
                }
                for mk in sorted(self.ledger.keys(), reverse=True)
            ],
            "user_cards": user_cards_summary,
            "total_cards_count": len(self.user_cards),
            "linked_cards_count": len(self.owned_linked),
            "verified_catalog_count": len(self.active_products),
            "monthly_opportunity": {
                "is_estimated": True,
                "issuer_confirmed_cashback_aed": None,
                "actual_estimated_cashback_aed": money_float(actual_earned_total),
                "optimal_owned_cashback_aed": money_float(optimal_owned_total),
                "estimated_missed_cashback_aed": money_float(missed_month_aed),
                "annualized_missed_opportunity_aed": money_float(q2(missed_month_aed * Decimal("12"))),
                "eligible_transactions_count": len(eligible_events),
                "linked_cards_analyzed_count": len(self.owned_linked),
                "category_comparison": category_comparison,
                "missed_switches": missed_opportunities[:25],
                "excluded_transactions": excluded_txs[:50],
                "excluded_transactions_count": len(excluded_txs),
                "plain_english_summary": (
                    f"You could have earned AED {money_float(missed_month_aed):,.2f} more by using different cards you already own for the same purchases."
                    if missed_month_aed > ZERO and len(eligible_events) > 0
                    else (
                        "Great job — based on your connected cards and available records, you already used the highest-earning cards for your purchases this month."
                        if len(eligible_events) > 0 and len(self.owned_linked) >= 2
                        else (
                            "Connect at least 2 of your cards in My Cards to see if switching cards could earn more cashback."
                            if len(eligible_events) > 0
                            else "No eligible transactions found for this period."
                        )
                    )
                ),
                "note": (
                    "Compares estimated cashback earned on the cards you used vs optimal routing strictly across cards you already own, respecting minimum spending thresholds and monthly caps."
                    if len(self.owned_linked) >= 2
                    else (
                        "Connect at least 2 of your cards to compare cross-card missed cashback."
                        if len(self.owned_linked) == 1
                        else "Connect your UAE credit cards in My Cards to unlock personalised cashback tracking."
                    )
                ),
            },
            "cheat_sheet": {
                "illustrative_amount_aed": money_float(illustrative_amt),
                "default_mode": "current",
                "rows": cheat_sheet_rows,
            },
            "category_recommendations": category_recommendations,
            "annual_reward_comparison": {
                "months_sampled": num_sample_months,
                "months_analyzed": [
                    {
                        "month": d["month"],
                        "label": d["label"],
                        "is_complete": d["is_complete"],
                        "eligible_spend_aed": d["eligible_spend_aed"],
                        "transaction_count": d["transaction_count"],
                    }
                    for d in shared_month_datasets
                ],
                "total_eligible_transactions": total_shared_tx_count,
                "total_eligible_spend_aed": money_float(total_shared_spend),
                "projected_annual_spend_aed": money_float(projected_annual_spend),
                "limited_history_warning": limited_history_warning,
                "period_distinction_note": period_distinction_note,
                "owned_cards": owned_annual_rows,
                "catalog_benchmark": catalog_annual_rows,
                "all_cards": all_annual_rows,
                "ranking_methodology": (
                    "Every card is simulated on the exact same eligible spending history, accounting for minimum spending, "
                    "caps, exclusions, and annual fee waivers. Ranked strictly by estimated net annual benefit — commercial "
                    "referral relationships never influence rankings."
                ),
            },
            "cap_tracking": cap_tracking,
            "min_spend_progress": min_spend_progress,
            "mcc_uncertainty_notice": MCC_UNCERTAINTY_NOTICE,
            "disclaimer": OFFICIAL_DISCLAIMER,
        }
