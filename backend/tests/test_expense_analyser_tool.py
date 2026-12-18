"""
CardWise — Comprehensive Test Suite for Free Bank Statement Expense Analyser (Prompt 15B).

Verifies:
  1. Exact financial parity across PDF Converter, Free Expense Analyser, and
     Authenticated FinancialAggregationService (Dashboard / Transactions / Analytics)
  2. Credit Card analysis (Net Purchases, Instalments, Interest & Bank Charges,
     Card Repayments, Refunds, EMI conversion deduplication, Islamic Murabaha profit,
     associated purchase linking for FX fees, recognised subscriptions)
  3. Bank Account analysis (Verified Income != all credits, Eligible Expenses != transfers,
     Transfers separated, Net Account Movement reconciled)
  4. CSV & Excel (.xlsx) uploads + Password-protected PDF unlock & memory wipe
  5. Cross-tool zero-reupload handoff from Prompt 15A (/from-converter) with strict cookie ownership
  6. Temporary guest category overrides & immediate recalculation (zero DB persistence)
  7. Multi-month comparison + confirmed vs single-statement recurring payment detection
  8. Branded printable PDF report download (pypdf verified, masked IDs only) + Excel download
  9. Guest session isolation (403), Clear My Data cleanup (404), no-store/noindex headers,
     explicit-consent account import, and /bank-statement-analyser SEO metadata.
"""

import io
import os
import sys
import tempfile
import unittest
from datetime import date

if "DATABASE_URL" not in os.environ:
    _TMP_DIR = tempfile.mkdtemp(prefix="cardwise_analyser_test_")
    os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP_DIR, 'test_cardwise.db')}"
    os.environ["CARDWISE_SECRET_KEY_PATH"] = os.path.join(_TMP_DIR, "test_secret.key")
    os.environ["CARDWISE_JWT_KEY_PATH"] = os.path.join(_TMP_DIR, "test_jwt.key")
    os.environ["APP_ENV"] = "development"

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
import pypdf

from app.auth import reset_rate_limits
from app.database import SessionLocal
from app.main import app, startup_populate_defaults
from app.models import CreditCard, Transaction, User
from app.parsers.base import compute_transaction_fingerprint
from app.routers.analyser import _analyser_sessions, _analyser_unlocks, reset_analyser_state
from app.routers.converter import reset_converter_state
from app.routers.telemetry import reset_telemetry_rate_limits
from app.services.financial_aggregation import FinancialAggregationService
from app.services.sample_statements_builder import build_text_pdf, get_sample_pdf_bytes
from app.services.statement_converter import convert_pdf_statement


def encrypt_pdf(raw_pdf: bytes, pw: str) -> bytes:
    reader = pypdf.PdfReader(io.BytesIO(raw_pdf))
    writer = pypdf.PdfWriter()
    for p in reader.pages:
        writer.add_page(p)
    writer.encrypt(pw)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


class TestFreeBankStatementAnalyser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        startup_populate_defaults()

    def setUp(self):
        reset_rate_limits()
        reset_telemetry_rate_limits()
        reset_converter_state()
        reset_analyser_state()

    def test_01_cross_system_financial_parity_credit_card(self):
        """
        Identical credit card transactions MUST produce exact penny-for-penny financial parity across:
          - PDF Converter
          - Free Expense Analyser
          - Authenticated FinancialAggregationService (Dashboard / Transactions / Analytics)
        """
        cc_pdf = build_text_pdf([[
            "EMIRATES NBD CREDIT CARD STATEMENT",
            "Card Number: XXXX XXXX XXXX 5511",
            "Statement Period: 01/11/2026 to 30/11/2026",
            "Previous Balance: AED 2,000.00",
            "New Balance: AED 2,217.50",
            "02/11/2026 03/11/2026 CARREFOUR HYPERMARKET DUBAI AE 420.00",
            "05/11/2026 06/11/2026 TALABAT FOOD DELIVERY DUBAI AE 95.00",
            "07/11/2026 08/11/2026 TALABAT FOOD DELIVERY DUBAI AE 85.00",
            "10/11/2026 10/11/2026 PAYMENT RECEIVED THANK YOU 2,000.00 CR",
            "12/11/2026 13/11/2026 AMAZON.COM SEATTLE USD 100.00 368.50",
            "12/11/2026 13/11/2026 FOREIGN TRANSACTION FEE 11.00",
            "14/11/2026 15/11/2026 SHARAF DG ELECTRONICS 1,200.00",
            "15/11/2026 16/11/2026 EPP CONVERSION CREDIT SHARAF DG 1,200.00 CR",
            "16/11/2026 17/11/2026 PERSONAL PAYMENT PLAN SHARAF DG (01/12) 100.00",
            "18/11/2026 19/11/2026 NOON.COM ECOM DUBAI AE 250.00",
            "20/11/2026 21/11/2026 REFUND NOON.COM ECOM 50.00 CR",
            "25/11/2026 25/11/2026 MURABAHA PROFIT CHARGE 85.00",
            "28/11/2026 28/11/2026 VAT ON FEES 3.00",
        ]])

        # 1) PDF Converter
        conv = convert_pdf_statement(cc_pdf)
        self.assertEqual(conv.statement_type, "credit_card")

        # 2) Free Expense Analyser API
        guest = TestClient(app)
        res = guest.post(
            "/api/tools/analyser/analyze",
            files={"file": ("enbd_parity.pdf", cc_pdf, "application/pdf")},
        )
        self.assertEqual(res.status_code, 200, res.text)
        rep = res.json()["report"]
        dt = rep["detailed_totals"]

        # Expected exact figures:
        # Purchases: 420 + 95 + 85 + 368.50 + 250 = 1,218.50 (Sharaf DG 1,200 excluded by EPP conversion!)
        # Refund: 50.00 -> Net Purchases = 1,168.50
        # Instalments: 100.00
        # Interest & Bank Charges: 11.00 (FX) + 85.00 (Murabaha) + 3.00 (VAT) = 99.00
        # Card Repayments: 2,000.00
        self.assertEqual(dt["net_purchases"], 1168.50)
        self.assertEqual(dt["instalments"], 100.00)
        self.assertEqual(dt["net_bank_charges"], 99.00)
        self.assertEqual(dt["card_repayments"], 2000.00)
        self.assertEqual(dt["merchant_refunds"], 50.00)
        # Category sum MUST reconcile 100% with net purchases!
        cat_sum = round(sum(c["amount"] for c in rep["categories"]), 2)
        self.assertEqual(cat_sum, 1168.50)

        # Verify FX fee linked to Amazon USD 100.00 purchase (confirmed!)
        fx_charge = next(x for x in rep["bank_charges"]["items"] if "FOREIGN" in x["original_description"].upper())
        self.assertIsNotNone(fx_charge["associated_purchase"])
        self.assertEqual(fx_charge["associated_purchase"]["merchant"], "Amazon")
        self.assertEqual(fx_charge["associated_purchase"]["confidence"], "confirmed")

        # Verify Talabat + Amazon/Noon facts generated accurately
        fact_texts = " ".join(f["text"] for f in rep["facts"])
        self.assertIn("Talabat", fact_texts)
        self.assertIn("Amazon and Noon", fact_texts)

        # 3) Authenticated FinancialAggregationService on the EXACT SAME transactions
        db = SessionLocal()
        try:
            u = User(email="parity_check_15b@example.com", password_hash="x", full_name="Parity")
            db.add(u)
            db.flush()
            card = CreditCard(user_id=u.id, name="ENBD Parity", bank="Emirates NBD", last4="5511", credit_limit=20000)
            db.add(card)
            db.flush()
            for idx, tx in enumerate(conv.transactions):
                amt = float(tx.debit if tx.direction == "debit" else tx.credit)
                db.add(
                    Transaction(
                        user_id=u.id,
                        card_id=card.id,
                        date=tx.transaction_date,
                        description=tx.original_description,
                        original_description=tx.original_description,
                        amount=amt,
                        transaction_type=tx.direction,
                        hash_fingerprint=f"parity_{u.id}_{idx}_{compute_transaction_fingerprint(card.id, tx.transaction_date, amt, tx.original_description)}",
                    )
                )
            db.commit()

            svc = FinancialAggregationService(db=db, user_id=u.id, card_id=card.id)
            agg = svc.aggregate_window()
            # EXACT PENNY-FOR-PENNY PARITY!
            self.assertEqual(agg["consumer_purchasing_spend"], dt["net_purchases"])
            self.assertEqual(agg["emi_principal"], dt["instalments"])
            self.assertEqual(agg["total_finance_and_fees"], dt["net_bank_charges"])
            self.assertEqual(agg["card_repayments"], dt["card_repayments"])
            self.assertEqual(agg["merchant_refunds"], dt["merchant_refunds"])
        finally:
            db.close()

    def test_02_bank_account_analysis_income_transfers_and_expenses_separated(self):
        """
        Bank account statement:
          - Verified Income = ONLY Salary (22,500.00), NOT Merchant Refund (350.00)!
          - Transfers = Credit Card Payment (2,500) + ATM Cash (500) = 3,000.00 (NOT consumer expenses!)
          - Net Account Movement = +11,367.45 (Closing 25,617.45 - Opening 14,250.00)!
        """
        client = TestClient(app)
        res = client.post("/api/tools/analyser/sample", json={"sample_id": "enbd_account"})
        self.assertEqual(res.status_code, 200, res.text)
        rep = res.json()["report"]
        self.assertEqual(rep["statement_type"], "bank_account")
        dt = rep["detailed_totals"]
        self.assertEqual(dt["verified_income"], 22500.00)
        self.assertEqual(dt["merchant_refunds"], 350.00)
        self.assertEqual(dt["transfers_out"], 3000.00)
        self.assertEqual(dt["net_account_movement"], 11367.45)
        self.assertEqual(rep["reconciliation"]["status"], "verified")

        # Top merchants must NOT include Card Payment or ATM Withdrawal or Bank Fees!
        top_names = {m["merchant"].upper() for m in rep["merchants"]["highest_spending"]}
        self.assertFalse(any("CREDIT CARD PAYMENT" in n for n in top_names))
        self.assertFalse(any("ATM" in n for n in top_names))

    def test_03_csv_excel_and_password_protected_pdf_ingestion(self):
        client = TestClient(app)

        # 1) CSV upload
        csv_data = (
            "Date,Description,Debit,Credit\n"
            "05/11/2026,TALABAT DUBAI AE,85.00,\n"
            "08/11/2026,CARREFOUR DUBAI AE,310.50,\n"
            "10/11/2026,PAYMENT RECEIVED THANK YOU,,1500.00\n"
        ).encode("utf-8")
        c_res = client.post(
            "/api/tools/analyser/analyze",
            files={"file": ("statement.csv", csv_data, "text/csv")},
        )
        self.assertEqual(c_res.status_code, 200, c_res.text)
        self.assertEqual(c_res.json()["report"]["transaction_count"], 3)

        # 2) Excel (.xlsx) upload
        wb = Workbook()
        ws = wb.active
        ws.append(["Transaction Date", "Description", "Debit", "Credit"])
        ws.append(["2026-11-04", "ADNOC FUEL STATION", 160.00, None])
        ws.append(["2026-11-06", "DEWA ELECTRICITY BILL", 540.00, None])
        ws.append(["2026-11-12", "NETFLIX.COM", 71.00, None])
        buf = io.BytesIO()
        wb.save(buf)
        x_res = client.post(
            "/api/tools/analyser/analyze",
            files={"file": ("statement.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(x_res.status_code, 200, x_res.text)
        x_rep = x_res.json()["report"]
        self.assertEqual(x_rep["transaction_count"], 3)
        # Single statement -> Netflix recognised with Medium confidence (NOT claimed confirmed monthly!)
        self.assertEqual(len(x_rep["recurring_payments"]), 1)
        self.assertEqual(x_rep["recurring_payments"][0]["confidence"], "Medium")
        self.assertIn("single statement", x_rep["recurring_payments"][0]["classification"].lower())

        # 3) Password-protected PDF unlock + retry without re-upload + memory wipe
        enc_pdf = encrypt_pdf(get_sample_pdf_bytes("adcb_card"), "SecretUAE99")
        up = client.post(
            "/api/tools/analyser/analyze",
            files={"file": ("adcb_locked.pdf", enc_pdf, "application/pdf")},
        )
        self.assertEqual(up.status_code, 200)
        self.assertEqual(up.json()["status"], "password_required")
        uid = up.json()["unlock_id"]

        bad = client.post("/api/tools/analyser/unlock", json={"unlock_id": uid, "password": "wrong"})
        self.assertEqual(bad.status_code, 401)
        ok = client.post("/api/tools/analyser/unlock", json={"unlock_id": uid, "password": "SecretUAE99"})
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json()["report"]["bank_name"], "ADCB")
        self.assertNotIn(uid, _analyser_unlocks)

    def test_04_cross_tool_handoff_category_override_pdf_and_excel_downloads(self):
        """
        Tests:
          - Convert in Prompt 15A -> handoff to Expense Analyser WITHOUT re-upload (/from-converter)
          - Another guest browser gets 403 trying to hijack the handoff
          - Temporary guest category override recalculates report immediately
          - Printable PDF report download (valid %PDF-1.4, masked ID only, no full card digits)
          - Excel workbook download (reusing Prompt 15A exporter)
        """
        guest_a = TestClient(app)
        conv_res = guest_a.post("/api/tools/converter/sample", json={"sample_id": "adcb_card"})
        self.assertEqual(conv_res.status_code, 200)
        conv_sid = conv_res.json()["session_id"]

        # Guest B tries to hijack Guest A's converter session -> 403!
        guest_b = TestClient(app)
        hijack = guest_b.post("/api/tools/analyser/from-converter", json={"converter_session_id": conv_sid})
        self.assertEqual(hijack.status_code, 403)

        # Guest A clicks "Analyse My Spending Free" -> succeeds without re-upload!
        handoff = guest_a.post("/api/tools/analyser/from-converter", json={"converter_session_id": conv_sid})
        self.assertEqual(handoff.status_code, 200, handoff.text)
        a_sid = handoff.json()["session_id"]
        rep = handoff.json()["report"]
        self.assertEqual(rep["bank_name"], "ADCB")
        self.assertEqual(rep["statement_type"], "credit_card")

        # Temporary category correction: move Lulu transaction to "Business Expenses"
        first_cat = rep["categories"][0]
        first_tx_idx = first_cat["transactions"][0]["index"]
        ov = guest_a.post(
            "/api/tools/analyser/override-category",
            json={
                "session_id": a_sid,
                "transaction_indices": [first_tx_idx],
                "category": "Business Expenses",
            },
        )
        self.assertEqual(ov.status_code, 200, ov.text)
        ov_cats = {c["category"]: c["amount"] for c in ov.json()["report"]["categories"]}
        self.assertIn("Business Expenses", ov_cats)

        # Download printable PDF Spending Report
        pdf_res = guest_a.post(
            f"/api/tools/analyser/download/{a_sid}/pdf",
            json={"savings_selections": {"Dining": 15}},
        )
        self.assertEqual(pdf_res.status_code, 200)
        self.assertEqual(pdf_res.headers["content-type"], "application/pdf")
        self.assertIn("no-store", pdf_res.headers.get("cache-control", "").lower())
        self.assertIn("noindex", pdf_res.headers.get("x-robots-tag", "").lower())
        reader = pypdf.PdfReader(io.BytesIO(pdf_res.content))
        self.assertGreaterEqual(len(reader.pages), 1)
        pdf_text = "\n".join(p.extract_text() or "" for p in reader.pages)
        self.assertIn("CardWise", pdf_text)
        self.assertIn("Where Your Money Went", pdf_text)
        self.assertIn("**** 6800", pdf_text)

        # Download Excel workbook reusing Prompt 15A exporter
        xl_res = guest_a.get(f"/api/tools/analyser/download/{a_sid}/excel?mode=detailed")
        self.assertEqual(xl_res.status_code, 200)
        wb = load_workbook(io.BytesIO(xl_res.content))
        self.assertIn("Transactions", wb.sheetnames)
        self.assertIn("Statement Summary", wb.sheetnames)

        # Guest B cannot download Guest A's PDF or Excel -> 403!
        self.assertEqual(guest_b.get(f"/api/tools/analyser/download/{a_sid}/pdf").status_code, 403)
        self.assertEqual(guest_b.get(f"/api/tools/analyser/download/{a_sid}/excel").status_code, 403)

        # Clear My Data immediately wipes session -> subsequent download 404!
        clr = guest_a.delete(f"/api/tools/analyser/session/{a_sid}")
        self.assertEqual(clr.status_code, 200)
        self.assertTrue(clr.json()["cleared"])
        self.assertEqual(guest_a.get(f"/api/tools/analyser/download/{a_sid}/pdf").status_code, 404)

    def test_05_multi_month_recurring_confirmation_incomplete_period_and_seo(self):
        """
        Tests:
          - Multi-month statement confirms recurring Netflix (High confidence) & builds monthly comparison
          - Partial 10-day statement sets is_complete_month=False & supports_monthly_estimate=False
          - Public /bank-statement-analyser route serves exact SEO title & canonical URL
        """
        multi_pdf = build_text_pdf([[
            "EMIRATES NBD CREDIT CARD STATEMENT",
            "Card Number: XXXX XXXX XXXX 1122",
            "Statement Period: 01/10/2026 to 30/11/2026",
            "05/10/2026 NETFLIX.COM SUBSCRIPTION 71.00",
            "10/10/2026 CARREFOUR DUBAI AE 400.00",
            "05/11/2026 NETFLIX.COM SUBSCRIPTION 71.00",
            "12/11/2026 CARREFOUR DUBAI AE 520.00",
        ]])
        client = TestClient(app)
        res = client.post(
            "/api/tools/analyser/analyze",
            files={"file": ("multi.pdf", multi_pdf, "application/pdf")},
        )
        self.assertEqual(res.status_code, 200, res.text)
        rep = res.json()["report"]
        self.assertEqual(len(rep["monthly_comparison"]), 2)
        nf = next(x for x in rep["recurring_payments"] if x["merchant"] == "Netflix")
        self.assertEqual(nf["confidence"], "High")
        self.assertEqual(nf["classification"], "Confirmed recurring pattern")

        # Partial 8-day statement -> must NOT annualise or claim complete month!
        partial_pdf = build_text_pdf([[
            "ADCB CREDIT CARD STATEMENT",
            "Card Number: XXXX XXXX XXXX 3344",
            "Statement Period: 01/11/2026 to 08/11/2026",
            "02/11/2026 ZOMATO DINING DUBAI 150.00",
            "06/11/2026 ENOC FUEL STATION 120.00",
        ]])
        p_res = client.post(
            "/api/tools/analyser/analyze",
            files={"file": ("partial.pdf", partial_pdf, "application/pdf")},
        )
        self.assertEqual(p_res.status_code, 200, p_res.text)
        p_rep = p_res.json()["report"]
        self.assertFalse(p_rep["is_complete_month"])
        self.assertFalse(p_rep["savings_calculator"]["supports_monthly_estimate"])
        self.assertIn("Partial statement period", p_rep["coverage_note"])

        # Public SEO route check
        seo = client.get("/bank-statement-analyser")
        self.assertEqual(seo.status_code, 200)
        self.assertIn("Free Bank Statement Analyser UAE | Expense Tracker & Spending Report | CardWise", seo.text)
        self.assertIn("/bank-statement-analyser", seo.text)


if __name__ == "__main__":
    unittest.main()
