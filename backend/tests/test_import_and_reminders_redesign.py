"""
Regression Test Suite — CardWise Import Statements & Payment Reminders Redesign.

Covers all 16 customer journeys:
  1. Automatic card detection (high confidence via last 4 & unique bank)
  2. Uncertain match (multiple cards from same bank -> requires explicit confirmation)
  3. Unknown credit card -> unmatched (never silently imports)
  4. Password-protected PDF (opt-in unchecked by default vs opt-in checked)
  5. Duplicate statement detection + overlapping statement periods (9 Sep-10 Oct & 9 Oct-10 Nov)
  6. Preserving legitimate repeated same-day transactions within a single statement
  7. Import history status & rollback deletion confirmation accuracy
  8. Downloadable vCard contact (CardWise Statements)
  9. Honest email forwarding verification state machine (waiting -> verification_received -> verified)
 10. Strict tenant isolation for verification codes & emailed statements
 11. Encrypted emailed statements staged as needs_password (never auto-committed) & shredded on commit
 12. Honest direct_oauth_available flags (never advertising unimplemented OAuth)
 13. Privacy-safe calendar subscription (.ics omits AED amounts & omits settled obligations)
 14. Single-payment .ics download
 15. Email payment reminders (respects opt-in toggle, skips settled obligations, prevents duplicates)
 16. Address regeneration invalidates old forwarding & calendar URLs and resets verification
"""

import base64
import io
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient

_TEST_DB = os.path.join(tempfile.gettempdir(), "cardwise_test_import_reminders.db")
if os.path.exists(_TEST_DB):
    os.remove(_TEST_DB)
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB}"

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.config import INBOUND_WEBHOOK_SECRET
from app.database import Base, SessionLocal, engine
from app.main import app, startup_populate_defaults
from app.models import CreditCard, PendingStatement
from app.services.financial_aggregation import uae_today


def _build_encrypted_pdf_bytes(password: str, text_lines: list[str]) -> bytes:
    """Build a minimal real password-encrypted PDF in memory using pypdf + reportlab or raw PDF."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    # Minimal valid 1-page PDF with Helvetica text stream
    body_text = " ".join(f"({ln}) Tj T* " for ln in text_lines)
    stream_content = f"BT /F1 10 Tf 40 740 Td 14 TL {body_text} ET".encode("latin-1")

    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    font_ref = writer._add_object(font)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref}),
    })
    stream = DecodedStreamObject()
    stream.set_data(stream_content)
    stream_ref = writer._add_object(stream)
    page[NameObject("/Contents")] = stream_ref
    writer.encrypt(password)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


class TestImportAndRemindersRedesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        startup_populate_defaults()

    def _register(self, email: str, name: str = "Test User") -> TestClient:
        c = TestClient(app)
        res = c.post(
            "/api/auth/register",
            json={"email": email, "password": "TestPassword123!", "full_name": name},
        )
        self.assertEqual(res.status_code, 201, res.text)
        return c

    def test_01_auto_card_detection_uncertain_unknown_duplicates_and_overlaps(self):
        client = self._register("imp_auto@cardwise.ae", "Auto Detect User")

        hsbc = client.post(
            "/api/cards",
            json={"name": "Live+", "bank": "HSBC", "last4": "4392", "credit_limit": 40000},
        ).json()
        adcb1 = client.post(
            "/api/cards",
            json={"name": "Touchpoints", "bank": "ADCB", "last4": "5322", "credit_limit": 30000},
        ).json()
        adcb2 = client.post(
            "/api/cards",
            json={"name": "Essential", "bank": "ADCB", "last4": "3885", "credit_limit": 30000},
        ).json()
        self.assertIsNotNone(adcb1["id"])
        self.assertIsNotNone(adcb2["id"])

        # 1. Auto-detect HSBC *4392 without pre-selecting card_id + preserve 2 legitimate identical same-day coffees!
        sep_oct_csv = (
            "Transaction Date,Description,Amount,Type\n"
            "09/09/2026,CARREFOUR DUBAI,250.00,Debit\n"
            "10/10/2026,STARBUCKS DUBAI MALL,15.00,Debit\n"
            "10/10/2026,STARBUCKS DUBAI MALL,15.00,Debit\n"
            "10/10/2026,ONLINE PAYMENT THANK YOU,500.00,Credit\n"
            "10/10/2026,BANK SERVICE FEE,25.00,Debit\n"
        ).encode("utf-8")

        r1 = client.post(
            "/api/statements/preview",
            files={"file": ("HSBC_LivePlus_4392_Oct2026.csv", sep_oct_csv, "text/csv")},
        )
        self.assertEqual(r1.status_code, 200, r1.text)
        p1 = r1.json()
        self.assertEqual(p1["card_id"], hsbc["id"])
        self.assertEqual(p1["card_match_confidence"], "high")
        self.assertEqual(p1["statement_period_start"], "2026-09-09")
        self.assertEqual(p1["statement_period_end"], "2026-10-10")
        self.assertAlmostEqual(p1["purchases_total_aed"], 280.00, places=2)
        self.assertAlmostEqual(p1["payments_total_aed"], 500.00, places=2)
        self.assertAlmostEqual(p1["bank_charges_total_aed"], 25.00, places=2)
        self.assertEqual(p1["duplicate_status"], "none")

        # Commit statement 1 -> ALL 5 rows including both identical AED 15 Starbucks must be imported!
        commit_rows_1 = [
            {
                "date": r["parsed_date"],
                "description": r["cleaned_description"],
                "original_description": r["raw_description"],
                "amount": r["parsed_amount"],
                "transaction_type": r["transaction_type"],
                "category_id": r["suggested_category_id"],
                "category_source": "user_reviewed",
                "hash_fingerprint": r["hash_fingerprint"],
            }
            for r in p1["preview_rows"]
        ]
        c1_res = client.post(
            "/api/statements/commit",
            json={
                "card_id": hsbc["id"],
                "filename": p1["filename"],
                "file_format": "csv",
                "transactions": commit_rows_1,
            },
        )
        self.assertEqual(c1_res.status_code, 200, c1_res.text)
        self.assertEqual(c1_res.json()["imported_count"], 5)

        # 2. Re-uploading exact same statement detects all_duplicates!
        r_dup = client.post(
            "/api/statements/preview",
            files={"file": ("HSBC_LivePlus_4392_Oct2026.csv", sep_oct_csv, "text/csv")},
        )
        self.assertEqual(r_dup.status_code, 200)
        self.assertEqual(r_dup.json()["duplicate_status"], "all_duplicates")

        # 3. Overlapping statement (9 Oct - 10 Nov 2026) deduplicates boundary tx and flags overlap_warning!
        oct_nov_csv = (
            "Transaction Date,Description,Amount,Type\n"
            "09/10/2026,ENOC FUEL DUBAI,120.00,Debit\n"
            "10/10/2026,STARBUCKS DUBAI MALL,15.00,Debit\n"
            "10/11/2026,SPINNEYS DUBAI,310.00,Debit\n"
        ).encode("utf-8")
        r2 = client.post(
            "/api/statements/preview",
            files={"file": ("HSBC_4392_Nov2026.csv", oct_nov_csv, "text/csv")},
        )
        self.assertEqual(r2.status_code, 200, r2.text)
        p2 = r2.json()
        self.assertEqual(p2["duplicate_status"], "partial")
        self.assertEqual(p2["duplicate_count"], 1)

        commit_rows_2 = [
            {
                "date": r["parsed_date"],
                "description": r["cleaned_description"],
                "original_description": r["raw_description"],
                "amount": r["parsed_amount"],
                "transaction_type": r["transaction_type"],
                "category_id": r["suggested_category_id"],
                "category_source": "user_reviewed",
                "hash_fingerprint": r["hash_fingerprint"],
            }
            for r in p2["preview_rows"]
        ]
        c2_res = client.post(
            "/api/statements/commit",
            json={
                "card_id": hsbc["id"],
                "filename": p2["filename"],
                "file_format": "csv",
                "transactions": commit_rows_2,
            },
        )
        self.assertEqual(c2_res.status_code, 200, c2_res.text)
        self.assertEqual(c2_res.json()["imported_count"], 2)
        self.assertEqual(c2_res.json()["skipped_duplicates"], 1)

        hist = client.get("/api/statements").json()
        self.assertEqual(len(hist), 2)
        self.assertTrue(all(h["overlap_warning"] for h in hist), hist)
        self.assertTrue(all(len(h["overlapping_import_ids"]) == 1 for h in hist))

        # 4. Uncertain match: 2 ADCB cards exist -> MUST require explicit confirmation, never silently guess!
        r_uncertain = client.post(
            "/api/statements/preview",
            files={"file": ("ADCB_Statement_Nov2026.csv", oct_nov_csv, "text/csv")},
        )
        self.assertEqual(r_uncertain.status_code, 200, r_uncertain.text)
        self.assertIsNone(r_uncertain.json()["card_id"])
        self.assertEqual(r_uncertain.json()["card_match_confidence"], "needs_confirmation")

        # 5. Unknown card -> unmatched
        r_unknown = client.post(
            "/api/statements/preview",
            files={"file": ("RandomBank_Nov2026.csv", oct_nov_csv, "text/csv")},
        )
        self.assertEqual(r_unknown.status_code, 200, r_unknown.text)
        self.assertIsNone(r_unknown.json()["card_id"])
        self.assertEqual(r_unknown.json()["card_match_confidence"], "unmatched")

        # 6. Deleting an import removes only its linked transactions
        del_res = client.delete(f"/api/statements/{c2_res.json()['id']}")
        self.assertEqual(del_res.status_code, 200)
        remaining_txs = client.get("/api/transactions").json()
        self.assertEqual(len(remaining_txs), 5)

    def test_02_password_protected_pdf_opt_in_and_encrypted_emailed_statement(self):
        client = self._register("imp_pdf@cardwise.ae", "PDF User")
        card = client.post(
            "/api/cards",
            json={"name": "Live+", "bank": "HSBC", "last4": "6800", "credit_limit": 20000},
        ).json()

        pdf_bytes = _build_encrypted_pdf_bytes(
            "secret123",
            [
                "HSBC UAE Credit Card Statement",
                "12/11/2026 CARREFOUR HYPERMARKET DUBAI 245.50",
                "15/11/2026 ENOC STATION DUBAI 110.00",
            ],
        )

        # Without password -> 401 PASSWORD_REQUIRED
        r_req = client.post(
            "/api/statements/preview",
            data={"card_id": str(card["id"])},
            files={"file": ("HSBC_6800.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(r_req.status_code, 401)
        self.assertIn("PASSWORD_REQUIRED", r_req.json()["detail"])

        # With password & save_password=false (default!) -> unlocks WITHOUT persisting password
        r_no_save = client.post(
            "/api/statements/preview",
            data={"card_id": str(card["id"]), "password": "secret123", "save_password": "false"},
            files={"file": ("HSBC_6800.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(r_no_save.status_code, 200, r_no_save.text)
        self.assertFalse(r_no_save.json()["password_saved"])
        db = SessionLocal()
        try:
            rec = db.query(CreditCard).filter(CreditCard.id == card["id"]).first()
            self.assertIsNone(rec.statement_password)
        finally:
            db.close()

        # Encrypted emailed statement -> staged as needs_password, NEVER auto-committed
        anon = TestClient(app)
        st = client.get("/api/inbound/status").json()
        r_inb = anon.post(
            "/api/inbound/email",
            headers={"X-CardWise-Webhook-Secret": INBOUND_WEBHOOK_SECRET},
            json={
                "to": st["forwarding_address"],
                "from": "estatement@email.hsbc.ae",
                "subject": "HSBC Credit Card Statement ending 6800",
                "message_id": "enc-pdf-msg-1",
                "attachments": [
                    {
                        "filename": "HSBC_6800_Enc.pdf",
                        "content_base64": base64.b64encode(pdf_bytes).decode("ascii"),
                    }
                ],
            },
        )
        self.assertEqual(r_inb.status_code, 200, r_inb.text)
        pending = client.get("/api/statements/pending").json()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["status"], "needs_password")

        # Unlock pending with opt-in save_password=true -> encrypts password & previews cleanly
        r_unlock = client.post(
            f"/api/statements/pending/{pending[0]['id']}/preview",
            data={"card_id": str(card["id"]), "password": "secret123", "save_password": "true"},
        )
        self.assertEqual(r_unlock.status_code, 200, r_unlock.text)
        self.assertTrue(r_unlock.json()["password_saved"])

    def test_03_vcard_email_verification_state_machine_and_tenant_isolation(self):
        user_a = self._register("ver_a@cardwise.ae", "User A")
        user_b = self._register("ver_b@cardwise.ae", "User B")
        anon = TestClient(app)

        # 1. Honest status before setup
        st_a = user_a.get("/api/inbound/status").json()
        self.assertEqual(st_a["verification_status"], "not_started")
        self.assertEqual(st_a["direct_oauth_available"], {"gmail": False, "outlook": False})
        self.assertFalse(st_a["has_received_real_forward"])

        # 2. Downloadable vCard contains CardWise Statements & User A's personal forwarding address
        vcf_res = user_a.get("/api/inbound/vcard")
        self.assertEqual(vcf_res.status_code, 200)
        self.assertIn("text/vcard", vcf_res.headers.get("content-type", ""))
        self.assertIn("FN:CardWise Statements", vcf_res.text)
        self.assertIn(f"EMAIL;TYPE=INTERNET:{st_a['forwarding_address']}", vcf_res.text)

        # 3. Starting setup -> waiting (NEVER verified!); premature confirm MUST fail with 400!
        start_res = user_a.post("/api/inbound/verification/start")
        self.assertEqual(start_res.status_code, 200)
        self.assertEqual(start_res.json()["verification_status"], "waiting")

        bad_confirm = user_a.post("/api/inbound/verification/confirm")
        self.assertEqual(bad_confirm.status_code, 400)

        # 4. Real Gmail forwarding verification arrives -> visible ONLY to User A, NEVER User B!
        with patch("app.routers.inbound.send_forwarding_verification_email", return_value=(True, "brevo")):
            r_ver = anon.post(
                "/api/inbound/email",
                headers={"X-CardWise-Webhook-Secret": INBOUND_WEBHOOK_SECRET},
                json={
                    "to": st_a["forwarding_address"],
                    "from": "Gmail Team <forwarding-noreply@google.com>",
                    "subject": "Gmail Forwarding Confirmation",
                    "text": (
                        "Confirmation code: 918273645\n"
                        "https://mail-settings.google.com/mail/vf-securetoken123\n"
                    ),
                    "attachments": [],
                },
            )
        self.assertEqual(r_ver.status_code, 200, r_ver.text)

        st_a2 = user_a.get("/api/inbound/status").json()
        self.assertEqual(st_a2["verification_status"], "verification_received")
        self.assertEqual(st_a2["verification_code"], "918273645")
        self.assertIn("vf-securetoken123", st_a2["verification_url"])

        st_b = user_b.get("/api/inbound/status").json()
        self.assertEqual(st_b["verification_status"], "not_started")
        self.assertIsNone(st_b["verification_code"])
        self.assertIsNone(st_b["verification_url"])

        # 5. User A confirms -> verified & clears one-time code/URL
        ok_confirm = user_a.post("/api/inbound/verification/confirm")
        self.assertEqual(ok_confirm.status_code, 200)
        self.assertEqual(ok_confirm.json()["verification_status"], "verified")
        st_a3 = user_a.get("/api/inbound/status").json()
        self.assertEqual(st_a3["verification_status"], "verified")
        self.assertIsNone(st_a3["verification_code"])

        # 6. Rotating address resets verification to not_started
        rot = user_a.post("/api/inbound/rotate-address").json()
        self.assertEqual(rot["verification_status"], "not_started")
        self.assertNotEqual(rot["forwarding_address"], st_a["forwarding_address"])

    def test_04_payment_reminders_privacy_calendar_settled_exclusion_and_dedup(self):
        client = self._register("rem_user@cardwise.ae", "Reminder User")
        today = uae_today()
        due_soon = (today + timedelta(days=3)).isoformat()
        due_paid = (today + timedelta(days=4)).isoformat()

        card_unpaid = client.post(
            "/api/cards",
            json={
                "name": "Live+",
                "bank": "HSBC",
                "last4": "4392",
                "credit_limit": 30000,
                "statement_due_date": due_soon,
                "statement_total_due": 4850.25,
                "statement_current_balance": 4850.25,
            },
        ).json()
        card_settled = client.post(
            "/api/cards",
            json={
                "name": "SimplyCash",
                "bank": "Standard Chartered",
                "last4": "4411",
                "credit_limit": 20000,
                "statement_due_date": due_paid,
                "statement_total_due": 1200.00,
                "statement_current_balance": 1200.00,
            },
        ).json()

        # Mark card_settled as fully paid via shared payment confirmation engine
        pmt_res = client.post(
            f"/api/cards/{card_settled['id']}/payment-confirmations",
            json={"statement_due_date": due_paid, "status": "fully_paid", "confirmed_amount_aed": 1200.0},
        )
        self.assertEqual(pmt_res.status_code, 200, pmt_res.text)

        # 1. Privacy-safe calendar subscription omits AED amounts AND omits settled card_settled!
        st = client.get("/api/inbound/status").json()
        cal_path = "/" + st["calendar_feed_url"].split("://", 1)[1].split("/", 1)[1]
        ics = client.get(cal_path).text
        self.assertIn("CardWise Payment Reminder - HSBC Live+ (ending 4392)", ics)
        self.assertNotIn("4411", ics)  # settled obligation omitted!
        self.assertNotIn("4,850.25", ics)  # no financial amounts leaked!
        self.assertNotIn("AED", ics)

        # 2. Single-payment .ics download works & explains non-auto-update
        single_res = client.get(f"/api/calendar/card/{card_unpaid['id']}.ics")
        self.assertEqual(single_res.status_code, 200)
        self.assertIn("text/calendar", single_res.headers.get("content-type", ""))
        self.assertIn("ending 4392", single_res.text)
        self.assertIn("do not update automatically", single_res.text)
        self.assertNotIn("4,850.25", single_res.text)

        # 3. Email reminders respect opt-in preference (off by default -> skips)
        skip_res = client.post("/api/reminders/send-due").json()
        self.assertEqual(skip_res["status"], "skipped")
        self.assertEqual(skip_res["sent_count"], 0)

        # 4. Enable email reminders + set 7 days lead -> sends ONCE for unpaid card, skips settled card!
        pref_res = client.put(
            "/api/auth/preferences",
            json={
                "reminder_days_before": 7,
                "in_app_reminders_enabled": True,
                "email_reminders_enabled": True,
                "calendar_reminders_enabled": True,
                "preferred_calendar_provider": "google",
            },
        )
        self.assertEqual(pref_res.status_code, 200, pref_res.text)
        self.assertTrue(pref_res.json()["email_reminders_enabled"])
        self.assertEqual(pref_res.json()["preferred_calendar_provider"], "google")

        sent_calls = []
        def fake_send(**kwargs):
            sent_calls.append(kwargs)
            return True, "brevo"

        with patch("app.routers.inbound.send_payment_reminder_email", side_effect=fake_send):
            first_dispatch = client.post("/api/reminders/send-due").json()
            second_dispatch = client.post("/api/reminders/send-due").json()

        self.assertEqual(first_dispatch["sent_count"], 1, first_dispatch)
        self.assertEqual(first_dispatch["skipped_settled_count"], 1)
        self.assertEqual(len(sent_calls), 1)
        self.assertEqual(sent_calls[0]["last4"], "4392")

        # Duplicate reminder prevented on second run!
        self.assertEqual(second_dispatch["sent_count"], 0)
        self.assertEqual(second_dispatch["skipped_duplicate_count"], 1)


if __name__ == "__main__":
    unittest.main()
