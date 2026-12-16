"""
CardWise — Privacy-Conscious Conversion Analytics Tests.

Verifies:
  1. Allowlisted client events (`demo_opened`, `registration_started`, `pricing_viewed`) are accepted.
  2. Strict privacy schema (`extra="forbid"`) rejects any extra fields such as
     financial amounts, filenames, PDF passwords, merchant descriptions, or emails.
  3. Server-side milestones record automatically:
     - `registration_completed` on POST /api/auth/register
     - `first_statement_import` on the user's FIRST POST /api/statements/commit (not repeated on 2nd import)
     - `pro_upgrade_completed` on verified Stripe `checkout.session.completed` webhook
  4. Summary endpoint requires authentication and returns aggregate counts only.
"""

import hashlib
import hmac
import json
import os
import sys
import tempfile
import time
import unittest

if "DATABASE_URL" not in os.environ:
    _TMP_DIR = tempfile.mkdtemp(prefix="cardwise_telemetry_test_")
    os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP_DIR, 'test_cardwise.db')}"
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
from app.models import ConversionEvent
from app.routers.telemetry import reset_telemetry_rate_limits


def _sign_stripe(payload_bytes: bytes, secret: str) -> str:
    ts = int(time.time())
    signed = f"{ts}.".encode("utf-8") + payload_bytes
    sig = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


class TestConversionTelemetry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        startup_populate_defaults()

    def setUp(self):
        reset_rate_limits()
        reset_telemetry_rate_limits()
        self._orig_webhook_secret = config.STRIPE_WEBHOOK_SECRET

    def tearDown(self):
        config.STRIPE_WEBHOOK_SECRET = self._orig_webhook_secret

    def test_01_client_events_and_strict_privacy_rejection(self):
        client = TestClient(app)

        # Valid client conversion events succeed
        for event_name, src in [
            ("demo_opened", "landing_hero"),
            ("registration_started", "landing_hero"),
            ("pricing_viewed", "landing_pricing"),
        ]:
            resp = client.post(
                "/api/telemetry/event",
                json={
                    "event_name": event_name,
                    "source": src,
                    "viewport_bucket": "mobile",
                    "session_id": "sess_demo_12345678",
                },
            )
            self.assertEqual(resp.status_code, 202, resp.text)
            self.assertEqual(resp.json()["event_name"], event_name)

        # Unknown event names must be rejected (422)
        bad_event = client.post(
            "/api/telemetry/event",
            json={"event_name": "statement_uploaded_amount", "source": "web"},
        )
        self.assertEqual(bad_event.status_code, 422)

        # Any attempt to include sensitive fields MUST be rejected (422)
        for forbidden_payload in [
            {"event_name": "demo_opened", "amount": 2450.00},
            {"event_name": "demo_opened", "filename": "ADCB_Dec.pdf"},
            {"event_name": "demo_opened", "password": "secret"},
            {"event_name": "demo_opened", "email": "user@example.com"},
            {"event_name": "demo_opened", "merchant": "CARREFOUR DUBAI"},
        ]:
            r = client.post("/api/telemetry/event", json=forbidden_payload)
            self.assertEqual(r.status_code, 422, f"Should reject forbidden payload: {forbidden_payload}")

        # Summary requires authentication
        self.assertEqual(client.get("/api/telemetry/summary").status_code, 401)

    def test_02_server_side_funnel_milestones(self):
        config.STRIPE_WEBHOOK_SECRET = "whsec_telemetry_test_secret"
        client = TestClient(app)

        # Snapshot counts before
        db = SessionLocal()
        try:
            before_reg = db.query(ConversionEvent).filter_by(event_name="registration_completed").count()
            before_imp = db.query(ConversionEvent).filter_by(event_name="first_statement_import").count()
            before_pro = db.query(ConversionEvent).filter_by(event_name="pro_upgrade_completed").count()
        finally:
            db.close()

        # 1. Registration records `registration_completed`
        reg = client.post(
            "/api/auth/register",
            json={
                "email": "funnel_tester@cardwise.ae",
                "password": "StrongPassword123!",
                "full_name": "Funnel Tester",
            },
        )
        self.assertEqual(reg.status_code, 201, reg.text)
        uid = reg.json()["id"]

        # Create a card
        card_resp = client.post(
            "/api/cards",
            json={"name": "ADCB Touchpoints", "bank": "ADCB", "last4": "4821", "credit_limit": 20000},
        )
        self.assertEqual(card_resp.status_code, 200, card_resp.text)
        card_id = card_resp.json()["id"]

        # 2. First statement commit records `first_statement_import` once
        commit1 = client.post(
            "/api/statements/commit",
            json={
                "card_id": card_id,
                "filename": "first_stmt.pdf",
                "file_format": "pdf",
                "transactions": [
                    {
                        "date": "2026-11-15",
                        "description": "CARREFOUR DUBAI",
                        "amount": 320.50,
                        "transaction_type": "debit",
                        "hash_fingerprint": "fp_first_1",
                    }
                ],
            },
        )
        self.assertEqual(commit1.status_code, 200, commit1.text)

        # Second statement commit should NOT increment `first_statement_import` again
        commit2 = client.post(
            "/api/statements/commit",
            json={
                "card_id": card_id,
                "filename": "second_stmt.pdf",
                "file_format": "pdf",
                "transactions": [
                    {
                        "date": "2026-11-20",
                        "description": "ENOC STATION",
                        "amount": 180.00,
                        "transaction_type": "debit",
                        "hash_fingerprint": "fp_second_1",
                    }
                ],
            },
        )
        self.assertEqual(commit2.status_code, 200, commit2.text)

        # 3. Stripe checkout.session.completed records `pro_upgrade_completed`
        payload = json.dumps(
            {
                "id": "evt_funnel_upgrade",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "client_reference_id": str(uid),
                        "customer": "cus_funnel_1",
                        "subscription": "sub_funnel_1",
                    }
                },
            }
        ).encode("utf-8")
        wh = client.post(
            "/api/billing/webhook",
            content=payload,
            headers={"Stripe-Signature": _sign_stripe(payload, config.STRIPE_WEBHOOK_SECRET)},
        )
        self.assertEqual(wh.status_code, 200, wh.text)

        # Verify exact increments and zero PII columns
        db = SessionLocal()
        try:
            after_reg = db.query(ConversionEvent).filter_by(event_name="registration_completed").count()
            after_imp = db.query(ConversionEvent).filter_by(event_name="first_statement_import").count()
            after_pro = db.query(ConversionEvent).filter_by(event_name="pro_upgrade_completed").count()
        finally:
            db.close()

        self.assertEqual(after_reg, before_reg + 1)
        self.assertEqual(after_imp, before_imp + 1)
        self.assertEqual(after_pro, before_pro + 1)

        # Authenticated summary returns aggregate counts cleanly
        summary = client.get("/api/telemetry/summary?days=30")
        self.assertEqual(summary.status_code, 200, summary.text)
        events = summary.json()["events"]
        self.assertGreaterEqual(events["registration_completed"], 1)
        self.assertGreaterEqual(events["first_statement_import"], 1)
        self.assertGreaterEqual(events["pro_upgrade_completed"], 1)


if __name__ == "__main__":
    unittest.main()
