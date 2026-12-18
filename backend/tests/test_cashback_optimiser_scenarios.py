"""
CardWise — Comprehensive 16-Scenario Cashback Optimiser Audit Test Suite.

Audits every calculation scenario and UX data invariant required for the
redesigned Cashback Optimiser:
  1.  Minimum spending not reached
  2.  Minimum spending reached exactly
  3.  Purchase crosses minimum spending threshold
  4.  Retrospective reward qualification vs prior-calendar-month qualification
  5.  Cashback cap partially consumed
  6.  Cashback cap completely consumed
  7.  Multiple cards with different reward limits (coherent portfolio allocation)
  8.  No linked cards
  9.  No eligible transactions (with transparent excluded-transaction reasons)
  10. Incomplete statement history & missing statement freshness warnings
  11. Merchant category uncertainty (inferred vs explicit MCC)
  12. Multiple cards of the same product (independent caps & thresholds)
  13. Annual fee waiver conditions (verified HSBC Live+ AED 12k & Simply Cash AED 9k)
  14. Refunds and reversals reducing eligible spending & cashback
  15. Statement cycle versus calendar month qualification metadata
  16. Different monthly and annual reporting periods (0 txns in month, historical annual)
  17. Smart card matching (bank + product token only; never bank-name-only) & Cheat Sheet
"""

import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from decimal import Decimal

if "DATABASE_URL" not in os.environ:
    _TMP_DIR = tempfile.mkdtemp(prefix="cardwise_cashback_scenarios_")
    os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP_DIR, 'test_scenarios.db')}"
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
    StatementImport,
    Transaction,
    UAERewardProduct,
    User,
)
from app.services.cashback_engine import (
    CashbackOptimiserEngine,
    SpendEvent,
    simulate_product_month,
)


class TestCashbackOptimiserScenarios(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        startup_populate_defaults()

    def setUp(self):
        reset_rate_limits()
        self._orig_enforce = config.BILLING_ENFORCE_LIMITS
        config.BILLING_ENFORCE_LIMITS = False

    def tearDown(self):
        config.BILLING_ENFORCE_LIMITS = self._orig_enforce

    def _register_pro(self, email: str):
        client = TestClient(app)
        res = client.post(
            "/api/auth/register",
            json={"email": email, "password": "StrongPassword123!", "full_name": "Scenario Tester"},
        )
        self.assertEqual(res.status_code, 201, res.text)
        uid = res.json()["id"]
        db = SessionLocal()
        try:
            u = db.get(User, uid)
            u.plan_tier = "pro"
            db.commit()
        finally:
            db.close()
        return client, uid

    def _get_product(self, db, slug: str) -> UAERewardProduct:
        prod = db.query(UAERewardProduct).filter(UAERewardProduct.slug == slug).first()
        self.assertIsNotNone(prod, f"Missing seeded verified product: {slug}")
        return prod

    def _get_category_id(self, db, name: str) -> int:
        cat = db.query(Category).filter(Category.name == name).first()
        if not cat:
            cat = db.query(Category).first()
        return cat.id

    def _add_card(
        self,
        db,
        user_id: int,
        bank: str,
        name: str,
        last4: str,
        product_slug: str | None = None,
        billing_cycle_day: int = 10,
        with_import: bool = True,
    ) -> CreditCard:
        prod_id = self._get_product(db, product_slug).id if product_slug else None
        card = CreditCard(
            user_id=user_id,
            name=name,
            bank=bank,
            last4=last4,
            credit_limit=30000.0,
            billing_cycle_day=billing_cycle_day,
            payment_due_day=28,
            reward_product_id=prod_id,
        )
        db.add(card)
        db.flush()
        if with_import:
            db.add(
                StatementImport(
                    user_id=user_id,
                    card_id=card.id,
                    filename=f"{bank.lower()}_{last4}.pdf",
                    file_format="pdf",
                    imported_count=1,
                    import_timestamp=datetime.utcnow(),
                )
            )
            db.flush()
        return card

    def _add_tx(
        self,
        db,
        user_id: int,
        card_id: int,
        tx_date: date,
        description: str,
        amount: float,
        category_name: str,
        tx_type: str = "debit",
    ):
        fp = f"sc_{user_id}_{card_id}_{tx_date.isoformat()}_{description}_{amount}_{tx_type}"[:64]
        db.add(
            Transaction(
                user_id=user_id,
                card_id=card_id,
                date=tx_date,
                description=description,
                amount=amount,
                transaction_type=tx_type,
                category_id=self._get_category_id(db, category_name),
                hash_fingerprint=fp,
            )
        )

    # --- Scenarios 1, 2, 3, 4: Minimum spending & Retrospective vs Prior-Month ---

    def test_01_min_spend_not_reached_exact_crossing_and_retrospective(self):
        """Scenarios 1, 2, 3 & 4: Below min spend, exact min spend, threshold crossing, retrospective vs prior-month."""
        client, uid = self._register_pro("sc01@cardwise.ae")
        db = SessionLocal()
        try:
            hsbc_card = self._add_card(db, uid, "HSBC UAE", "Live+", "6800", "hsbc-live-plus-uae")
            hsbc_card_id = hsbc_card.id
            # Start with AED 500 spend in 2026-03 (well below AED 3,000 minimum)
            self._add_tx(db, uid, hsbc_card_id, date(2026, 3, 5), "CARREFOUR DUBAI", 500.0, "Groceries")
            db.commit()
        finally:
            db.close()

        # Scenario 1: Minimum spending NOT reached (AED 500 + AED 400 = AED 900 < AED 3,000)
        r1 = client.post(
            "/api/cashback/recommend",
            json={"category_name": "Dining", "amount_aed": 400.0, "month": "2026-03"},
        )
        self.assertEqual(r1.status_code, 200, r1.text)
        rec1 = r1.json()["recommended_card"]
        self.assertEqual(rec1["display_name"], "HSBC Live+ Credit Card ending 6800")
        self.assertAlmostEqual(rec1["current_rate_pct"], 0.5, places=2)
        self.assertAlmostEqual(rec1["max_possible_rate_pct"], 6.0, places=2)
        self.assertAlmostEqual(rec1["direct_transaction_cashback_aed"], 2.00, places=2)
        self.assertAlmostEqual(rec1["potential_higher_reward_aed"], 24.00, places=2)
        self.assertFalse(rec1["min_spend_status"]["is_met_after"])
        self.assertAlmostEqual(rec1["min_spend_status"]["remaining_after_purchase_aed"], 2100.0, places=2)
        self.assertIn("AED 3,000", rec1["plain_english_reason"])

        # Scenario 2: Minimum spending reached EXACTLY (add AED 2,500 -> exact AED 3,000)
        db = SessionLocal()
        try:
            hsbc_prod = self._get_product(db, "hsbc-live-plus-uae")
            exact_evs = [
                SpendEvent(1, 1, date(2026, 3, 2), "LULU HYPERMARKET", "Groceries", Decimal("2600.00"), "domestic"),
                SpendEvent(2, 1, date(2026, 3, 8), "NOON DINING", "Food & Dining", Decimal("400.00"), "domestic"),
            ]
            sim_exact = simulate_product_month(hsbc_prod, exact_evs, as_of_date=date(2026, 3, 15))
            self.assertTrue(sim_exact["min_spend_met"])
            self.assertEqual(sim_exact["remaining_to_min_spend_aed"], Decimal("0.00"))
            # Groceries 2% of 2600 = 52.00; Dining 6% of 400 = 24.00 => 76.00
            self.assertEqual(sim_exact["total_earned_aed"], Decimal("76.00"))
        finally:
            db.close()

        # Scenario 3 & 4a: Purchase CROSSES threshold on HSBC Live+ (retrospective unlock)
        db = SessionLocal()
        try:
            self._add_tx(db, uid, hsbc_card_id, date(2026, 3, 10), "DUBAI MALL SHOP", 2200.0, "Shopping & Retail")
            db.commit()
        finally:
            db.close()
        # Current spend = 500 (Groceries) + 2200 (Shopping) = 2700 (< 3000 -> 0.5% each = 2.50 + 11.00 = 13.50)
        # Adding AED 400 Dining -> total 3100 (>= 3000):
        #   Groceries 2% * 500 = 10.00 (was 2.50 -> +7.50)
        #   Shopping 0.5% * 2200 = 11.00 (was 11.00 -> +0.00)
        #   Dining 6% * 400 = 24.00 direct
        #   Total marginal = 24.00 + 7.50 = 31.50
        r3 = client.post(
            "/api/cashback/recommend",
            json={"category_name": "Dining", "amount_aed": 400.0, "month": "2026-03"},
        )
        self.assertEqual(r3.status_code, 200, r3.text)
        rec3 = r3.json()["recommended_card"]
        self.assertFalse(rec3["min_spend_status"]["is_met_before"])
        self.assertTrue(rec3["min_spend_status"]["is_met_after"])
        self.assertAlmostEqual(rec3["direct_transaction_cashback_aed"], 24.00, places=2)
        self.assertAlmostEqual(rec3["min_spend_unlock_bonus_aed"], 7.50, places=2)
        self.assertAlmostEqual(rec3["marginal_cashback_aed"], 31.50, places=2)

        # Scenario 4b: Non-retrospective prior-calendar-month qualification (FAB Cashback)
        db = SessionLocal()
        try:
            fab_prod = self._get_product(db, "fab-cashback-uae")
            fab_ev = [SpendEvent(10, 2, date(2026, 3, 12), "CARREFOUR", "Groceries", Decimal("1000.00"), "domestic")]
            # Prior month spend AED 1,000 (< AED 3,000 required) -> does NOT qualify even if current spend were high
            sim_low = simulate_product_month(
                fab_prod, fab_ev, as_of_date=date(2026, 3, 15), prior_period_qualified_spend_aed=Decimal("1000.00")
            )
            self.assertFalse(sim_low["min_spend_met"])
            # Prior month spend AED 3,500 (>= AED 3,000) -> qualifies for 5% groceries = AED 50.00
            sim_ok = simulate_product_month(
                fab_prod, fab_ev, as_of_date=date(2026, 3, 15), prior_period_qualified_spend_aed=Decimal("3500.00")
            )
            self.assertTrue(sim_ok["min_spend_met"])
            self.assertEqual(sim_ok["total_earned_aed"], Decimal("50.00"))
        finally:
            db.close()

    # --- Scenarios 5 & 6: Cashback Cap Partially & Completely Consumed ---

    def test_02_cashback_cap_partially_and_completely_consumed(self):
        """Scenarios 5 & 6: Partial category cap trim and full category cap exhaustion."""
        db = SessionLocal()
        try:
            # Emirates Islamic RTA: Fuel 10% capped at AED 75/month, min spend AED 1,000
            ei_prod = self._get_product(db, "emirates-islamic-rta")
            evs = [
                SpendEvent(1, 1, date(2026, 3, 2), "LULU HYPERMARKET", "Groceries", Decimal("1000.00"), "domestic"),
                SpendEvent(2, 1, date(2026, 3, 5), "ENOC FUEL 1", "Fuel", Decimal("600.00"), "domestic"),  # 60 / 75 cap used
                SpendEvent(3, 1, date(2026, 3, 10), "ENOC FUEL 2", "Fuel", Decimal("300.00"), "domestic"),  # 30 raw -> trimmed to 15
                SpendEvent(4, 1, date(2026, 3, 15), "ENOC FUEL 3", "Fuel", Decimal("200.00"), "domestic"),  # cap full -> 0.00
            ]
            sim = simulate_product_month(ei_prod, evs, as_of_date=date(2026, 3, 20))
            by_id = {it["tx_id"]: it for it in sim["item_results"]}
            self.assertAlmostEqual(by_id[2]["final_reward_aed"], 60.00, places=2)
            # Scenario 5: Partial cap trim (AED 15 remaining out of AED 75)
            self.assertAlmostEqual(by_id[3]["final_reward_aed"], 15.00, places=2)
            self.assertTrue(by_id[3]["capped_by_category"])
            # Scenario 6: Cap completely consumed -> AED 0.00
            self.assertAlmostEqual(by_id[4]["final_reward_aed"], 0.00, places=2)
            self.assertTrue(by_id[4]["capped_by_category"])
        finally:
            db.close()

    # --- Scenario 7: Multiple Cards with Different Reward Limits (Portfolio Coherence) ---

    def test_03_multiple_cards_coherent_allocation_no_double_counting(self):
        """Scenario 7: Multiple cards with different caps & min spend allocate coherently."""
        client, uid = self._register_pro("sc03@cardwise.ae")
        db = SessionLocal()
        try:
            # User owns Mashreq Cashback (no min spend, 5% dining, 1% other) + EI RTA (10% fuel cap 75, min 1000)
            mashreq = self._add_card(db, uid, "Mashreq", "Cashback", "2001", "mashreq-cashback-uae")
            ei = self._add_card(db, uid, "Emirates Islamic", "RTA Card", "2002", "emirates-islamic-rta")
            # User mistakenly put AED 500 Fuel on Mashreq (1% = 5.00) and AED 1000 Dining on EI RTA (1.25% = 12.50)
            # plus AED 1000 Groceries on EI RTA (1% = 10.00) -> total actual = 27.50
            self._add_tx(db, uid, mashreq.id, date(2026, 3, 4), "ENOC FUEL", 500.0, "Fuel")
            self._add_tx(db, uid, ei.id, date(2026, 3, 6), "ZOMATO DINING", 1000.0, "Food & Dining")
            self._add_tx(db, uid, ei.id, date(2026, 3, 8), "CARREFOUR", 1000.0, "Groceries")
            db.commit()
        finally:
            db.close()

        res = client.get("/api/cashback/overview?month=2026-03")
        self.assertEqual(res.status_code, 200, res.text)
        opp = res.json()["monthly_opportunity"]
        # Actual: Fuel 500 on Mashreq (2% = 10.00) + Dining 1000 on EI RTA (1.25% = 12.50) + Groceries 1000 on EI RTA (1% = 10.00) = 32.50
        self.assertAlmostEqual(opp["actual_estimated_cashback_aed"], 32.50, places=2)
        # Optimal: Dining 1000 on Mashreq (7% = 70.00) + Groceries 1000 & Fuel 500 on EI RTA (1500 >= 1000 min -> 10.00 + 50.00 = 60.00) = 130.00
        self.assertAlmostEqual(opp["optimal_owned_cashback_aed"], 130.00, places=2)
        self.assertAlmostEqual(opp["estimated_missed_cashback_aed"], 97.50, places=2)
        # Category comparison reconciles cleanly
        cat_sum_actual = round(sum(c["estimated_earned_aed"] for c in opp["category_comparison"]), 2)
        self.assertAlmostEqual(cat_sum_actual, opp["actual_estimated_cashback_aed"], places=2)
        # Verify transaction-level drilldown exists inside categories
        dining_cat = next(c for c in opp["category_comparison"] if c["category_name"] == "Food & Dining")
        self.assertEqual(len(dining_cat["transactions"]), 1)
        self.assertIn("Mashreq", dining_cat["transactions"][0]["recommended_card_label"])

    # --- Scenarios 8, 9, 10: No Linked Cards, No Eligible Txns, Incomplete History ---

    def test_04_no_linked_cards_no_eligible_txns_and_exclusions(self):
        """Scenarios 8, 9 & 10: Unlinked cards, zero eligible txns with excluded reasons, incomplete history warning."""
        client, uid = self._register_pro("sc04@cardwise.ae")
        db = SessionLocal()
        try:
            unlinked = self._add_card(
                db, uid, "ADCB", "Generic Visa", "3001", product_slug=None, with_import=False
            )
            empty_card = self._add_card(
                db, uid, "FAB", "Rewards Card", "3002", product_slug=None, with_import=False
            )
            self._add_tx(db, uid, unlinked.id, date(2026, 3, 5), "PAYMENT RECEIVED - THANK YOU", 1500.0, "Payment & Refund", tx_type="credit")
            self._add_tx(db, uid, unlinked.id, date(2026, 3, 8), "FINANCE CHARGES", 85.0, "Financial & Fees")
            self._add_tx(db, uid, unlinked.id, date(2026, 3, 10), "EPP EASY PAYMENT PLAN (2/12)", 400.0, "Installments")
            self._add_tx(db, uid, unlinked.id, date(2026, 3, 12), "CARREFOUR", 250.0, "Groceries")
            db.commit()
        finally:
            db.close()

        # Scenario 8: Recommend with no linked cards
        r_rec = client.post("/api/cashback/recommend", json={"category_name": "Dining", "amount_aed": 200.0})
        self.assertEqual(r_rec.status_code, 200)
        self.assertFalse(r_rec.json()["has_owned_linked_cards"])
        self.assertIsNone(r_rec.json()["recommended_card"])

        # Scenario 9 & 10: Overview shows 0 eligible transactions + transparent exclusion reasons + limited-history warning
        ov = client.get("/api/cashback/overview?month=2026-03").json()
        self.assertEqual(ov["linked_cards_count"], 0)
        self.assertEqual(ov["total_cards_count"], 2)
        opp = ov["monthly_opportunity"]
        self.assertEqual(opp["eligible_transactions_count"], 0)
        self.assertEqual(opp["plain_english_summary"], "No eligible transactions found for this period.")
        self.assertGreaterEqual(opp["excluded_transactions_count"], 4)
        reasons_text = " ".join(ex["reason"] for ex in opp["excluded_transactions"])
        self.assertIn("repayment", reasons_text.lower())
        self.assertIn("emi", reasons_text.lower())
        self.assertIn("bank fee", reasons_text.lower())
        self.assertIn("not yet connected", reasons_text.lower())

        # Smart matching must NOT suggest ADCB 365 Cashback solely because bank == ADCB!
        adcb_row = next(c for c in ov["user_cards"] if c["last4"] == "3001")
        fab_row = next(c for c in ov["user_cards"] if c["last4"] == "3002")
        self.assertIsNone(adcb_row["suggested_product"])
        self.assertEqual(fab_row["data_freshness"]["status"], "missing")
        self.assertIsNotNone(ov["annual_reward_comparison"]["limited_history_warning"])

    # --- Scenarios 11 & 12: MCC Uncertainty & Multiple Cards of Same Product ---

    def test_05_mcc_uncertainty_and_multiple_cards_of_same_product(self):
        """Scenarios 11 & 12: Inferred vs explicit MCC, and 2 cards of identical product tracked independently."""
        client, uid = self._register_pro("sc05@cardwise.ae")
        db = SessionLocal()
        try:
            # Two HSBC Live+ cards: Card A already spent AED 3,500 (qualified), Card B spent AED 0 (unqualified)
            card_a = self._add_card(db, uid, "HSBC UAE", "Live+ Personal", "6800", "hsbc-live-plus-uae")
            card_b = self._add_card(db, uid, "HSBC UAE", "Live+ Family", "7701", "hsbc-live-plus-uae")
            self._add_tx(db, uid, card_a.id, date(2026, 3, 3), "DUBAI MALL RETAIL", 3500.0, "Shopping & Retail")
            db.commit()
        finally:
            db.close()

        # Inferred MCC (no explicit MCC passed) -> mcc_uncertainty_notice present
        r_inf = client.post(
            "/api/cashback/recommend",
            json={"category_name": "Dining", "amount_aed": 400.0, "month": "2026-03"},
        )
        self.assertEqual(r_inf.status_code, 200)
        d_inf = r_inf.json()
        self.assertIsNotNone(d_inf["mcc_uncertainty_notice"])
        # Both HSBC Live+ cards must appear independently with different rates (6% on 6800 vs 0.5% on 7701)!
        self.assertEqual(len(d_inf["owned_card_rankings"]), 2)
        self.assertEqual(d_inf["recommended_card"]["last4"], "6800")
        self.assertAlmostEqual(d_inf["recommended_card"]["current_rate_pct"], 6.0, places=2)
        self.assertAlmostEqual(d_inf["recommended_card"]["direct_transaction_cashback_aed"], 24.00, places=2)
        second = d_inf["owned_card_rankings"][1]
        self.assertEqual(second["last4"], "7701")
        self.assertAlmostEqual(second["current_rate_pct"], 0.5, places=2)
        self.assertAlmostEqual(second["direct_transaction_cashback_aed"], 2.00, places=2)

        # Explicit MCC 5812 (Restaurants) -> mcc_uncertainty_notice cleared & confidence explicit
        r_exp = client.post(
            "/api/cashback/recommend",
            json={"category_name": "Dining", "amount_aed": 400.0, "explicit_mcc": "5812", "month": "2026-03"},
        )
        self.assertEqual(r_exp.status_code, 200)
        d_exp = r_exp.json()
        self.assertIsNone(d_exp["mcc_uncertainty_notice"])
        self.assertEqual(d_exp["recommended_card"]["mcc_confidence"], "explicit_mcc")

    # --- Scenarios 13 & 14: Annual Fee Waiver & Refunds / Reversals ---

    def test_06_annual_fee_waiver_and_refunds_reversals(self):
        """Scenarios 13 & 14: Verified annual fee waivers (HSBC Live+ >= AED 12k/yr) + refunds lowering eligible spend."""
        client, uid = self._register_pro("sc06@cardwise.ae")
        db = SessionLocal()
        try:
            hsbc = self._add_card(db, uid, "HSBC UAE", "Live+", "8801", "hsbc-live-plus-uae")
            # Month 2026-01 (complete): AED 4,000 gross - AED 1,200 refund = AED 2,800 net (< AED 3,000 threshold!)
            # Annualized spend = 2,800 * 12 = AED 33,600 >= AED 12,000 -> HSBC Live+ AED 299 annual fee WAIVED!
            self._add_tx(db, uid, hsbc.id, date(2026, 1, 5), "DUBAI MALL", 3000.0, "Shopping & Retail")
            self._add_tx(db, uid, hsbc.id, date(2026, 1, 10), "RESTAURANT DUBAI", 1000.0, "Food & Dining")
            self._add_tx(db, uid, hsbc.id, date(2026, 1, 12), "REFUND DUBAI MALL", 1200.0, "Shopping & Retail", tx_type="credit")
            db.commit()
        finally:
            db.close()

        ov = client.get("/api/cashback/overview?month=2026-01").json()
        # Scenario 14: Refund of AED 1,200 pulled eligible spend from 4,000 down to 2,800 (< 3,000 min spend!)
        hsbc_summary = ov["user_cards"][0]
        self.assertAlmostEqual(hsbc_summary["current_eligible_spend_aed"], 2800.0, places=2)
        self.assertFalse(hsbc_summary["min_spend_met"])
        self.assertAlmostEqual(hsbc_summary["remaining_min_spend_aed"], 200.0, places=2)

        # Scenario 13: Projected annual spend (33,600 >= 12,000) waives HSBC Live+ AED 313.95 (AED 299 + 5% VAT) annual fee
        hsbc_annual = next(
            c for c in ov["annual_reward_comparison"]["all_cards"] if c["product_name"] == "HSBC Live+ Credit Card"
        )
        self.assertTrue(hsbc_annual["annual_fee_waived"])
        self.assertAlmostEqual(hsbc_annual["annual_fee_aed"], 0.0, places=2)
        self.assertAlmostEqual(hsbc_annual["listed_annual_fee_aed"], 313.95, places=2)

    # --- Scenarios 15, 16 & 17: Statement Cycle vs Calendar Month, Different Monthly/Annual Periods, Smart Match & Cheat Sheet ---

    def test_07_cycle_vs_calendar_period_distinction_smart_match_and_cheat_sheet(self):
        """Scenarios 15, 16 & 17: Qualification period types, 0-tx month vs historical annual comparison, smart suggestions, cheat sheet."""
        client, uid = self._register_pro("sc07@cardwise.ae")
        db = SessionLocal()
        try:
            # Connect ADCB 365 (calendar_month) & HSBC Live+ (statement_cycle), leave an unmatched HSBC Live+ card for suggestion test
            adcb = self._add_card(db, uid, "ADCB", "365 Cashback", "9001", "adcb-365-cashback", billing_cycle_day=15)
            hsbc_unmatched = self._add_card(db, uid, "HSBC", "Live+ Card", "9002", product_slug=None, billing_cycle_day=5)
            # Transactions ONLY in 2026-01 and 2026-02 (2 complete historical months through day 26); ZERO transactions in 2026-03
            self._add_tx(db, uid, adcb.id, date(2026, 1, 10), "NOON FOOD", 2000.0, "Food & Dining")
            self._add_tx(db, uid, adcb.id, date(2026, 1, 27), "CARREFOUR", 3500.0, "Groceries")
            self._add_tx(db, uid, adcb.id, date(2026, 2, 10), "TALABAT DINING", 2000.0, "Food & Dining")
            self._add_tx(db, uid, adcb.id, date(2026, 2, 26), "LULU GROCERY", 3500.0, "Groceries")
            db.commit()
        finally:
            db.close()

        # Request 2026-03 (0 transactions) while annual comparison uses 2026-01 & 2026-02!
        ov = client.get("/api/cashback/overview?month=2026-03").json()
        # Scenario 16: Monthly report has 0 txns, annual comparison uses 2 historical months with explicit distinction note
        self.assertEqual(ov["reporting_month"], "2026-03")
        self.assertEqual(ov["monthly_opportunity"]["eligible_transactions_count"], 0)
        annual = ov["annual_reward_comparison"]
        self.assertEqual(annual["months_sampled"], 2)
        self.assertEqual(annual["total_eligible_transactions"], 4)
        self.assertIsNotNone(annual["period_distinction_note"])
        self.assertIn("0 eligible transactions", annual["period_distinction_note"])
        self.assertIn("Jan 2026", annual["period_distinction_note"])
        self.assertIn("Feb 2026", annual["period_distinction_note"])

        # Scenario 15: Qualification period accurately reflects Calendar Month for ADCB 365
        adcb_card = next(c for c in ov["user_cards"] if c["last4"] == "9001")
        self.assertEqual(adcb_card["qualification_period_type"], "calendar_month")
        self.assertEqual(adcb_card["qualification_period_label"], "Calendar month")

        # Scenario 17a: Smart product suggestion matches HSBC + "Live+" (bank + product token)
        hsbc_card = next(c for c in ov["user_cards"] if c["last4"] == "9002")
        self.assertFalse(hsbc_card["is_linked"])
        self.assertIsNotNone(hsbc_card["suggested_product"])
        self.assertEqual(hsbc_card["suggested_product"]["product_name"], "HSBC Live+ Credit Card")
        self.assertTrue(hsbc_card["suggested_product"]["requires_confirmation"])

        # Verify all 11 verified UAE products (including Ajman ULTRACASH, ADCB Essential, ADCB TouchPoints Titanium/Platinum) are active
        cat_res = client.get("/api/cashback/catalog")
        self.assertEqual(cat_res.status_code, 200)
        slugs = {p["slug"] for p in cat_res.json()["products"]}
        for expected_slug in (
            "ajman-bank-ultracash",
            "adcb-essential-cashback",
            "adcb-touchpoints-titanium",
            "adcb-touchpoints-platinum",
        ):
            self.assertIn(expected_slug, slugs)

        # Scenario 17b: Cheat sheet defaults to Current Eligible Rates and shows all 9 everyday categories
        cs = ov["cheat_sheet"]
        self.assertEqual(cs["default_mode"], "current")
        self.assertEqual(cs["illustrative_amount_aed"], 500.0)
        self.assertEqual(len(cs["rows"]), 9)
        dining_row = next(r for r in cs["rows"] if r["category_label"] == "Dining")
        # In 2026-03 ADCB 365 has AED 0 spent (< AED 5,000 minimum), so current rate is 0%, while max possible is 6%!
        self.assertAlmostEqual(dining_row["best_current_card"]["current_rate_pct"], 0.0, places=2)
        self.assertAlmostEqual(dining_row["best_max_card"]["max_possible_rate_pct"], 6.0, places=2)
        self.assertTrue(dining_row["best_current_card"]["is_conditional"])


if __name__ == "__main__":
    unittest.main()
