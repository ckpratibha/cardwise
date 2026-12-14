"""
CardWise SaaS Phase 4 — Free vs. Pro Subscription Plans & Stripe Billing Tests.

Verifies:
  1. Public `/api/billing/plans` AED catalog & authenticated `/api/billing/status`
  2. Free-tier 2-card limit enforcement (`402 Payment Required`) when enabled
  3. RFC-compliant `Stripe-Signature` HMAC-SHA256 webhook verification:
     - Rejects missing, tampered, or expired timestamps with `400`
     - Upgrades user to `pro` on `checkout.session.completed` (unlocking 3+ cards)
     - Downgrades user back to `free` on `customer.subscription.deleted`
  4. Stripe Checkout session creation (clean `503` when unconfigured, mocked `200` when configured)
"""

import hashlib
import hmac
import json
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

if "DATABASE_URL" not in os.environ:
    _TMP_DIR = tempfile.mkdtemp(prefix="cardwise_billing_test_")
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
from app.main import app, startup_populate_defaults


def _sign_stripe_payload(payload_bytes: bytes, secret: str, ts: int = None) -> str:
    timestamp = int(time.time()) if ts is None else ts
    signed = f"{timestamp}.".encode("utf-8") + payload_bytes
    sig = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={sig}"


class TestPhase4Billing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        startup_populate_defaults()

    def setUp(self):
        reset_rate_limits()
        self._orig_enforce = config.BILLING_ENFORCE_LIMITS
        self._orig_webhook_secret = config.STRIPE_WEBHOOK_SECRET
        self._orig_stripe_key = config.STRIPE_SECRET_KEY
        self._orig_price_monthly = config.STRIPE_PRICE_ID_MONTHLY
        self._orig_price_yearly = config.STRIPE_PRICE_ID_YEARLY

    def tearDown(self):
        config.BILLING_ENFORCE_LIMITS = self._orig_enforce
        config.STRIPE_WEBHOOK_SECRET = self._orig_webhook_secret
        config.STRIPE_SECRET_KEY = self._orig_stripe_key
        config.STRIPE_PRICE_ID_MONTHLY = self._orig_price_monthly
        config.STRIPE_PRICE_ID_YEARLY = self._orig_price_yearly

    def _register_and_login(self, email: str):
        client = TestClient(app)
        resp = client.post(
            "/api/auth/register",
            json={"email": email, "password": "StrongPassword123!", "full_name": "Billing Tester"},
        )
        self.assertIn(resp.status_code, (200, 201), resp.text)
        data = resp.json()
        return client, data.get("user", data)

    def test_plans_catalog_and_auth_status(self):
        anon = TestClient(app)
        plans_resp = anon.get("/api/billing/plans")
        self.assertEqual(plans_resp.status_code, 200)
        body = plans_resp.json()
        self.assertEqual(body["currency"], "AED")
        plan_ids = [p["id"] for p in body["plans"]]
        self.assertEqual(plan_ids, ["free", "pro"])
        pro = next(p for p in body["plans"] if p["id"] == "pro")
        self.assertEqual(pro["price_monthly_aed"], 15)
        self.assertEqual(pro["price_yearly_aed"], 100)

        # Unauthenticated status check must be rejected
        self.assertEqual(anon.get("/api/billing/status").status_code, 401)

        client, user = self._register_and_login("billing_status@cardwise.ae")
        self.assertEqual(user["plan_tier"], "free")
        status_resp = client.get("/api/billing/status")
        self.assertEqual(status_resp.status_code, 200)
        st = status_resp.json()
        self.assertFalse(st["is_pro"])
        self.assertEqual(st["plan_tier"], "free")
        self.assertEqual(st["max_cards"], 5)
        self.assertEqual(st["active_cards"], 0)

    def test_free_card_limit_and_stripe_webhook_upgrade_downgrade(self):
        config.BILLING_ENFORCE_LIMITS = True
        config.STRIPE_WEBHOOK_SECRET = "whsec_cardwise_test_secret"

        client, user = self._register_and_login("billing_limits@cardwise.ae")
        uid = user["id"]

        # Create 5 cards on Free tier -> allowed
        for idx in (1, 2, 3, 4, 5):
            r = client.post(
                "/api/cards",
                json={
                    "name": f"Card {idx}",
                    "bank": "ADCB",
                    "last4": f"100{idx}",
                    "credit_limit": 10000,
                },
            )
            self.assertEqual(r.status_code, 200, r.text)

        # 6th card on Free tier -> blocked with 402 Payment Required
        r3 = client.post(
            "/api/cards",
            json={"name": "Card 6", "bank": "FAB", "last4": "1006", "credit_limit": 15000},
        )
        self.assertEqual(r3.status_code, 402, r3.text)
        self.assertIn("CardWise Pro", r3.json()["detail"])

        # Webhook security: reject invalid or expired Stripe-Signature
        upgrade_payload = json.dumps(
            {
                "id": "evt_test_upgrade",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "client_reference_id": str(uid),
                        "customer": "cus_test_123",
                        "subscription": "sub_test_456",
                    }
                },
            }
        ).encode("utf-8")

        bad_sig = client.post(
            "/api/billing/webhook",
            content=upgrade_payload,
            headers={"Stripe-Signature": "t=1700000000,v1=deadbeef"},
        )
        self.assertEqual(bad_sig.status_code, 400)

        expired_sig = _sign_stripe_payload(
            upgrade_payload, config.STRIPE_WEBHOOK_SECRET, ts=int(time.time()) - 600
        )
        expired_resp = client.post(
            "/api/billing/webhook",
            content=upgrade_payload,
            headers={"Stripe-Signature": expired_sig},
        )
        self.assertEqual(expired_resp.status_code, 400)

        # Valid signed checkout.session.completed upgrades user to Pro
        valid_sig = _sign_stripe_payload(upgrade_payload, config.STRIPE_WEBHOOK_SECRET)
        ok_resp = client.post(
            "/api/billing/webhook",
            content=upgrade_payload,
            headers={"Stripe-Signature": valid_sig},
        )
        self.assertEqual(ok_resp.status_code, 200, ok_resp.text)
        self.assertEqual(ok_resp.json()["action"], "upgraded")

        # User is now Pro and can add 3rd card
        st = client.get("/api/billing/status").json()
        self.assertTrue(st["is_pro"])
        self.assertIsNone(st["max_cards"])

        r3_pro = client.post(
            "/api/cards",
            json={"name": "Card 3", "bank": "FAB", "last4": "1003", "credit_limit": 15000},
        )
        self.assertEqual(r3_pro.status_code, 200, r3_pro.text)

        # Valid signed customer.subscription.deleted downgrades back to Free
        downgrade_payload = json.dumps(
            {
                "id": "evt_test_cancel",
                "type": "customer.subscription.deleted",
                "data": {
                    "object": {
                        "id": "sub_test_456",
                        "customer": "cus_test_123",
                        "status": "canceled",
                    }
                },
            }
        ).encode("utf-8")
        cancel_sig = _sign_stripe_payload(downgrade_payload, config.STRIPE_WEBHOOK_SECRET)
        cancel_resp = client.post(
            "/api/billing/webhook",
            content=downgrade_payload,
            headers={"Stripe-Signature": cancel_sig},
        )
        self.assertEqual(cancel_resp.status_code, 200, cancel_resp.text)
        self.assertEqual(cancel_resp.json()["plan_tier"], "free")

        st_after = client.get("/api/billing/status").json()
        self.assertFalse(st_after["is_pro"])
        self.assertEqual(st_after["subscription_status"], "canceled")

        # Adding a 4th card is blocked again
        r4 = client.post(
            "/api/cards",
            json={"name": "Card 4", "bank": "HSBC", "last4": "1004", "credit_limit": 20000},
        )
        self.assertEqual(r4.status_code, 402)

    def test_checkout_unconfigured_and_mocked_success(self):
        client, _ = self._register_and_login("billing_checkout@cardwise.ae")

        # Unconfigured Stripe returns 503 cleanly
        config.STRIPE_SECRET_KEY = ""
        config.STRIPE_PRICE_ID_YEARLY = ""
        r_unconf = client.post("/api/billing/checkout", json={"interval": "yearly"})
        self.assertEqual(r_unconf.status_code, 503)

        # Configured Stripe calls Stripe Checkout Sessions API via httpx
        config.STRIPE_SECRET_KEY = "sk_test_mock"
        config.STRIPE_PRICE_ID_YEARLY = "price_test_yearly_aed"
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.json.return_value = {
            "id": "cs_test_999",
            "url": "https://checkout.stripe.com/c/pay/cs_test_999",
        }
        with patch("app.routers.billing.httpx.post", return_value=fake_resp) as mock_post:
            r_ok = client.post("/api/billing/checkout", json={"interval": "yearly"})
            self.assertEqual(r_ok.status_code, 200, r_ok.text)
            self.assertEqual(r_ok.json()["session_id"], "cs_test_999")
            self.assertTrue(r_ok.json()["checkout_url"].startswith("https://checkout.stripe.com/"))
            mock_post.assert_called_once()


if __name__ == "__main__":
    unittest.main()
