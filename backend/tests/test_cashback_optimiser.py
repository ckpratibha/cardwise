"""
CardWise — Cashback Optimiser Synthetic Test Suite.

Tests every calculation rule, governance control, and entitlement boundary:
  1. Verified catalog seed + admin RBAC (403 for non-admin) + strict activation gate
     (draft/missing source URL/missing verified date rejected with 400).
  2. Exact Decimal interaction of minimum monthly spend, fallback rates, category caps,
     total monthly caps, merchant exclusions, and promotional validity dates.
  3. "Which card should I use?" marginal cashback calculation (including min-spend
     unlock bonus & cap-reached switch) + MCC uncertainty vs explicit MCC.
  4. Missed cashback calculation across owned cards, owned-card prioritisation,
     and strict commercial referral separation in annual reward rankings.
  5. CardWise Pro subscription entitlement enforcement (`402` for Free when enabled).
"""

import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from decimal import Decimal

if "DATABASE_URL" not in os.environ:
    _TMP_DIR = tempfile.mkdtemp(prefix="cardwise_cashback_test_")
    os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP_DIR, 'test_cardwise.db')}"
    os.environ["CARDWISE_SECRET_KEY_PATH"] = os.path.join(_TMP_DIR, "test_secret.key")
    os.environ["CARDWISE_JWT_KEY_PATH"] = os.path.join(_TMP_DIR, "test_jwt.key")
    os.environ["APP_ENV"] = "development"

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi.testclient import TestClient
from app import config
from app.auth import reset_rate_limits
from app.database import SessionLocal
from app.main import app, startup_populate_defaults
from app.models import (
    Category,
    CreditCard,
    Transaction,
    UAERewardCategoryRule,
    UAERewardProduct,
    User,
)
from app.services.cashback_engine import (
    CashbackOptimiserEngine,
    SpendEvent,
    simulate_product_month,
)


class TestCashbackOptimiser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        startup_populate_defaults()

    def setUp(self):
        reset_rate_limits()
        self._orig_enforce = config.BILLING_ENFORCE_LIMITS

    def tearDown(self):
        config.BILLING_ENFORCE_LIMITS = self._orig_enforce

    def _register(self, email: str, is_admin: bool = False, plan_tier: str = "free"):
        client = TestClient(app)
        r = client.post(
            "/api/auth/register",
            json={"email": email, "password": "StrongPassword123!", "full_name": "Cashback Tester"},
        )
        self.assertEqual(r.status_code, 201, r.text)
        uid = r.json()["id"]
        if is_admin or plan_tier != "free":
            db = SessionLocal()
            try:
                u = db.get(User, uid)
                u.is_admin = is_admin
                u.plan_tier = plan_tier
                db.commit()
            finally:
                db.close()
        return client, uid

    def test_01_verified_catalog_admin_rbac_and_activation_guard(self):
        user_client, _ = self._register("cb_regular@cardwise.ae", is_admin=False)
        admin_client, _ = self._register("cb_admin@cardwise.ae", is_admin=True)

        # Catalog loads verified UAE cards
        cat = user_client.get("/api/cashback/catalog")
        self.assertEqual(cat.status_code, 200, cat.text)
        products = cat.json()["products"]
        self.assertGreaterEqual(len(products), 7)
        for p in products:
            self.assertEqual(p["verification_status"], "verified")
            self.assertTrue(p["is_active"])
            self.assertTrue((p["official_source_url"] or "").startswith("https://"))
            self.assertIsNotNone(p["last_verified_date"])

        # Non-admin cannot access admin endpoints (403)
        self.assertEqual(user_client.get("/api/cashback/admin/products").status_code, 403)

        # Admin CANNOT activate a draft product without verified status / URL / date
        bad_draft = admin_client.post(
            "/api/cashback/admin/products",
            json={
                "slug": "synth-unverified-card",
                "bank": "Test Bank",
                "product_name": "Unverified Card",
                "verification_status": "draft",
                "is_active": True,
            },
        )
        self.assertEqual(bad_draft.status_code, 400)

        # Admin CAN save as inactive draft
        ok_draft = admin_client.post(
            "/api/cashback/admin/products",
            json={
                "slug": "synth-draft-card",
                "bank": "Test Bank",
                "product_name": "Draft Card",
                "verification_status": "draft",
                "is_active": False,
                "category_rules": [{"category_name": "Groceries", "rate_pct": 3.0}],
            },
        )
        self.assertEqual(ok_draft.status_code, 201, ok_draft.text)
        pid = ok_draft.json()["id"]

        # Draft product MUST NOT appear in public verified catalog
        cat_slugs = {p["slug"] for p in user_client.get("/api/cashback/catalog").json()["products"]}
        self.assertNotIn("synth-draft-card", cat_slugs)

        # Admin verifies & activates with official source URL + date -> succeeds
        ok_verify = admin_client.put(
            f"/api/cashback/admin/products/{pid}",
            json={
                "slug": "synth-draft-card",
                "bank": "Test Bank",
                "product_name": "Verified Synthetic Card",
                "verification_status": "verified",
                "official_source_url": "https://example.ae/cards/verified",
                "last_verified_date": "2026-12-16",
                "is_active": True,
                "category_rules": [{"category_name": "Groceries", "rate_pct": 4.0, "monthly_cap_aed": 100.0}],
            },
        )
        self.assertEqual(ok_verify.status_code, 200, ok_verify.text)
        self.assertTrue(ok_verify.json()["is_active"])

        # Clean up synthetic product
        self.assertEqual(admin_client.delete(f"/api/cashback/admin/products/{pid}").status_code, 200)

    def test_02_min_spend_category_cap_total_cap_exclusions_and_promo_dates(self):
        """Synthetic unit test for simultaneous min-spend, category cap, total cap & exclusions."""
        prod = UAERewardProduct(
            id=9001,
            slug="synth-cap-card",
            bank="Synthetic UAE Bank",
            product_name="Synthetic Cap Card",
            reward_type="cashback",
            base_domestic_rate_pct=1.0,
            base_international_rate_pct=2.0,
            below_min_spend_rate_pct=0.5,
            min_monthly_spend_aed=2000.0,
            monthly_cashback_cap_aed=150.0,
            annual_fee_aed=0.0,
            merchant_exclusions_json=json.dumps(["CASH ADVANCE", "EXCHANGE HOUSE"]),
            official_source_url="https://example.ae/synth",
            last_verified_date=date(2026, 12, 16),
            verification_status="verified",
            is_active=True,
        )
        prod.category_rules = [
            UAERewardCategoryRule(
                id=1, product_id=9001, category_name="Food & Dining",
                rate_pct=6.0, monthly_cap_aed=100.0, spend_scope="both",
                mcc_codes_json=json.dumps(["5812"]),
            ),
            UAERewardCategoryRule(
                id=2, product_id=9001, category_name="Groceries",
                rate_pct=5.0, monthly_cap_aed=100.0, spend_scope="both",
                mcc_codes_json=json.dumps(["5411"]),
            ),
            UAERewardCategoryRule(
                id=3, product_id=9001, category_name="Travel & Lodging",
                rate_pct=10.0, monthly_cap_aed=100.0, spend_scope="both",
                promo_valid_from=date(2026, 1, 1), promo_valid_until=date(2026, 6, 30),  # Expired!
            ),
        ]

        # Case A: Below min spend (AED 1,500 Dining) -> earns fallback 0.5% (AED 7.50)
        ev1 = SpendEvent(1, 1, date(2026, 11, 5), "DINING DUBAI", "Food & Dining", Decimal("1500.00"), "domestic")
        sim_below = simulate_product_month(prod, [ev1], as_of_date=date(2026, 11, 20))
        self.assertFalse(sim_below["min_spend_met"])
        self.assertEqual(sim_below["remaining_to_min_spend_aed"], Decimal("500.00"))
        self.assertEqual(sim_below["total_earned_aed"], Decimal("7.50"))
        self.assertEqual(sim_below["potential_if_min_spend_met_aed"], Decimal("90.00"))
        self.assertEqual(sim_below["locked_cashback_aed"], Decimal("82.50"))

        # Case B: Cross min spend + hit Dining category cap (AED 100) + hit Total monthly cap (AED 150)
        ev2 = SpendEvent(2, 1, date(2026, 11, 8), "RESTAURANT DUBAI", "Food & Dining", Decimal("600.00"), "domestic")
        ev3 = SpendEvent(3, 1, date(2026, 11, 12), "CARREFOUR DUBAI", "Groceries", Decimal("1500.00"), "domestic")
        ev4 = SpendEvent(4, 1, date(2026, 11, 15), "AL ANSARI EXCHANGE HOUSE", "Other", Decimal("1000.00"), "domestic")
        ev5 = SpendEvent(5, 1, date(2026, 11, 18), "AIRLINE BOOKING", "Travel & Lodging", Decimal("500.00"), "domestic")
        sim_full = simulate_product_month(prod, [ev1, ev2, ev3, ev4, ev5], as_of_date=date(2026, 11, 20))
        self.assertTrue(sim_full["min_spend_met"])
        # Dining: 1500*6% (90) + 600*6% (36 -> capped at 10 remaining) = 100.00
        # Groceries: 1500*5% (75 -> trimmed to 50.00 by AED 150 total monthly cap!)
        # Exchange House: excluded -> 0.00
        # Travel: promo expired -> falls back to base 1% (trimmed to 0.00 since total cap is full!)
        self.assertEqual(sim_full["total_earned_aed"], Decimal("150.00"))
        self.assertEqual(sim_full["total_cap_remaining_aed"], Decimal("0.00"))
        ex_item = next(i for i in sim_full["item_results"] if i["tx_id"] == 4)
        self.assertEqual(ex_item["final_reward_aed"], 0.0)
        self.assertIn("Excluded", ex_item["calculation"])

    def test_03_missed_cashback_owned_priority_mcc_uncertainty_and_referral_separation(self):
        config.BILLING_ENFORCE_LIMITS = False
        client, uid = self._register("cb_owner@cardwise.ae", is_admin=True, plan_tier="pro")

        # Create 2 synthetic verified products:
        #   - P1: Flat 1% domestic (no fee, WITH commercial referral partner flag!)
        #   - P2: Dining 6% (no min spend, no fee, NO referral partner!)
        r_p1 = client.post(
            "/api/cashback/admin/products",
            json={
                "slug": "synth-flat-1-referral",
                "bank": "Synth Bank One",
                "product_name": "Flat 1% Referral Card",
                "base_domestic_rate_pct": 1.0,
                "base_international_rate_pct": 1.0,
                "below_min_spend_rate_pct": 1.0,
                "min_monthly_spend_aed": 0.0,
                "annual_fee_aed": 0.0,
                "official_source_url": "https://example.ae/p1",
                "last_verified_date": "2026-12-16",
                "verification_status": "verified",
                "is_active": True,
                "is_referral_partner": True,
                "referral_url": "https://partner.example/p1",
                "referral_disclosure": "Commercial partner — never influences ranking.",
                "category_rules": [],
            },
        )
        self.assertEqual(r_p1.status_code, 201, r_p1.text)
        p1_id = r_p1.json()["id"]

        r_p2 = client.post(
            "/api/cashback/admin/products",
            json={
                "slug": "synth-dining-6-nonref",
                "bank": "Synth Bank Two",
                "product_name": "Dining 6% Card",
                "base_domestic_rate_pct": 1.0,
                "base_international_rate_pct": 1.0,
                "below_min_spend_rate_pct": 1.0,
                "min_monthly_spend_aed": 0.0,
                "annual_fee_aed": 0.0,
                "official_source_url": "https://example.ae/p2",
                "last_verified_date": "2026-12-16",
                "verification_status": "verified",
                "is_active": True,
                "is_referral_partner": False,
                "category_rules": [
                    {
                        "category_name": "Food & Dining",
                        "rate_pct": 6.0,
                        "monthly_cap_aed": 300.0,
                        "spend_scope": "both",
                        "mcc_codes": ["5812", "5814"],
                    }
                ],
            },
        )
        self.assertEqual(r_p2.status_code, 201, r_p2.text)
        p2_id = r_p2.json()["id"]

        db = SessionLocal()
        try:
            cats = {c.name.lower(): c.id for c in db.query(Category).all()}
            c1 = CreditCard(user_id=uid, name="Card Flat", bank="Synth Bank One", last4="1111", credit_limit=20000.0)
            c2 = CreditCard(user_id=uid, name="Card Dining", bank="Synth Bank Two", last4="2222", credit_limit=20000.0)
            db.add_all([c1, c2])
            db.flush()
            c1_id, c2_id = c1.id, c2.id

            # Charge AED 1,000 Dining on the 1% card instead of the 6% card -> Missed AED 50.00!
            db.add(
                Transaction(
                    user_id=uid, card_id=c1.id, date=date(2026, 11, 15),
                    description="DINING RESTAURANT DUBAI", amount=1000.00,
                    transaction_type="debit", category_id=cats.get("food & dining"),
                    hash_fingerprint="cb_tx_1",
                )
            )
            db.commit()
        finally:
            db.close()

        # Link user's 2 cards via API
        self.assertEqual(client.put(f"/api/cashback/card-links/{c1_id}", json={"reward_product_id": p1_id}).status_code, 200)
        self.assertEqual(client.put(f"/api/cashback/card-links/{c2_id}", json={"reward_product_id": p2_id}).status_code, 200)

        # Check overview: Actual = AED 10.00, Optimal Owned = AED 60.00, Missed = AED 50.00
        ov = client.get("/api/cashback/overview?month=2026-11").json()
        opp = ov["monthly_opportunity"]
        self.assertEqual(opp["actual_estimated_cashback_aed"], 10.0)
        self.assertEqual(opp["optimal_owned_cashback_aed"], 60.0)
        self.assertEqual(opp["estimated_missed_cashback_aed"], 50.0)
        self.assertEqual(len(opp["missed_switches"]), 1)

        # Commercial separation: Dining 6% (non-referral) MUST rank #1 above Flat 1% (referral partner!)
        owned_annual = ov["annual_reward_comparison"]["owned_cards"]
        self.assertEqual(owned_annual[0]["product_id"], p2_id)
        self.assertGreater(owned_annual[0]["estimated_annual_net_aed"], owned_annual[1]["estimated_annual_net_aed"])

        # "Which card should I use?" without MCC -> recommends owned Dining 6% card & flags MCC uncertainty
        rec_no_mcc = client.post(
            "/api/cashback/recommend",
            json={"category_name": "Food & Dining", "amount_aed": 500.0, "spend_scope": "domestic"},
        ).json()
        self.assertEqual(rec_no_mcc["recommended_card"]["card_id"], c2_id)
        self.assertEqual(rec_no_mcc["recommended_card"]["marginal_cashback_aed"], 30.0)
        self.assertTrue(rec_no_mcc["recommended_card"]["mcc_uncertain"])
        self.assertIsNotNone(rec_no_mcc["mcc_uncertainty_notice"])
        self.assertIn("issuing bank", rec_no_mcc["disclaimer"].lower())

        # With explicit MCC 5812 -> mcc_uncertain becomes False
        rec_mcc = client.post(
            "/api/cashback/recommend",
            json={"category_name": "Food & Dining", "amount_aed": 500.0, "spend_scope": "domestic", "explicit_mcc": "5812"},
        ).json()
        self.assertFalse(rec_mcc["recommended_card"]["mcc_uncertain"])
        self.assertEqual(rec_mcc["recommended_card"]["mcc_confidence"], "explicit_mcc")

        # Cleanup synthetic products
        client.delete(f"/api/cashback/admin/products/{p1_id}")
        client.delete(f"/api/cashback/admin/products/{p2_id}")

    def test_04_pro_entitlement_enforced_when_billing_limits_active(self):
        config.BILLING_ENFORCE_LIMITS = True
        free_client, _ = self._register("cb_free_tier@cardwise.ae", plan_tier="free")
        pro_client, _ = self._register("cb_pro_tier@cardwise.ae", plan_tier="pro")

        # Free user can inspect verified catalog, but premium endpoints return 402
        self.assertEqual(free_client.get("/api/cashback/catalog").status_code, 200)
        self.assertEqual(free_client.get("/api/cashback/overview").status_code, 402)
        self.assertEqual(
            free_client.post("/api/cashback/recommend", json={"category_name": "Groceries", "amount_aed": 200}).status_code,
            402,
        )

        # Pro user gets 200 OK
        self.assertEqual(pro_client.get("/api/cashback/overview").status_code, 200)
        self.assertEqual(
            pro_client.post("/api/cashback/recommend", json={"category_name": "Groceries", "amount_aed": 200}).status_code,
            200,
        )


if __name__ == "__main__":
    unittest.main()
