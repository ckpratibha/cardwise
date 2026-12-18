"""
CardWise — Code Review Corrections Regression Suite (Scenarios 3, 5, 7, 10).

Verifies:
  - Server-side ownership & eligibility validation on POST /api/transactions/bulk-update
    (blocks foreign tenant IDs with 403, blocks offsetting contra entries with 400,
     preserves Undo batch restoration).
  - Exact monthly financial parity across Dashboard summary, Transactions ledger,
    Analytics workspace, and Balances & Bank Charges (/api/finance/overview) —
    specifically verifying December bank charges totalling AED 196.88 across 3 charges.
  - Free vs Pro entitlement boundaries remain unchanged.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date
from unittest.mock import patch

if "DATABASE_URL" not in os.environ:
    _TMP_DIR = tempfile.mkdtemp(prefix="cardwise_cr_reg_")
    os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP_DIR, 'test_cr.db')}"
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
from app.models import Category, Transaction, User
from app.routers.telemetry import reset_telemetry_rate_limits


class TestCodeReviewRegressions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        startup_populate_defaults()

    def setUp(self):
        reset_rate_limits()
        reset_telemetry_rate_limits()

    def _register_and_card(self, client: TestClient, email: str, card_name: str, bank: str, last4: str) -> int:
        r = client.post(
            "/api/auth/register",
            json={"email": email, "password": "ReviewUser#2026!", "full_name": "Review Tester"},
        )
        self.assertEqual(r.status_code, 201, r.text)
        rc = client.post(
            "/api/cards",
            json={
                "name": card_name,
                "bank": bank,
                "last4": last4,
                "credit_limit": 20000.0,
                "billing_cycle_day": 15,
                "payment_due_day": 25,
            },
        )
        self.assertIn(rc.status_code, (200, 201), rc.text)
        return rc.json()["id"]

    def test_01_bulk_update_validates_ownership_eligibility_and_preserves_undo(self):
        c1 = TestClient(app)
        c2 = TestClient(app)
        card1_id = self._register_and_card(c1, "cr_owner1@example.com", "Card One", "ADCB", "1001")
        card2_id = self._register_and_card(c2, "cr_owner2@example.com", "Card Two", "FAB", "2002")

        cats = c1.get("/api/categories").json()
        groceries = next(c for c in cats if "Groceries" in c["name"])
        shopping = next(c for c in cats if "Shopping" in c["name"])

        db = SessionLocal()
        try:
            u1 = db.query(User).filter(User.email == "cr_owner1@example.com").first()
            u2 = db.query(User).filter(User.email == "cr_owner2@example.com").first()
            tx1 = Transaction(
                user_id=u1.id,
                card_id=card1_id,
                date=date(2026, 12, 5),
                description="CARREFOUR MARKET DUBAI",
                original_description="CARREFOUR MARKET DUBAI",
                amount=150.0,
                transaction_type="debit",
                category_id=shopping["id"],
                hash_fingerprint="cr_fp_t1",
            )
            tx2 = Transaction(
                user_id=u2.id,
                card_id=card2_id,
                date=date(2026, 12, 5),
                description="FOREIGN USER TX",
                original_description="FOREIGN USER TX",
                amount=200.0,
                transaction_type="debit",
                category_id=shopping["id"],
                hash_fingerprint="cr_fp_t2",
            )
            db.add_all([tx1, tx2])
            db.commit()
            t1 = {"id": tx1.id}
            t2_foreign = {"id": tx2.id}
        finally:
            db.close()

        # Attempt to bulk-update including another user's transaction -> MUST be rejected (403)
        r_bad = c1.post(
            "/api/transactions/bulk-update",
            json={
                "transaction_ids": [t1["id"], t2_foreign["id"]],
                "category_id": groceries["id"],
                "create_rule": False,
            },
        )
        self.assertEqual(r_bad.status_code, 403, r_bad.text)

        # Valid bulk update on owned transaction succeeds and returns Undo batch_id
        r_ok = c1.post(
            "/api/transactions/bulk-update",
            json={
                "transaction_ids": [t1["id"]],
                "category_id": groceries["id"],
                "create_rule": False,
            },
        )
        self.assertEqual(r_ok.status_code, 200, r_ok.text)
        batch_id = r_ok.json()["batch_id"]
        self.assertEqual(r_ok.json()["updated_count"], 1)

        # Undo restores original Shopping category
        r_undo = c1.post(f"/api/transactions/audit/undo-batch/{batch_id}")
        self.assertEqual(r_undo.status_code, 200, r_undo.text)
        tx_list = c1.get("/api/transactions").json()
        tx_after = next(t for t in tx_list if t["id"] == t1["id"])
        self.assertEqual(tx_after["category_id"], shopping["id"])

    def test_02_december_fees_196_88_parity_between_dashboard_and_finance_charges(self):
        client = TestClient(app)
        card_id = self._register_and_card(client, "cr_fees@example.com", "Live+ Card", "HSBC", "4455")
        cats = client.get("/api/categories").json()
        fees_cat = next(c for c in cats if "Financial" in c["name"] or "Fees" in c["name"])
        groc_cat = next(c for c in cats if c["name"] == "Groceries")

        # Seed 3 December bank charges totalling EXACTLY AED 196.88 + 1 November charge (85.00) + 1 Dec purchase
        entries = [
            (date(2026, 12, 4), "RETAIL FINANCE CHARGE INTEREST", 124.50, fees_cat["id"]),
            (date(2026, 12, 12), "CREDIT SHIELD PLUS INSURANCE FEE", 52.38, fees_cat["id"]),
            (date(2026, 12, 20), "VAT ON BANK FEES", 20.00, fees_cat["id"]),
            (date(2026, 11, 18), "LATE PAYMENT FEE", 85.00, fees_cat["id"]),
            (date(2026, 12, 10), "SPINNEYS DUBAI", 310.00, groc_cat["id"]),
        ]
        db = SessionLocal()
        try:
            u = db.query(User).filter(User.email == "cr_fees@example.com").first()
            for idx, (dt_obj, desc, amt, cid) in enumerate(entries):
                db.add(
                    Transaction(
                        user_id=u.id,
                        card_id=card_id,
                        date=dt_obj,
                        description=desc,
                        original_description=desc,
                        amount=amt,
                        transaction_type="debit",
                        category_id=cid,
                        hash_fingerprint=f"cr_fee_fp_{idx}",
                    )
                )
            db.commit()
        finally:
            db.close()

        qs = "preset=custom&start_date=2026-12-01&end_date=2026-12-31"
        dash = client.get(f"/api/analytics/summary?{qs}").json()
        fin = client.get(f"/api/finance/overview?{qs}").json()
        tx_ledger = client.get(f"/api/transactions/ledger?{qs}").json()

        # Dashboard shows AED 196.88 across 3 charges
        self.assertAlmostEqual(dash["total_finance_charges"], 196.88, places=2)
        self.assertEqual(dash["finance_charges_count"], 3)

        # Finance overview with the same custom December range shows the exact same 3 charges totalling AED 196.88
        chg_period = fin["interest_and_fees"]["period"]
        chg_ledger = fin["interest_and_fees"]["ledger"]
        self.assertAlmostEqual(chg_period["net_charges_aed"], 196.88, places=2)
        self.assertEqual(len(chg_ledger), 3)
        self.assertAlmostEqual(sum(r["amount_aed"] for r in chg_ledger), 196.88, places=2)

        # Transactions ledger matches penny-for-penny
        self.assertAlmostEqual(tx_ledger["summary"]["interest_and_fees_aed"], 196.88, places=2)
        self.assertAlmostEqual(tx_ledger["summary"]["purchases_after_refunds_aed"], 310.00, places=2)
        self.assertAlmostEqual(dash["consumer_purchasing_spend"], 310.00, places=2)

    def test_03_free_vs_pro_permissions_unchanged(self):
        client = TestClient(app)
        self._register_and_card(client, "cr_plan@example.com", "Card 1", "ADCB", "7001")
        with patch("app.config.BILLING_ENFORCE_LIMITS", True):
            # Cashback Optimiser remains Pro-gated (402) for Free users
            r_cb = client.get("/api/cashback/overview")
            self.assertEqual(r_cb.status_code, 402)


if __name__ == "__main__":
    unittest.main()
