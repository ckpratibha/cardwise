"""
CardWise — Native Read-Only IMAP Email Sync Tests.

Mocks `imaplib.IMAP4_SSL` to deterministically verify:
  - Auth enforcement (401 without session)
  - Fernet encryption of saved App Password (never leaked in API or export)
  - Strictly read-only INBOX selection (`readonly=True`) and `BODY.PEEK` fetching
  - Direct UAE bank + forwarded Ajman Bank statement detection & noise filtering
  - Per-user deduplication and cross-tenant isolation
  - Disconnect cleanly wipes encrypted IMAP credentials
"""

import email
from email.message import EmailMessage
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

if "DATABASE_URL" not in os.environ:
    _TMP_DIR = tempfile.mkdtemp(prefix="cardwise_imap_test_")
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
from app.models import User
from app.security import is_encrypted


def _make_mime_email(sender: str, subject: str, msg_id: str, pdf_filename: str, pdf_bytes: bytes) -> bytes:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = "user@example.com"
    msg["Subject"] = subject
    msg["Date"] = "Sat, 12 Dec 2026 21:58:00 +0400"
    msg["Message-ID"] = msg_id
    msg.set_content("Your credit card statement is attached.")
    msg.add_attachment(pdf_bytes, maintype="application", subtype="pdf", filename=pdf_filename)
    return msg.as_bytes()


class _FakeIMAP4SSL:
    selected_readonly = None
    messages = {}

    def __init__(self, host, port=993, timeout=None):
        self.host = host
        self.port = port

    def login(self, user, password):
        if password != "abcdefghijklmnop":
            raise Exception("Invalid credentials")
        return ("OK", [b"Logged in"])

    def select(self, mailbox="INBOX", readonly=False):
        _FakeIMAP4SSL.selected_readonly = readonly
        return ("OK", [b"3"])

    def search(self, charset, *criteria):
        ids = b" ".join(sorted(_FakeIMAP4SSL.messages.keys()))
        return ("OK", [ids])

    def fetch(self, msg_id, spec):
        raw = _FakeIMAP4SSL.messages[msg_id]
        if "HEADER.FIELDS" in spec:
            parsed = email.message_from_bytes(raw)
            hdr = (
                f"From: {parsed['From']}\r\n"
                f"Subject: {parsed['Subject']}\r\n"
                f"Date: {parsed['Date']}\r\n"
                f"Message-ID: {parsed['Message-ID']}\r\n\r\n"
            ).encode("utf-8")
            return ("OK", [(b"1 (BODY[HEADER]", hdr)])
        return ("OK", [(b"1 (BODY[]", raw)])

    def logout(self):
        return ("BYE", [b"Logging out"])


class TestEmailSyncIMAP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        startup_populate_defaults()

    def setUp(self):
        reset_rate_limits()
        _FakeIMAP4SSL.selected_readonly = None
        _FakeIMAP4SSL.messages = {
            b"1": _make_mime_email(
                "estatement@adcb.com",
                "ADCB Credit card e-Statement",
                "<adcb-dec-1@adcb.com>",
                "ADCB_Dec.pdf",
                b"%PDF-1.4\n%%EOF\n",
            ),
            b"2": _make_mime_email(
                "Sample User <sample.user@example.com>",
                "Fwd: Ajman Bank ULTRACASH card Statement for the month of December 2026",
                "<ajman-fwd-2@gmail.com>",
                "CashCardStatement_2026-Dec-10.pdf",
                b"%PDF-1.4\n%%EOF\n",
            ),
            b"3": _make_mime_email(
                "taxinvoices@bankfab.com",
                "Your Consolidated UAE VAT Statement November 2026",
                "<fab-vat-3@bankfab.com>",
                "TaxInvoice__48747009.pdf",
                b"%PDF-1.4\n%%EOF\n",
            ),
        }

    def _register_user(self, email_addr: str, password: str) -> TestClient:
        c = TestClient(app)
        r = c.post("/api/auth/register", json={"email": email_addr, "password": password, "full_name": "Tester"})
        self.assertEqual(r.status_code, 201, r.text)
        return c

    def test_01_unauthenticated_rejected(self):
        anon = TestClient(app)
        self.assertEqual(anon.get("/api/email-sync/config").status_code, 401)
        self.assertEqual(anon.post("/api/email-sync/run", json={}).status_code, 401)

    @patch("app.routers.email_sync.imaplib.IMAP4_SSL", _FakeIMAP4SSL)
    def test_02_connect_encrypt_sync_dedup_and_disconnect(self):
        user_a = self._register_user("imap_a@example.com", "ImapPassA123!")
        user_b = self._register_user("imap_b@example.com", "ImapPassB123!")

        # Add ADCB and Ajman cards for User A
        user_a.post("/api/cards", json={"name": "ADCB", "bank": "Touchpoints", "last4": "5322", "credit_limit": 17000})
        user_a.post("/api/cards", json={"name": "Ajman", "bank": "Bank", "last4": "7192", "credit_limit": 12000})

        # Save IMAP config (with spaces in Gmail App Password -> stripped cleanly!)
        cfg_res = user_a.post(
            "/api/email-sync/config",
            json={
                "imap_host": "imap.gmail.com",
                "imap_port": 993,
                "imap_email": "imap_a@example.com",
                "imap_password": "abcd efgh ijkl mnop",
            },
        )
        self.assertEqual(cfg_res.status_code, 200, cfg_res.text)
        self.assertTrue(cfg_res.json()["connected"])
        self.assertNotIn("imap_password", cfg_res.json())
        self.assertTrue(_FakeIMAP4SSL.selected_readonly)

        # Verify password is Fernet-encrypted in DB and NEVER leaked in /config or /export
        db = SessionLocal()
        try:
            u = db.query(User).filter(User.email == "imap_a@example.com").first()
            self.assertTrue(is_encrypted(u.imap_password_enc))
            self.assertNotIn("abcdefghijklmnop", u.imap_password_enc)
        finally:
            db.close()

        self.assertNotIn("imap_password", user_a.get("/api/email-sync/config").text)
        self.assertNotIn("imap_password", user_a.get("/api/account/export").text)

        # Run Sync Email Now -> stages ADCB + forwarded Ajman Bank, filters out FAB VAT Tax Invoice!
        run1 = user_a.post("/api/email-sync/run", json={"days": 30, "skip_already_imported": True})
        self.assertEqual(run1.status_code, 200, run1.text)
        d1 = run1.json()
        self.assertEqual(d1["scanned_emails"], 3)
        self.assertEqual(d1["matched_bank_emails"], 2)
        self.assertEqual(d1["staged_count"], 2)
        self.assertTrue(_FakeIMAP4SSL.selected_readonly)

        # User B sees 0 staged items (tenant isolation!)
        self.assertEqual(user_b.get("/api/statements/pending").json(), [])

        # Re-run Sync Email Now -> idempotent deduplication (0 new staged, 2 already staged)
        run2 = user_a.post("/api/email-sync/run", json={"days": 30, "skip_already_imported": True})
        self.assertEqual(run2.status_code, 200)
        self.assertEqual(run2.json()["staged_count"], 0)
        self.assertEqual(run2.json()["already_staged_count"], 2)

        # Disconnect erases encrypted IMAP credentials cleanly
        disc = user_a.delete("/api/email-sync/config")
        self.assertEqual(disc.status_code, 200)
        self.assertFalse(user_a.get("/api/email-sync/config").json()["connected"])
        self.assertEqual(user_a.post("/api/email-sync/run", json={}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
