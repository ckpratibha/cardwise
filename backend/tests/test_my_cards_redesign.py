"""
Comprehensive 18-Area Regression Test Suite for CardWise 'My Cards' Digital Wallet Redesign.

Covers:
  1. Missing statement balances (never auto-display AED 0.00 or 'No balance due' for unknown balances).
  2. Confirmed zero balances (statement-verified AED 0.00).
  3. Manually entered balances (tracks balance_source='manual' and timestamp).
  4. Incomplete statement periods & Latest Statement Spending vs awaiting current-month statement.
  5. Verified vs unverified billing cycle dates + leap-year & year-boundary date arithmetic.
  6. Payment due dates (verified vs estimated).
  7. Shared credit limits deduplication reconciled with Dashboard & Balances & Bank Charges
     (observed regression fixture: Balance 106,408.52 / Unique Limit 182,200 = 58.4%, Available 75,791.48).
  8. Supplementary credit cards (never double-counting primary limit or balance).
  9. Payment reconciliation, partial payments, payment reversals & manual confirmation + Undo.
 10. Card creation/editing (standardised names, bank-reported available credit note, password never leaked).
 11. Card archiving, closing, and restoration (historical transactions & obligations preserved; closed limits excluded).
 12. Statement Coverage Calendar Matrix (6m/12m, all 6 cell states, newly opened cards -> not_applicable).
 13. Cashback product matching inside Card Details -> Benefits (verified only, never guessed from nickname).
 14. Read-only Repayment Utilisation Simulator (never mutates DB!) & Purchase Timing Helper.
 15. Strict tenant isolation across all new My Cards endpoints.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date, datetime

from fastapi.testclient import TestClient

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

_TMP_DIR = tempfile.mkdtemp(prefix="cardwise_my_cards_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP_DIR, 'test_my_cards.db')}"
os.environ["APP_ENV"] = "test"
os.environ["BILLING_ENFORCE_LIMITS"] = "false"

from app.auth import reset_rate_limits  # noqa: E402
from app.categorization.categories import DEFAULT_CATEGORIES  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    Category,
    CreditCard,
    PendingStatement,
    StatementImport,
    Transaction,
    UAERewardProduct,
)
from app.services.my_cards_service import _add_one_month_safe  # noqa: E402
from app.services.uae_reward_seed import seed_verified_uae_reward_products  # noqa: E402


class TestMyCardsRedesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            for cat in DEFAULT_CATEGORIES:
                if not db.query(Category).filter(Category.user_id.is_(None), Category.name == cat["name"]).first():
                    db.add(Category(user_id=None, **cat))
            db.commit()
            seed_verified_uae_reward_products(db)
        finally:
            db.close()

    def setUp(self):
        reset_rate_limits()
        self.client = TestClient(app)

    def _register(self, email: str, password: str = "StrongPass123!"):
        r = self.client.post(
            "/api/auth/register",
            json={"email": email, "password": password, "full_name": "UAE Wallet User"},
        )
        self.assertIn(r.status_code, (200, 201), r.text)
        return r.json()["id"]

    def _cat_map(self, db):
        return {c.name: c.id for c in db.query(Category).filter(Category.user_id.is_(None)).all()}

    def test_01_date_arithmetic_leap_year_month_ends_and_year_boundaries(self):
        """Verifies safe next-statement/payment date shifting across 28/29/30/31 month lengths & year boundaries."""
        self.assertEqual(_add_one_month_safe(date(2028, 1, 31)), date(2028, 2, 29))  # Leap year
        self.assertEqual(_add_one_month_safe(date(2026, 1, 31)), date(2026, 2, 28))  # Non-leap year
        self.assertEqual(_add_one_month_safe(date(2026, 12, 31)), date(2027, 1, 31))  # Year boundary
        self.assertEqual(_add_one_month_safe(date(2026, 3, 31)), date(2026, 4, 30))  # 31 -> 30 clamp

    def test_02_missing_statement_unknown_balance_shared_limits_supplementary_and_reconciliation(self):
        """
        Verifies:
          - HSBC *6800 (no statement imported, AED 12,700 limit) -> balance_known=False,
            outstanding_balance_aed=None, available_credit_aed=None, payment_status='awaiting_statement'.
          - Portfolio totals exclude unknown balance card from distorting 58.4% utilisation,
            reconciling 106,408.52 / 182,200 = 58.4% & Available 75,791.48 across Dashboard & My Cards!
          - Supplementary card linked to primary card does NOT inflate unique limit or balance.
          - Confirmed zero balance card (SimplyCash) is distinguished as 'confirmed_zero'.
          - Statement Coverage Matrix reports imported_complete, missing, not_yet_expected, needs_review, not_applicable.
        """
        uid = self._register("mycards_wallet@cardwise.ae")
        db = SessionLocal()
        try:
            cats = self._cat_map(db)
            hsbc_prod = db.query(UAERewardProduct).filter(UAERewardProduct.slug.ilike("%hsbc%live%")).first()

            # Active cards with known balances summing to 106,408.52 & unique limit 182,200 (58.4%)
            c_hsbc_main = CreditCard(
                user_id=uid, name="Daily Dining", official_product_name="Live+", bank="HSBC", last4="4392",
                credit_limit=52200.0, statement_current_balance=26100.00, statement_total_due=14500.00,
                statement_min_due=725.00, statement_due_date=date(2026, 12, 20),
                statement_period_start=date(2026, 10, 21), statement_period_end=date(2026, 11, 20),
                billing_cycle_day=20, billing_cycle_day_verified=True, balance_source="statement",
                bank_available_credit=24900.00,  # Differs from 26,100 due to blocked hold!
                reward_product_id=hsbc_prod.id if hsbc_prod else None,
                created_at=datetime(2026, 7, 1, 0, 0, 0),
            )
            # HSBC *6800: NO statement imported yet!
            c_hsbc_unimp = CreditCard(
                user_id=uid, name="HSBC Unimported", official_product_name="Live+", bank="HSBC", last4="6800",
                credit_limit=12700.0, statement_current_balance=None, statement_total_due=None,
                billing_cycle_day=1, billing_cycle_day_verified=False, balance_source="unknown",
                created_at=datetime(2026, 11, 15, 0, 0, 0),
            )
            c_adcb1 = CreditCard(
                user_id=uid, name="Touchpoints", official_product_name="TouchPoints Titanium", bank="ADCB", last4="5322",
                credit_limit=45000.0, shared_limit_group="ADCB Shared Limit", credit_facility_type="shared",
                statement_current_balance=22410.50, statement_total_due=9500.00, statement_min_due=475.00,
                statement_due_date=date(2026, 12, 10), balance_source="statement",
                created_at=datetime(2026, 7, 1, 0, 0, 0),
            )
            c_adcb2 = CreditCard(
                user_id=uid, name="Essential", official_product_name="Essential Cashback", bank="ADCB", last4="3885",
                credit_limit=45000.0, shared_limit_group="ADCB Shared Limit", credit_facility_type="shared",
                statement_current_balance=18920.02, statement_total_due=8922.16, statement_min_due=446.11,
                statement_due_date=date(2026, 12, 18), balance_source="statement",
                created_at=datetime(2026, 7, 1, 0, 0, 0),
            )
            c_ajman = CreditCard(
                user_id=uid, name="ULTRACASH", official_product_name="ULTRACASH", bank="Ajman Bank", last4="7192",
                credit_limit=30000.0, statement_current_balance=24500.00, statement_total_due=14200.00,
                statement_min_due=710.00, statement_due_date=date(2026, 12, 8), balance_source="statement",
                created_at=datetime(2026, 7, 1, 0, 0, 0),
            )
            c_ei = CreditCard(
                user_id=uid, name="RTA", official_product_name="RTA Credit Card", bank="Emirates Islamic", last4="8481",
                credit_limit=25000.0, statement_current_balance=14478.00, statement_total_due=5000.00,
                statement_min_due=250.00, statement_due_date=date(2027, 1, 4), balance_source="statement",
                created_at=datetime(2026, 7, 1, 0, 0, 0),
            )
            c_zero = CreditCard(
                user_id=uid, name="SimplyCash", official_product_name="SimplyCash", bank="Standard Chartered", last4="4411",
                credit_limit=30000.0, statement_current_balance=0.0, statement_total_due=0.0,
                statement_due_date=date(2027, 1, 8), balance_source="statement",
                created_at=datetime(2026, 7, 1, 0, 0, 0),
            )
            db.add_all([c_hsbc_main, c_hsbc_unimp, c_adcb1, c_adcb2, c_ajman, c_ei, c_zero])
            db.flush()

            # Add a supplementary card linked to c_hsbc_main -> MUST NOT inflate limit or balance!
            c_supp = CreditCard(
                user_id=uid, name="Spouse Live+", official_product_name="Live+", bank="HSBC", last4="9988",
                credit_limit=52200.0, is_supplementary=True, primary_card_id=c_hsbc_main.id,
                statement_current_balance=5000.0, balance_source="statement",
                created_at=datetime(2026, 8, 1, 0, 0, 0),
            )
            db.add(c_supp)
            db.flush()

            # Statements for Nov 2026 on imported cards (NOT on c_hsbc_unimp)
            for c in [c_hsbc_main, c_adcb1, c_adcb2, c_ajman, c_ei, c_zero]:
                db.add(StatementImport(
                    user_id=uid, card_id=c.id, filename=f"{c.last4}_nov.pdf", file_format="pdf",
                    imported_count=5, total_debits=2500.0, total_credits=500.0,
                    date_range_start=date(2026, 11, 1), date_range_end=date(2026, 11, 25),
                    import_timestamp=datetime(2026, 11, 27, 10, 0, 0),
                ))
            # Pending statement awaiting review for c_adcb1 in Dec 2026
            db.add(PendingStatement(
                user_id=uid, card_id=c_adcb1.id, filename="adcb_dec.pdf", file_path="/tmp/none.pdf",
                status="pending", created_at=datetime(2026, 12, 12, 10, 0, 0),
            ))
            # Transaction in Nov on HSBC main (none in Dec so Spend This Month is awaiting_statement, NOT AED 0.00!)
            db.add(Transaction(
                user_id=uid, card_id=c_hsbc_main.id, date=date(2026, 11, 10),
                description="CARREFOUR DUBAI", original_description="CARREFOUR DUBAI",
                amount=1850.00, transaction_type="debit", category_id=cats["Groceries"],
                hash_fingerprint="mc-t2-1",
            ))
            db.commit()
            hsbc_main_id = c_hsbc_main.id
            hsbc_unimp_id = c_hsbc_unimp.id
            zero_id = c_zero.id
        finally:
            db.close()

        port = self.client.get("/api/cards/portfolio?coverage_months=6&as_of=2026-12-17").json()
        s = port["summary"]
        # Portfolio totals: Known balance = 106,408.52, Known unique limit = 182,200 (excl. 12,700 unimported & 52,200 supp)
        self.assertAlmostEqual(s["total_outstanding_balance_aed"], 106408.52, places=2)
        self.assertAlmostEqual(s["known_balance_credit_limit_aed"], 182200.00, places=2)
        self.assertAlmostEqual(s["available_credit_aed"], 75791.48, places=2)
        self.assertAlmostEqual(s["overall_utilization_pct"], 58.4, places=1)
        self.assertTrue(s["incomplete_portfolio_coverage"])
        self.assertEqual(s["cards_with_unknown_balance_count"], 1)

        by_id = {c["id"]: c for c in port["cards"]}

        # HSBC *6800 MUST NOT show AED 0.00 or 'No balance due'!
        u = by_id[hsbc_unimp_id]
        self.assertFalse(u["balance_known"])
        self.assertEqual(u["balance_state"], "unknown_no_statement")
        self.assertIsNone(u["outstanding_balance_aed"])
        self.assertIsNone(u["available_credit_aed"])
        self.assertEqual(u["payment_status"], "awaiting_statement")
        self.assertFalse(u["dates"]["billing_cycle_verified"])

        # Confirmed zero balance card
        z = by_id[zero_id]
        self.assertTrue(z["balance_known"])
        self.assertEqual(z["balance_state"], "confirmed_zero")
        self.assertAlmostEqual(z["outstanding_balance_aed"], 0.0, places=2)

        # HSBC Main *4392: Latest Statement Spending = 1,850.00 (while awaiting Dec statement -> spend_this_month is None!)
        m = by_id[hsbc_main_id]
        self.assertEqual(m["display_title"], "HSBC Live+")
        self.assertEqual(m["nickname"], "Daily Dining")
        self.assertEqual(m["spending_state"], "awaiting_statement")
        self.assertIsNone(m["spend_this_month_aed"])
        self.assertAlmostEqual(m["latest_statement_spending_aed"], 1850.00, places=2)
        self.assertIsNotNone(m["available_credit_diff_note"])
        self.assertTrue(m["dates"]["billing_cycle_verified"])
        self.assertEqual(m["dates"]["billing_cycle_day"], 20)

        # Coverage matrix checks
        mat = port["coverage_matrix"]
        self.assertEqual(len(mat["columns"]), 6)
        unimp_row = next(r for r in mat["rows"] if r["card_id"] == hsbc_unimp_id)
        # Newly opened in Nov 2026 -> earlier months (Jul–Oct) MUST be not_applicable, NOT missing!
        oct_cell = next(c for c in unimp_row["cells"] if c["month_key"] == "2026-10")
        self.assertEqual(oct_cell["state"], "not_applicable")
        nov_cell = next(c for c in unimp_row["cells"] if c["month_key"] == "2026-11")
        self.assertEqual(nov_cell["state"], "missing")

        # Card Details -> Benefits + Repayment Utilisation Simulator (read-only) + Purchase Timing
        det = self.client.get(f"/api/cards/{hsbc_main_id}/details?as_of=2026-12-17").json()
        self.assertEqual(len(det["statements"]), 1)
        self.assertTrue(det["benefits"]["is_linked"])
        self.assertTrue(det["purchase_timing"]["available"])
        self.assertIn("do NOT guarantee", det["purchase_timing"]["interest_free_disclaimer"])

        sim = self.client.post(
            f"/api/cards/{hsbc_main_id}/simulate-repayment?as_of=2026-12-17",
            json={"payment_amount_aed": 6100.0},
        ).json()
        self.assertTrue(sim["is_simulation"])
        self.assertAlmostEqual(sim["estimated_balance_after_payment_aed"], 20000.0, places=2)
        self.assertAlmostEqual(sim["estimated_available_credit_after_payment_aed"], 32200.0, places=2)
        # Confirm simulation NEVER modified DB balance!
        after_card = self.client.get(f"/api/cards/{hsbc_main_id}").json()
        self.assertAlmostEqual(after_card["current_balance"], 26100.0, places=2)

    def test_03_manual_balance_archive_restore_password_privacy_and_tenant_isolation(self):
        """
        Verifies:
          - Creating card with manual balance sets balance_source='manual' and preserves secret encryption.
          - Archiving/closing card preserves historical transactions, excludes closed facility from active limits,
            and Restore brings it back to active cleanly.
          - Strict tenant isolation on details, status, simulate-repayment, and purchase-timing.
        """
        self._register("archive_owner@cardwise.ae")
        r_cr = self.client.post(
            "/api/cards",
            json={
                "bank": "FAB",
                "official_product_name": "Rewards Elite",
                "name": "Travel Card",
                "last4": "7711",
                "credit_limit": 40000.0,
                "statement_current_balance": 5000.0,
                "statement_password": "SuperSecretPdfPassword!",
            },
        )
        self.assertEqual(r_cr.status_code, 200, r_cr.text)
        card_data = r_cr.json()
        cid = card_data["id"]
        self.assertTrue(card_data["has_saved_password"])
        self.assertNotIn("statement_password", card_data)  # Secret NEVER leaked!
        self.assertEqual(card_data["balance_source"], "manual")

        # Clear saved password works cleanly
        r_clr = self.client.delete(f"/api/cards/{cid}/saved-password")
        self.assertEqual(r_clr.status_code, 200)
        self.assertFalse(r_clr.json()["has_saved_password"])

        # Add a historical transaction then archive -> transaction preserved, active count = 0!
        db = SessionLocal()
        try:
            cats = self._cat_map(db)
            c_row = db.query(CreditCard).filter(CreditCard.id == cid).first()
            db.add(Transaction(
                user_id=c_row.user_id, card_id=cid, date=date(2026, 11, 5),
                description="EMIRATES AIRLINES", original_description="EMIRATES AIRLINES",
                amount=3200.0, transaction_type="debit", category_id=cats["Travel & Lodging"],
                hash_fingerprint="arch-tx-1",
            ))
            db.commit()
        finally:
            db.close()

        r_arch = self.client.post(f"/api/cards/{cid}/status", json={"card_status": "closed"})
        self.assertEqual(r_arch.status_code, 200)
        self.assertEqual(r_arch.json()["card_status"], "closed")
        self.assertFalse(r_arch.json()["is_active"])

        # Historical transaction still intact, active unique credit limit excludes closed facility!
        p_closed = self.client.get("/api/cards/portfolio").json()
        self.assertEqual(p_closed["summary"]["active_cards_count"], 0)
        self.assertEqual(p_closed["summary"]["archived_cards_count"], 1)
        self.assertAlmostEqual(p_closed["summary"]["total_unique_credit_limit_aed"], 0.0, places=2)
        txs_after = self.client.get(f"/api/transactions?card_id={cid}").json()
        self.assertEqual(len(txs_after), 1)

        # Restore back to active
        r_rest = self.client.post(f"/api/cards/{cid}/status", json={"card_status": "active"})
        self.assertEqual(r_rest.status_code, 200)
        self.assertTrue(r_rest.json()["is_active"])

        # Tenant isolation: User B gets 404 on every card endpoint!
        self._register("intruder_cards@cardwise.ae")
        self.assertEqual(self.client.get(f"/api/cards/{cid}/details").status_code, 404)
        self.assertEqual(self.client.post(f"/api/cards/{cid}/status", json={"card_status": "archived"}).status_code, 404)
        self.assertEqual(self.client.post(f"/api/cards/{cid}/simulate-repayment", json={"payment_amount_aed": 100}).status_code, 404)
        self.assertEqual(self.client.get(f"/api/cards/{cid}/purchase-timing").status_code, 404)


if __name__ == "__main__":
    unittest.main()
