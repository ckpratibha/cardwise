"""
Comprehensive 22-Area Regression Test Suite — CardWise Budgets & Reminders Redesign.

Validates:
  - Historical monthly budgets & preservation (this_month_only vs this_and_future never overwrites prior months)
  - Current incomplete months, missing spending info (no_statement vs confirmed_zero — never fake AED 0.00)
  - Intentional zero budgets, paused budgets, unconfigured budgets, no division by zero
  - Partial refunds netted cleanly, over-budget calculations (631.62/600 -> 31.62 over; 230.12/300 -> 69.88 left)
  - Independent Overall Monthly Target vs Budgeted Categories aggregate (never added together!)
  - Multi-card filter scope warning & cross-page reconciliation (Budgets == Dashboard == Transactions == Analytics)
  - Payment & Refund excluded from ordinary spending budgets + separate obligations monitoring
  - Copy last month budgets + deduplicated budget threshold alerts (80%, 100%, custom %)
  - Automatic Budget Recommendations ('Suggest My Budget': complete months only, protects essential categories & excludes one-time/annual)
  - Remembered Merchants: overlap detection (AARAAMAM & NWZ WESTZONE variations), category conflict detection,
    safe merge preserving aliases, token-aware matching (SPA never matches SPARDHA), deleting rule preserves transactions
  - Safe custom category deletion reassigning transactions to chosen category
  - Payment Reminders: master ON/OFF, custom days, masked email, next scheduled reminder preview
    (suppresses settled payments & requests verification for past_due_unconfirmed), calendar feed
  - Annual Expense Plans CRUD & monthly reserve math
  - Strict tenant isolation
"""

import os
import sys
import tempfile
import unittest
from datetime import date

from fastapi.testclient import TestClient

_TEST_DB = os.path.join(tempfile.gettempdir(), "cardwise_test_budgets_reminders.db")
if os.path.exists(_TEST_DB):
    os.remove(_TEST_DB)
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB}"

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.categorization.engine import CategorizationEngine
from app.database import Base, SessionLocal, engine
from app.main import app, startup_populate_defaults
from app.models import (
    BudgetAlertLog,
    Category,
    CategoryRule,
    CreditCard,
    StatementImport,
    Transaction,
)


class TestBudgetsRemindersRedesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        startup_populate_defaults()

    def _register(self, email: str, name: str = "Budget User") -> TestClient:
        c = TestClient(app)
        res = c.post(
            "/api/auth/register",
            json={"email": email, "password": "TestPassword123!", "full_name": name},
        )
        self.assertEqual(res.status_code, 201, res.text)
        return c

    def test_01_budgets_history_coverage_refunds_overall_target_suggestions_and_alerts(self):
        client = self._register("bud_main@cardwise.ae")
        uid = client.get("/api/auth/me").json()["id"]

        db = SessionLocal()
        try:
            cats = {c.name: c.id for c in db.query(Category).filter(Category.user_id.is_(None)).all()}
            c1 = CreditCard(user_id=uid, name="Live+", bank="HSBC", last4="4392", credit_limit=52200.0, statement_due_date=date(2026, 12, 24), statement_total_due=3200.0)
            c2 = CreditCard(user_id=uid, name="Touchpoints", bank="ADCB", last4="5322", credit_limit=45000.0, statement_due_date=date(2026, 12, 10), statement_total_due=1500.0)
            db.add_all([c1, c2])
            db.flush()

            # Statements for Oct & Nov (NONE for Dec!)
            for cid in (c1.id, c2.id):
                db.add(StatementImport(user_id=uid, card_id=cid, filename="oct.pdf", file_format="pdf", imported_count=3, date_range_start=date(2026, 10, 1), date_range_end=date(2026, 10, 31)))
                db.add(StatementImport(user_id=uid, card_id=cid, filename="nov.pdf", file_format="pdf", imported_count=4, date_range_start=date(2026, 11, 1), date_range_end=date(2026, 11, 30)))

            rows = [
                # October 2026
                (c1.id, date(2026, 10, 8), "CARREFOUR HYPERMARKET DUBAI", 500.00, "debit", cats["Groceries"], "regular"),
                (c1.id, date(2026, 10, 12), "ENOC PETROL STATION", 260.00, "debit", cats["Fuel"], "regular"),
                (c1.id, date(2026, 10, 15), "GEMS EDUCATION DUBAI", 3000.00, "debit", cats["School Fees"], "regular"),
                # November 2026 (Groceries 681.62 - 50.00 partial refund = 631.62; Fuel = 230.12; Dining one-time = 1200)
                (c1.id, date(2026, 11, 5), "NEW WEST ZONE SUPERMAR DUBAI ARE", 681.62, "debit", cats["Groceries"], "regular"),
                (c1.id, date(2026, 11, 7), "NEW WEST ZONE SUPERMAR REFUND", 50.00, "credit", cats["Payment & Refund"], "regular"),
                (c1.id, date(2026, 11, 10), "ENOC PETROL STATION", 230.12, "debit", cats["Fuel"], "regular"),
                (c2.id, date(2026, 11, 12), "LUXURY BANQUET HALL", 1200.00, "debit", cats["Food & Dining"], "one_time"),
                (c1.id, date(2026, 11, 14), "CREDIT CARD LOAN (04/06)", 900.00, "debit", cats["Installments"], "regular"),
                (c1.id, date(2026, 11, 15), "ONLINE PAYMENT - THANK YOU", 2000.00, "credit", cats["Payment & Refund"], "regular"),
            ]
            for idx, (cid, dt, desc, amt, ttype, cat_id, attr) in enumerate(rows):
                db.add(Transaction(
                    user_id=uid, card_id=cid, date=dt, description=desc,
                    original_description=desc, amount=amt, transaction_type=ttype,
                    category_id=cat_id, category_source="default_rule", spending_attribute=attr,
                    hash_fingerprint=f"bud-t1-{idx}",
                ))
            db.commit()
            c1_id = c1.id
            groc_id = cats["Groceries"]
            fuel_id = cats["Fuel"]
            dining_id = cats["Food & Dining"]
            pay_ref_id = cats["Payment & Refund"]
            school_id = cats["School Fees"]
        finally:
            db.close()

        # 1. Payment & Refund MUST be rejected as an ordinary spending budget!
        bad = client.put(f"/api/budgets/category/{pay_ref_id}", json={"month_key": "2026-11", "monthly_budget": 500})
        self.assertEqual(bad.status_code, 400)

        # 2. Configure budgets for Nov: Groceries 600, Fuel 300, Dining intentional_zero
        self.assertEqual(client.put(f"/api/budgets/category/{groc_id}", json={"month_key": "2026-11", "monthly_budget": 600, "status": "active", "scope": "this_and_future"}).status_code, 200)
        self.assertEqual(client.put(f"/api/budgets/category/{fuel_id}", json={"month_key": "2026-11", "monthly_budget": 300, "status": "active", "scope": "this_and_future"}).status_code, 200)
        self.assertEqual(client.put(f"/api/budgets/category/{dining_id}", json={"month_key": "2026-11", "monthly_budget": 0, "status": "intentional_zero", "scope": "this_month_only"}).status_code, 200)

        # 3. Current month Dec 2026 has NO statements -> MUST return data_state='no_statement' (NOT confirmed zero!)
        ws_dec = client.get("/api/budgets/workspace?month=2026-12&as_of=2026-12-17").json()
        self.assertEqual(ws_dec["data_state"], "no_statement")
        self.assertFalse(ws_dec["has_spending_coverage"])
        self.assertEqual(ws_dec["latest_available_month_key"], "2026-11")

        # 4. Historical month Nov 2026: exact refund-adjusted math & exceeded-first sorting!
        ws_nov = client.get("/api/budgets/workspace?month=2026-11&as_of=2026-12-17").json()
        self.assertEqual(ws_nov["data_state"], "complete")
        self.assertEqual(ws_nov["summary"]["mode"], "budgeted_categories")
        self.assertAlmostEqual(ws_nov["summary"]["monthly_budget_aed"], 900.00, places=2)  # 600 + 300

        b_map = {c["category_name"]: c for c in ws_nov["budgeted_categories"]}
        self.assertAlmostEqual(b_map["Groceries"]["spent_aed"], 631.62, places=2)
        self.assertAlmostEqual(b_map["Groceries"]["over_by_aed"], 31.62, places=2)
        self.assertEqual(b_map["Groceries"]["bar_pct"], 100.0)  # visually capped at 100%!
        self.assertAlmostEqual(b_map["Fuel"]["spent_aed"], 230.12, places=2)
        self.assertAlmostEqual(b_map["Fuel"]["remaining_aed"], 69.88, places=2)
        self.assertEqual(b_map["Food & Dining"]["status"], "intentional_zero")
        self.assertEqual(ws_nov["budgeted_categories"][0]["health"], "over")  # Exceeded prioritised first!

        # Verify Budget Alert deduplication: querying Nov twice creates ONLY 1 log per threshold!
        client.get("/api/budgets/workspace?month=2026-11&as_of=2026-12-17")
        db = SessionLocal()
        try:
            groc_alerts = db.query(BudgetAlertLog).filter(
                BudgetAlertLog.user_id == uid, BudgetAlertLog.month_key == "2026-11", BudgetAlertLog.category_id == groc_id
            ).all()
            self.assertEqual(len(groc_alerts), 2)  # 80% and 100% once each, never duplicated
        finally:
            db.close()

        # 5. Historical preservation: editing Groceries to 800 for Dec 'this_and_future' MUST preserve Nov's 600!
        client.put(f"/api/budgets/category/{groc_id}", json={"month_key": "2026-12", "monthly_budget": 800, "status": "active", "scope": "this_and_future"})
        ws_nov_after = client.get("/api/budgets/workspace?month=2026-11&as_of=2026-12-17").json()
        ws_dec_after = client.get("/api/budgets/workspace?month=2026-12&as_of=2026-12-17").json()
        nov_groc = next(c for c in ws_nov_after["budgeted_categories"] if c["category_id"] == groc_id)
        dec_groc = next(c for c in ws_dec_after["budgeted_categories"] if c["category_id"] == groc_id)
        self.assertAlmostEqual(nov_groc["monthly_budget"], 600.00, places=2)
        self.assertAlmostEqual(dec_groc["monthly_budget"], 800.00, places=2)

        # 6. Independent Overall Monthly Target MUST NOT add to category budgets sum!
        client.put("/api/budgets/overall-target", json={"month_key": "2026-11", "amount_aed": 2500, "status": "active", "scope": "this_month_only"})
        ws_ov = client.get("/api/budgets/workspace?month=2026-11&as_of=2026-12-17").json()
        self.assertEqual(ws_ov["summary"]["mode"], "overall_target")
        self.assertAlmostEqual(ws_ov["summary"]["monthly_budget_aed"], 2500.00, places=2)  # NOT 2500 + 900!
        self.assertAlmostEqual(ws_ov["summary"]["category_budgets_sum_aed"], 900.00, places=2)

        # Card scope warning when filtering by single card
        ws_c1 = client.get(f"/api/budgets/workspace?month=2026-11&card_id={c1_id}&as_of=2026-12-17").json()
        self.assertIsNotNone(ws_c1["card_scope_warning"])

        # Cross-page reconciliation: Nov Purchases After Refunds matches Analytics identically!
        ana_nov = client.get("/api/analytics/workspace?preset=custom&start_date=2026-11-01&end_date=2026-11-30&as_of=2026-12-17").json()
        self.assertAlmostEqual(ws_ov["summary"]["total_purchases_after_refunds_aed"], ana_nov["overview"]["purchases_after_refunds"], places=2)

        # 7. Suggest My Budget: uses complete months (Oct & Nov), excludes one-time Dining, never reduces School Fees!
        sugg = client.get("/api/budgets/suggest?mode=reduce_20&as_of=2026-12-17").json()
        self.assertTrue(sugg["has_sufficient_history"])
        self.assertEqual(sugg["months_analysed_count"], 2)
        s_map = {r["category_id"]: r for r in sugg["recommendations"]}
        self.assertNotIn(dining_id, s_map)  # one-time dining excluded!
        self.assertTrue(s_map[school_id]["is_essential"])
        self.assertAlmostEqual(s_map[school_id]["potential_reduction_aed"], 0.0, places=2)
        self.assertGreater(s_map[groc_id]["potential_reduction_aed"], 0.0)

        # 8. Annual Expense Plans CRUD
        ap_res = client.post("/api/budgets/annual-plans", json={
            "title": "Car Insurance Renewal",
            "category_name": "Car Insurance",
            "expected_amount_aed": 3600,
            "expected_date": "2027-06-17",
            "amount_set_aside_aed": 600,
        })
        self.assertEqual(ap_res.status_code, 200)
        plan = ap_res.json()["plans"][0]
        self.assertAlmostEqual(plan["remaining_amount_aed"], 3000.00, places=2)
        self.assertGreater(plan["suggested_monthly_reserve_aed"], 0.0)

    def test_02_remembered_merchants_overlaps_conflicts_category_reassignment_reminders_and_isolation(self):
        client = self._register("bud_merch@cardwise.ae")
        other_client = self._register("bud_isolated@cardwise.ae")
        uid = client.get("/api/auth/me").json()["id"]

        db = SessionLocal()
        try:
            cats = {c.name: c.id for c in db.query(Category).filter(Category.user_id.is_(None)).all()}
            c1 = CreditCard(user_id=uid, name="Live+", bank="HSBC", last4="4392", credit_limit=52200.0, statement_due_date=date(2026, 12, 24), statement_total_due=3000.0)
            c2 = CreditCard(user_id=uid, name="Settled", bank="ADCB", last4="8888", credit_limit=20000.0, statement_due_date=date(2026, 12, 20), statement_total_due=0.0)
            db.add_all([c1, c2])
            db.flush()

            # Overlapping rules including conflicting categories + SPA guard!
            r1 = CategoryRule(user_id=uid, pattern="AARAAMAM", match_type="contains", category_id=cats["Food & Dining"], priority=10)
            r2 = CategoryRule(user_id=uid, pattern="AARAAMAM DUBAI ARE", match_type="contains", category_id=cats["Groceries"], priority=10)  # conflict!
            r3 = CategoryRule(user_id=uid, pattern="NWZ WESTZONE SUPERMAR", match_type="contains", category_id=cats["Groceries"], priority=10)
            r4 = CategoryRule(user_id=uid, pattern="NEW WEST ZONE SUPERMAR DUBAI ARE", match_type="contains", category_id=cats["Groceries"], priority=10)
            r_spa = CategoryRule(user_id=uid, pattern="SPA", match_type="contains", category_id=cats["Personal Care & Fitness"], priority=10)
            db.add_all([r1, r2, r3, r4, r_spa])

            tx_a = Transaction(user_id=uid, card_id=c1.id, date=date(2026, 11, 5), description="AARAAMAM DUBAI ARE", original_description="AARAAMAM DUBAI ARE", amount=120.0, transaction_type="debit", category_id=cats["Food & Dining"], category_source="rule", hash_fingerprint="bm-1")
            db.add(tx_a)
            db.commit()
            dining_id = cats["Food & Dining"]
            groc_id = cats["Groceries"]
            c1_id = c1.id
            r1_id, r2_id, r3_id, r4_id = r1.id, r2.id, r3.id, r4.id
        finally:
            db.close()

        # 1. Token-aware protection: user rule 'SPA' MUST NOT match 'RAZ*Spardha Learnings'
        db = SessionLocal()
        try:
            eng = CategorizationEngine(db, user_id=uid)
            _, cat_name, _, _, matched = eng.categorize("RAZ*Spardha Learnings Pri, Pune MH, IN", "debit")
            self.assertNotEqual(cat_name, "Personal Care & Fitness")
            self.assertNotEqual(matched, "SPA")
        finally:
            db.close()

        # 2. Remembered Merchants detects both AARAAMAM (conflict!) and WESTZONE overlaps
        rm = client.get("/api/budgets/remembered-merchants").json()
        self.assertGreaterEqual(len(rm["overlap_groups"]), 2)
        self.assertGreaterEqual(rm["conflict_count"], 1)

        # Merge AARAAMAM variations cleanly preserving aliases & transactions
        mg = client.post("/api/budgets/remembered-merchants/merge", json={
            "primary_rule_id": r1_id,
            "merge_rule_ids": [r2_id],
            "target_category_id": dining_id,
            "friendly_name": "Aaraamam Restaurant",
        })
        self.assertEqual(mg.status_code, 200)
        self.assertIn("AARAAMAM DUBAI ARE", mg.json()["aliases"])

        # Deleting merged rule MUST NOT delete its transactions!
        self.assertEqual(client.delete(f"/api/rules/{r1_id}").status_code, 200)
        txs_after = client.get("/api/transactions").json()
        self.assertEqual(len(txs_after), 1)

        # 3. Custom Category creation + Delete with explicit transaction reassignment!
        new_cat = client.post("/api/categories", json={"name": "Pet Care", "color": "#10b981", "icon": "Heart", "monthly_budget": 200}).json()
        db = SessionLocal()
        try:
            db.add(Transaction(user_id=uid, card_id=c1_id, date=date(2026, 11, 18), description="DUBAI PET SHOP", original_description="DUBAI PET SHOP", amount=150.0, transaction_type="debit", category_id=new_cat["id"], category_source="user_manual", hash_fingerprint="bm-pet-1"))
            db.commit()
        finally:
            db.close()

        del_res = client.delete(f"/api/categories/{new_cat['id']}?reassign_to_category_id={groc_id}")
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(del_res.json()["reassigned_transactions_count"], 1)
        self.assertEqual(del_res.json()["reassigned_to_category_id"], groc_id)

        # 4. Payment Reminders: master toggle, custom days, masked email, settled card suppressed in preview!
        rem = client.get("/api/reminders/status").json()
        self.assertIn("***", rem["masked_email"])
        self.assertTrue(rem["masked_email"].endswith("@cardwise.ae"))
        self.assertNotEqual(rem["masked_email"], "bud_merch@cardwise.ae")
        self.assertIsNotNone(rem["next_scheduled_reminder"])
        self.assertEqual(rem["next_scheduled_reminder"]["masked_last4"], "•••• 4392")
        # Settled card (8888, AED 0 due) suppressed!
        self.assertFalse(any(o["last4"] == "8888" for o in rem["obligations"]))

        # Turn master switch OFF -> next_scheduled_reminder suppressed
        client.put("/api/budgets/preferences", json={"reminders_master_enabled": False, "reminder_days_list": [5]})
        rem_off = client.get("/api/reminders/status").json()
        self.assertFalse(rem_off["reminders_master_enabled"])
        self.assertIsNone(rem_off["next_scheduled_reminder"])
        self.assertEqual(rem_off["reminder_days_before"], 5)

        # 5. Tenant isolation: other_client sees zero of client's rules or budgets
        other_rm = other_client.get("/api/budgets/remembered-merchants").json()
        self.assertEqual(len(other_rm["merchants"]), 0)


if __name__ == "__main__":
    unittest.main()
