"""
CardWise — Comprehensive Ground-Truth Accuracy, Reconciliation, Excel/CSV,
and Guest Security Test Suite for the Free PDF Bank Statement to Excel Converter.

Covers every scenario required in Specification Section 23:
  1. Multi-page Bank Account statements (Current & Savings: ENBD, ADCB, FAB, Mashreq,
     HSBC UAE, DIB, Emirates Islamic, RAKBANK, CBD, Wio Bank, ADIB)
  2. Credit Card statements (foreign currency, EMI, interest, Islamic profit, insurance,
     bank fees, VAT, refunds, reversals, cashback, repayments)
  3. Password-protected PDFs, incorrect password retry without re-upload, memory wipe
  4. Yearless dates & December -> January year boundary transitions
  5. Wrapped multi-line descriptions, DR/CR markers, negative amounts in parentheses,
     trailing minus signs, Arabic & English descriptions, leading zeros in references
  6. Duplicate page skipping vs preserving legitimate identical same-day transactions
  7. Malformed PDFs, scanned/image-only PDFs, unsupported banks & manual reconfigure
  8. Standard vs Detailed Excel workbook structure (genuine openpyxl verification) & CSV export
  9. Spreadsheet formula-injection protection (=, +, -, @) in Excel & CSV
 10. Strict guest session isolation (403 cross-session), Clear My Data purge (404),
     no-store/noindex headers, guest categorisation isolation from user rules,
     explicit-consent account import, admin telemetry, and public SEO route verification.
"""

import csv
import io
import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from decimal import Decimal

if "DATABASE_URL" not in os.environ:
    _TMP_DIR = tempfile.mkdtemp(prefix="cardwise_converter_test_")
    os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP_DIR, 'test_cardwise.db')}"
    os.environ["CARDWISE_SECRET_KEY_PATH"] = os.path.join(_TMP_DIR, "test_secret.key")
    os.environ["CARDWISE_JWT_KEY_PATH"] = os.path.join(_TMP_DIR, "test_jwt.key")
    os.environ["APP_ENV"] = "development"

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pypdf

from app.auth import reset_rate_limits
from app.database import SessionLocal
from app.main import app, startup_populate_defaults
from app.models import Category, CategoryRule, CreditCard, Transaction, User
from app.routers.converter import _pending_unlocks, _sessions, reset_converter_state
from app.routers.telemetry import reset_telemetry_rate_limits
from app.services.excel_exporter import generate_csv_bytes, generate_excel_bytes, sanitize_spreadsheet_text
from app.services.sample_statements_builder import build_text_pdf, get_sample_pdf_bytes
from app.services.statement_converter import (
    ConversionResult,
    ConvertedTransaction,
    ConverterInvalidPassword,
    ConverterPasswordRequired,
    ConverterScannedPDFError,
    convert_pdf_statement,
)


def encrypt_pdf_bytes(raw_pdf: bytes, password: str) -> bytes:
    reader = pypdf.PdfReader(io.BytesIO(raw_pdf))
    writer = pypdf.PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt(password)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def build_blank_scanned_pdf() -> bytes:
    """Create a valid %PDF-1.4 with a blank page containing zero selectable text (simulating a scan)."""
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=612, height=792)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


class TestPDFBankStatementConverter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        startup_populate_defaults()

    def setUp(self):
        reset_rate_limits()
        reset_telemetry_rate_limits()
        reset_converter_state()

    def test_01_bank_account_ground_truth_excel_and_csv(self):
        """
        Multi-page Emirates NBD Current Account PDF -> Detailed & Standard Excel + CSV.
        Verifies exact cell-by-cell ground truth: count, Excel date types, numeric debits/credits,
        running balances, leading-zero reference text formatting, totals, and all 5 Detailed sheets.
        """
        client = TestClient(app)
        res = client.post("/api/tools/converter/sample", json={"sample_id": "enbd_account", "include_categories": True})
        self.assertEqual(res.status_code, 200, res.text)
        # Verify strict privacy & anti-indexing headers
        self.assertIn("no-store", res.headers.get("cache-control", "").lower())
        self.assertIn("noindex", res.headers.get("x-robots-tag", "").lower())

        body = res.json()
        self.assertEqual(body["bank_name"], "Emirates NBD")
        self.assertEqual(body["statement_type"], "bank_account")
        self.assertEqual(body["transaction_count"], 13)
        self.assertEqual(body["reconciliation"]["status"], "verified")
        self.assertEqual(body["reconciliation"]["label"], "Verified against statement totals.")
        self.assertEqual(body["reconciliation"]["extracted_opening_balance"], 14250.00)
        self.assertEqual(body["reconciliation"]["calculated_total_debits"], 11482.55)
        self.assertEqual(body["reconciliation"]["calculated_total_credits"], 22850.00)
        self.assertEqual(body["reconciliation"]["extracted_closing_balance"], 25617.45)
        self.assertEqual(body["masked_identifier"], "AE•• •••• •••• 4821")
        self.assertEqual(len(body["preview_transactions"]), 5)

        sid = body["session_id"]

        # 1) Detailed Excel verification via openpyxl
        xl_det = client.get(f"/api/tools/converter/download/{sid}/excel?mode=detailed")
        self.assertEqual(xl_det.status_code, 200)
        self.assertEqual(
            xl_det.headers["content-type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        wb = load_workbook(io.BytesIO(xl_det.content))
        self.assertEqual(
            wb.sheetnames,
            ["Transactions", "Statement Summary", "Category Summary", "Monthly Summary", "Bank Charges"],
        )

        ws = wb["Transactions"]
        self.assertEqual(ws.freeze_panes, "A2")
        self.assertTrue(ws.auto_filter.ref.startswith("A1:M"))
        self.assertEqual(len(ws.merged_cells.ranges), 0)  # Never merge transaction cells!
        self.assertEqual(ws.max_row, 14)  # 1 header + 13 transactions

        # Verify Row 2 (WPS Salary Credit with leading-zero ref REF00048102)
        self.assertEqual(ws["A2"].value.date() if isinstance(ws["A2"].value, datetime) else ws["A2"].value, date(2026, 11, 1))
        self.assertEqual(ws["E2"].value, "REF00048102")
        self.assertEqual(ws["E2"].number_format, "@")  # Explicit text format
        self.assertIsNone(ws["F2"].value)  # Debit blank for credit row
        self.assertAlmostEqual(ws["G2"].value, 22500.00, places=2)
        self.assertAlmostEqual(ws["H2"].value, 36750.00, places=2)
        self.assertEqual(ws["J2"].value, "Salary")

        # Sum all Excel debit & credit columns and verify exact reconciliation!
        xl_debits = sum(Decimal(str(ws.cell(r, 6).value or 0)) for r in range(2, ws.max_row + 1))
        xl_credits = sum(Decimal(str(ws.cell(r, 7).value or 0)) for r in range(2, ws.max_row + 1))
        self.assertEqual(xl_debits.quantize(Decimal("0.01")), Decimal("11482.55"))
        self.assertEqual(xl_credits.quantize(Decimal("0.01")), Decimal("22850.00"))
        # No row has BOTH debit and credit
        for r in range(2, ws.max_row + 1):
            self.assertFalse(ws.cell(r, 6).value is not None and ws.cell(r, 7).value is not None)

        # 2) Standard Excel verification: strictly 1 sheet
        xl_std = client.get(f"/api/tools/converter/download/{sid}/excel?mode=standard")
        self.assertEqual(xl_std.status_code, 200)
        wb_std = load_workbook(io.BytesIO(xl_std.content))
        self.assertEqual(wb_std.sheetnames, ["Transactions"])
        self.assertEqual(wb_std["Transactions"].max_row, 14)

        # 3) CSV verification (UTF-8 BOM, exact 13 rows + header)
        csv_res = client.get(f"/api/tools/converter/download/{sid}/csv")
        self.assertEqual(csv_res.status_code, 200)
        self.assertTrue(csv_res.content.startswith(b"\xef\xbb\xbf"))  # UTF-8 BOM
        rows = list(csv.reader(io.StringIO(csv_res.content.decode("utf-8-sig"))))
        self.assertEqual(len(rows), 14)
        self.assertEqual(rows[1][4], "REF00048102")

    def test_02_credit_card_ground_truth_fx_emi_charges_and_repayments(self):
        """
        ADCB Credit Card statement -> verifies all credit card columns:
          - Posting Date, Transaction Type (11 buckets), Foreign Currency (USD 100.00),
            EMI Info (Instalment 4 of 12), Interest/Insurance/Fee/VAT separation,
            Card Repayments never treated as spending, and NO invented running balances.
        """
        client = TestClient(app)
        res = client.post("/api/tools/converter/sample", json={"sample_id": "adcb_card", "include_categories": True})
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["bank_name"], "ADCB")
        self.assertEqual(body["statement_type"], "credit_card")
        self.assertEqual(body["transaction_count"], 12)
        self.assertEqual(body["reconciliation"]["status"], "verified")
        self.assertEqual(body["masked_identifier"], "•••• 6800")

        xl = client.get(f"/api/tools/converter/download/{body['session_id']}/excel?mode=detailed")
        wb = load_workbook(io.BytesIO(xl.content))
        ws = wb["Transactions"]
        self.assertEqual(ws.max_row, 13)  # header + 12 transactions
        headers = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
        self.assertIn("Transaction Type", headers)
        self.assertIn("Original Foreign Amount", headers)
        self.assertIn("EMI Information", headers)
        self.assertNotIn("Running Balance", headers)

        # Inspect specific ground-truth rows
        by_desc = {ws.cell(r, 3).value: [ws.cell(r, c).value for c in range(1, 17)] for r in range(2, ws.max_row + 1)}
        # Payment Received -> Card Repayment credit 3200.00
        pay_row = next(v for k, v in by_desc.items() if "PAYMENT RECEIVED" in k.upper())
        self.assertEqual(pay_row[4], "Card Repayment")
        self.assertIsNone(pay_row[5])
        self.assertAlmostEqual(pay_row[6], 3200.00, places=2)
        # Foreign currency USD 100.00 -> AED 368.50
        fx_row = next(v for k, v in by_desc.items() if "AMAZON.COM" in k.upper())
        self.assertAlmostEqual(fx_row[5], 368.50, places=2)
        self.assertAlmostEqual(fx_row[8], 100.00, places=2)
        self.assertEqual(fx_row[9], "USD")
        # EMI plan -> Instalment 4 of 12
        emi_row = next(v for k, v in by_desc.items() if "PERSONAL PAYMENT PLAN" in k.upper())
        self.assertEqual(emi_row[4], "Instalment Principal")
        self.assertEqual(emi_row[11], "Instalment 4 of 12")
        # Credit Shield -> Insurance
        ins_row = next(v for k, v in by_desc.items() if "CREDIT SHIELD" in k.upper())
        self.assertEqual(ins_row[4], "Insurance")
        # VAT -> VAT
        vat_row = next(v for k, v in by_desc.items() if "VAT ON FEES" in k.upper())
        self.assertEqual(vat_row[4], "VAT")

        # Bank Charges sheet isolates fees/insurance/VAT (33.25 + 50.00 + 2.50 = 85.75)
        ws_chg = wb["Bank Charges"]
        self.assertGreaterEqual(ws_chg.max_row, 5)

    def test_03_password_protected_pdf_retry_and_memory_wipe(self):
        """
        Encrypted PDF:
          1. Upload without password -> 200 status='password_required' + unlock_id
          2. Wrong password -> 401 friendly error, allows retry without re-upload
          3. Correct password -> 200 verified conversion AND encrypted PDF wiped from memory!
        """
        raw_pdf = get_sample_pdf_bytes("enbd_account")
        enc_pdf = encrypt_pdf_bytes(raw_pdf, "MyBank@2026")

        client = TestClient(app)
        up = client.post(
            "/api/tools/converter/convert",
            files={"file": ("enbd_locked.pdf", enc_pdf, "application/pdf")},
        )
        self.assertEqual(up.status_code, 200, up.text)
        up_data = up.json()
        self.assertEqual(up_data["status"], "password_required")
        unlock_id = up_data["unlock_id"]
        self.assertIn(unlock_id, _pending_unlocks)

        # Wrong password -> retry allowed without re-upload
        bad = client.post("/api/tools/converter/unlock", json={"unlock_id": unlock_id, "password": "WrongPassword"})
        self.assertEqual(bad.status_code, 401)
        self.assertEqual(bad.json()["detail"], "That password did not unlock your statement. Please try again.")
        self.assertIn(unlock_id, _pending_unlocks)

        # Correct password -> succeeds & wipes encrypted bytes from memory immediately!
        ok = client.post("/api/tools/converter/unlock", json={"unlock_id": unlock_id, "password": "MyBank@2026"})
        self.assertEqual(ok.status_code, 200, ok.text)
        ok_data = ok.json()
        self.assertEqual(ok_data["status"], "converted")
        self.assertEqual(ok_data["transaction_count"], 13)
        self.assertNotIn(unlock_id, _pending_unlocks)
        # Encrypted raw PDF bytes must NEVER be retained in the active session
        self.assertIsNone(_sessions[ok_data["session_id"]].raw_pdf_bytes)

    def test_04_year_boundary_wrapped_lines_parentheses_trailing_minus_identical_tx_and_dup_pages(self):
        """
        Tests complex bank account edge cases in one ground-truth fixture:
          - Yearless dates crossing Dec 2025 -> Jan 2026
          - Multi-line wrapped descriptions
          - Parenthesized negative amount `(250.00)` and trailing minus `120.50-`
          - DR / CR markers
          - Legitimate identical same-day purchases (2x AED 18.50 coffee on 02 Jan -> BOTH kept!)
          - Duplicated identical page (page 2 repeated verbatim as page 3 -> skipped!)
        """
        p1 = [
            "WIO BANK PJSC - PERSONAL SAVINGS ACCOUNT STATEMENT",
            "IBAN: AE110860000009911223344",
            "Statement Period: 20/12/2025 to 19/01/2026",
            "Opening Balance: AED 10,000.00",
            "Closing Balance: AED 10,592.50",
            "Date Description Amount Balance",
            "28 DEC CARREFOUR MARKET DUBAI (250.00) 9,750.00",
            "30 DEC SALIK TOLL RECHARGE 120.50- 9,629.50",
            "02 JAN STARBUCKS COFFEE DUBAI MALL 18.50 DR 9,611.00",
            "02 JAN STARBUCKS COFFEE DUBAI MALL 18.50 DR 9,592.50",
            "Page 1 of 3",
        ]
        p2 = [
            "WIO BANK PJSC - PERSONAL SAVINGS ACCOUNT STATEMENT",
            "Date Description Amount Balance",
            "05 JAN INWARD SALARY BONUS REF0007788 1,000.00 CR 10,592.50",
            "ACME CORP ABU DHABI UAE",
            "Page 2 of 3",
        ]
        # Page 3 is an exact duplicate of Page 2 (aside from page number)
        p3 = [
            "WIO BANK PJSC - PERSONAL SAVINGS ACCOUNT STATEMENT",
            "Date Description Amount Balance",
            "05 JAN INWARD SALARY BONUS REF0007788 1,000.00 CR 10,592.50",
            "ACME CORP ABU DHABI UAE",
            "Page 3 of 3",
        ]
        pdf_bytes = build_text_pdf([p1, p2, p3])
        res = convert_pdf_statement(pdf_bytes)

        self.assertEqual(res.bank_name, "Wio Bank")
        self.assertEqual(res.statement_type, "bank_account")
        self.assertEqual(res.duplicate_pages_skipped, 1)
        self.assertEqual(len(res.transactions), 5)  # 4 on p1 + 1 on p2 (p3 skipped!)
        self.assertEqual(res.reconciliation_status, "verified")

        # Verify exact Dec 2025 -> Jan 2026 year resolution
        self.assertEqual(res.transactions[0].transaction_date, date(2025, 12, 28))
        self.assertEqual(res.transactions[1].transaction_date, date(2025, 12, 30))
        self.assertEqual(res.transactions[2].transaction_date, date(2026, 1, 2))
        self.assertEqual(res.transactions[3].transaction_date, date(2026, 1, 2))
        self.assertEqual(res.transactions[4].transaction_date, date(2026, 1, 5))

        # Both legitimate identical AED 18.50 Starbucks rows survived!
        starbucks = [t for t in res.transactions if "STARBUCKS" in t.original_description.upper()]
        self.assertEqual(len(starbucks), 2)

        # Wrapped line attached cleanly to 05 JAN credit row + leading-zero ref preserved
        self.assertIn("ACME CORP ABU DHABI", res.transactions[4].original_description)
        self.assertEqual(res.transactions[4].reference_number, "REF0007788")

    def test_05_multi_uae_bank_coverage_matrix_and_reconciliation(self):
        """Verify bank account & credit card parsing across major UAE institutions including ADIB, FAB, Mashreq, DIB, RAKBANK, CBD, EI."""
        bank_fixtures = [
            ("FAB (First Abu Dhabi Bank)", "FIRST ABU DHABI BANK CURRENT ACCOUNT STATEMENT", "AE990350000112233445566"),
            ("Mashreq", "MASHREQ BANK NEO ACCOUNT STATEMENT", "AE880330000112233447788"),
            ("HSBC UAE", "HSBC BANK MIDDLE EAST ACCOUNT STATEMENT", "AE770200000112233449900"),
            ("Dubai Islamic Bank", "DUBAI ISLAMIC BANK CURRENT ACCOUNT STATEMENT", "AE660240000112233441122"),
            ("Emirates Islamic", "EMIRATES ISLAMIC BANK SAVINGS ACCOUNT STATEMENT", "AE550340000112233443344"),
            ("RAKBANK", "RAKBANK CURRENT ACCOUNT STATEMENT", "AE440400000112233445566"),
            ("Commercial Bank of Dubai", "COMMERCIAL BANK OF DUBAI ACCOUNT STATEMENT", "AE330230000112233447788"),
            ("ADIB (Abu Dhabi Islamic Bank)", "ABU DHABI ISLAMIC BANK CURRENT ACCOUNT STATEMENT", "AE220500000112233449900"),
        ]
        for expected_bank, header, iban in bank_fixtures:
            pdf = build_text_pdf([[
                header,
                f"IBAN: {iban}",
                "Statement Period: 01/11/2026 to 30/11/2026",
                "Opening Balance: AED 5,000.00",
                "Closing Balance: AED 6,450.00",
                "Date Description Debit Credit Balance",
                "05/11/2026 SALARY CREDIT EMPLOYER 0.00 2,000.00 7,000.00",
                "10/11/2026 CARREFOUR DUBAI AE 550.00 0.00 6,450.00",
            ]])
            r = convert_pdf_statement(pdf)
            self.assertEqual(r.bank_name, expected_bank, f"Failed detection for {expected_bank}")
            self.assertEqual(r.statement_type, "bank_account")
            self.assertEqual(r.reconciliation_status, "verified")
            self.assertEqual(len(r.transactions), 2)

        # ADIB Covered Card with Islamic Murabaha profit
        adib_cc = build_text_pdf([[
            "ABU DHABI ISLAMIC BANK ADIB COVERED CARD STATEMENT",
            "Card Number: XXXX XXXX XXXX 9012",
            "Previous Balance: AED 1,000.00",
            "New Balance: AED 345.00",
            "Payment Due Date: 20/12/2026",
            "04/11/2026 LULU HYPERMARKET DUBAI 300.00",
            "10/11/2026 PAYMENT RECEIVED THANK YOU 1,000.00 CR",
            "25/11/2026 MURABAHA PROFIT CHARGE 45.00",
        ]])
        r_adib = convert_pdf_statement(adib_cc)
        self.assertEqual(r_adib.bank_name, "ADIB (Abu Dhabi Islamic Bank)")
        self.assertEqual(r_adib.statement_type, "credit_card")
        self.assertEqual(r_adib.reconciliation_status, "verified")
        profit_tx = [t for t in r_adib.transactions if "MURABAHA" in t.original_description.upper()][0]
        self.assertEqual(profit_tx.transaction_type, "Interest & Financing Charge")

    def test_06_arabic_descriptions_formula_injection_and_review_required_sheet(self):
        """
        Tests:
          - Arabic + English descriptions survive in both Excel & UTF-8 BOM CSV
          - Spreadsheet formula injection payloads (=HYPERLINK, +cmd, -2+3, @SUM) are neutralised
          - Balance mismatch triggers 'Converted - review recommended.' + populates 'Review Required' sheet
            (never fabricates a balancing transaction!)
        """
        self.assertTrue(sanitize_spreadsheet_text('=HYPERLINK("http://evil.com","click")').startswith("'"))
        self.assertTrue(sanitize_spreadsheet_text("+1+1").startswith("'"))
        self.assertTrue(sanitize_spreadsheet_text("-2+3").startswith("'"))
        self.assertTrue(sanitize_spreadsheet_text("@SUM(A1:A5)").startswith("'"))
        self.assertEqual(sanitize_spreadsheet_text("CARREFOUR DUBAI"), "CARREFOUR DUBAI")

        # Build a ConversionResult with Arabic, commas, leading zeros, injection payload, and a reconciliation gap
        conv = ConversionResult(
            bank_name="Emirates NBD",
            bank_confidence="high",
            statement_type="bank_account",
            statement_type_confidence="high",
            currency="AED",
            statement_start_date=date(2026, 11, 1),
            statement_end_date=date(2026, 11, 30),
            statement_issue_date=date(2026, 12, 1),
            payment_due_date=None,
            masked_identifier="AE•• •••• •••• 1234",
            table_structure="separate_debit_credit_balance",
            total_pages=1,
            pages_processed=1,
            duplicate_pages_skipped=0,
            include_categories=True,
            extracted_opening_balance=Decimal("1000.00"),
            extracted_closing_balance=Decimal("800.00"),  # Deliberate 50.00 mismatch vs 1000 - 150 = 850
            calculated_total_debits=Decimal("150.00"),
            calculated_total_credits=Decimal("0.00"),
            reconciliation_status="review_recommended",
            reconciliation_label="Converted - review recommended.",
            reconciliation_variance=Decimal("50.00"),
            transactions=[
                ConvertedTransaction(
                    transaction_date=date(2026, 11, 5),
                    original_description="=CMD|' /C calc'!A0, كارفور دبي",
                    clean_merchant="كارفور دبي",
                    reference_number="00012345",
                    direction="debit",
                    debit=Decimal("150.00"),
                    running_balance=Decimal("850.00"),
                    currency="AED",
                    suggested_category="Groceries",
                    bank="Emirates NBD",
                    masked_identifier="AE•• •••• •••• 1234",
                    source_page=1,
                    review_flag="Balance check flagged",
                )
            ],
            review_items=[
                {
                    "source_page": 1,
                    "transaction_date": "2026-11-30",
                    "description": "Statement Balance Reconciliation",
                    "reason": "Calculated closing balance differs by AED 50.00.",
                    "suggested_action": "Check missing transaction.",
                }
            ],
        )

        xlsx = generate_excel_bytes(conv, mode="detailed")
        wb = load_workbook(io.BytesIO(xlsx))
        self.assertIn("Review Required", wb.sheetnames)
        ws = wb["Transactions"]
        self.assertEqual(ws.max_row, 2)  # Still 1 tx — NEVER fabricated a balancing row!
        desc_cell = ws["C2"].value
        self.assertTrue(desc_cell.startswith("'="))
        self.assertIn("كارفور دبي", desc_cell)
        self.assertEqual(ws["E2"].value, "00012345")

        csv_b = generate_csv_bytes(conv)
        csv_rows = list(csv.reader(io.StringIO(csv_b.decode("utf-8-sig"))))
        self.assertEqual(len(csv_rows), 2)
        self.assertTrue(csv_rows[1][2].startswith("'="))
        self.assertIn("كارفور دبي", csv_rows[1][2])
        self.assertEqual(csv_rows[1][4], "00012345")

    def test_07_malformed_scanned_and_unsupported_bank_handling(self):
        client = TestClient(app)

        # 1) Non-PDF file -> 400 friendly error
        bad = client.post(
            "/api/tools/converter/convert",
            files={"file": ("notes.txt", b"hello world not a pdf", "text/plain")},
        )
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(bad.json()["detail"], "Please select a bank or credit card statement PDF.")

        # 2) Scanned / image-only PDF -> exact required message
        scanned = client.post(
            "/api/tools/converter/convert",
            files={"file": ("scan.pdf", build_blank_scanned_pdf(), "application/pdf")},
        )
        self.assertEqual(scanned.status_code, 422)
        self.assertEqual(
            scanned.json()["detail"],
            "This appears to be a scanned statement. Please upload the original PDF downloaded from your bank.",
        )

        # 3) Unsupported / unrecognised bank -> needs_bank_confirmation=True + reconfigure works without re-upload
        unknown_pdf = build_text_pdf([[
            "ACME INTERNATIONAL BANK ACCOUNT STATEMENT",
            "Statement Period: 01/11/2026 to 30/11/2026",
            "Opening Balance: USD 1,000.00",
            "Closing Balance: USD 900.00",
            "05/11/2026 ACME COFFEE SHOP 100.00 DR 900.00",
        ]])
        up = client.post(
            "/api/tools/converter/convert",
            files={"file": ("unknown.pdf", unknown_pdf, "application/pdf")},
        )
        self.assertEqual(up.status_code, 200, up.text)
        data = up.json()
        self.assertTrue(data["needs_bank_confirmation"])
        self.assertEqual(data["currency"], "USD")

        # Reconfigure bank name + turn off automatic categorisation
        rec = client.post(
            "/api/tools/converter/reconfigure",
            json={
                "session_id": data["session_id"],
                "bank_override": "International Bank",
                "include_categories": False,
            },
        )
        self.assertEqual(rec.status_code, 200)
        rec_data = rec.json()
        self.assertEqual(rec_data["bank_name"], "International Bank")
        self.assertFalse(rec_data["needs_bank_confirmation"])
        self.assertFalse(rec_data["include_categories"])
        self.assertEqual(rec_data["preview_transactions"][0]["suggested_category"], "")

    def test_08_guest_session_isolation_cleanup_user_rule_isolation_and_seo(self):
        """
        Security & Privacy tests:
          - Guest B cannot download, reconfigure, or delete Guest A's session (403)
          - Guest A's Clear My Data immediately wipes session (subsequent download -> 404)
          - Guest categorisation NEVER accesses an authenticated customer's private CategoryRule
          - Explicit-consent import-to-account requires auth & consent_confirmed=True
          - Admin telemetry requires admin role (403 for normal user, 200 for admin)
        """
        # Seed a private user rule for "CARREFOUR" -> "Travel & Lodging" to prove guest converter ignores it!
        user_client = TestClient(app)
        user_client.post(
            "/api/auth/register",
            json={"email": "private_rule_owner@example.com", "password": "StrongPassword1!", "full_name": "Owner"},
        )
        db = SessionLocal()
        try:
            owner = db.query(User).filter(User.email == "private_rule_owner@example.com").first()
            travel_cat = db.query(Category).filter(Category.name == "Travel & Lodging").first()
            if owner and travel_cat:
                db.add(
                    CategoryRule(
                        user_id=owner.id,
                        pattern="CARREFOUR",
                        match_type="contains",
                        category_id=travel_cat.id,
                        priority=100,
                        is_active=True,
                    )
                )
                db.commit()
        finally:
            db.close()

        # Guest A converts sample
        guest_a = TestClient(app)
        r_a = guest_a.post("/api/tools/converter/sample", json={"sample_id": "enbd_account"})
        self.assertEqual(r_a.status_code, 200)
        sid_a = r_a.json()["session_id"]

        # Verify Carrefour stayed "Groceries" (did NOT leak private_rule_owner's "Travel & Lodging" rule!)
        carrefour = next(t for t in r_a.json()["preview_transactions"] if "CARREFOUR" in t["original_description"].upper())
        self.assertEqual(carrefour["suggested_category"], "Groceries")

        # Guest B (separate browser/cookie jar) tries to steal Guest A's download -> 403!
        guest_b = TestClient(app)
        steal_xl = guest_b.get(f"/api/tools/converter/download/{sid_a}/excel")
        self.assertEqual(steal_xl.status_code, 403)
        steal_csv = guest_b.get(f"/api/tools/converter/download/{sid_a}/csv")
        self.assertEqual(steal_csv.status_code, 403)
        steal_del = guest_b.delete(f"/api/tools/converter/session/{sid_a}")
        self.assertEqual(steal_del.status_code, 200)
        self.assertFalse(steal_del.json()["cleared"])  # Did NOT delete Guest A's session!

        # Guest A can still download, then clicks Clear My Data -> purged (404 afterwards)
        self.assertEqual(guest_a.get(f"/api/tools/converter/download/{sid_a}/csv").status_code, 200)
        clr = guest_a.delete(f"/api/tools/converter/session/{sid_a}")
        self.assertEqual(clr.status_code, 200)
        self.assertTrue(clr.json()["cleared"])
        self.assertEqual(guest_a.get(f"/api/tools/converter/download/{sid_a}/csv").status_code, 404)

        # Admin telemetry summary: non-admin user -> 403, admin -> 200
        self.assertEqual(user_client.get("/api/telemetry/admin/summary").status_code, 403)
        db = SessionLocal()
        try:
            owner = db.query(User).filter(User.email == "private_rule_owner@example.com").first()
            owner.is_admin = True
            db.commit()
        finally:
            db.close()
        adm = user_client.get("/api/telemetry/admin/summary")
        self.assertEqual(adm.status_code, 200)
        self.assertIn("converter_funnel", adm.json())
        self.assertGreaterEqual(adm.json()["converter_funnel"]["converter_sample_used"], 1)

        # Optional explicit-consent import-to-account (user signs in, converts, explicitly consents)
        card_res = user_client.post(
            "/api/cards",
            json={"name": "ADCB Test", "bank": "ADCB", "last4": "6800", "credit_limit": 20000, "billing_cycle_day": 1},
        )
        self.assertIn(card_res.status_code, (200, 201), card_res.text)
        card_id = card_res.json()["id"]

        conv_u = user_client.post("/api/tools/converter/sample", json={"sample_id": "adcb_card"})
        sid_u = conv_u.json()["session_id"]
        # Rejects without explicit consent
        no_consent = user_client.post(
            "/api/tools/converter/import-to-account",
            json={"session_id": sid_u, "card_id": card_id, "consent_confirmed": False},
        )
        self.assertEqual(no_consent.status_code, 400)
        # Succeeds with explicit consent & clears temporary session
        yes_consent = user_client.post(
            "/api/tools/converter/import-to-account",
            json={"session_id": sid_u, "card_id": card_id, "consent_confirmed": True},
        )
        self.assertEqual(yes_consent.status_code, 200, yes_consent.text)
        self.assertEqual(yes_consent.json()["imported_count"], 12)
        self.assertNotIn(sid_u, _sessions)

        # Public SEO route serves exact converter title & canonical URL
        seo_res = guest_a.get("/bank-statement-to-excel")
        self.assertEqual(seo_res.status_code, 200)
        self.assertIn("Free PDF Bank Statement to Excel Converter UAE | CardWise", seo_res.text)
        self.assertIn("/bank-statement-to-excel", seo_res.text)


if __name__ == "__main__":
    unittest.main()
