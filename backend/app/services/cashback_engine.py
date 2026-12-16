"""
CardWise — Cashback Optimiser Calculation Engine (Premium Feature).

Design guarantees:
  1. Uses exact Decimal arithmetic (`Decimal`, quantized to 2dp `ROUND_HALF_UP`).
  2. Activates ONLY verified product rules (`is_active == True`,
     `verification_status == 'verified'`, `official_source_url` present,
     `last_verified_date` present, and within promotional validity dates if set).
  3. Models full interactions between minimum monthly spend thresholds,
     per-category monthly cashback caps, total monthly cashback caps,
     domestic/international spend scope, and merchant exclusions.
  4. Reuses `SavingsInsightsEngine` transaction classification so card repayments,
     merchant refunds, bank fees, EMIs, and overlapping statement duplicates are
     handled consistently without inflating rewards.
  5. Prioritises cards the user ALREADY owns; commercial referral metadata
     (`is_referral_partner`, `referral_url`) is NEVER used in scoring or ranking.
  6. Explicitly communicates MCC uncertainty whenever 4-digit MCCs are inferred
     from statement categories/descriptions rather than explicitly provided.
"""

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session, joinedload

from ..models import CreditCard, UAERewardCategoryRule, UAERewardProduct
from .insights_engine import (
    ZERO,
    ClassifiedTx,
    D,
    SavingsInsightsEngine,
    format_month_label,
    money_float,
    q2,
)

OFFICIAL_DISCLAIMER = (
    "Cashback Optimiser provides informational estimates only. Actual cashback, points, "
    "monthly caps, minimum spending eligibility, and merchant exclusions depend strictly on "
    "your issuing bank's official terms and how each merchant's Merchant Category Code (MCC) "
    "is classified by Visa/Mastercard. CardWise does not guarantee reward outcomes."
)

MCC_UNCERTAINTY_NOTICE = (
    "UAE bank statements rarely include 4-digit Merchant Category Codes (MCCs). "
    "Estimated rates below are inferred from merchant descriptions and CardWise categories "
    "and may differ if the merchant is registered under a different MCC."
)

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


def _safe_json_list(raw: Optional[str]) -> List[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        return [str(x) for x in parsed] if isinstance(parsed, list) else []
    except Exception:
        return []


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
    check_d = on_date or date.today()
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
        # Commercial separation metadata (never used in ranking)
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
    cat_low = (event.category_name or "Other").strip().lower()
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
                "mcc_note": f"Matched excluded merchant term '{ex}'.",
            }

    valid_rules = [
        r
        for r in (product.category_rules or [])
        if is_rule_valid_on_date(r, event.date)
        and ((r.spend_scope or "both") == "both" or (r.spend_scope or "both") == event.spend_scope)
    ]

    # 2a. Explicit MCC match (highest certainty!)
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
                    or f"Matched merchant hint for {r.category_name}; actual reward depends on issuer MCC classification."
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
                    or f"MCC unavailable on statement; inferred from category '{r.category_name}'."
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
            f"Uses base {event.spend_scope} rate ({base_rate}%); select/excluded MCCs may earn less per issuer terms."
        ),
    }


def simulate_product_month(
    product: UAERewardProduct,
    events: List[SpendEvent],
    refunds_aed: Decimal = ZERO,
    as_of_date: Optional[date] = None,
) -> Dict[str, Any]:
    """
    Exact Decimal simulation of one card product over a monthly set of purchasing SpendEvents,
    modeling interactions between:
      - Minimum monthly spend requirement (`min_monthly_spend_aed` + `below_min_spend_rate_pct`)
      - Category monthly cashback caps (`UAERewardCategoryRule.monthly_cap_aed`)
      - Total monthly cashback cap (`UAERewardProduct.monthly_cashback_cap_aed`)
      - Merchant exclusions & domestic/international scope
    """
    check_date = as_of_date or date.today()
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
        }

    ordered_events = sorted(events, key=lambda e: (e.date, e.tx_id or 0))
    resolutions = [(ev, resolve_rule_for_event(product, ev)) for ev in ordered_events]

    gross_qualified = sum((ev.amount for ev, res in resolutions if not res["excluded"]), ZERO)
    qualified_spend = max(ZERO, q2(gross_qualified - refunds_aed))
    min_spend_aed = D(product.min_monthly_spend_aed)
    min_spend_met = (min_spend_aed <= ZERO) or (qualified_spend >= min_spend_aed)
    remaining_to_min = max(ZERO, q2(min_spend_aed - qualified_spend))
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
                        "applied_rate_pct": 0.0,
                        "raw_reward_aed": 0.0,
                        "final_reward_aed": 0.0,
                        "capped_by_category": False,
                        "capped_by_total": False,
                        "mcc_confidence": res["mcc_confidence"],
                        "calculation": f"Excluded merchant ({res['exclusion_reason']}) -> AED 0.00.",
                    }
                )
                continue

            base_resolved_rate = res["rate_pct"]
            eff_rate = base_resolved_rate if treat_min_met else min(base_resolved_rate, below_rate)
            raw_reward = q2((ev.amount * eff_rate) / Decimal("100"))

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

            # Deduct from BOTH caps simultaneously
            if rid is not None and rid in cat_rem:
                cat_rem[rid] = max(ZERO, q2(cat_rem[rid] - final_reward))
                cat_earned[rid] = q2(cat_earned[rid] + final_reward)
            if total_rem is not None:
                total_rem = max(ZERO, q2(total_rem - final_reward))

            total_earned = q2(total_earned + final_reward)

            # Build transparent formula string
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
                    "raw_reward_aed": money_float(raw_reward),
                    "final_reward_aed": money_float(final_reward),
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
        pct_u = float(min(Decimal("100"), (earned_d / cap_d) * Decimal("100")).quantize(Decimal("0.1"))) if cap_d > ZERO else 0.0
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
        "qualified_spend_aed": qualified_spend,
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
    }


class CashbackOptimiserEngine:
    """Computes all 7 Cashback Optimiser features strictly scoped to a single authenticated user."""

    def __init__(self, db: Session, user_id: int, as_of_date: Optional[date] = None):
        self.db = db
        self.user_id = user_id
        self.as_of_date = as_of_date or date.today()

        # Load verified active UAE catalog
        all_products = (
            db.query(UAERewardProduct)
            .options(joinedload(UAERewardProduct.category_rules))
            .order_by(UAERewardProduct.bank.asc(), UAERewardProduct.product_name.asc())
            .all()
        )
        self.active_products: Dict[int, UAERewardProduct] = {
            p.id: p for p in all_products if is_product_verified_and_active(p, on_date=self.as_of_date)
        }

        # Load user's own credit cards
        self.user_cards: List[CreditCard] = (
            db.query(CreditCard)
            .filter(CreditCard.user_id == user_id, CreditCard.is_active == True)
            .order_by(CreditCard.id.asc())
            .all()
        )
        self.cards_by_id: Dict[int, CreditCard] = {c.id: c for c in self.user_cards}

        # Map owned cards that are linked to a verified active product
        self.owned_linked: List[Tuple[CreditCard, UAERewardProduct]] = []
        for c in self.user_cards:
            if c.reward_product_id and c.reward_product_id in self.active_products:
                self.owned_linked.append((c, self.active_products[c.reward_product_id]))

        # Reuse Phase 2 SavingsInsightsEngine for exact deduplication & bucket classification
        self.insights = SavingsInsightsEngine(db=db, user_id=user_id, as_of_date=self.as_of_date)
        self.ledger = self.insights._compute_monthly_ledger()

    def _month_events_by_card(self, mk: Optional[str]) -> Tuple[Dict[int, List[SpendEvent]], Dict[int, Decimal], List[SpendEvent]]:
        by_card: Dict[int, List[SpendEvent]] = defaultdict(list)
        refunds_by_card: Dict[int, Decimal] = defaultdict(lambda: ZERO)
        all_events: List[SpendEvent] = []
        if not mk or mk not in self.ledger:
            return by_card, refunds_by_card, all_events

        for tx in self.ledger[mk]["_purchase_and_refund_txs"]:
            if tx.bucket == "merchant_refund":
                refunds_by_card[tx.card_id] = q2(refunds_by_card[tx.card_id] + tx.amount)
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
        return by_card, refunds_by_card, all_events

    def _active_reporting_month(self, requested_month: Optional[str] = None) -> Optional[str]:
        if requested_month and requested_month in self.ledger:
            return requested_month
        if not self.ledger:
            return None
        sorted_mks = sorted(self.ledger.keys())
        # Prefer latest month with transactions for live cap & min-spend tracking
        return sorted_mks[-1]

    # --- Feature 1: Which card should I use? ---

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
        active_mk = self._active_reporting_month(month)
        by_card, refunds_by_card, _ = self._month_events_by_card(active_mk) if consider_current_month_usage else ({}, {}, [])

        hypothetical = SpendEvent(
            tx_id=-1,
            card_id=None,
            date=self.as_of_date,
            description=merchant_name.strip() if merchant_name else category_name,
            category_name=category_name,
            amount=amt,
            spend_scope="international" if spend_scope == "international" else "domestic",
            explicit_mcc=explicit_mcc.strip() if explicit_mcc else None,
        )

        owned_results = []
        for card, prod in self.owned_linked:
            existing_events = by_card.get(card.id, []) if consider_current_month_usage else []
            existing_refunds = refunds_by_card.get(card.id, ZERO) if consider_current_month_usage else ZERO

            before = simulate_product_month(prod, existing_events, existing_refunds, as_of_date=self.as_of_date)
            after = simulate_product_month(prod, existing_events + [hypothetical], existing_refunds, as_of_date=self.as_of_date)

            marginal = max(ZERO, q2(after["total_earned_aed"] - before["total_earned_aed"]))
            hyp_item = next((i for i in after["item_results"] if i["tx_id"] == -1), None)
            direct_reward = D(hyp_item["final_reward_aed"]) if hyp_item else ZERO
            unlock_bonus = max(ZERO, q2(marginal - direct_reward))
            eff_rate = float(((marginal / amt) * Decimal("100")).quantize(Decimal("0.01"))) if amt > ZERO else 0.0

            notes = []
            if not before["min_spend_met"] and after["min_spend_met"]:
                notes.append(
                    f"Crosses AED {prod.min_monthly_spend_aed:,.0f} minimum spend, unlocking AED {unlock_bonus} on earlier spend this month."
                )
            elif not after["min_spend_met"]:
                notes.append(
                    f"Still AED {after['remaining_to_min_spend_aed']} below AED {prod.min_monthly_spend_aed:,.0f} min spend; earns fallback {prod.below_min_spend_rate_pct}%."
                )
            if hyp_item and hyp_item.get("capped_by_category"):
                notes.append("Trimmed by category monthly cap.")
            if hyp_item and hyp_item.get("capped_by_total"):
                notes.append("Trimmed by total monthly cashback cap.")

            owned_results.append(
                {
                    "card_id": card.id,
                    "card_label": f"{card.bank} — {card.name} (*{card.last4})",
                    "product_id": prod.id,
                    "bank": prod.bank,
                    "product_name": prod.product_name,
                    "reward_type": prod.reward_type,
                    "is_owned": True,
                    "marginal_cashback_aed": money_float(marginal),
                    "direct_transaction_cashback_aed": money_float(direct_reward),
                    "min_spend_unlock_bonus_aed": money_float(unlock_bonus),
                    "effective_rate_pct": eff_rate,
                    "headline_rule_rate_pct": hyp_item["applied_rate_pct"] if hyp_item else 0.0,
                    "calculation": hyp_item["calculation"] if hyp_item else "",
                    "interaction_notes": notes,
                    "mcc_confidence": hyp_item["mcc_confidence"] if hyp_item else "inferred_from_category",
                    "mcc_uncertain": (hyp_item["mcc_confidence"] != "explicit_mcc") if hyp_item else True,
                    "mcc_note": hyp_item.get("mcc_note") if hyp_item else MCC_UNCERTAINTY_NOTICE,
                    "official_source_url": prod.official_source_url,
                    "last_verified_date": prod.last_verified_date.isoformat() if prod.last_verified_date else None,
                }
            )

        # Strictly sort by marginal_cashback_aed desc, then lower annual fee — NEVER referral metadata
        owned_results.sort(
            key=lambda r: (-r["marginal_cashback_aed"], -r["direct_transaction_cashback_aed"], r["card_id"])
        )

        return {
            "query": {
                "category_name": category_name,
                "amount_aed": money_float(amt),
                "spend_scope": hypothetical.spend_scope,
                "merchant_name": merchant_name,
                "explicit_mcc": explicit_mcc,
                "considered_month": active_mk if consider_current_month_usage else None,
            },
            "has_owned_linked_cards": len(owned_results) > 0,
            "recommended_card": owned_results[0] if owned_results else None,
            "owned_card_rankings": owned_results,
            "mcc_uncertainty_notice": None if explicit_mcc else MCC_UNCERTAINTY_NOTICE,
            "disclaimer": OFFICIAL_DISCLAIMER,
        }

    # --- Features 2, 3, 4, 5, 6, 7: Complete Portfolio Overview ---

    def _optimize_owned_month_allocation(
        self,
        events: List[SpendEvent],
        refunds_total: Decimal,
    ) -> Tuple[Decimal, Dict[int, Tuple[int, Decimal, str]]]:
        """
        Compute the best achievable cashback across ONLY the user's owned linked cards
        for a given month's purchasing events, testing both:
          (a) Greedy marginal allocation across all owned cards (respects live caps + min spend)
          (b) Concentrating spend on each single owned card (catches threshold unlocks where
              splitting spend across 2 cards would miss a AED 3,000/5,000 minimum spend!)
        Returns (best_total_cashback_aed, {tx_id: (best_card_id, reward_aed, calculation)}).
        """
        if not self.owned_linked or not events:
            return ZERO, {}

        # Candidate A: Single-card concentration for each owned card
        best_total = Decimal("-1")
        best_assignment: Dict[int, Tuple[int, Decimal, str]] = {}

        for card, prod in self.owned_linked:
            sim = simulate_product_month(prod, events, refunds_total, as_of_date=self.as_of_date)
            if sim["total_earned_aed"] > best_total:
                best_total = sim["total_earned_aed"]
                best_assignment = {
                    it["tx_id"]: (card.id, D(it["final_reward_aed"]), it["calculation"])
                    for it in sim["item_results"]
                    if it["tx_id"] is not None
                }

        # Candidate B: Multi-card greedy marginal allocation (if user owns >= 2 linked cards)
        if len(self.owned_linked) >= 2:
            # Sort largest transactions first so high-value spend fills top rates before caps
            sorted_evs = sorted(events, key=lambda e: (-e.amount, e.date, e.tx_id or 0))
            assigned_by_card: Dict[int, List[SpendEvent]] = defaultdict(list)

            for ev in sorted_evs:
                best_cid = self.owned_linked[0][0].id
                best_delta = Decimal("-1")
                best_rate_tie = Decimal("-1")
                for card, prod in self.owned_linked:
                    cur_list = assigned_by_card[card.id]
                    before = simulate_product_month(prod, cur_list, ZERO, as_of_date=self.as_of_date)
                    after = simulate_product_month(prod, cur_list + [ev], ZERO, as_of_date=self.as_of_date)
                    delta = q2(after["total_earned_aed"] - before["total_earned_aed"])
                    res_rule = resolve_rule_for_event(prod, ev)
                    tie_rate = res_rule["rate_pct"]
                    if delta > best_delta or (delta == best_delta and tie_rate > best_rate_tie):
                        best_delta = delta
                        best_rate_tie = tie_rate
                        best_cid = card.id
                assigned_by_card[best_cid].append(ev)

            # Evaluate full greedy allocation cleanly
            greedy_total = ZERO
            greedy_map: Dict[int, Tuple[int, Decimal, str]] = {}
            for card, prod in self.owned_linked:
                c_evs = assigned_by_card.get(card.id, [])
                if not c_evs:
                    continue
                sim = simulate_product_month(prod, c_evs, ZERO, as_of_date=self.as_of_date)
                greedy_total = q2(greedy_total + sim["total_earned_aed"])
                for it in sim["item_results"]:
                    if it["tx_id"] is not None:
                        greedy_map[it["tx_id"]] = (card.id, D(it["final_reward_aed"]), it["calculation"])

            if greedy_total > best_total:
                best_total = greedy_total
                best_assignment = greedy_map

        return max(ZERO, best_total), best_assignment

    def build_overview(self, requested_month: Optional[str] = None) -> Dict[str, Any]:
        active_mk = self._active_reporting_month(requested_month)
        by_card, refunds_by_card, all_events = self._month_events_by_card(active_mk)
        active_month_meta = self.ledger.get(active_mk) if active_mk else None

        # Linked cards status (so user can map any card in 1 click)
        user_cards_summary = []
        for c in self.user_cards:
            prod = self.active_products.get(c.reward_product_id) if c.reward_product_id else None
            user_cards_summary.append(
                {
                    "card_id": c.id,
                    "name": c.name,
                    "bank": c.bank,
                    "last4": c.last4,
                    "reward_product_id": prod.id if prod else None,
                    "reward_product_name": prod.product_name if prod else None,
                    "reward_bank": prod.bank if prod else None,
                    "is_linked": prod is not None,
                }
            )

        # Features 6 & 7: Cap Tracking & Minimum Spend Progress + Actual Cashback Earned
        cap_tracking: List[Dict[str, Any]] = []
        min_spend_progress: List[Dict[str, Any]] = []
        actual_earned_total = ZERO
        actual_by_tx: Dict[int, Tuple[int, Decimal, str]] = {}

        for card, prod in self.owned_linked:
            c_evs = by_card.get(card.id, [])
            c_ref = refunds_by_card.get(card.id, ZERO)
            sim = simulate_product_month(prod, c_evs, c_ref, as_of_date=self.as_of_date)
            actual_earned_total = q2(actual_earned_total + sim["total_earned_aed"])
            for it in sim["item_results"]:
                if it["tx_id"] is not None:
                    actual_by_tx[it["tx_id"]] = (card.id, D(it["final_reward_aed"]), it["calculation"])

            total_cap = sim["total_cap_aed"]
            total_pct = (
                float(min(Decimal("100"), (sim["total_earned_aed"] / total_cap) * Decimal("100")).quantize(Decimal("0.1")))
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
                }
            )

            ms_req = sim["min_spend_aed"]
            ms_pct = (
                float(min(Decimal("100"), (sim["qualified_spend_aed"] / ms_req) * Decimal("100")).quantize(Decimal("0.1")))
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
                }
            )

        # Features 2 & 3: Estimated Missed Cashback & Monthly Cashback Opportunity
        # Only evaluate events belonging to user's cards when >= 1 owned card is linked
        linked_card_ids = {c.id for c, _ in self.owned_linked}
        eligible_events = [e for e in all_events if e.card_id in linked_card_ids]
        eligible_refunds = sum((refunds_by_card.get(cid, ZERO) for cid in linked_card_ids), ZERO)

        optimal_owned_total, optimal_by_tx = self._optimize_owned_month_allocation(
            eligible_events, eligible_refunds
        )
        missed_month_aed = max(ZERO, q2(optimal_owned_total - actual_earned_total))

        missed_opportunities: List[Dict[str, Any]] = []
        for ev in eligible_events:
            act_cid, act_rew, act_calc = actual_by_tx.get(ev.tx_id, (ev.card_id, ZERO, "Card unlinked or excluded"))
            opt_cid, opt_rew, opt_calc = optimal_by_tx.get(ev.tx_id, (ev.card_id, act_rew, act_calc))
            diff = q2(opt_rew - act_rew)
            if opt_cid != act_cid and diff >= Decimal("0.50"):
                act_card = self.cards_by_id.get(act_cid)
                opt_card = self.cards_by_id.get(opt_cid)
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
                        "mcc_uncertain": True,
                    }
                )
        missed_opportunities.sort(key=lambda x: x["missed_cashback_aed"], reverse=True)

        # Feature 4: Category-Based Card Recommendations (strictly owned cards first)
        category_recommendations: List[Dict[str, Any]] = []
        for cat_name in STANDARD_CATEGORIES:
            ranked = []
            sample_ev = SpendEvent(
                tx_id=None,
                card_id=None,
                date=self.as_of_date,
                description=cat_name,
                category_name=cat_name,
                amount=Decimal("500.00"),
                spend_scope="domestic",
            )
            for card, prod in self.owned_linked:
                res = resolve_rule_for_event(prod, sample_ev)
                ranked.append(
                    {
                        "card_id": card.id,
                        "card_label": f"{card.bank} — {card.name} (*{card.last4})",
                        "product_name": prod.product_name,
                        "rate_pct": float(res["rate_pct"]),
                        "monthly_cap_aed": (
                            money_float(res["monthly_cap_aed"]) if res["monthly_cap_aed"] is not None else None
                        ),
                        "min_monthly_spend_aed": float(prod.min_monthly_spend_aed or 0.0),
                        "mcc_codes": res["mcc_codes"],
                        "mcc_note": res["mcc_note"],
                    }
                )
            ranked.sort(key=lambda x: (-x["rate_pct"], x["min_monthly_spend_aed"]))
            if ranked:
                category_recommendations.append(
                    {
                        "category_name": cat_name,
                        "best_owned_card": ranked[0],
                        "runner_up_owned_card": ranked[1] if len(ranked) > 1 else None,
                    }
                )

        # Feature 5: Annual Estimated Reward Comparison (Owned vs Verified Catalog Benchmark)
        # Compute representative monthly spend events from up to last 3 complete months (or active month)
        complete_mks = [mk for mk in sorted(self.ledger.keys()) if self.ledger[mk]["is_complete"]]
        sample_mks = complete_mks[-3:] if complete_mks else ([active_mk] if active_mk else [])
        annual_scale = Decimal("12") / Decimal(str(max(1, len(sample_mks)))) if sample_mks else ZERO

        owned_product_ids = {p.id for _, p in self.owned_linked}
        owned_annual_rows = []
        catalog_annual_rows = []

        for prod in self.active_products.values():
            gross_window = ZERO
            if sample_mks:
                for mk in sample_mks:
                    _, m_ref_by_card, m_all_evs = self._month_events_by_card(mk)
                    m_ref = sum(m_ref_by_card.values(), ZERO)
                    sim = simulate_product_month(prod, m_all_evs, m_ref, as_of_date=self.as_of_date)
                    gross_window = q2(gross_window + sim["total_earned_aed"])
            annual_gross = q2(gross_window * annual_scale) if sample_mks else ZERO
            annual_fee = D(prod.annual_fee_aed)
            net_annual = q2(annual_gross - annual_fee)
            is_owned = prod.id in owned_product_ids

            row = {
                "product_id": prod.id,
                "bank": prod.bank,
                "product_name": prod.product_name,
                "reward_type": prod.reward_type,
                "is_owned": is_owned,
                "estimated_annual_gross_aed": money_float(annual_gross),
                "annual_fee_aed": money_float(annual_fee),
                "annual_fee_waiver_note": prod.annual_fee_waiver_note,
                "estimated_annual_net_aed": money_float(net_annual),
                "min_monthly_spend_aed": float(prod.min_monthly_spend_aed or 0.0),
                "monthly_cashback_cap_aed": (
                    float(prod.monthly_cashback_cap_aed) if prod.monthly_cashback_cap_aed is not None else None
                ),
                "official_source_url": prod.official_source_url,
                "last_verified_date": prod.last_verified_date.isoformat() if prod.last_verified_date else None,
                "calculation": (
                    f"AED {gross_window} across {len(sample_mks)} month(s) × {float(annual_scale):.1f} = "
                    f"AED {annual_gross} gross − AED {annual_fee} annual fee = AED {net_annual} net/year."
                    if sample_mks
                    else f"Upload statements to project annual rewards (annual fee: AED {annual_fee})."
                ),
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

        # Strictly ranked by net annual AED value — NEVER by commercial referral status
        owned_annual_rows.sort(key=lambda r: (-r["estimated_annual_net_aed"], r["annual_fee_aed"]))
        catalog_annual_rows.sort(key=lambda r: (-r["estimated_annual_net_aed"], r["annual_fee_aed"]))

        return {
            "currency": "AED",
            "reporting_month": active_mk,
            "reporting_label": format_month_label(active_mk) if active_mk else None,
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
            "linked_cards_count": len(self.owned_linked),
            "verified_catalog_count": len(self.active_products),
            "monthly_opportunity": {
                "actual_estimated_cashback_aed": money_float(actual_earned_total),
                "optimal_owned_cashback_aed": money_float(optimal_owned_total),
                "estimated_missed_cashback_aed": money_float(missed_month_aed),
                "annualized_missed_opportunity_aed": money_float(q2(missed_month_aed * Decimal("12"))),
                "eligible_transactions_count": len(eligible_events),
                "missed_switches": missed_opportunities[:15],
                "note": (
                    "Compares estimated cashback earned on the cards you used vs optimal routing strictly across cards you already own."
                    if len(self.owned_linked) >= 2
                    else (
                        "Link at least 2 of your cards to verified UAE products to compare cross-card missed cashback."
                        if len(self.owned_linked) == 1
                        else "Select the exact UAE credit card products you own above to unlock personalised cashback tracking."
                    )
                ),
            },
            "category_recommendations": category_recommendations,
            "annual_reward_comparison": {
                "months_sampled": len(sample_mks),
                "owned_cards": owned_annual_rows,
                "catalog_benchmark": catalog_annual_rows,
                "ranking_methodology": (
                    "Owned cards are always prioritized first. Within each section, cards are sorted strictly by "
                    "Net Estimated Annual Reward (Gross Cashback − Annual Fee). Commercial referral relationships "
                    "are completely separated and never affect ranking."
                ),
            },
            "cap_tracking": cap_tracking,
            "min_spend_progress": min_spend_progress,
            "mcc_uncertainty_notice": MCC_UNCERTAINTY_NOTICE,
            "disclaimer": OFFICIAL_DISCLAIMER,
        }
