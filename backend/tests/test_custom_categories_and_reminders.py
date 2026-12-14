"""
CardWise — Custom User Categories & Customizable Reminder Lead-Days Tests.

Verifies:
  1. Per-user custom category creation, rename/recolor, duplicate guard,
     strict tenant isolation, and safe deletion (blocks deleting system categories).
  2. `PUT /api/auth/preferences` persists `reminder_days_before` (1–30 days),
     rejects out-of-range values with 422, and dynamically shifts `.ics` calendar
     feed reminder dates (`due_date - reminder_days_before`).
"""

import os
import sys
import tempfile
import unittest

if "DATABASE_URL" not in os.environ:
    _TMP_DIR = tempfile.mkdtemp(prefix="cardwise_cat_rem_test_")
    os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP_DIR, 'test_cardwise.db')}"
    os.environ["CARDWISE_SECRET_KEY_PATH"] = os.path.join(_TMP_DIR, "test_secret.key")
    os.environ["CARDWISE_JWT_KEY_PATH"] = os.path.join(_TMP_DIR, "test_jwt.key")
    os.environ["APP_ENV"] = "development"

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi.testclient import TestClient
from app.auth import reset_rate_limits
from app.main import app, startup_populate_defaults


class TestCustomCategoriesAndReminders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        startup_populate_defaults()

    def setUp(self):
        reset_rate_limits()

    def _register_client(self, email: str):
        client = TestClient(app)
        resp = client.post(
            "/api/auth/register",
            json={"email": email, "password": "StrongPassword123!", "full_name": "Prefs User"},
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        return client, resp.json()

    def test_custom_category_crud_and_isolation(self):
        alice, _ = self._register_client("alice_cats@cardwise.ae")
        bob, _ = self._register_client("bob_cats@cardwise.ae")

        # Alice creates a custom category
        create_resp = alice.post(
            "/api/categories",
            json={
                "name": "Pet Care",
                "color": "#ec4899",
                "icon": "PawPrint",
                "monthly_budget": 450,
            },
        )
        self.assertEqual(create_resp.status_code, 200, create_resp.text)
        cat = create_resp.json()
        self.assertEqual(cat["name"], "Pet Care")
        self.assertEqual(cat["icon"], "PawPrint")
        self.assertEqual(cat["monthly_budget"], 450.0)
        self.assertFalse(cat["is_system"])

        # Duplicate name (case-insensitive) is rejected for Alice
        dup_resp = alice.post(
            "/api/categories",
            json={"name": "pet care", "color": "#000000", "icon": "Tag", "monthly_budget": 0},
        )
        self.assertEqual(dup_resp.status_code, 400)

        # Bob cannot see or delete Alice's custom category
        bob_names = [c["name"] for c in bob.get("/api/categories").json()]
        self.assertNotIn("Pet Care", bob_names)
        self.assertEqual(bob.delete(f"/api/categories/{cat['id']}").status_code, 404)

        # Alice can rename & recolor her custom category
        upd = alice.put(
            f"/api/categories/{cat['id']}",
            json={"name": "Pets & Vet", "color": "#14b8a6", "monthly_budget": 600},
        )
        self.assertEqual(upd.status_code, 200, upd.text)
        self.assertEqual(upd.json()["name"], "Pets & Vet")
        self.assertEqual(upd.json()["monthly_budget"], 600.0)

        # System category cannot be deleted
        all_cats = alice.get("/api/categories").json()
        sys_cat = next(c for c in all_cats if c["is_system"])
        self.assertEqual(alice.delete(f"/api/categories/{sys_cat['id']}").status_code, 400)

        # Alice can delete her custom category
        del_resp = alice.delete(f"/api/categories/{cat['id']}")
        self.assertEqual(del_resp.status_code, 200)
        after_names = [c["name"] for c in alice.get("/api/categories").json()]
        self.assertNotIn("Pets & Vet", after_names)

    def test_customizable_reminder_days_and_ics_feed(self):
        client, user = self._register_client("reminders_pref@cardwise.ae")
        self.assertEqual(user["reminder_days_before"], 7)

        # Out-of-range values rejected (must be 1..30)
        self.assertEqual(client.put("/api/auth/preferences", json={"reminder_days_before": 0}).status_code, 422)
        self.assertEqual(client.put("/api/auth/preferences", json={"reminder_days_before": 31}).status_code, 422)

        # Update to 3 days before due date
        upd = client.put("/api/auth/preferences", json={"reminder_days_before": 3})
        self.assertEqual(upd.status_code, 200, upd.text)
        self.assertEqual(upd.json()["reminder_days_before"], 3)
        self.assertEqual(client.get("/api/auth/me").json()["reminder_days_before"], 3)

        # Add a card with fixed statement_due_date 2026-12-20
        card_resp = client.post(
            "/api/cards",
            json={
                "name": "ADCB Essential",
                "bank": "ADCB",
                "last4": "5544",
                "credit_limit": 15000,
                "statement_due_date": "2026-12-20",
                "statement_total_due": 2450.50,
            },
        )
        self.assertEqual(card_resp.status_code, 200, card_resp.text)

        # Verify private .ics calendar feed uses 3-day lead time (2026-12-17)
        inbound_status = client.get("/api/inbound/status").json()
        cal_url = inbound_status["calendar_feed_url"]
        ics_resp = client.get(cal_url)
        self.assertEqual(ics_resp.status_code, 200)
        ics_text = ics_resp.text
        self.assertIn("DTSTART;VALUE=DATE:20261217", ics_text)
        self.assertIn("CardWise 3-day advance reminder", ics_text)

        # Switch to 10 days -> feed shifts immediately to 2026-12-10
        client.put("/api/auth/preferences", json={"reminder_days_before": 10})
        ics_text_10 = client.get(cal_url).text
        self.assertIn("DTSTART;VALUE=DATE:20261210", ics_text_10)
        self.assertIn("CardWise 10-day advance reminder", ics_text_10)

    def test_auto_learn_strips_uae_city_and_updates_matching_transactions(self):
        from app.categorization.engine import extract_merchant_pattern

        self.assertEqual(extract_merchant_pattern("AARAAMAM DUBAI ARE"), "AARAAMAM")
        self.assertEqual(extract_merchant_pattern("CARREFOUR HYPERMARKET ABU DHABI AE"), "CARREFOUR HYPERMARKET")
        self.assertEqual(extract_merchant_pattern("CCA*Abu Abdulla Electr, AUH, AE"), "ABU ABDULLA ELECTR")

        client, _ = self._register_client("aaraamam_rule@cardwise.ae")
        card = client.post(
            "/api/cards",
            json={"name": "EI Card", "bank": "Emirates Islamic", "last4": "8481", "credit_limit": 10000},
        ).json()
        cats = client.get("/api/categories").json()
        food_cat = next(c for c in cats if c["name"] == "Food & Dining")
        other_cat = next(c for c in cats if c["name"] == "Other")

        # Commit two AARAAMAM transactions in different UAE cities under Other
        client.post(
            "/api/statements/commit",
            json={
                "card_id": card["id"],
                "filename": "ei_oct.pdf",
                "file_format": "pdf",
                "transactions": [
                    {
                        "date": "2026-10-21",
                        "description": "AARAAMAM DUBAI ARE",
                        "original_description": "AARAAMAM DUBAI ARE",
                        "amount": 10.50,
                        "transaction_type": "debit",
                        "category_id": other_cat["id"],
                        "category_source": "user_reviewed",
                        "hash_fingerprint": "fp-aaraamam-dubai-1",
                    },
                    {
                        "date": "2026-10-25",
                        "description": "AARAAMAM SHARJAH AE",
                        "original_description": "AARAAMAM SHARJAH AE",
                        "amount": 25.00,
                        "transaction_type": "debit",
                        "category_id": other_cat["id"],
                        "category_source": "user_reviewed",
                        "hash_fingerprint": "fp-aaraamam-sharjah-2",
                    },
                ],
            },
        )
        txs = client.get("/api/transactions").json()
        dubai_tx = next(t for t in txs if "DUBAI" in t["description"])

        # Recategorize just the Dubai transaction -> learns 'AARAAMAM' & updates Sharjah tx too!
        upd = client.put(
            f"/api/transactions/{dubai_tx['id']}",
            json={"category_id": food_cat["id"], "create_rule": True},
        )
        self.assertEqual(upd.status_code, 200, upd.text)

        rules = client.get("/api/rules").json()
        self.assertTrue(any(r["pattern"] == "AARAAMAM" and r["category_id"] == food_cat["id"] for r in rules))

        txs_after = client.get("/api/transactions").json()
        for t in txs_after:
            self.assertEqual(t["category_id"], food_cat["id"])


if __name__ == "__main__":
    unittest.main()
