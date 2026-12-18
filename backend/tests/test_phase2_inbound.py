"""
CardWise SaaS Phase 2 — Inbound Email-Forwarding Webhook & Private Calendar Feed Tests.

Execute via:
    python -m unittest discover -s backend/tests -v
"""

import base64
import os
import sys
import tempfile
import unittest

# Ensure isolated temporary DB if run standalone
if "DATABASE_URL" not in os.environ:
    _TMP_DIR = tempfile.mkdtemp(prefix="cardwise_phase2_test_")
    os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP_DIR, 'test_cardwise.db')}"
    os.environ["CARDWISE_SECRET_KEY_PATH"] = os.path.join(_TMP_DIR, "test_secret.key")
    os.environ["CARDWISE_JWT_KEY_PATH"] = os.path.join(_TMP_DIR, "test_jwt.key")
    os.environ["APP_ENV"] = "development"

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi.testclient import TestClient
from app.auth import reset_rate_limits
from app.config import INBOUND_WEBHOOK_SECRET
from app.main import app, startup_populate_defaults


SAMPLE_CSV = (
    b"Date,Description,Amount\n"
    b"2026-11-12,CARREFOUR DUBAI AE,145.50\n"
    b"2026-11-14,ENOC SERVICE STATION,90.00\n"
)


class TestPhase2InboundAndCalendar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        startup_populate_defaults()

    def setUp(self):
        reset_rate_limits()

    def _register_user(self, email: str, password: str, name: str) -> TestClient:
        c = TestClient(app)
        r = c.post("/api/auth/register", json={"email": email, "password": password, "full_name": name})
        self.assertEqual(r.status_code, 201, r.text)
        return c

    def test_01_webhook_secret_enforced(self):
        anon = TestClient(app)
        # Missing secret -> 401
        r1 = anon.post("/api/inbound/email", json={"to": "u-deadbeef1234@import.cardwise.ae"})
        self.assertEqual(r1.status_code, 401)
        # Wrong secret -> 401
        r2 = anon.post(
            "/api/inbound/email",
            headers={"X-CardWise-Webhook-Secret": "wrong-secret"},
            json={"to": "u-deadbeef1234@import.cardwise.ae"},
        )
        self.assertEqual(r2.status_code, 401)

    def test_02_postmark_cloudflare_multipart_and_tenant_isolation(self):
        user_a = self._register_user("p2_user_a@example.com", "Phase2PassA!", "User A")
        user_b = self._register_user("p2_user_b@example.com", "Phase2PassB!", "User B")

        # User A adds an ADCB card
        card_a = user_a.post(
            "/api/cards",
            json={
                "name": "ADCB Touchpoints",
                "bank": "ADCB",
                "last4": "5322",
                "credit_limit": 17000,
                "statement_due_date": "2026-12-14",
                "statement_total_due": 3585.01,
            },
        ).json()

        status_a = user_a.get("/api/inbound/status").json()
        fwd_a = status_a["forwarding_address"]
        cal_url_a = status_a["calendar_feed_url"]
        self.assertIn("@import.cardwise.ae", fwd_a)
        self.assertIn("estatement@adcb.com", status_a["gmail_filter_query"])

        anon = TestClient(app)
        headers = {"X-CardWise-Webhook-Secret": INBOUND_WEBHOOK_SECRET}

        # 1. Postmark-format inbound JSON with real CSV attachment + a filtered Tax Invoice PDF + fake PDF
        pm_payload = {
            "OriginalRecipient": fwd_a,
            "From": "estatement@adcb.com",
            "Subject": "ADCB Credit card e-Statement",
            "Date": "12 Dec 2026 10:00:00 +0400",
            "MessageID": "pm-msg-001",
            "Attachments": [
                {
                    "Name": "ADCB_Dec_2026.csv",
                    "Content": base64.b64encode(SAMPLE_CSV).decode("ascii"),
                    "ContentType": "text/csv",
                },
                {
                    "Name": "ADCB_Tax_Invoice_Dec.pdf",
                    "Content": base64.b64encode(b"%PDF-1.4 fake").decode("ascii"),
                    "ContentType": "application/pdf",
                },
                {
                    "Name": "corrupted.pdf",
                    "Content": base64.b64encode(b"NOT_A_REAL_PDF").decode("ascii"),
                    "ContentType": "application/pdf",
                },
            ],
        }
        res_pm = anon.post("/api/inbound/email", headers=headers, json=pm_payload)
        self.assertEqual(res_pm.status_code, 200, res_pm.text)
        body_pm = res_pm.json()
        self.assertEqual(body_pm["staged_count"], 1)
        actions = {r["filename"]: r["action"] for r in body_pm["results"]}
        self.assertEqual(actions["ADCB_Dec_2026.csv"], "staged")
        self.assertEqual(actions["ADCB_Tax_Invoice_Dec.pdf"], "filtered")
        self.assertEqual(actions["corrupted.pdf"], "rejected")

        # Duplicate MessageID delivery must NOT double-stage
        res_dup = anon.post("/api/inbound/email", headers=headers, json=pm_payload)
        self.assertEqual(res_dup.status_code, 200)
        self.assertEqual(res_dup.json()["staged_count"], 0)
        dup_actions = {r["filename"]: r["action"] for r in res_dup.json()["results"]}
        self.assertEqual(dup_actions["ADCB_Dec_2026.csv"], "duplicate")

        # 2. Multipart Mailgun/SendGrid format delivery
        res_mp = anon.post(
            "/api/inbound/email",
            headers=headers,
            data={
                "recipient": fwd_a,
                "sender": "estatement@adcb.com",
                "subject": "ADCB Credit card e-Statement (Multipart)",
                "Message-Id": "mp-msg-002",
            },
            files={"attachment-1": ("ADCB_MP.csv", SAMPLE_CSV, "text/csv")},
        )
        self.assertEqual(res_mp.status_code, 200, res_mp.text)
        self.assertEqual(res_mp.json()["staged_count"], 1)

        # Verify User A sees BOTH staged statements auto-matched to ADCB card, and User B sees ZERO
        pending_a = user_a.get("/api/statements/pending").json()
        self.assertEqual(len(pending_a), 2)
        self.assertTrue(all(p["card_id"] == card_a["id"] for p in pending_a))
        self.assertTrue(all(p["source"] == "email_forward" for p in pending_a))
        self.assertTrue(all(p["total_parsed"] == 2 for p in pending_a))
        self.assertEqual(user_b.get("/api/statements/pending").json(), [])

        # 3. Local test-forward endpoint works for authenticated user
        res_tf = user_b.post(
            "/api/inbound/test-forward",
            files={"file": ("test_stmt.csv", SAMPLE_CSV, "text/csv")},
        )
        self.assertEqual(res_tf.status_code, 200, res_tf.text)
        self.assertEqual(len(user_b.get("/api/statements/pending").json()), 1)

        # 4. Private Calendar Feed (.ics) returns valid 7-day advance reminder ONLY for User A's cards
        cal_path = "/" + cal_url_a.split("://", 1)[1].split("/", 1)[1]
        res_ics = anon.get(cal_path)
        self.assertEqual(res_ics.status_code, 200, res_ics.text)
        self.assertIn("text/calendar", res_ics.headers.get("content-type", ""))
        ics_txt = res_ics.text
        self.assertIn("BEGIN:VCALENDAR", ics_txt)
        self.assertIn("SUMMARY:CardWise Payment Reminder - ADCB Touchpoints (ending 5322)", ics_txt)
        self.assertNotIn("3,585.01", ics_txt)
        self.assertNotIn("AED", ics_txt)
        self.assertIn("DTSTART;VALUE=DATE:20261207", ics_txt)  # 7 days before 2026-12-14

        # 5. Rotate forwarding address invalidates old forwarding address AND old calendar URL immediately
        rot = user_a.post("/api/inbound/rotate-address").json()
        self.assertNotEqual(rot["forwarding_address"], fwd_a)
        self.assertNotEqual(rot["calendar_feed_url"], cal_url_a)

        old_fwd_res = anon.post(
            "/api/inbound/email",
            headers=headers,
            json={"to": fwd_a, "from": "estatement@adcb.com", "subject": "Test", "attachments": []},
        )
        self.assertEqual(old_fwd_res.status_code, 404)
        self.assertEqual(anon.get(cal_path).status_code, 404)

        new_cal_path = "/" + rot["calendar_feed_url"].split("://", 1)[1].split("/", 1)[1]
        self.assertEqual(anon.get(new_cal_path).status_code, 200)

    def test_03_postmark_plus_prefix_and_gmail_forwarding_verification_relay(self):
        from unittest.mock import patch
        from app import config as app_config

        user = self._register_user("p2_postmark@example.com", "Phase2PassPM!", "PM User")
        anon = TestClient(app)

        orig_domain = app_config.INBOUND_EMAIL_DOMAIN
        orig_prefix = app_config.INBOUND_EMAIL_PREFIX
        try:
            app_config.INBOUND_EMAIL_DOMAIN = "inbound.postmarkapp.com"
            app_config.INBOUND_EMAIL_PREFIX = "pmhash998877"

            st = user.get("/api/inbound/status").json()
            fwd = st["forwarding_address"]
            self.assertTrue(fwd.startswith("pmhash998877+u-"), fwd)
            self.assertTrue(fwd.endswith("@inbound.postmarkapp.com"), fwd)

            # 1. Postmark sends Gmail Forwarding Confirmation email (no PDF attachment) using ?secret= query param
            gmail_verify_payload = {
                "OriginalRecipient": fwd,
                "MailboxHash": fwd.split("+", 1)[1].split("@", 1)[0],
                "From": "Gmail Team <forwarding-noreply@google.com>",
                "Subject": "Gmail Forwarding Confirmation - Receive Mail from user@gmail.com",
                "TextBody": (
                    "Confirmation code: 482910537\n"
                    "Please click the link below to confirm the request:\n"
                    "https://mail-settings.google.com/mail/vf-abc123XYZ-999\n"
                ),
                "Attachments": [],
            }
            captured = {}

            def fake_relay(**kwargs):
                captured.update(kwargs)
                return True, "smtp"

            with patch("app.routers.inbound.send_forwarding_verification_email", side_effect=fake_relay):
                r_ver = anon.post(
                    f"/api/inbound/email?secret={INBOUND_WEBHOOK_SECRET}",
                    json=gmail_verify_payload,
                )

            self.assertEqual(r_ver.status_code, 200, r_ver.text)
            body = r_ver.json()
            self.assertEqual(body["verification_relay"]["action"], "forwarding_verification_relayed")
            self.assertTrue(body["verification_relay"]["delivered"])
            self.assertEqual(captured["to_email"], "p2_postmark@example.com")
            self.assertEqual(captured["confirmation_code"], "482910537")
            self.assertEqual(
                captured["verification_url"],
                "https://mail-settings.google.com/mail/vf-abc123XYZ-999",
            )

            # 2. Postmark delivers a real CSV statement via +mailbox hash
            r_stmt = anon.post(
                f"/api/inbound/email?secret={INBOUND_WEBHOOK_SECRET}",
                json={
                    "OriginalRecipient": fwd,
                    "MailboxHash": fwd.split("+", 1)[1].split("@", 1)[0],
                    "From": "estatement@adcb.com",
                    "Subject": "ADCB Credit Card Statement",
                    "MessageID": "pm-plus-001",
                    "Attachments": [
                        {
                            "Name": "ADCB_Plus.csv",
                            "Content": base64.b64encode(SAMPLE_CSV).decode("ascii"),
                            "ContentType": "text/csv",
                        }
                    ],
                },
            )
            self.assertEqual(r_stmt.status_code, 200, r_stmt.text)
            self.assertEqual(r_stmt.json()["staged_count"], 1)
        finally:
            app_config.INBOUND_EMAIL_DOMAIN = orig_domain
            app_config.INBOUND_EMAIL_PREFIX = orig_prefix


if __name__ == "__main__":
    unittest.main()
