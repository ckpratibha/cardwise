import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal

# Isolated SQLite test DB before app imports
_TMP_DIR = tempfile.mkdtemp(prefix="cardwise_p0_tests_")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP_DIR, 'p0_test.db')}"
os.environ["APP_ENV"] = "development"
os.environ["BILLING_ENFORCE_LIMITS"] = "false"

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PROJECT_ROOT = os.path.abspath(os.path.join(BACKEND_DIR, ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi.testclient import TestClient

from app.database import Base, SessionLocal, engine
from app.main import app, startup_populate_defaults
from app.models import (
    Category,
    CreditCard,
    PendingStatement,
    StatementImport,
    Transaction,
    User,
    UserCategoryBudget,
)
from app.security import encrypt_secret, hash_password
from app.services.financial_aggregation import uae_today


class TestFinancialConsistencyAndPrivacyP0(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        startup_populate_defaults()
        cls.client = TestClient(app)

    def _register_and_login(self, email: str):
        r = self.client.post(
            "/api/auth/register",
            json={"email": email, "password": "TestPassword123!", "full_name": "P0 Tester"},
        )
        self.assertIn(r.status_code, (200, 201), r.text)
        return r.json()

    def test_01_demo_regression_consistency_and_category_reconciliation(self):
        """
        Regression fixture reproducing the exact observed demo values:
          - This Month debits sum = AED 5,411.08
          - This Month categories: Installments 1,525.00, Bills & Utilities 1,044.20,
            Groceries 801.15, Shopping & Retail 624.60, plus remaining categories summing to 5,411.08
          - This Month repayment credit = AED 6,250.00 -> Net Card Activity = -838.92
          - All Time categories: Installments 4,200.00, Bills & Utilities 3,280.60,
            Groceries 2,197.55, Shopping & Retail 1,325.60
        Verifies Dashboard summary and Spend by Category reconcile 100% (0.00 variance)
        and multi-month budgets scale properly instead of comparing to 1 month.
        """
        me = self._register_and_login("p0_regression@cardwise.ae")
        user_id = me["id"]

        db = SessionLocal()
        try:
            today = uae_today()
            cur_y, cur_m = today.year, today.month
            m1_y, m1_m = (cur_y, cur_m - 1) if cur_m > 1 else (cur_y - 1, 12)
            m2_y, m2_m = (m1_y, m1_m - 1) if m1_m > 1 else (m1_y - 1, 12)

            cats = {c.name: c.id for c in db.query(Category).filter(Category.user_id.is_(None)).all()}
            db.add(UserCategoryBudget(user_id=user_id, category_id=cats["Groceries"], monthly_budget=1000.0))

            c1 = CreditCard(
                user_id=user_id,
                name="365 Cashback",
                bank="ADCB",
                last4="4821",
                credit_limit=25000.0,
                statement_current_balance=5120.00,
                statement_total_due=3410.50,
            )
            c2 = CreditCard(
                user_id=user_id,
                name="Live+",
                bank="HSBC UAE",
                last4="2156",
                credit_limit=20000.0,
                statement_current_balance=2000.58,
                statement_total_due=2000.58,
            )
            db.add_all([c1, c2])
            db.flush()

            d_cur = lambda d: date(cur_y, cur_m, min(d, max(1, today.day)))
            d_m1 = lambda d: date(m1_y, m1_m, min(d, 28))
            d_m2 = lambda d: date(m2_y, m2_m, min(d, 28))

            rows = [
                # Current month: total debits = 5,411.08
                (c1.id, d_cur(1), "EASY PAYMENT PLAN APPLE (4/12)", 1525.00, "debit", "Installments"),
                (c1.id, d_cur(2), "DEWA ELECTRICITY DUBAI", 1044.20, "debit", "Bills & Utilities"),
                (c2.id, d_cur(3), "CARREFOUR HYPERMARKET", 801.15, "debit", "Groceries"),
                (c1.id, d_cur(4), "AMAZON.AE RETAIL", 624.60, "debit", "Shopping & Retail"),
                (c2.id, d_cur(5), "TALABAT FOOD DELIVERY", 518.40, "debit", "Food & Dining"),
                (c1.id, d_cur(6), "ENOC PETROL STATION", 422.73, "debit", "Fuel"),
                (c1.id, d_cur(7), "FINANCE CHARGE INTEREST", 315.00, "debit", "Financial & Fees"),
                (c2.id, d_cur(8), "VOX CINEMAS MOE", 160.00, "debit", None),  # Uncategorised -> Other
                (c1.id, d_cur(9), "PAYMENT RECEIVED - THANK YOU", 6250.00, "credit", "Payment & Refund"),
                # Prior months (bringing All Time totals to exact regression numbers)
                (c1.id, d_m1(5), "EASY PAYMENT PLAN APPLE (3/12)", 1350.00, "debit", "Installments"),
                (c1.id, d_m1(6), "DEWA ELECTRICITY DUBAI", 1150.40, "debit", "Bills & Utilities"),
                (c2.id, d_m1(7), "CARREFOUR HYPERMARKET", 720.40, "debit", "Groceries"),
                (c1.id, d_m1(8), "NOON.COM DUBAI", 380.00, "debit", "Shopping & Retail"),
                (c1.id, d_m2(5), "EASY PAYMENT PLAN APPLE (2/12)", 1325.00, "debit", "Installments"),
                (c1.id, d_m2(6), "DEWA ELECTRICITY DUBAI", 1086.00, "debit", "Bills & Utilities"),
                (c2.id, d_m2(7), "LULU HYPERMARKET", 676.00, "debit", "Groceries"),
                (c1.id, d_m2(8), "AMAZON.AE RETAIL", 321.00, "debit", "Shopping & Retail"),
            ]
            for idx, (cid, dt, desc, amt, ttype, cname) in enumerate(rows):
                db.add(
                    Transaction(
                        user_id=user_id,
                        card_id=cid,
                        date=dt,
                        description=desc,
                        original_description=desc,
                        amount=amt,
                        transaction_type=ttype,
                        category_id=cats.get(cname) if cname else None,
                        hash_fingerprint=f"reg_tx_{idx}",
                    )
                )
            db.commit()
        finally:
            db.close()

        # 1. Default summary & default category-breakdown MUST BOTH be This Month and reconcile to 5,411.08
        sum_r = self.client.get("/api/analytics/summary")
        self.assertEqual(sum_r.status_code, 200)
        summary = sum_r.json()
        self.assertEqual(summary["period_preset"], "this_month")
        self.assertAlmostEqual(summary["total_period_expenditure"], 5411.08, places=2)
        self.assertAlmostEqual(summary["total_spent_this_month"], 5411.08, places=2)
        self.assertAlmostEqual(summary["card_repayments"], 6250.00, places=2)
        self.assertAlmostEqual(summary["net_card_activity"], -838.92, places=2)
        # Consumer purchasing spend = 5411.08 - 1525.00 (EMI) - 315.00 (Interest) = 3571.08 (repayment NEVER reduces it!)
        self.assertAlmostEqual(summary["consumer_purchasing_spend"], 3571.08, places=2)

        cat_r = self.client.get("/api/analytics/category-breakdown")
        self.assertEqual(cat_r.status_code, 200)
        cats_this_month = cat_r.json()
        cat_map = {c["category_name"]: c["total_amount"] for c in cats_this_month}
        self.assertAlmostEqual(cat_map["Installments"], 1525.00, places=2)
        self.assertAlmostEqual(cat_map["Bills & Utilities"], 1044.20, places=2)
        self.assertAlmostEqual(cat_map["Groceries"], 801.15, places=2)
        self.assertAlmostEqual(cat_map["Shopping & Retail"], 624.60, places=2)
        self.assertAlmostEqual(cat_map["Uncategorised"], 160.00, places=2)
        # Exact reconciliation including uncategorised rows
        cat_sum = sum(Decimal(str(c["total_amount"])) for c in cats_this_month)
        self.assertEqual(cat_sum, Decimal("5411.08"))

        # 2. Top-N grouping consolidates tail into "Other Categories" (never merging into Other) and STILL reconciles to exact 5,411.08
        top4 = self.client.get("/api/analytics/category-breakdown?top_n=4").json()
        self.assertEqual(len(top4), 5)  # Top 4 + Other Categories
        self.assertEqual(top4[-1]["category_name"], "Other Categories")
        top4_sum = sum(Decimal(str(c["total_amount"])) for c in top4)
        self.assertEqual(top4_sum, Decimal("5411.08"))

        # 3. All Time preset returns the All Time totals AND multi-month scaled budgets
        all_cats = self.client.get("/api/analytics/category-breakdown?preset=all_time").json()
        all_map = {c["category_name"]: c for c in all_cats}
        self.assertAlmostEqual(all_map["Installments"]["total_amount"], 4200.00, places=2)
        self.assertAlmostEqual(all_map["Bills & Utilities"]["total_amount"], 3280.60, places=2)
        self.assertAlmostEqual(all_map["Groceries"]["total_amount"], 2197.55, places=2)
        self.assertAlmostEqual(all_map["Shopping & Retail"]["total_amount"], 1325.60, places=2)
        self.assertEqual(all_map["Groceries"]["budget_mode"], "multi_month")
        self.assertEqual(all_map["Groceries"]["months_in_period"], 3)
        self.assertAlmostEqual(all_map["Groceries"]["period_budget"], 3000.00, places=2)

        # 4. Definitions endpoint documents Net Card Activity & core metrics
        defs = self.client.get("/api/analytics/definitions").json()
        self.assertIn("net_card_activity", defs["definitions"])
        self.assertIn("consumer_purchasing_spend", defs["definitions"])

    def test_02_ten_types_refunds_reversals_duplicates_emi_and_multicard(self):
        """
        Tests all 10 separated transaction types, overlapping statement deduplication,
        EMI conversion double-counting prevention, refunds, reversals, and Decimal accuracy.
        """
        me = self._register_and_login("p0_tentypes@cardwise.ae")
        user_id = me["id"]

        db = SessionLocal()
        try:
            today = uae_today()
            d1 = date(today.year, today.month, 1)
            cats = {c.name: c.id for c in db.query(Category).filter(Category.user_id.is_(None)).all()}

            c1 = CreditCard(user_id=user_id, name="Card A", bank="ENBD", last4="1111", credit_limit=15000.0)
            c2 = CreditCard(user_id=user_id, name="Card B", bank="FAB", last4="2222", credit_limit=15000.0)
            db.add_all([c1, c2])
            db.flush()

            s1 = StatementImport(user_id=user_id, card_id=c1.id, filename="s1.pdf", file_format="pdf", imported_count=5)
            s2 = StatementImport(user_id=user_id, card_id=c1.id, filename="s2_overlap.pdf", file_format="pdf", imported_count=2)
            db.add_all([s1, s2])
            db.flush()

            txs = [
                # Purchase 1 (with decimal precision .10 + .20)
                (c1.id, s1.id, d1, "CARREFOUR DUBAI", 100.10, "debit", cats["Groceries"]),
                (c2.id, None, d1, "SPINNEYS DUBAI", 200.20, "debit", cats["Groceries"]),
                # Overlapping duplicate of CARREFOUR DUBAI from second statement -> MUST be deduplicated!
                (c1.id, s2.id, d1, "CARREFOUR DUBAI", 100.10, "debit", cats["Groceries"]),
                # Financed original lump sum + EPP conversion credit -> MUST NOT double-count purchase!
                (c1.id, s1.id, d1, "SHARAF DG ELECTRONICS", 1200.00, "debit", cats["Shopping & Retail"]),
                (c1.id, s1.id, d1, "EPP CONVERSION CREDIT SHARAF DG", 1200.00, "credit", cats["Payment & Refund"]),
                # EMI principal
                (c1.id, s1.id, d1, "EASY PAYMENT PLAN SHARAF DG (1/12)", 100.00, "debit", cats["Installments"]),
                # Financing charge (Credit Shield)
                (c1.id, s1.id, d1, "CREDIT SHIELD PLUS CHARGE", 25.00, "debit", cats["Financial & Fees"]),
                # Interest
                (c1.id, s1.id, d1, "FINANCE CHARGE INTEREST", 40.00, "debit", cats["Financial & Fees"]),
                # Bank fee
                (c2.id, None, d1, "LATE PAYMENT FEE", 50.00, "debit", cats["Financial & Fees"]),
                # Merchant refund (nets against purchases!)
                (c2.id, None, d1, "SPINNEYS DUBAI REFUND", 50.20, "credit", cats["Groceries"]),
                # Card repayment (MUST NOT reduce consumer purchasing spend!)
                (c1.id, s1.id, d1, "PAYMENT RECEIVED THANK YOU", 500.00, "credit", cats["Payment & Refund"]),
                # Cashback credit
                (c2.id, None, d1, "MONTHLY CASHBACK REWARD CREDIT", 35.00, "credit", cats["Payment & Refund"]),
                # Reversal / Fee waiver
                (c2.id, None, d1, "LATE FEE WAIVER REVERSAL", 50.00, "credit", cats["Financial & Fees"]),
                # Other credit
                (c2.id, None, d1, "MISCELLANEOUS STATEMENT CREDIT", 10.00, "credit", None),
            ]
            for idx, (cid, sid, dt, desc, amt, ttype, cat_id) in enumerate(txs):
                db.add(
                    Transaction(
                        user_id=user_id,
                        card_id=cid,
                        statement_id=sid,
                        date=dt,
                        description=desc,
                        original_description=desc,
                        amount=amt,
                        transaction_type=ttype,
                        category_id=cat_id,
                        hash_fingerprint=f"tt_tx_{idx}",
                    )
                )
            db.commit()
        finally:
            db.close()

        summary = self.client.get("/api/analytics/summary?preset=this_month").json()
        self.assertEqual(summary["duplicate_import_count"], 1)
        self.assertEqual(summary["financed_original_excluded_count"], 1)

        b = summary["buckets"]
        self.assertAlmostEqual(b["purchases"], 300.30, places=2)  # 100.10 + 200.20 (dup & financed excluded!)
        self.assertAlmostEqual(b["emi_principal"], 100.00, places=2)
        self.assertAlmostEqual(b["financing_charges"], 25.00, places=2)
        self.assertAlmostEqual(b["interest"], 40.00, places=2)
        self.assertAlmostEqual(b["bank_fees"], 50.00, places=2)
        self.assertAlmostEqual(b["merchant_refunds"], 50.20, places=2)
        self.assertAlmostEqual(b["card_repayments"], 500.00, places=2)
        self.assertAlmostEqual(b["cashback_credits"], 35.00, places=2)
        self.assertAlmostEqual(b["reversals"], 1250.00, places=2)  # 1200 EPP conversion + 50 fee waiver
        self.assertAlmostEqual(b["other_credits"], 10.00, places=2)

        # Consumer purchasing spend = 300.30 - 50.20 = 250.10 (repayment NEVER reduces it!)
        self.assertAlmostEqual(summary["consumer_purchasing_spend"], 250.10, places=2)
        # Net finance & fees = 40 + 25 + 50 - 50 waiver = 65.00
        self.assertAlmostEqual(summary["total_finance_charges"], 65.00, places=2)
        # Total period expenditure = 250.10 + 100.00 + 65.00 = 415.10
        self.assertAlmostEqual(summary["total_period_expenditure"], 415.10, places=2)

    def test_03_pdf_opt_in_consent_password_removal_and_uae_samples(self):
        """
        Verifies:
          - Default preview does NOT save card PDF password (explicit opt-in required).
          - DELETE /api/cards/{id}/saved-password clears previously saved passwords.
          - Abandoned pending statements (>7d) are shredded by /api/statements/pending/cleanup.
          - All 4 fictional UAE bank sample CSVs parse cleanly via /api/statements/preview.
        """
        me = self._register_and_login("p0_privacy@cardwise.ae")
        user_id = me["id"]

        card = self.client.post(
            "/api/cards",
            json={"name": "Duo", "bank": "Emirates NBD", "last4": "9090", "credit_limit": 20000},
        ).json()
        card_id = card["id"]

        # 1. Verify all 4 UAE bank sample statements parse cleanly & default save_password=False does NOT persist password
        sample_files = [
            "emirates_nbd_statement_sample.csv",
            "adcb_statement_sample.csv",
            "fab_statement_sample.csv",
            "mashreq_statement_sample.csv",
        ]
        for fname in sample_files:
            fpath = os.path.join(PROJECT_ROOT, "sample_statements", fname)
            self.assertTrue(os.path.isfile(fpath), f"Missing UAE sample file: {fname}")
            with open(fpath, "rb") as f:
                resp = self.client.post(
                    "/api/statements/preview",
                    data={"card_id": str(card_id), "password": "TempPasswordOnly"},
                    files={"file": (fname, f, "text/csv")},
                )
            self.assertEqual(resp.status_code, 200, f"{fname} preview failed: {resp.text}")
            body = resp.json()
            self.assertGreaterEqual(body["total_parsed"], 5)
            self.assertFalse(body["password_saved"])
            self.assertIn("reconciliation_note", body)

        # Card must NOT have saved password because user did not opt in
        card_after = self.client.get(f"/api/cards/{card_id}").json()
        self.assertFalse(card_after["has_saved_password"])

        # 2. Save password explicitly, then remove via DELETE /api/cards/{id}/saved-password
        db = SessionLocal()
        try:
            c_obj = db.query(CreditCard).filter(CreditCard.id == card_id).first()
            c_obj.statement_password = encrypt_secret("OptedInSecret123")
            # Seed one stale (>7d) and one fresh (<7d) staged pending statement
            stale_path = os.path.join(_TMP_DIR, "abandoned_old.pdf")
            fresh_path = os.path.join(_TMP_DIR, "fresh_new.pdf")
            with open(stale_path, "wb") as f:
                f.write(b"%PDF-1.4 stale")
            with open(fresh_path, "wb") as f:
                f.write(b"%PDF-1.4 fresh")
            db.add_all(
                [
                    PendingStatement(
                        user_id=user_id,
                        card_id=card_id,
                        source="email_forward",
                        filename="abandoned_old.pdf",
                        file_path=stale_path,
                        status="needs_password",
                        created_at=datetime.utcnow() - timedelta(days=10),
                    ),
                    PendingStatement(
                        user_id=user_id,
                        card_id=card_id,
                        source="email_forward",
                        filename="fresh_new.pdf",
                        file_path=fresh_path,
                        status="needs_password",
                        created_at=datetime.utcnow() - timedelta(days=1),
                    ),
                ]
            )
            db.commit()
        finally:
            db.close()

        self.assertTrue(self.client.get(f"/api/cards/{card_id}").json()["has_saved_password"])
        cleared = self.client.delete(f"/api/cards/{card_id}/saved-password")
        self.assertEqual(cleared.status_code, 200)
        self.assertFalse(cleared.json()["has_saved_password"])

        # 3. Abandoned pending cleanup shreds only the >7d PDF and keeps the 1-day-old PDF
        clean_r = self.client.post("/api/statements/pending/cleanup?max_age_days=7")
        self.assertEqual(clean_r.status_code, 200)
        self.assertEqual(clean_r.json()["shredded_count"], 1)
        self.assertFalse(os.path.exists(stale_path))
        self.assertTrue(os.path.exists(fresh_path))


if __name__ == "__main__":
    unittest.main()
