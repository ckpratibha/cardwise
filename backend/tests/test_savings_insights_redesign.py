"""
CardWise — Comprehensive 16-Scenario Savings & Insights Redesign Regression Suite.

Uses observed production amounts as regression fixtures (never hardcoded in app logic):
  - September AED 1,761.58 (1 card) vs October AED 15,845.37 (3 cards)
  - Bills & Utilities AED 2,310.00 actual vs AED 250.00 budget (AED 2,060.00 overrun)
  - Dining AED 1,193.90 (15% discretionary reduction = AED 179.09)
  - Duplicate Amazon payments AED 39.99 within 2 days
  - EMI principal recorded in month vs active scheduled EMI commitments
  - Bank charges (interest, annual fee, service fee, insurance, VAT, FX/DCC) + reversals
  - One-time / irregular classifications, alert dismissals, savings plan simulator,
    zero spending, partial months, subscription reliability, and strict reconciliation.
"""

import os
import sys
import tempfile
import unittest
from datetime import date, datetime

if "DATABASE_URL" not in os.environ:
    _TMP_DIR = tempfile.mkdtemp(prefix="cardwise_insights_redesign_")
    os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP_DIR, 'test_redesign.db')}"
    os.environ["CARDWISE_SECRET_KEY_PATH"] = os.path.join(_TMP_DIR, "test_secret.key")
    os.environ["CARDWISE_JWT_KEY_PATH"] = os.path.join(_TMP_DIR, "test_jwt.key")
    os.environ["APP_ENV"] = "development"

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi.testclient import TestClient
from app.auth import reset_rate_limits
from app.database import SessionLocal
from app.main import app, startup_populate_defaults
from app.models import (
    Category,
    CreditCard,
    StatementImport,
    Transaction,
    UserCategoryBudget,
)


class TestSavingsInsightsRedesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        startup_populate_defaults()

    def setUp(self):
        reset_rate_limits()

    def _register(self, email: str):
        client = TestClient(app)
        res = client.post(
            "/api/auth/register",
            json={"email": email, "password": "StrongPassword123!", "full_name": "Insights Redesign Tester"},
        )
        self.assertEqual(res.status_code, 201, res.text)
        return client, res.json()["id"]

    def _seed_observed_regression_ledger(self, uid: int):
        """
        Seed the exact observed regression figures cleanly without hardcoding:
          - Sep 2026 (card 1 only): AED 1,761.58 net purchases
          - Oct 2026 (cards 1, 2, 3): AED 15,845.37 net purchases
              - Dining: AED 1,193.90 (15% = AED 179.09)
              - Bills & Utilities: AED 2,310.00 vs budget AED 250.00 (overrun AED 2,060.00)
              - Duplicate Amazon.ae: 2 x AED 39.99 within 2 days
              - Refund: AED 300.00 Amazon refund netted against gross purchases
              - Bank charges: Interest 245.50, Annual Fee 315.00, Service Fee 50.00,
                Insurance (Credit Shield) 118.20, FX Fee 48.00, VAT 8.31, Fee Reversal 50.00
              - EMI plans: 2 active plans (1250 + 850 = 2100/mo) in Sep, 0 billed in Oct?
                We put EMI rows in Sep so Oct shows AED 0.00 recorded vs AED 2,100.00 active scheduled!
          - Nov 2026 (partial month Day 1-8): AED 530.00
        """
        db = SessionLocal()
        try:
            cats = {c.name: c.id for c in db.query(Category).all()}
            def cid(name):
                return cats.get(name) or next(iter(cats.values()))

            db.add(UserCategoryBudget(user_id=uid, category_id=cid("Bills & Utilities"), monthly_budget=250.0))
            db.add(UserCategoryBudget(user_id=uid, category_id=cid("Food & Dining"), monthly_budget=600.0))

            c1 = CreditCard(user_id=uid, name="Live+", bank="HSBC UAE", last4="6800", credit_limit=40000.0)
            c2 = CreditCard(user_id=uid, name="365 Cashback", bank="ADCB", last4="5322", credit_limit=50000.0)
            c3 = CreditCard(user_id=uid, name="Cashback", bank="Mashreq", last4="9505", credit_limit=30000.0)
            c4 = CreditCard(user_id=uid, name="RTA Card", bank="Emirates Islamic", last4="8481", credit_limit=25000.0)
            db.add_all([c1, c2, c3, c4])
            db.flush()

            db.add(StatementImport(user_id=uid, card_id=c1.id, filename="hsbc_sep.pdf", file_format="pdf", imported_count=5, date_range_start=date(2026, 9, 1), date_range_end=date(2026, 9, 28), import_timestamp=datetime.utcnow()))
            db.add(StatementImport(user_id=uid, card_id=c1.id, filename="hsbc_oct.pdf", file_format="pdf", imported_count=8, date_range_start=date(2026, 10, 1), date_range_end=date(2026, 10, 29), import_timestamp=datetime.utcnow()))
            db.add(StatementImport(user_id=uid, card_id=c2.id, filename="adcb_oct.pdf", file_format="pdf", imported_count=8, date_range_start=date(2026, 10, 1), date_range_end=date(2026, 10, 29), import_timestamp=datetime.utcnow()))
            db.add(StatementImport(user_id=uid, card_id=c3.id, filename="mashreq_oct.pdf", file_format="pdf", imported_count=6, date_range_start=date(2026, 10, 1), date_range_end=date(2026, 10, 28), import_timestamp=datetime.utcnow()))
            db.flush()

            tx_rows = [
                # Sep 2026 (Card 1 ONLY) -> Net purchases = 680.58 + 410.00 + 71.00 + 600.00 = 1,761.58
                (c1.id, date(2026, 9, 5), "CARREFOUR DUBAI", 680.58, "Groceries", "debit"),
                (c1.id, date(2026, 9, 12), "ZOMATO DINING", 410.00, "Food & Dining", "debit"),
                (c1.id, date(2026, 9, 18), "NETFLIX.COM", 71.00, "Subscriptions & Tech", "debit"),
                (c1.id, date(2026, 9, 26), "DEWA ELECTRICITY", 600.00, "Bills & Utilities", "debit"),
                # Active EMI plans billed in Sep (0 billed in Oct -> exercises EMI reconciliation note!)
                (c1.id, date(2026, 9, 27), "EPP APPLE MACBOOK (4/12)", 1250.00, "Installments", "debit"),
                (c1.id, date(2026, 9, 27), "PERSONAL PAYMENT PLAN FURNITURE (9/12)", 850.00, "Installments", "debit"),
                # Oct 2026 (Cards 1, 2, 3; Card 4 missing!)
                # Gross purchases: 740 + 593.90 + 600 + 1410 + 900 + 86 + 39.99 + 39.99 + 6500 + 2435.49 + 2800 = 16,145.37
                # Less Amazon refund 300.00 => Net purchases = 15,845.37 EXACTLY!
                (c1.id, date(2026, 10, 3), "CARREFOUR DUBAI", 740.00, "Groceries", "debit"),
                (c1.id, date(2026, 10, 6), "ZOMATO DINING", 593.90, "Food & Dining", "debit"),
                (c2.id, date(2026, 10, 9), "PIERCHIC DINING", 600.00, "Food & Dining", "debit"),
                (c1.id, date(2026, 10, 12), "DEWA ELECTRICITY", 1410.00, "Bills & Utilities", "debit"),
                (c2.id, date(2026, 10, 14), "ETISALAT HOME BILL", 900.00, "Bills & Utilities", "debit"),
                (c1.id, date(2026, 10, 18), "NETFLIX.COM", 86.00, "Subscriptions & Tech", "debit"),
                (c2.id, date(2026, 10, 15), "AMAZON.AE PRIME", 39.99, "Shopping & Retail", "debit"),
                (c2.id, date(2026, 10, 16), "AMAZON.AE PRIME", 39.99, "Shopping & Retail", "debit"),
                (c3.id, date(2026, 10, 20), "DUBAI AMERICAN SCHOOL FEES", 6500.00, "School Fees", "debit"),
                (c3.id, date(2026, 10, 22), "CLEVELAND CLINIC MEDICAL", 2435.49, "Health & Medical", "debit"),
                (c2.id, date(2026, 10, 25), "EMIRATES AIRLINES FLIGHT", 2800.00, "Travel & Lodging", "debit"),
                (c2.id, date(2026, 10, 27), "REFUND AMAZON.AE", 300.00, "Shopping & Retail", "credit"),
                # Bank charges + reversal in Oct
                (c1.id, date(2026, 10, 28), "RETAIL INTEREST CHARGE", 245.50, "Financial & Fees", "debit"),
                (c1.id, date(2026, 10, 28), "ANNUAL MEMBERSHIP FEE", 315.00, "Financial & Fees", "debit"),
                (c1.id, date(2026, 10, 28), "MONTHLY SERVICE FEE", 50.00, "Financial & Fees", "debit"),
                (c1.id, date(2026, 10, 28), "MONTHLY SERVICE FEE REVERSAL WAIVER", 50.00, "Financial & Fees", "credit"),
                (c1.id, date(2026, 10, 28), "CREDIT SHIELD PLUS INSURANCE", 118.20, "Financial & Fees", "debit"),
                (c2.id, date(2026, 10, 28), "FOREIGN TRANSACTION FEE DCC", 48.00, "Financial & Fees", "debit"),
                (c2.id, date(2026, 10, 28), "VAT ON FEES", 8.31, "Financial & Fees", "debit"),
                # Card repayment & Cashback credit in Oct (excluded from purchases!)
                (c1.id, date(2026, 10, 29), "PAYMENT RECEIVED - THANK YOU", 8500.00, "Payment & Refund", "credit"),
                (c2.id, date(2026, 10, 29), "CASHBACK CREDIT REWARD", 125.00, "Payment & Refund", "credit"),
                # Nov 2026 partial month (Day 1..8)
                (c1.id, date(2026, 11, 4), "CARREFOUR DUBAI", 320.00, "Groceries", "debit"),
                (c1.id, date(2026, 11, 8), "ZOMATO DINING", 210.00, "Food & Dining", "debit"),
            ]
            created_ids = {}
            for idx, (card_id, dt, desc, amt, cname, ttype) in enumerate(tx_rows):
                tx = Transaction(
                    user_id=uid,
                    card_id=card_id,
                    date=dt,
                    description=desc,
                    amount=amt,
                    transaction_type=ttype,
                    category_id=cid(cname),
                    hash_fingerprint=f"red_{uid}_{idx}_{card_id}_{dt.isoformat()}_{amt}",
                )
                db.add(tx)
                db.flush()
                created_ids[desc] = tx.id
            db.commit()
            return created_ids
        finally:
            db.close()

    def test_01_budget_overruns_not_auto_savings_and_coverage_parity_reconciliation(self):
        """Scenarios 1, 3, 4, 5, 6, 7, 8, 12, 14, 15, 16: Full financial accuracy, coverage parity, EMIs, fees, reconciliation."""
        client, uid = self._register("redesign_01@cardwise.ae")
        self._seed_observed_regression_ledger(uid)

        res = client.get("/api/insights/overview?months=6&month=2026-10")
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()

        # Exact reconciliation of observed Oct figure (AED 15,845.37)
        ms = data["monthly_summary"]
        self.assertAlmostEqual(ms["gross_purchases_aed"], 16145.37, places=2)
        self.assertAlmostEqual(ms["merchant_refunds_aed"], 300.00, places=2)
        self.assertAlmostEqual(ms["net_purchases_aed"], 15845.37, places=2)
        self.assertAlmostEqual(ms["card_repayments_excluded_aed"], 8500.00, places=2)
        self.assertAlmostEqual(ms["cashback_credits_aed"], 125.00, places=2)

        # Total Net Card Charges = net_purchases + emi + interest_and_fees
        expected_net_charges = round(ms["net_purchases_aed"] + ms["emi_repayments_aed"] + ms["interest_and_fees_aed"], 2)
        self.assertAlmostEqual(ms["total_net_card_charges_aed"], expected_net_charges, places=2)

        # Statement Coverage Parity (Sep 1 card AED 1,761.58 vs Oct 3 cards AED 15,845.37)
        cmp = data["monthly_comparison"]
        self.assertFalse(cmp["coverage_comparable"])
        self.assertFalse(cmp["is_comparable"])
        self.assertIsNotNone(cmp["coverage_warning"])
        self.assertIn("3 cards", cmp["coverage_warning"])
        self.assertIn("1 card", cmp["coverage_warning"])
        lfl = cmp["like_for_like"]
        self.assertIsNotNone(lfl)
        self.assertEqual(lfl["common_cards_count"], 1)
        self.assertAlmostEqual(lfl["previous_net_purchases_aed"], 1761.58, places=2)
        # On Card 1 in Oct: Carrefour 740 + Zomato 593.90 + DEWA 1410 + Netflix 86 = 2,829.90
        self.assertAlmostEqual(lfl["current_net_purchases_aed"], 2829.90, places=2)
        self.assertEqual(len(lfl["newly_added_cards_in_current"]), 2)

        # Trend coverage: 3 months available within selected 6-month period!
        cov6 = data["spending_trends"]["coverage"]["6m"]
        self.assertEqual(cov6["available_months"], 3)
        self.assertEqual(cov6["requested_months"], 6)
        self.assertIn("3 months of data available within the selected 6-month period", cov6["coverage_label"])
        self.assertEqual(cov6["complete_months"], 2)  # Sep & Oct complete; Nov partial excluded!

        # CRITICAL SAVINGS FIX: Bills & Utilities AED 2,060 overrun MUST NOT inflate recurring savings!
        sav = data["savings_opportunities"]
        self.assertLess(sav["estimated_monthly_recurring_savings_aed"], 500.0)
        # Verify Bills & Utilities overrun appears cleanly inside budget_overruns (AED 2,310 vs AED 250 = AED 2,060)
        bills_over = next(b for b in sav["budget_overruns"] if b["category_name"] == "Bills & Utilities")
        self.assertAlmostEqual(bills_over["actual_spend_aed"], 2310.00, places=2)
        self.assertAlmostEqual(bills_over["budget_aed"], 250.00, places=2)
        self.assertAlmostEqual(bills_over["over_budget_aed"], 2060.00, places=2)
        self.assertTrue(bills_over["is_essential"])

        # Discretionary dining card: AED 1,193.90 -> 15% = AED 179.09!
        dining_disc = next(d for d in sav["discretionary_spending"] if d["category_name"] == "Food & Dining")
        self.assertAlmostEqual(dining_disc["current_month_spend_aed"], 1193.90, places=2)
        opt15 = next(p for p in dining_disc["preset_options"] if p["pct"] == 15)
        self.assertAlmostEqual(opt15["monthly_saving_aed"], 179.09, places=2)

        # Essential categories MUST NOT appear in adjustable discretionary spending
        disc_cats = {d["category_name"] for d in sav["discretionary_spending"]}
        self.assertNotIn("Bills & Utilities", disc_cats)
        self.assertNotIn("School Fees", disc_cats)
        self.assertNotIn("Health & Medical", disc_cats)

        # Credit Shield Insurance is reviewable (NOT auto-counted in headline potential savings!)
        shield_rec = next(r for r in sav["recommendations"] if r["id"] == "sav_credit_shield")
        self.assertFalse(shield_rec["included_in_potential_total"])
        self.assertIn("coverage needs", shield_rec["explanation"].lower())

        # Bank Charges Breakdown separates Interest, Annual fees, Service fees (with 50 reversal netted -> 0), Insurance, FX, VAT
        fees = data["bank_fees_breakdown"]
        subtypes = {f["subtype"]: f["net_amount"] for f in fees["by_type"]}
        self.assertAlmostEqual(subtypes["interest_finance"], 245.50, places=2)
        self.assertAlmostEqual(subtypes["annual_fee"], 315.00, places=2)
        self.assertAlmostEqual(subtypes["service_fee"], 0.00, places=2)  # 50 charged - 50 reversed = 0!
        self.assertAlmostEqual(subtypes["credit_shield"], 118.20, places=2)
        self.assertAlmostEqual(subtypes["fx_dcc_fee"], 48.00, places=2)
        self.assertAlmostEqual(subtypes["vat_on_fees"], 8.31, places=2)
        self.assertAlmostEqual(fees["waivers_and_reversals"], 50.00, places=2)

        # EMI Reconciliation: Oct recorded principal AED 0.00 vs active scheduled AED 2,100.00/mo!
        emi = data["emi_timeline"]
        self.assertAlmostEqual(emi["emi_principal_recorded_in_month_aed"], 0.00, places=2)
        self.assertAlmostEqual(emi["current_scheduled_monthly_emi_aed"], 2100.00, places=2)
        self.assertEqual(emi["active_plans_count"], 2)
        self.assertIsNotNone(emi["reconciliation_note"])

        # Missing statement alert generated for Card 4 (Emirates Islamic *8481)
        alerts = data["alerts"]
        self.assertTrue(any(a["alert_type"] == "missing_statement" and "8481" in a["title"] for a in alerts["items"]))

        # Subscription detection reliability: 2 Netflix charges (Sep 71 -> Oct 86) -> monthly provisional note, never annual!
        subs = data["subscriptions"]["items"]
        nf = next(s for s in subs if "NETFLIX" in s["merchant_key"])
        self.assertEqual(nf["cadence"], "monthly")
        self.assertIn("2 statements", nf["reliability_note"])

    def test_02_one_time_classification_alert_dismissals_and_savings_plan_simulator(self):
        """Scenarios 2, 10, 13 & 14: One-time tagging excludes from discretionary savings, persistent dismissals, Savings Plan simulator."""
        client, uid = self._register("redesign_02@cardwise.ae")
        tx_ids = self._seed_observed_regression_ledger(uid)

        # 1. Classify Emirates Airlines AED 2,800 flight as "travel" (exclude_from_recurring=True)
        flight_id = tx_ids["EMIRATES AIRLINES FLIGHT"]
        r_cls = client.put(
            f"/api/insights/transactions/{flight_id}/classification",
            json={"classification": "travel", "exclude_from_recurring": True},
        )
        self.assertEqual(r_cls.status_code, 200, r_cls.text)

        ov = client.get("/api/insights/overview?months=6&month=2026-10").json()
        # Historical net_purchases MUST STILL INCLUDE the AED 2,800 flight (15,845.37)
        self.assertAlmostEqual(ov["monthly_summary"]["net_purchases_aed"], 15845.37, places=2)
        # Discretionary spending MUST EXCLUDE Travel & Lodging now that the flight is marked non-recurring!
        disc_cats = {d["category_name"] for d in ov["savings_opportunities"]["discretionary_spending"]}
        self.assertNotIn("Travel & Lodging", disc_cats)

        # 2. Persistent Alert Dismissal: Mark duplicate Amazon AED 39.99 as "both_correct"
        dup_alert = next(a for a in ov["alerts"]["items"] if a["alert_type"] == "duplicate" and "Amazon" in a["title"])
        r_dis = client.put(
            "/api/insights/alerts/dismiss",
            json={"alert_key": dup_alert["alert_key"], "alert_type": "duplicate", "resolution": "both_correct"},
        )
        self.assertEqual(r_dis.status_code, 200, r_dis.text)
        ov2 = client.get("/api/insights/overview?months=6&month=2026-10").json()
        self.assertFalse(any(a["alert_key"] == dup_alert["alert_key"] for a in ov2["alerts"]["items"]))
        self.assertTrue(any(a["alert_key"] == dup_alert["alert_key"] and a["resolution"] == "both_correct" for a in ov2["alerts"]["dismissed"]))

        # 3. Interactive Savings Plan Simulator: Recurring items annualise x12; one-time items NEVER annualise!
        r_plan = client.put(
            "/api/insights/savings-plan",
            json={
                "monthly_target_aed": 500.0,
                "selected_items": [
                    {
                        "id": "disc_food_and_dining",
                        "kind": "discretionary_reduction",
                        "label": "Reduce dining expenses (15%)",
                        "category_name": "Food & Dining",
                        "reduction_pct": 15.0,
                        "base_amount_aed": 1193.90,
                        "planned_monthly_aed": 179.09,
                        "is_one_time": False,
                    },
                    {
                        "id": "sav_interest_late_fees",
                        "kind": "avoidable_charge",
                        "label": "Avoid future interest",
                        "base_amount_aed": 245.50,
                        "planned_monthly_aed": 122.75,
                        "is_one_time": False,
                    },
                    {
                        "id": "sav_one_time_dup",
                        "kind": "custom",
                        "label": "Dispute duplicate charge",
                        "base_amount_aed": 39.99,
                        "planned_monthly_aed": 39.99,
                        "is_one_time": True,
                    },
                ],
                "excluded_categories": ["Entertainment & Leisure"],
                "sync_target_baseline_aed": 4500.0,
                "start_month": "2026-10",
            },
        )
        self.assertEqual(r_plan.status_code, 200, r_plan.text)
        plan = r_plan.json()
        # Planned monthly = 179.09 + 122.75 = 301.84 (excludes one-time 39.99!)
        self.assertAlmostEqual(plan["planned_monthly_savings_aed"], 301.84, places=2)
        self.assertAlmostEqual(plan["planned_one_time_savings_aed"], 39.99, places=2)
        self.assertAlmostEqual(plan["remaining_target_aed"], 198.16, places=2)
        # Estimated annual benefit = 301.84 * 12 = 3,622.08 (one-time NOT annualised!)
        self.assertAlmostEqual(plan["estimated_annual_benefit_aed"], 3622.08, places=2)
        self.assertIn("distinction", plan)
        self.assertAlmostEqual(plan["distinction"]["planned_monthly_aed"], 301.84, places=2)

    def test_03_zero_spending_account_graceful_empty_state(self):
        """Scenario 9: Brand-new account with zero transactions returns clean empty structure and 0 fabricated savings."""
        client, _ = self._register("redesign_empty@cardwise.ae")
        res = client.get("/api/insights/overview?months=6")
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        self.assertEqual(data["monthly_summary"]["net_purchases_aed"], 0.0)
        self.assertEqual(data["savings_opportunities"]["estimated_monthly_recurring_savings_aed"], 0.0)
        self.assertEqual(data["alerts"]["active_count"], 0)
        self.assertEqual(data["emi_timeline"]["active_plans_count"], 0)


if __name__ == "__main__":
    unittest.main()
