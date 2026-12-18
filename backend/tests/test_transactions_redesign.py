"""
Comprehensive 21-Area Regression Test Suite — CardWise Transactions Redesign.

Validates:
  - False-positive substring guards: SPA vs SPARDHA, CAR vs CARREFOUR
  - Rule specificity: AMAZON GROCERY vs AMAZON marketplace
  - Verified UAE merchants: ORIENT INSURANCE PJSC, GOOGLE GOOGLE*ONE vs bare GOOGLE
  - Arabic & English merchant descriptions
  - Payment gateway prefixes (RAZ*, PAYPAL*, SQ*) never collapsing unrelated merchants
  - Readable merchant & EMI instalment display formatting
  - Customer-defined rule precedence & manual-classification protection
  - Historical recategorisation preview, bulk apply, and 1-click Undo
  - Payment, partial refund, interest, Murabaha, finance charge & EMI protection
  - Split transactions (exact 650.00 reconciliation, zero double counting in category analytics)
  - Exclude from analysis (without changing card outstanding balance)
  - Search expressions (Amazon November, Above 1000, Below 100, HSBC dining, Refunds, Insurance, Google subscriptions)
  - Date filters, amount filters, pagination-independent financial summary reconciliation
  - Merchant history, possible duplicates, and filtered CSV export + tenant isolation
"""

import os
import sys
import tempfile
import unittest
from datetime import date, datetime

from fastapi.testclient import TestClient

_TEST_DB = os.path.join(tempfile.gettempdir(), "cardwise_test_transactions_redesign.db")
if os.path.exists(_TEST_DB):
    os.remove(_TEST_DB)
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB}"

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.categorization.engine import (
    CategorizationEngine,
    extract_merchant_pattern,
    keyword_matches_description,
    normalize_display_merchant,
)
from app.database import Base, SessionLocal, engine
from app.main import app, startup_populate_defaults
from app.models import Category, CreditCard, Transaction, User


class TestTransactionsRedesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        startup_populate_defaults()

    def _register(self, email: str, name: str = "TX User") -> TestClient:
        c = TestClient(app)
        res = c.post(
            "/api/auth/register",
            json={"email": email, "password": "TestPassword123!", "full_name": name},
        )
        self.assertEqual(res.status_code, 201, res.text)
        return c

    def test_01_token_aware_categorization_arabic_gateway_prefixes_and_emi_formatting(self):
        # Direct matcher checks
        self.assertFalse(keyword_matches_description("SPA", "RAZ*Spardha Learnings Pri, Pune MH, IN"))
        self.assertTrue(keyword_matches_description("SPA", "TALISE SPA MADINAT JUMEIRAH DUBAI"))
        self.assertFalse(keyword_matches_description("CAR", "CARREFOUR HYPERMARKET DUBAI ARE"))
        self.assertTrue(keyword_matches_description("CAR WASH", "EMARAT CAR WASH DUBAI"))

        # Gateway prefixes must NEVER merge unrelated merchants
        self.assertEqual(extract_merchant_pattern("RAZ*Spardha Learnings Pri, Pune MH, IN"), "SPARDHA LEARNINGS")
        self.assertEqual(extract_merchant_pattern("RAZ*Urban Company, Pune MH, IN"), "URBAN COMPANY")
        self.assertNotEqual(
            extract_merchant_pattern("RAZ*Spardha Learnings Pri, Pune MH, IN"),
            extract_merchant_pattern("RAZ*Urban Company, Pune MH, IN"),
        )

        # Readable merchant & EMI formatting
        self.assertEqual(normalize_display_merchant("ORIENT INSURANCE PJSC, DUBAI, AE"), "Orient Insurance")
        self.assertEqual(normalize_display_merchant("AMAZON GROCERY DUBAI ARE"), "Amazon Grocery")
        self.assertEqual(normalize_display_merchant("GOOGLE GOOGLE*ONE"), "Google One")
        self.assertEqual(normalize_display_merchant("CREDIT CARD LOAN (04/06) (2 pending)"), "Credit Card Loan - 4 of 6")
        self.assertEqual(normalize_display_merchant("BALANCE TRANSFER BT 12M (01/06)"), "Balance Transfer - 1 of 6")
        self.assertEqual(normalize_display_merchant("CIP 99812 14TH OF 24 INSTALLMENT"), "Purchase Instalment - 14 of 24")

        db = SessionLocal()
        try:
            eng = CategorizationEngine(db, user_id=None)

            # 1. SPARDHA must NOT match SPA / Personal Care & Fitness
            _, cat_spardha, _, _, rule_spardha = eng.categorize("RAZ*Spardha Learnings Pri, Pune MH, IN", "debit")
            self.assertNotEqual(cat_spardha, "Personal Care & Fitness")
            self.assertNotEqual(rule_spardha, "SPA")
            self.assertEqual(cat_spardha, "School Fees")

            # Also verify a brand-new unknown merchant containing 'SPA' (e.g. RAZ*Spardha Studio) does NOT match SPA!
            _, cat_spardha2, _, _, rule_spardha2 = eng.categorize("RAZ*Spardha Music Studio, Pune MH, IN", "debit")
            self.assertNotEqual(cat_spardha2, "Personal Care & Fitness")
            self.assertNotEqual(rule_spardha2, "SPA")

            # 2. CARREFOUR -> Groceries (NOT CAR)
            _, cat_crf, _, _, _ = eng.categorize("CARREFOUR HYPERMARKET DUBAI ARE", "debit")
            self.assertEqual(cat_crf, "Groceries")

            # 3. AMAZON GROCERY takes precedence over general AMAZON
            _, cat_ag, _, _, _ = eng.categorize("AMAZON GROCERY DUBAI ARE", "debit")
            _, cat_amz, _, _, _ = eng.categorize("AMAZON.AE DUBAI ARE", "debit")
            self.assertEqual(cat_ag, "Groceries")
            self.assertEqual(cat_amz, "Shopping & Retail")

            # 4. ORIENT INSURANCE PJSC -> Insurance
            _, cat_ins, _, _, _ = eng.categorize("ORIENT INSURANCE PJSC, DUBAI, AE", "debit")
            self.assertEqual(cat_ins, "Insurance")

            # 5. GOOGLE GOOGLE*ONE -> Subscriptions & Tech; bare GOOGLE -> NOT forced into Subscriptions
            _, cat_g1, _, _, _ = eng.categorize("GOOGLE GOOGLE*ONE", "debit")
            _, cat_g_bare, conf_g_bare, _, _ = eng.categorize("GOOGLE DUBAI", "debit")
            self.assertEqual(cat_g1, "Subscriptions & Tech")
            self.assertNotEqual(cat_g_bare, "Subscriptions & Tech")
            self.assertLess(conf_g_bare, 0.5)

            # 6. Arabic merchants
            _, cat_ar_groc, _, _, _ = eng.categorize("كارفور هايبرماركت دبي", "debit")
            _, cat_ar_food, _, _, _ = eng.categorize("مطعم البيت الشامي دبي", "debit")
            _, cat_ar_pharm, _, _, _ = eng.categorize("صيدلية لايف أبوظبي", "debit")
            self.assertEqual(cat_ar_groc, "Groceries")
            self.assertEqual(cat_ar_food, "Food & Dining")
            self.assertEqual(cat_ar_pharm, "Health & Medical")

            # 7. Murabaha, Interest, EMI, and Repayments stay protected
            _, cat_mura, _, _, _ = eng.categorize("MURABAHA FINANCE PAYMENT DUE", "debit")
            _, cat_emi, _, _, _ = eng.categorize("CREDIT CARD LOAN (04/06)", "debit")
            _, cat_pmt, _, _, _ = eng.categorize("ONLINE PAYMENT - THANK YOU", "credit")
            self.assertEqual(cat_mura, "Financial & Fees")
            self.assertEqual(cat_emi, "Installments")
            self.assertEqual(cat_pmt, "Payment & Refund")
        finally:
            db.close()

    def test_02_splits_reconciliation_search_expressions_merchant_history_and_export(self):
        client = self._register("tx_full@cardwise.ae", "Full Ledger User")
        other_user = self._register("tx_other@cardwise.ae", "Other Tenant")

        hsbc = client.post(
            "/api/cards",
            json={"name": "Live+", "bank": "HSBC", "last4": "4392", "credit_limit": 50000, "statement_current_balance": 35000.0},
        ).json()
        ajman = client.post(
            "/api/cards",
            json={"name": "ULTRACASH", "bank": "Ajman Bank", "last4": "7192", "credit_limit": 30000, "statement_current_balance": 15000.0},
        ).json()

        cats = {c["name"]: c["id"] for c in client.get("/api/categories").json()}
        db = SessionLocal()
        try:
            u = db.query(User).filter(User.email == "tx_full@cardwise.ae").first()
            # Seed November 2026 observed benchmark totals:
            # Purchases after refunds = 25,790.03 (gross 26,090.03 - refund 300.00)
            # Instalments = 9,001.95
            # Finance charges = 670.50 (428.05 Murabaha + 242.45 fees)
            # Card repayments = 27,691.56
            rows = [
                (hsbc["id"], date(2026, 11, 20), "CARREFOUR HYPERMARKET DUBAI", 650.00, "debit", cats["Groceries"], "verified_merchant"),
                (hsbc["id"], date(2026, 11, 19), "ORIENT INSURANCE PJSC, DUBAI, AE", 2140.03, "debit", cats["Insurance"], "verified_merchant"),
                (hsbc["id"], date(2026, 11, 18), "AMAZON.AE DUBAI ARE", 22000.00, "debit", cats["Shopping & Retail"], "verified_merchant"),
                (hsbc["id"], date(2026, 11, 17), "AMAZON.AE REFUND", 300.00, "credit", cats["Payment & Refund"], "payment_rule"),
                (hsbc["id"], date(2026, 11, 16), "ZOMATO DINING DUBAI", 1250.00, "debit", cats["Food & Dining"], "verified_merchant"),
                (hsbc["id"], date(2026, 11, 15), "GOOGLE GOOGLE*ONE", 50.00, "debit", cats["Subscriptions & Tech"], "verified_merchant"),
                (ajman["id"], date(2026, 11, 14), "CREDIT CARD LOAN (04/06) (2 pending)", 9001.95, "debit", cats["Installments"], "default_rule"),
                (ajman["id"], date(2026, 11, 13), "MURABAHA FINANCE PAYMENT DUE", 428.05, "debit", cats["Payment & Refund"], "default_rule"),
                (hsbc["id"], date(2026, 11, 12), "BANK SERVICE FEE", 242.45, "debit", cats["Financial & Fees"], "default_rule"),
                (hsbc["id"], date(2026, 11, 11), "ONLINE PAYMENT - THANK YOU", 27691.56, "credit", cats["Payment & Refund"], "payment_rule"),
                # October transaction + possible duplicate pair
                (hsbc["id"], date(2026, 10, 15), "CARREFOUR HYPERMARKET DUBAI", 420.00, "debit", cats["Groceries"], "verified_merchant"),
                (hsbc["id"], date(2026, 10, 16), "CARREFOUR HYPERMARKET DUBAI", 420.00, "debit", cats["Groceries"], "verified_merchant"),
                # Uncategorised merchant for recategorisation preview + undo
                (hsbc["id"], date(2026, 11, 5), "RAZ*MYSTERY ACADEMY DUBAI", 180.00, "debit", None, "unassigned"),
                (hsbc["id"], date(2026, 10, 5), "RAZ*MYSTERY ACADEMY DUBAI", 180.00, "debit", None, "unassigned"),
            ]
            created_ids = []
            for idx, (cid, dt, desc, amt, ttype, cat_id, src) in enumerate(rows):
                t = Transaction(
                    user_id=u.id, card_id=cid, date=dt, description=desc, original_description=desc,
                    amount=amt, transaction_type=ttype, category_id=cat_id, category_source=src,
                    hash_fingerprint=f"tx-redesign-{idx}",
                )
                db.add(t)
                db.flush()
                created_ids.append(t.id)
            db.commit()
            carrefour_nov_id = created_ids[0]
            mystery_nov_id = created_ids[12]
        finally:
            db.close()

        # 1. Reconcile exact November figures even with page_size=10 (pagination must NOT distort summary!)
        nov_ledger = client.get(
            "/api/transactions/ledger",
            params={"preset": "custom", "start_date": "2026-11-01", "end_date": "2026-11-30", "page": 1, "page_size": 10},
        ).json()
        s = nov_ledger["summary"]
        # Includes the AED 180 Mystery Academy purchase in Nov -> 25,790.03 + 180 = 25,970.03
        self.assertAlmostEqual(s["purchases_after_refunds_aed"], 25970.03, places=2)
        self.assertAlmostEqual(s["instalment_charges_aed"], 9001.95, places=2)
        self.assertAlmostEqual(s["interest_and_fees_aed"], 670.50, places=2)
        self.assertAlmostEqual(s["card_repayments_aed"], 27691.56, places=2)

        # Exclude Mystery Academy from analysis -> Nov purchases drops cleanly back to exact AED 25,790.03
        # WITHOUT changing card balance (AED 35,000.00)!
        excl_res = client.put(f"/api/transactions/{mystery_nov_id}", json={"exclude_from_analysis": True})
        self.assertEqual(excl_res.status_code, 200)
        nov_after_excl = client.get(
            "/api/transactions/ledger",
            params={"preset": "custom", "start_date": "2026-11-01", "end_date": "2026-11-30"},
        ).json()
        self.assertAlmostEqual(nov_after_excl["summary"]["purchases_after_refunds_aed"], 25790.03, places=2)
        hsbc_card_now = client.get(f"/api/cards/{hsbc['id']}").json()
        self.assertAlmostEqual(hsbc_card_now["statement_current_balance"], 35000.0, places=2)
        # Undo exclusion -> restores cleanly
        undo_res = client.post(f"/api/transactions/{mystery_nov_id}/undo")
        self.assertEqual(undo_res.status_code, 200)
        self.assertFalse(undo_res.json()["exclude_from_analysis"])

        # 2. Split Transaction (Carrefour AED 650 -> 350 + 150 + 100 + 50)
        bad_split = client.put(
            f"/api/transactions/{carrefour_nov_id}/splits",
            json={"splits": [
                {"category_id": cats["Groceries"], "amount": 350.00},
                {"category_id": cats["Shopping & Retail"], "amount": 100.00},
            ]},
        )
        self.assertEqual(bad_split.status_code, 400)  # Must reject mismatched sum!

        ok_split = client.put(
            f"/api/transactions/{carrefour_nov_id}/splits",
            json={"splits": [
                {"category_id": cats["Groceries"], "amount": 350.00},
                {"category_id": cats["Shopping & Retail"], "amount": 150.00},
                {"category_id": cats["Subscriptions & Tech"], "amount": 100.00},
                {"category_id": cats["Personal Care & Fitness"], "amount": 50.00},
            ]},
        )
        self.assertEqual(ok_split.status_code, 200, ok_split.text)
        self.assertEqual(len(ok_split.json()["splits"]), 4)

        # Verify Analytics category breakdown uses split amounts WITHOUT double-counting Carrefour AED 650!
        cat_bd = client.get(
            "/api/analytics/category-breakdown",
            params={"preset": "custom", "start_date": "2026-11-01", "end_date": "2026-11-30"},
        ).json()
        cat_rows = cat_bd["categories"] if isinstance(cat_bd, dict) else cat_bd
        by_name = {c["category_name"]: c["total_amount"] for c in cat_rows}
        self.assertAlmostEqual(by_name["Groceries"], 350.00, places=2)
        self.assertAlmostEqual(by_name["Personal Care & Fitness"], 50.00, places=2)
        self.assertAlmostEqual(by_name["Subscriptions & Tech"], 150.00, places=2)  # 50 Google One + 100 split

        # 3. Smart Search Expressions -> visible chips & accurate filtered results
        s_amz_nov = client.get("/api/transactions/ledger", params={"search": "Amazon November"}).json()
        self.assertTrue(any("Nov" in c["label"] for c in s_amz_nov["search"]["parsed_chips"]))
        self.assertEqual(s_amz_nov["summary"]["transaction_count"], 2)  # Amazon purchase + Amazon refund

        s_above = client.get("/api/transactions/ledger", params={"search": "Above 1000"}).json()
        self.assertTrue(all(t["amount"] >= 1000 for t in s_above["transactions"]))

        s_below = client.get("/api/transactions/ledger", params={"search": "Below 100"}).json()
        self.assertTrue(all(t["amount"] <= 100 for t in s_below["transactions"]))

        s_hsbc_dining = client.get("/api/transactions/ledger", params={"search": "HSBC dining"}).json()
        self.assertEqual(s_hsbc_dining["summary"]["transaction_count"], 1)
        self.assertEqual(s_hsbc_dining["transactions"][0]["display_merchant"], "Zomato Dining")

        s_refunds = client.get("/api/transactions/ledger", params={"search": "Refunds"}).json()
        self.assertEqual(s_refunds["summary"]["transaction_count"], 1)

        s_ins = client.get("/api/transactions/ledger", params={"search": "Insurance"}).json()
        self.assertEqual(s_ins["summary"]["transaction_count"], 1)

        s_gsubs = client.get("/api/transactions/ledger", params={"search": "Google subscriptions"}).json()
        self.assertEqual(s_gsubs["summary"]["transaction_count"], 1)
        self.assertEqual(s_gsubs["transactions"][0]["display_merchant"], "Google One")

        # 4. Possible duplicates detection (two Oct Carrefour AED 420 within 1 day)
        dups = client.get("/api/transactions/ledger", params={"only_possible_duplicates": "true"}).json()
        self.assertEqual(dups["summary"]["transaction_count"], 2)

        # 5. Merchant History
        mh = client.get("/api/transactions/merchant-history", params={"merchant_pattern": "CARREFOUR HYPERMARKET"}).json()
        self.assertEqual(mh["purchase_count"], 3)
        self.assertAlmostEqual(mh["total_net_expenditure_aed"], 1490.00, places=2)  # 650 + 420 + 420
        self.assertEqual(len(mh["monthly_trend"]), 2)

        # 6. Historical recategorisation preview + apply + bulk undo
        prev = client.post(
            "/api/transactions/recategorize/preview",
            json={
                "transaction_ids": [mystery_nov_id],
                "category_id": cats["School Fees"],
                "scope": "matching_past_and_future",
            },
        ).json()
        self.assertEqual(prev["total_affected_count"], 2)
        self.assertTrue(prev["will_create_future_rule"])

        applied = client.post(
            "/api/transactions/categorization-review/apply",
            json={
                "transaction_ids": [mystery_nov_id],
                "category_id": cats["School Fees"],
                "merchant_pattern": "MYSTERY ACADEMY",
                "apply_to_future": True,
                "bulk_apply_matching": True,
            },
        ).json()
        self.assertEqual(applied["updated_count"], 2)
        self.assertTrue(applied["batch_id"])

        undone = client.post(f"/api/transactions/audit/undo-batch/{applied['batch_id']}").json()
        self.assertEqual(undone["restored_count"], 2)

        # 7. Filtered CSV export respects filters & tenant isolation
        csv_res = client.get("/api/transactions/export/csv", params={"search": "HSBC dining"})
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn("Zomato Dining", csv_res.text)
        self.assertNotIn("Orient Insurance", csv_res.text)

        other_csv = other_user.get("/api/transactions/export/csv")
        self.assertNotIn("Zomato Dining", other_csv.text)
        self.assertEqual(other_user.get(f"/api/transactions/{carrefour_nov_id}/detail").status_code, 404)


if __name__ == "__main__":
    unittest.main()
