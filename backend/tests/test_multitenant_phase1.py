"""
CardWise SaaS Phase 1 — Multi-Tenant Security, Auth & Isolation Test Suite.

Runs against an isolated temporary SQLite database (never touches production DB).
Execute via:
    python -m unittest discover -s backend/tests -v
"""

import os
import sys
import tempfile
import unittest

# Configure isolated temporary DB & keys BEFORE importing app modules
_TMP_DIR = tempfile.mkdtemp(prefix="cardwise_phase1_test_")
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
from app.models import CreditCard, PendingStatement
from app.security import is_encrypted


class TestPhase1MultiTenantSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        startup_populate_defaults()

    def setUp(self):
        reset_rate_limits()

    def _register_client(self, email: str, password: str, full_name: str) -> TestClient:
        client = TestClient(app)
        resp = client.post(
            "/api/auth/register",
            json={"email": email, "password": password, "full_name": full_name},
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        return client

    def test_01_unauthenticated_routes_rejected(self):
        anon = TestClient(app)
        protected_gets = [
            "/api/auth/me",
            "/api/cards",
            "/api/transactions",
            "/api/statements",
            "/api/statements/pending",
            "/api/analytics/summary",
            "/api/analytics/category-breakdown",
            "/api/analytics/monthly-trends",
            "/api/analytics/cards-comparison",
            "/api/analytics/top-merchants",
            "/api/categories",
            "/api/rules",
            "/api/account/export",
        ]
        for path in protected_gets:
            res = anon.get(path)
            self.assertEqual(res.status_code, 401, f"Expected 401 for unauthenticated GET {path}, got {res.status_code}")

        # Health endpoint remains public
        health = anon.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(health.headers.get("x-frame-options"), "DENY")

    def test_02_auth_lifecycle_and_rate_limiting(self):
        client = self._register_client("alice@example.com", "StrongPass123!", "Alice")
        me = client.get("/api/auth/me")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["email"], "alice@example.com")
        self.assertIn("@import.cardwise.ae", me.json()["forwarding_address"])

        # Logout clears session cookie
        out = client.post("/api/auth/logout")
        self.assertEqual(out.status_code, 200)
        self.assertEqual(client.get("/api/auth/me").status_code, 401)

        # Login succeeds with valid password
        ok_login = client.post("/api/auth/login", json={"email": "alice@example.com", "password": "StrongPass123!"})
        self.assertEqual(ok_login.status_code, 200)
        self.assertEqual(client.get("/api/auth/me").status_code, 200)

        # Change password works
        pw_res = client.put(
            "/api/auth/password",
            json={"current_password": "StrongPass123!", "new_password": "NewStrongPass456!"},
        )
        self.assertEqual(pw_res.status_code, 200)

        # Rate limiter triggers 429 after repeated bad attempts
        reset_rate_limits()
        bad_client = TestClient(app)
        for _ in range(10):
            r = bad_client.post("/api/auth/login", json={"email": "alice@example.com", "password": "wrong"})
            self.assertEqual(r.status_code, 401)
        r_limited = bad_client.post("/api/auth/login", json={"email": "alice@example.com", "password": "wrong"})
        self.assertEqual(r_limited.status_code, 429)

    def test_03_strict_cross_tenant_isolation_and_encryption(self):
        user_a = self._register_client("tenant_a@example.com", "TenantAPass123!", "Tenant A")
        user_b = self._register_client("tenant_b@example.com", "TenantBPass123!", "Tenant B")

        # User A creates a card with a PDF password
        card_a_resp = user_a.post(
            "/api/cards",
            json={
                "name": "ADCB Touchpoints",
                "bank": "ADCB",
                "last4": "5322",
                "credit_limit": 17000,
                "statement_password": "SuperSecretPDFPassword",
            },
        )
        self.assertEqual(card_a_resp.status_code, 200, card_a_resp.text)
        card_a = card_a_resp.json()
        self.assertTrue(card_a["has_saved_password"])
        self.assertNotIn("statement_password", card_a)

        # Verify DB stores password encrypted (enc:v1:) and never plaintext
        db = SessionLocal()
        try:
            db_card = db.get(CreditCard, card_a["id"])
            self.assertTrue(is_encrypted(db_card.statement_password))
            self.assertNotIn("SuperSecretPDFPassword", db_card.statement_password)
        finally:
            db.close()

        # User A commits transactions
        commit_a = user_a.post(
            "/api/statements/commit",
            json={
                "card_id": card_a["id"],
                "filename": "adcb_nov.pdf",
                "file_format": "pdf",
                "statement_total_due": 3585.01,
                "statement_current_balance": 11668.24,
                "transactions": [
                    {
                        "date": "2026-11-15",
                        "description": "AMAZON GROCERY DUBAI",
                        "amount": 125.50,
                        "transaction_type": "debit",
                        "hash_fingerprint": "shared_fp_same_tx_001",
                    }
                ],
            },
        )
        self.assertEqual(commit_a.status_code, 200, commit_a.text)
        tx_a = user_a.get("/api/transactions").json()[0]

        # User A sets a monthly budget on a shared system category & creates a custom rule
        cats_a = user_a.get("/api/categories").json()
        groceries = next(c for c in cats_a if c["name"] == "Groceries")
        upd_b = user_a.put(f"/api/categories/{groceries['id']}", json={"monthly_budget": 1500.0})
        self.assertEqual(upd_b.status_code, 200)
        self.assertEqual(upd_b.json()["monthly_budget"], 1500.0)

        rule_a = user_a.post(
            "/api/rules",
            json={"pattern": "CARREFOUR", "match_type": "contains", "category_id": groceries["id"]},
        ).json()

        # User A stages a pending CSV statement
        stage_a = user_a.post(
            "/api/statements/pending/stage",
            data={"card_id": str(card_a["id"]), "source_message_id": "gmail-msg-shared-1"},
            files={"file": ("stmt.csv", b"Date,Description,Amount\n2026-11-18,LULU HYPERMARKET,55.00\n", "text/csv")},
        )
        self.assertEqual(stage_a.status_code, 200, stage_a.text)
        pending_a_id = stage_a.json()["id"]

        # --- Verify User B sees ZERO of User A's data ---
        self.assertEqual(user_b.get("/api/cards").json(), [])
        self.assertEqual(user_b.get("/api/transactions").json(), [])
        self.assertEqual(user_b.get("/api/rules").json(), [])
        self.assertEqual(user_b.get("/api/statements").json(), [])
        self.assertEqual(user_b.get("/api/statements/pending").json(), [])
        summary_b = user_b.get("/api/analytics/summary").json()
        self.assertEqual(summary_b["total_cards"], 0)
        self.assertEqual(summary_b["total_current_balance"], 0.0)

        # User B's budget on shared system category "Groceries" must still be 0.0
        cats_b = user_b.get("/api/categories").json()
        groceries_b = next(c for c in cats_b if c["name"] == "Groceries")
        self.assertEqual(groceries_b["monthly_budget"], 0.0)

        # User B direct ID probes against User A's resources MUST return 404
        self.assertEqual(user_b.get(f"/api/cards/{card_a['id']}").status_code, 404)
        self.assertEqual(user_b.put(f"/api/cards/{card_a['id']}", json={"name": "Hacked"}).status_code, 404)
        self.assertEqual(user_b.delete(f"/api/cards/{card_a['id']}").status_code, 404)
        self.assertEqual(user_b.put(f"/api/transactions/{tx_a['id']}", json={"notes": "Hacked"}).status_code, 404)
        self.assertEqual(user_b.delete(f"/api/transactions/{tx_a['id']}").status_code, 404)
        self.assertEqual(user_b.delete(f"/api/rules/{rule_a['id']}").status_code, 404)
        self.assertEqual(user_b.post(f"/api/statements/pending/{pending_a_id}/preview").status_code, 404)
        self.assertEqual(user_b.delete(f"/api/statements/pending/{pending_a_id}").status_code, 404)

        # Verify User B can commit an identical transaction & stage same source_message_id without unique collision
        card_b = user_b.post(
            "/api/cards",
            json={"name": "HSBC Live+", "bank": "HSBC", "last4": "4392", "credit_limit": 20000},
        ).json()
        commit_b = user_b.post(
            "/api/statements/commit",
            json={
                "card_id": card_b["id"],
                "filename": "hsbc_nov.pdf",
                "file_format": "pdf",
                "transactions": [
                    {
                        "date": "2026-11-15",
                        "description": "AMAZON GROCERY DUBAI",
                        "amount": 125.50,
                        "transaction_type": "debit",
                        "hash_fingerprint": "shared_fp_same_tx_001",
                    }
                ],
            },
        )
        self.assertEqual(commit_b.status_code, 200, commit_b.text)
        stage_b = user_b.post(
            "/api/statements/pending/stage",
            data={"card_id": str(card_b["id"]), "source_message_id": "gmail-msg-shared-1"},
            files={"file": ("stmt.csv", b"Date,Description,Amount\n2026-11-18,LULU HYPERMARKET,55.00\n", "text/csv")},
        )
        self.assertEqual(stage_b.status_code, 200, stage_b.text)

        # --- Verify Export & Account Deletion + PDF Shredding ---
        export_a = user_a.get("/api/account/export").json()
        self.assertEqual(len(export_a["cards"]), 1)
        self.assertEqual(len(export_a["transactions"]), 1)
        self.assertNotIn("statement_password", export_a["cards"][0])

        # Record staged file path for User A before deleting account
        db = SessionLocal()
        try:
            staged_path_a = db.get(PendingStatement, pending_a_id).file_path
            self.assertTrue(os.path.isfile(staged_path_a))
        finally:
            db.close()

        # Wrong password rejected
        bad_del = user_a.request("DELETE", "/api/account", json={"password": "wrong"})
        self.assertEqual(bad_del.status_code, 403)

        # Correct password deletes User A, shreds User A's staged file, leaves User B untouched
        ok_del = user_a.request("DELETE", "/api/account", json={"password": "TenantAPass123!"})
        self.assertEqual(ok_del.status_code, 200, ok_del.text)
        self.assertFalse(os.path.exists(staged_path_a))
        self.assertEqual(user_a.get("/api/auth/me").status_code, 401)
        self.assertEqual(len(user_b.get("/api/cards").json()), 1)
        self.assertEqual(len(user_b.get("/api/transactions").json()), 1)


if __name__ == "__main__":
    unittest.main()
