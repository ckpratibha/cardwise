"""
CardWise Phase 2 — Comprehensive Fictional Fixture Tests for Savings & Insights.

Tests every financial calculation requirement and edge case:
  1. Exact Decimal arithmetic (no binary float drift)
  2. Overlapping statement deduplication (same tx in two statement_ids excluded from totals)
  3. Credit card repayments excluded from purchasing spend
  4. Merchant refunds & bank fee waivers netted cleanly
  5. Original financed purchases excluded so EMI repayments are never double-counted
  6. Strict separation of Net Purchases, EMI Principal, Interest, Bank Fees, and Repayments
  7. Complete vs. Incomplete month handling + comparable reporting periods + MTD pace
  8. Monthly, quarterly, and annual recurring subscription detection + user Confirm/Dismiss/Correct
  9. Subscription price increase detection
 10. Unusual spending detection (single outlier & category monthly spike)
 11. Possible duplicate transaction detection (overlap, same-day, near-date)
 12. Personalised savings opportunities (zero fabrication + zero double-counting across overlapping tx IDs)
 13. EMI completion timeline & monthly cash-flow release schedule
 14. Savings target persistence & multi-month tracking across future statement uploads
 15. Strict tenant isolation & authentication
"""

import os
import sys
import tempfile
import unittest
from datetime import date, datetime

if "DATABASE_URL" not in os.environ:
    _TMP_DIR = tempfile.mkdtemp(prefix="cardwise_insights_test_")
    os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP_DIR, 'test_cardwise.db')}"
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
from app.models import Category, CreditCard, StatementImport, Transaction, UserCategoryBudget
from app.services.insights_engine import SavingsInsightsEngine


class TestPhase2SavingsInsights(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        startup_populate_defaults()

    def setUp(self):
        reset_rate_limits()

    def _register_user(self, email: str, name: str = "Insights Tester"):
        client = TestClient(app)
        resp = client.post(
            "/api/auth/register",
            json={"email": email, "password": "StrongPassword123!", "full_name": name},
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        return client, resp.json()

    def _seed_rich_fixture(self, user_id: int):
        """
        Insert a rich, strictly fictional multi-month UAE ledger exercising all 12 Phase 2 features
        and every accounting edge case.
        """
        db = SessionLocal()
        try:
            cats = {c.name.lower(): c.id for c in db.query(Category).all()}
            cat_groceries = cats.get("groceries")
            cat_dining = cats.get("food & dining")
            cat_shopping = cats.get("shopping & retail")
            cat_subs = cats.get("subscriptions & tech") or cats.get("bills & utilities") or cats.get("other")
            cat_fees = cats.get("financial & fees")
            cat_emi = cats.get("installments")
            cat_pay = cats.get("payment & refund")

            card = CreditCard(
                user_id=user_id,
                name="ADCB Touchpoints Fixture",
                bank="ADCB",
                last4="4821",
                credit_limit=40000.0,
                currency="AED",
            )
            db.add(card)
            db.flush()

            # Set a Shopping budget of AED 400/month to test budget-overrun savings opportunity
            if cat_shopping:
                db.add(UserCategoryBudget(user_id=user_id, category_id=cat_shopping, monthly_budget=400.0))

            stmt_oct = StatementImport(
                user_id=user_id, card_id=card.id, filename="oct_2026.pdf", file_format="pdf",
                date_range_start=date(2026, 10, 1), date_range_end=date(2026, 10, 31),
                imported_count=10, import_timestamp=datetime.utcnow(),
            )
            stmt_nov = StatementImport(
                user_id=user_id, card_id=card.id, filename="nov_2026.pdf", file_format="pdf",
                date_range_start=date(2026, 10, 28), date_range_end=date(2026, 11, 30),
                imported_count=15, import_timestamp=datetime.utcnow(),
            )
            stmt_dec = StatementImport(
                user_id=user_id, card_id=card.id, filename="dec_partial.pdf", file_format="pdf",
                date_range_start=date(2026, 12, 1), date_range_end=date(2026, 12, 14),
                imported_count=5, import_timestamp=datetime.utcnow(),
            )
            db.add_all([stmt_oct, stmt_nov, stmt_dec])
            db.flush()

            fp_counter = [0]

            def add_tx(d, desc, amt, tx_type="debit", cat_id=None, stmt_id=None):
                fp_counter[0] += 1
                db.add(
                    Transaction(
                        user_id=user_id,
                        card_id=card.id,
                        date=d,
                        description=desc,
                        original_description=desc,
                        amount=amt,
                        transaction_type=tx_type,
                        category_id=cat_id,
                        statement_id=stmt_id,
                        hash_fingerprint=f"fix_{user_id}_{fp_counter[0]}",
                    )
                )

            # --- Prior year annual subscription charge (for Annual cadence detection) ---
            add_tx(date(2025, 11, 10), "AMAZON PRIME UAE ANNUAL", 140.00, "debit", cat_subs, stmt_oct.id)

            # --- Earlier quarterly subscription charge (Aug 2026) ---
            add_tx(date(2026, 8, 12), "ICLOUD STORAGE QUARTERLY", 90.00, "debit", cat_subs, stmt_oct.id)

            # --- Sep 2026 (Complete month for trailing baseline & 3-month subscription history) ---
            add_tx(date(2026, 9, 5), "CARREFOUR DUBAI AE", 300.10, "debit", cat_groceries, stmt_oct.id)
            add_tx(date(2026, 9, 8), "TALABAT DUBAI", 120.00, "debit", cat_dining, stmt_oct.id)
            add_tx(date(2026, 9, 10), "NETFLIX.COM UAE", 49.00, "debit", cat_subs, stmt_oct.id)
            add_tx(date(2026, 9, 15), "NOON.COM DUBAI", 200.00, "debit", cat_shopping, stmt_oct.id)

            # --- Oct 2026 (Complete month #1 for comparison) ---
            # Decimal precision check: 100.10 + 200.20 = 300.30 exactly
            add_tx(date(2026, 10, 4), "CARREFOUR DUBAI AE", 100.10, "debit", cat_groceries, stmt_oct.id)
            add_tx(date(2026, 10, 12), "CARREFOUR ABU DHABI AE", 200.20, "debit", cat_groceries, stmt_oct.id)
            add_tx(date(2026, 10, 10), "NETFLIX.COM UAE", 49.00, "debit", cat_subs, stmt_oct.id)
            add_tx(date(2026, 10, 14), "TALABAT DUBAI", 110.00, "debit", cat_dining, stmt_oct.id)
            add_tx(date(2026, 10, 18), "NOON.COM DUBAI", 250.00, "debit", cat_shopping, stmt_oct.id)
            # Card repayment (MUST be excluded from purchasing spend!)
            add_tx(date(2026, 10, 22), "PAYMENT RECEIVED THANK YOU", 2500.00, "credit", cat_pay, stmt_oct.id)
            # Financed original purchase + EMI conversion credit (MUST NOT count as regular purchase!)
            add_tx(date(2026, 10, 20), "APPLE STORE DUBAI MALL", 5400.00, "debit", cat_shopping, stmt_oct.id)
            add_tx(date(2026, 10, 21), "EPP CONVERSION CREDIT APPLE", 5400.00, "credit", cat_pay, stmt_oct.id)
            # Overlapping boundary tx present in BOTH stmt_oct and stmt_nov!
            add_tx(date(2026, 10, 29), "SPINNEYS DUBAI MARINA", 185.50, "debit", cat_groceries, stmt_oct.id)
            add_tx(date(2026, 10, 29), "SPINNEYS DUBAI MARINA", 185.50, "debit", cat_groceries, stmt_nov.id)

            # --- Nov 2026 (Complete month #2 for comparison) ---
            add_tx(date(2026, 11, 3), "CARREFOUR DUBAI AE", 320.00, "debit", cat_groceries, stmt_nov.id)
            # Quarterly & Annual subscriptions renewing in Nov 2026
            add_tx(date(2026, 11, 11), "ICLOUD STORAGE QUARTERLY", 90.00, "debit", cat_subs, stmt_nov.id)
            add_tx(date(2026, 11, 11), "AMAZON PRIME UAE ANNUAL", 140.00, "debit", cat_subs, stmt_nov.id)
            # Monthly Netflix with price increase (49.00 -> 56.00 = +AED 7.00 / +14.3%)
            add_tx(date(2026, 11, 10), "NETFLIX.COM UAE", 56.00, "debit", cat_subs, stmt_nov.id)
            # Shopping spike + merchant refund (Noon 650 + Amazon 300 - Amazon refund 100 = 850 net Shopping)
            add_tx(date(2026, 11, 7), "NOON.COM DUBAI", 650.00, "debit", cat_shopping, stmt_nov.id)  # Unusual (>2.5x median 225)
            add_tx(date(2026, 11, 9), "AMAZON.AE DUBAI", 300.00, "debit", cat_shopping, stmt_nov.id)
            add_tx(date(2026, 11, 12), "AMAZON.AE REFUND", 100.00, "credit", cat_shopping, stmt_nov.id)
            # Same-day duplicate charge in same statement (Dining)
            add_tx(date(2026, 11, 15), "PAUL BAKERY DUBAI", 85.00, "debit", cat_dining, stmt_nov.id)
            add_tx(date(2026, 11, 15), "PAUL BAKERY DUBAI", 85.00, "debit", cat_dining, stmt_nov.id)
            # EMI monthly installments (separated from regular purchases)
            add_tx(date(2026, 11, 18), "SMART PAY APPLE MACBOOK (1/12)", 450.00, "debit", cat_emi, stmt_nov.id)
            add_tx(date(2026, 11, 18), "IKEA EASY PAYMENT PLAN (10/12)", 325.00, "debit", cat_emi, stmt_nov.id)
            # Bank interest, late fee + partial reversal, Credit Shield, FX fee, VAT
            add_tx(date(2026, 11, 25), "RETAIL INTEREST CHARGE", 150.00, "debit", cat_fees, stmt_nov.id)
            add_tx(date(2026, 11, 25), "LATE PAYMENT FEE", 230.00, "debit", cat_fees, stmt_nov.id)
            add_tx(date(2026, 11, 26), "LATE FEE REVERSAL WAIVER", 100.00, "credit", cat_fees, stmt_nov.id)
            add_tx(date(2026, 11, 25), "CREDIT SHIELD PLUS", 60.00, "debit", cat_fees, stmt_nov.id)
            add_tx(date(2026, 11, 25), "FOREIGN TRANSACTION FEE DCC", 45.00, "debit", cat_fees, stmt_nov.id)
            add_tx(date(2026, 11, 25), "VAT ON BANK FEES 5%", 15.00, "debit", cat_fees, stmt_nov.id)
            # Card bill repayment (excluded from spend!)
            add_tx(date(2026, 11, 28), "AUTOPAY THANK YOU", 3000.00, "credit", cat_pay, stmt_nov.id)

            # --- Dec 2026 (Incomplete ongoing month as of 2026-12-16) ---
            add_tx(date(2026, 12, 4), "CARREFOUR DUBAI AE", 210.00, "debit", cat_groceries, stmt_dec.id)
            add_tx(date(2026, 12, 10), "NETFLIX.COM UAE", 56.00, "debit", cat_subs, stmt_dec.id)

            db.commit()
            return card.id
        finally:
            db.close()

    def test_01_full_financial_engine_accuracy_and_edge_cases(self):
        client, user = self._register_user("phase2_fixture@cardwise.ae")
        card_id = self._seed_rich_fixture(user["id"])

        db = SessionLocal()
        try:
            engine = SavingsInsightsEngine(
                db=db,
                user_id=user["id"],
                card_id=card_id,
                as_of_date=date(2026, 12, 16),
            )
            report = engine.build_report(months_window=6)
        finally:
            db.close()

        # 1. Overlapping statement deduplication & financed purchase exclusion
        meta = report["accounting_metadata"]
        self.assertEqual(meta["deduplicated_overlapping_statement_rows"], 1)
        self.assertEqual(meta["financed_original_purchases_excluded_count"], 1)
        self.assertAlmostEqual(meta["financed_original_purchases_excluded_aed"], 5400.0, places=2)

        # 2. Complete vs Incomplete month handling: compares Nov 2026 vs Oct 2026 (NOT partial Dec 2026!)
        mc = report["monthly_comparison"]
        self.assertTrue(mc["is_comparable"])
        self.assertEqual(mc["current_month"]["month"], "2026-11")
        self.assertTrue(mc["current_month"]["is_complete"])
        self.assertEqual(mc["previous_month"]["month"], "2026-10")
        self.assertTrue(mc["previous_month"]["is_complete"])

        # Exact Decimal totals for Oct 2026:
        # 100.10 + 200.20 + 49.00 + 110.00 + 250.00 + 185.50 (Spinneys counted ONCE!) = 894.80
        # Apple 5400 excluded (financed) & Payment 2500 excluded (repayment)
        self.assertEqual(mc["previous_month"]["net_purchases"], 894.8)
        self.assertEqual(mc["previous_month"]["card_repayments"], 2500.0)

        # Exact Decimal totals for Nov 2026:
        # Purchases: 320 + 90 + 140 + 56 + 650 + 300 + 85 + 85 = 1726.00; Refund: 100.00 -> Net Purchases = 1626.00
        # EMI principal: 450 + 325 = 775.00
        # Interest: 150.00
        # Bank Fees: 230 (late) - 100 (waiver) + 60 (shield) + 45 (FX) + 15 (VAT) = 250.00
        # Total Outflow: 1626 + 775 + 150 + 250 = 2801.00
        self.assertEqual(mc["current_month"]["gross_purchases"], 1726.0)
        self.assertEqual(mc["current_month"]["merchant_refunds"], 100.0)
        self.assertEqual(mc["current_month"]["net_purchases"], 1626.0)
        self.assertEqual(mc["current_month"]["emi_repayments"], 775.0)
        self.assertEqual(mc["current_month"]["interest"], 150.0)
        self.assertEqual(mc["current_month"]["bank_fees"], 250.0)
        self.assertEqual(mc["current_month"]["total_outflow"], 2801.0)
        self.assertEqual(mc["current_month"]["card_repayments"], 3000.0)

        # MTD pace for incomplete Dec 2026 (Dec 1..16 vs Nov 1..16)
        mtd = mc["mtd_pace"]
        self.assertIsNotNone(mtd)
        self.assertEqual(mtd["current_month"], "2026-12")
        self.assertFalse(mtd["is_complete"])
        self.assertEqual(mtd["day_cutoff"], 16)
        self.assertEqual(mtd["current_net_purchases"], 266.0)

        # 3. Category-level spending changes (Shopping & Retail: 850 net in Nov vs 250 in Oct = +600)
        cat_map = {c["category_name"]: c for c in report["category_changes"]}
        self.assertIn("Shopping & Retail", cat_map)
        self.assertEqual(cat_map["Shopping & Retail"]["current_amount"], 850.0)
        self.assertEqual(cat_map["Shopping & Retail"]["previous_amount"], 250.0)
        self.assertEqual(cat_map["Shopping & Retail"]["delta_amount"], 600.0)
        self.assertGreater(len(cat_map["Shopping & Retail"]["transactions"]), 0)

        # 4. Top 10 merchants (normalized Carrefour across Dubai & Abu Dhabi, Amazon refund netted)
        merchants = report["top_merchants"]
        self.assertGreaterEqual(len(merchants), 5)
        self.assertLessEqual(len(merchants), 10)
        merchant_names = [m["merchant"] for m in merchants]
        self.assertIn("CARREFOUR", merchant_names)
        amazon_entry = next((m for m in merchants if "AMAZON.AE" in m["merchant"]), None)
        if amazon_entry:
            self.assertEqual(amazon_entry["net_spend"], 200.0)

        # 5. Trends over 3, 6, 12 months
        self.assertEqual(len(report["spending_trends"]["3m"]), 3)
        self.assertGreaterEqual(len(report["spending_trends"]["6m"]), 4)
        self.assertGreaterEqual(len(report["spending_trends"]["12m"]), 4)

        # 6. Recurring subscriptions: Monthly (Netflix), Quarterly (iCloud), Annual (Amazon Prime)
        subs = report["subscriptions"]["items"]
        cadences = {s["cadence"] for s in subs}
        self.assertIn("monthly", cadences)
        self.assertIn("quarterly", cadences)
        self.assertIn("annual", cadences)
        netflix = next(s for s in subs if "NETFLIX" in s["merchant_key"])
        self.assertIn(netflix["confidence"], {"high", "medium"})
        self.assertGreaterEqual(len(netflix["transactions"]), 3)

        # 7. Subscription price increase detection (Netflix 49 -> 56 = +7/mo, +84/yr)
        incs = report["subscription_price_increases"]
        self.assertTrue(any("NETFLIX" in i["merchant_key"] for i in incs))
        nf_inc = next(i for i in incs if "NETFLIX" in i["merchant_key"])
        self.assertEqual(nf_inc["previous_amount"], 49.0)
        self.assertEqual(nf_inc["current_amount"], 56.0)
        self.assertEqual(nf_inc["increase_amount"], 7.0)
        self.assertEqual(nf_inc["annualized_extra_aed"], 84.0)

        # 8. Unusual spending detection (Noon AED 650 outlier & Shopping spike)
        unusual = report["unusual_spending"]
        self.assertGreaterEqual(len(unusual), 1)
        self.assertTrue(all(len(u["transactions"]) > 0 for u in unusual))

        # 9. Possible duplicates (Spinneys overlapping statement + Paul Bakery same-day duplicate)
        dups = report["possible_duplicates"]
        reasons = {d["reason"] for d in dups}
        self.assertIn("overlapping_statement_import", reasons)
        self.assertIn("same_day_duplicate", reasons)

        # 10. Bank fee & interest breakdown (gross 500, waiver 100 -> net 400)
        fees = report["bank_fees_breakdown"]
        self.assertEqual(fees["gross_charges"], 500.0)
        self.assertEqual(fees["waivers_and_reversals"], 100.0)
        self.assertEqual(fees["net_charges"], 400.0)
        self.assertGreaterEqual(len(fees["by_type"]), 4)

        # 11. Personalised savings opportunities — strict non-overlapping tx IDs & one-time separation
        sav = report["savings_opportunities"]
        recs = sav["recommendations"]
        self.assertGreaterEqual(len(recs), 4)
        seen_tx_ids = set()
        for r in recs:
            self.assertTrue(r["explanation"])
            self.assertTrue(r["calculation"])
            self.assertTrue(len(r["assumptions"]) > 0)
            self.assertTrue(len(r["transactions"]) > 0)
            for t in r["transactions"]:
                self.assertNotIn(
                    t["id"],
                    seen_tx_ids,
                    f"Transaction {t['id']} was double-counted across savings recommendations!",
                )
                seen_tx_ids.add(t["id"])
        # One-time duplicate AED 85 must be in one_time_recoverable, NOT recurring monthly!
        self.assertEqual(sav["one_time_recoverable_savings_aed"], 85.0)

        # 12. EMI completion timeline (Apple 1/12 -> 11 remaining, IKEA 10/12 -> 2 remaining)
        emi = report["emi_timeline"]
        self.assertEqual(emi["active_plans_count"], 2)
        self.assertEqual(emi["total_monthly_emi_aed"], 775.0)
        # Remaining principal: 450*11 (4950) + 325*2 (650) = 5600.00
        self.assertEqual(emi["total_remaining_principal_aed"], 5600.0)
        self.assertEqual(emi["debt_free_month"], "2027-10")
        self.assertEqual(len(emi["monthly_schedule"]), 11)
        # Month 2 (Jan 2027) is 775.00; Month 3 (Feb 2027) drops to 450.00 after IKEA finishes!
        self.assertEqual(emi["monthly_schedule"][1]["total_emi_aed"], 775.0)
        self.assertEqual(emi["monthly_schedule"][2]["total_emi_aed"], 450.0)

    def test_02_zero_fabricated_savings_for_clean_account(self):
        client, user = self._register_user("phase2_clean@cardwise.ae")
        db = SessionLocal()
        try:
            card = CreditCard(user_id=user["id"], name="Clean Card", bank="FAB", last4="9911", credit_limit=20000.0)
            db.add(card)
            db.flush()
            db.add(
                Transaction(
                    user_id=user["id"],
                    card_id=card.id,
                    date=date(2026, 10, 10),
                    description="CARREFOUR DUBAI",
                    amount=300.00,
                    transaction_type="debit",
                    hash_fingerprint="clean_1",
                )
            )
            db.add(
                Transaction(
                    user_id=user["id"],
                    card_id=card.id,
                    date=date(2026, 11, 10),
                    description="CARREFOUR DUBAI",
                    amount=290.00,
                    transaction_type="debit",
                    hash_fingerprint="clean_2",
                )
            )
            db.commit()
        finally:
            db.close()

        resp = client.get("/api/insights/overview")
        self.assertEqual(resp.status_code, 200, resp.text)
        sav = resp.json()["savings_opportunities"]
        self.assertEqual(sav["estimated_monthly_recurring_savings_aed"], 0.0)
        self.assertEqual(sav["one_time_recoverable_savings_aed"], 0.0)
        self.assertEqual(len(sav["recommendations"]), 0)

    def test_03_subscription_overrides_savings_target_and_tenant_isolation(self):
        # Unauthenticated calls must fail with 401
        anon = TestClient(app)
        self.assertEqual(anon.get("/api/insights/overview").status_code, 401)
        self.assertEqual(anon.get("/api/insights/savings-target").status_code, 401)

        client_a, user_a = self._register_user("phase2_tenant_a@cardwise.ae", "User A")
        client_b, _ = self._register_user("phase2_tenant_b@cardwise.ae", "User B")
        card_a_id = self._seed_rich_fixture(user_a["id"])

        # User B cannot query User A's card_id
        r_forbid = client_b.get(f"/api/insights/overview?card_id={card_a_id}")
        self.assertEqual(r_forbid.status_code, 404)

        # User A confirms & renames Netflix subscription, dismisses iCloud
        r_conf = client_a.put(
            "/api/insights/subscriptions",
            json={
                "merchant_key": "NETFLIX.COM",
                "status": "confirmed",
                "display_name": "Netflix Premium UAE",
                "cadence": "monthly",
                "expected_amount": 56.0,
            },
        )
        self.assertEqual(r_conf.status_code, 200, r_conf.text)

        r_dis = client_a.put(
            "/api/insights/subscriptions",
            json={"merchant_key": "ICLOUD STORAGE QUARTERLY", "status": "dismissed"},
        )
        self.assertEqual(r_dis.status_code, 200, r_dis.text)

        ov_a = client_a.get("/api/insights/overview").json()
        nf = next(s for s in ov_a["subscriptions"]["items"] if "NETFLIX" in s["merchant_key"])
        self.assertEqual(nf["status"], "confirmed")
        self.assertEqual(nf["display_name"], "Netflix Premium UAE")
        ic = next(s for s in ov_a["subscriptions"]["items"] if "ICLOUD" in s["merchant_key"])
        self.assertEqual(ic["status"], "dismissed")

        # User A sets a monthly savings target and tracks results across months
        r_tgt = client_a.put(
            "/api/insights/savings-target",
            json={
                "monthly_target_aed": 300.0,
                "baseline_monthly_spend_aed": 2500.0,
                "start_month": "2026-10",
                "notes": "Cut avoidable fees and dining",
            },
        )
        self.assertEqual(r_tgt.status_code, 200, r_tgt.text)
        tgt_data = r_tgt.json()
        self.assertTrue(tgt_data["has_target"])
        self.assertEqual(tgt_data["target"]["monthly_target_aed"], 300.0)
        self.assertGreaterEqual(len(tgt_data["tracking_history"]), 2)
        self.assertGreater(tgt_data["cumulative_saved_aed"], 0.0)

        # User B's target & subscriptions remain completely isolated
        ov_b = client_b.get("/api/insights/overview").json()
        self.assertFalse(ov_b["savings_target"]["has_target"])
        self.assertEqual(ov_b["subscriptions"]["active_count"], 0)

        # Reset subscription override & delete target cleanly
        self.assertEqual(client_a.delete("/api/insights/subscriptions/NETFLIX.COM").status_code, 200)
        self.assertEqual(client_a.delete("/api/insights/savings-target").status_code, 200)

    def test_04_implicit_financed_purchase_exclusion_and_future_statement_target_tracking(self):
        client, user = self._register_user("phase2_implicit_emi@cardwise.ae")
        db = SessionLocal()
        try:
            cats = {c.name.lower(): c.id for c in db.query(Category).all()}
            card = CreditCard(user_id=user["id"], name="ENBD Fixture", bank="Emirates NBD", last4="7392", credit_limit=30000.0)
            db.add(card)
            db.flush()

            # Oct 2026: Regular AED 500 + Original financed purchase AED 3,600 (NO conversion credit line)
            db.add_all([
                Transaction(
                    user_id=user["id"], card_id=card.id, date=date(2026, 10, 5),
                    description="CARREFOUR DUBAI", amount=500.00, transaction_type="debit",
                    category_id=cats.get("groceries"), hash_fingerprint="imp_1",
                ),
                Transaction(
                    user_id=user["id"], card_id=card.id, date=date(2026, 10, 12),
                    description="SHARAF DG DUBAI MALL", amount=3600.00, transaction_type="debit",
                    category_id=cats.get("shopping & retail"), hash_fingerprint="imp_2",
                ),
                # Oct 2026: First EMI installment 1/6 of AED 600 (6 * 600 = 3600 principal!)
                Transaction(
                    user_id=user["id"], card_id=card.id, date=date(2026, 10, 26),
                    description="SHARAF DG EASY PAYMENT PLAN (1/6)", amount=600.00, transaction_type="debit",
                    category_id=cats.get("installments"), hash_fingerprint="imp_3",
                ),
            ])
            db.commit()

            engine1 = SavingsInsightsEngine(db=db, user_id=user["id"], as_of_date=date(2026, 11, 2))
            rep1 = engine1.build_report(months_window=6)
            self.assertEqual(rep1["accounting_metadata"]["financed_original_purchases_excluded_count"], 1)
            self.assertEqual(rep1["accounting_metadata"]["financed_original_purchases_excluded_aed"], 3600.0)
            # Net purchasing spend in Oct MUST be 500.00 (NOT 4100.00!), and EMI repayments MUST be 600.00
            self.assertEqual(rep1["monthly_summary"]["net_purchases_aed"], 500.0)
            self.assertEqual(rep1["monthly_summary"]["emi_repayments_aed"], 600.0)

            # Set savings target starting 2026-11 against AED 500 baseline (goal: save AED 100/mo)
            r_tgt = client.put(
                "/api/insights/savings-target",
                json={
                    "monthly_target_aed": 100.0,
                    "baseline_monthly_spend_aed": 500.0,
                    "start_month": "2026-11",
                },
            )
            self.assertEqual(r_tgt.status_code, 200, r_tgt.text)

            # Upload a future statement for Nov 2026 with only AED 360 spend (saved AED 140 >= AED 100 goal!)
            db.add(
                Transaction(
                    user_id=user["id"], card_id=card.id, date=date(2026, 11, 27),
                    description="CARREFOUR DUBAI", amount=360.00, transaction_type="debit",
                    category_id=cats.get("groceries"), hash_fingerprint="imp_4",
                )
            )
            db.commit()

            engine2 = SavingsInsightsEngine(db=db, user_id=user["id"], as_of_date=date(2026, 12, 2))
            rep2 = engine2.build_report(months_window=6)
            st = rep2["savings_target"]
            self.assertEqual(st["months_tracked"], 1)
            self.assertEqual(st["months_met_target"], 1)
            self.assertEqual(st["cumulative_saved_aed"], 140.0)
            self.assertTrue(st["tracking_history"][0]["met_target"])
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
