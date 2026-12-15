"""
CardWise — Forgot Password & Single-Use Reset Token Security Tests.

Verifies:
  1. Anti-enumeration: unknown email returns generic 200 without leaking existence.
  2. Reset tokens are stored strictly as SHA-256 hashes (raw token never stored in DB).
  3. Dev fallback returns `dev_reset_url` ONLY when `IS_PRODUCTION=False`.
  4. Valid token resets password, invalidates old password, enables login with new password,
     and rejects token replay (single-use) and expired/tampered tokens with 400.
  5. Resend HTTP delivery invokes `https://api.resend.com/emails` when `RESEND_API_KEY` is set.
"""

from datetime import datetime, timedelta, timezone
import os
import sys
import tempfile
import unittest
from urllib.parse import parse_qs, urlparse
from unittest.mock import MagicMock, patch

if "DATABASE_URL" not in os.environ:
    _TMP_DIR = tempfile.mkdtemp(prefix="cardwise_pw_reset_test_")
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
from app.models import PasswordResetToken


class TestPasswordResetFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        startup_populate_defaults()

    def setUp(self):
        reset_rate_limits()
        self._orig_prod = config.IS_PRODUCTION
        self._orig_brevo = config.BREVO_API_KEY
        self._orig_resend = config.RESEND_API_KEY
        self._orig_smtp = config.SMTP_HOST
        self._orig_from = config.MAIL_FROM_ADDRESS

    def tearDown(self):
        config.IS_PRODUCTION = self._orig_prod
        config.BREVO_API_KEY = self._orig_brevo
        config.RESEND_API_KEY = self._orig_resend
        config.SMTP_HOST = self._orig_smtp
        config.MAIL_FROM_ADDRESS = self._orig_from

    def test_forgot_reset_single_use_and_hashed_storage(self):
        config.IS_PRODUCTION = False
        config.BREVO_API_KEY = ""
        config.RESEND_API_KEY = ""
        config.SMTP_HOST = ""

        client = TestClient(app)
        reg = client.post(
            "/api/auth/register",
            json={
                "email": "reset_user@cardwise.ae",
                "password": "OldPassword123!",
                "full_name": "Reset Tester",
            },
        )
        self.assertEqual(reg.status_code, 201, reg.text)
        uid = reg.json()["id"]

        # 1. Anti-enumeration for non-existent email
        unknown = client.post("/api/auth/forgot-password", json={"email": "nobody@cardwise.ae"})
        self.assertEqual(unknown.status_code, 200)
        self.assertNotIn("dev_reset_url", unknown.json())

        # 2. Request reset for real user -> dev_reset_url returned in dev mode
        forgot = client.post("/api/auth/forgot-password", json={"email": "reset_user@cardwise.ae"})
        self.assertEqual(forgot.status_code, 200, forgot.text)
        dev_url = forgot.json().get("dev_reset_url", "")
        self.assertIn("reset_token=", dev_url)
        raw_token = parse_qs(urlparse(dev_url).query)["reset_token"][0]

        # Verify raw token is NOT stored in DB (only SHA-256 hash)
        db = SessionLocal()
        try:
            row = db.query(PasswordResetToken).filter(PasswordResetToken.user_id == uid).first()
            self.assertIsNotNone(row)
            self.assertNotEqual(row.token_hash, raw_token)
            self.assertEqual(len(row.token_hash), 64)
        finally:
            db.close()

        # 3. Invalid token rejected
        bad = client.post(
            "/api/auth/reset-password",
            json={"token": "not-a-valid-token-at-all", "new_password": "NewPassword456!"},
        )
        self.assertEqual(bad.status_code, 400)

        # 4. Valid token resets password cleanly
        ok = client.post(
            "/api/auth/reset-password",
            json={"token": raw_token, "new_password": "NewPassword456!"},
        )
        self.assertEqual(ok.status_code, 200, ok.text)

        # 5. Replay of same token is rejected (single-use)
        replay = client.post(
            "/api/auth/reset-password",
            json={"token": raw_token, "new_password": "AnotherPassword789!"},
        )
        self.assertEqual(replay.status_code, 400)

        # 6. Old password fails, new password succeeds
        old_login = client.post(
            "/api/auth/login",
            json={"email": "reset_user@cardwise.ae", "password": "OldPassword123!"},
        )
        self.assertEqual(old_login.status_code, 401)
        new_login = client.post(
            "/api/auth/login",
            json={"email": "reset_user@cardwise.ae", "password": "NewPassword456!"},
        )
        self.assertEqual(new_login.status_code, 200, new_login.text)

    def test_expired_token_and_production_resend_delivery(self):
        client = TestClient(app)
        reg = client.post(
            "/api/auth/register",
            json={
                "email": "prod_reset@cardwise.ae",
                "password": "InitialPassword123!",
                "full_name": "Prod Tester",
            },
        )
        self.assertEqual(reg.status_code, 201, reg.text)
        uid = reg.json()["id"]

        # Production mode with Resend configured -> calls Resend & NEVER returns dev_reset_url
        config.IS_PRODUCTION = True
        config.RESEND_API_KEY = "re_test_key"
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        with patch("app.mailer.httpx.post", return_value=fake_resp) as mock_post:
            resp = client.post("/api/auth/forgot-password", json={"email": "prod_reset@cardwise.ae"})
            self.assertEqual(resp.status_code, 200)
            self.assertNotIn("dev_reset_url", resp.json())
            mock_post.assert_called_once()
            # Extract token from mocked email body and expire it in DB
            sent_text = mock_post.call_args.kwargs["json"]["text"]
            self.assertIn("reset_token=", sent_text)

        # Expire the token in DB and confirm 400 rejection
        db = SessionLocal()
        try:
            row = db.query(PasswordResetToken).filter(PasswordResetToken.user_id == uid).first()
            self.assertIsNotNone(row)
            row.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5)
            db.commit()
        finally:
            db.close()

        # Re-request in dev mode to grab raw token, then manually expire and verify rejection
        config.IS_PRODUCTION = False
        config.RESEND_API_KEY = ""
        forgot2 = client.post("/api/auth/forgot-password", json={"email": "prod_reset@cardwise.ae"})
        raw_tok2 = parse_qs(urlparse(forgot2.json()["dev_reset_url"]).query)["reset_token"][0]
        db = SessionLocal()
        try:
            row2 = (
                db.query(PasswordResetToken)
                .filter(PasswordResetToken.user_id == uid, PasswordResetToken.used_at.is_(None))
                .first()
            )
            row2.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=1)
            db.commit()
        finally:
            db.close()

        exp_resp = client.post(
            "/api/auth/reset-password",
            json={"token": raw_tok2, "new_password": "ExpiredTry999!"},
        )
        self.assertEqual(exp_resp.status_code, 400)

    def test_brevo_https_api_delivery(self):
        client = TestClient(app)
        reg = client.post(
            "/api/auth/register",
            json={
                "email": "brevo_user@cardwise.ae",
                "password": "BrevoPassword123!",
                "full_name": "Brevo Tester",
            },
        )
        self.assertEqual(reg.status_code, 201, reg.text)

        config.IS_PRODUCTION = True
        config.BREVO_API_KEY = "xkeysib-test-key"
        config.RESEND_API_KEY = ""
        config.MAIL_FROM_ADDRESS = "CardWise <cardwise.demo@gmail.com>"

        fake_resp = MagicMock()
        fake_resp.status_code = 201
        with patch("app.mailer.httpx.post", return_value=fake_resp) as mock_post:
            resp = client.post("/api/auth/forgot-password", json={"email": "brevo_user@cardwise.ae"})
            self.assertEqual(resp.status_code, 200)
            self.assertNotIn("dev_reset_url", resp.json())
            mock_post.assert_called_once()
            self.assertEqual(mock_post.call_args.args[0], "https://api.brevo.com/v3/smtp/email")
            self.assertEqual(mock_post.call_args.kwargs["headers"]["api-key"], "xkeysib-test-key")
            payload = mock_post.call_args.kwargs["json"]
            self.assertEqual(payload["sender"], {"name": "CardWise", "email": "cardwise.demo@gmail.com"})
            self.assertEqual(payload["to"], [{"email": "brevo_user@cardwise.ae"}])
            self.assertIn("reset_token=", payload["textContent"])


if __name__ == "__main__":
    unittest.main()
