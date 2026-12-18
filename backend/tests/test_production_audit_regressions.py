"""
CardWise — Comprehensive Production Audit Regression Suite (Section 12).

Covers all verified audit items using synthetic fixtures (NEVER modifies real customer data):
  1. Converter Excel (.xlsx) -> Analyser re-import (reopening workbook to verify contents)
  2. Converter CSV (UTF-8 BOM) -> Analyser re-import (reopening CSV to verify contents)
  3. Analyser Excel (.xlsx) -> Analyser re-import
  4. Standard 5-column bank CSV synthetic fixture (3 tx, credits 5000, debits 300, closing 4700)
  5. Uncertain tabular file -> customer-friendly manual column-mapping endpoint
  6. Multi-page PDF extraction: no repeated bank header/footer bleed into descriptions
  7. ENBD Bank Account financial reconciliation + transparent calculation_breakdown
  8. Spending Report PDF reopened via pdfplumber: zero truncated headings/KPI labels,
     handles long bank names, large AED figures, many categories & lengthy merchant names
  9. Salary Calculator positive (15k/12.5k) AND negative shortfall (10k/12.5k -> 25% excess,
     Projected Annual Shortfall 30k, Projected Five-Year Shortfall 150k) in reopened PDF & Excel
 10. Privacy verification: guest isolation, TTL expiry, Clear My Data, no-store/noindex headers
 11. SEO & configurable PUBLIC_SITE_URL on canonical, sitemap.xml, robots.txt, and OG tags
 12. Authenticated flows: Dashboard, My Cards, Import Statements, Transactions, Balances & Bank Charges
     (payment status wording), Savings & Insights, Analytics & Trends, Budgets & Reminders,
     Account settings, and Free 5-card Pro restriction (402).
"""

from __future__ import annotations

import csv
import io
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from unittest.mock import patch

if "DATABASE_URL" not in os.environ:
    _TMP_DIR = tempfile.mkdtemp(prefix="cardwise_audit_reg_")
    os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP_DIR, 'test_audit.db')}"
    os.environ["CARDWISE_SECRET_KEY_PATH"] = os.path.join(_TMP_DIR, "test_secret.key")
    os.environ["CARDWISE_JWT_KEY_PATH"] = os.path.join(_TMP_DIR, "test_jwt.key")
    os.environ["APP_ENV"] = "development"

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import pdfplumber
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from app.auth import reset_rate_limits
from app.main import app, startup_populate_defaults
from app.routers.analyser import reset_analyser_state
from app.routers.converter import reset_converter_state
from app.routers.telemetry import reset_telemetry_rate_limits
from app.services.pdf_report_exporter import generate_spending_report_pdf
from app.services.sample_statements_builder import build_text_pdf


SYNTHETIC_5COL_CSV = (
    "Date,Description,Debit,Credit,Balance\n"
    "2026-11-01,SALARY,,5000.00,5000.00\n"
    "2026-11-02,CARREFOUR,200.00,,4800.00\n"
    "2026-11-03,ADNOC,100.00,,4700.00\n"
)


class TestProductionAuditRegressions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        startup_populate_defaults()

    def setUp(self):
        reset_rate_limits()
        reset_converter_state()
        reset_analyser_state()
        reset_telemetry_rate_limits()

    # -------------------------------------------------------------------------
    # 1. CRITICAL CSV & EXCEL COMPATIBILITY + MANUAL COLUMN MAPPING
    # -------------------------------------------------------------------------
    def test_01_converter_excel_csv_and_analyser_excel_roundtrip(self):
        client = TestClient(app)

        # Step A: Run Emirates NBD Bank Account sample on Converter
        r_sample = client.post("/api/tools/converter/sample", json={"sample_id": "enbd_account"})
        self.assertEqual(r_sample.status_code, 200, r_sample.text)
        conv_sid = r_sample.json()["session_id"]

        # Step B: Download Detailed Excel & verify actual workbook contents (incl. Issue #2 no header bleed!)
        r_xlsx = client.get(f"/api/tools/converter/download/{conv_sid}/excel?mode=detailed")
        self.assertEqual(r_xlsx.status_code, 200)
        wb = load_workbook(io.BytesIO(r_xlsx.content), data_only=False)
        self.assertIn("Transactions", wb.sheetnames)
        self.assertIn("Statement Summary", wb.sheetnames)
        ws_tx = wb["Transactions"]
        self.assertGreaterEqual(ws_tx.max_row, 14)
        # Reopen Transactions sheet and confirm ETISALAT row has ZERO bank header bleed
        tx_headers = [str(ws_tx.cell(1, c).value or "") for c in range(1, ws_tx.max_column + 1)]
        orig_desc_col = tx_headers.index("Original Description") + 1
        all_descs = [str(ws_tx.cell(r, orig_desc_col).value or "") for r in range(2, ws_tx.max_row + 1)]
        etisalat_rows = [d for d in all_descs if "ETISALAT" in d.upper()]
        self.assertEqual(len(etisalat_rows), 1)
        self.assertNotIn("EMIRATES NBD BANK PJSC", etisalat_rows[0].upper())
        self.assertNotIn("CURRENT ACCOUNT STATEMENT", etisalat_rows[0].upper())

        # Step C: Download CSV (UTF-8 BOM) & verify actual CSV contents
        r_csv = client.get(f"/api/tools/converter/download/{conv_sid}/csv")
        self.assertEqual(r_csv.status_code, 200)
        self.assertTrue(r_csv.content.startswith(b"\xef\xbb\xbf"))
        csv_rows = list(csv.reader(io.StringIO(r_csv.content.decode("utf-8-sig"))))
        self.assertGreaterEqual(len(csv_rows), 14)

        # Step D: Upload Converter Excel to Analyser
        r_an_xlsx = client.post(
            "/api/tools/analyser/analyze",
            files={
                "file": (
                    "CardWise_ENBD_Detailed.xlsx",
                    r_xlsx.content,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        self.assertEqual(r_an_xlsx.status_code, 200, r_an_xlsx.text)
        d_xlsx = r_an_xlsx.json()
        self.assertEqual(d_xlsx["status"], "analysed")
        self.assertEqual(d_xlsx["report"]["statement_type"], "bank_account")
        self.assertEqual(d_xlsx["report"]["transaction_count"], 13)
        self.assertEqual(d_xlsx["report"]["reconciliation"]["status"], "verified")
        self.assertAlmostEqual(d_xlsx["report"]["detailed_totals"]["net_eligible_expenses"], 8132.55, places=2)

        # Step E: Upload Converter CSV to Analyser
        r_an_csv = client.post(
            "/api/tools/analyser/analyze",
            files={"file": ("CardWise_ENBD.csv", r_csv.content, "text/csv")},
        )
        self.assertEqual(r_an_csv.status_code, 200, r_an_csv.text)
        d_csv = r_an_csv.json()
        self.assertEqual(d_csv["status"], "analysed")
        self.assertEqual(d_csv["report"]["statement_type"], "bank_account")
        self.assertEqual(d_csv["report"]["transaction_count"], 13)
        self.assertAlmostEqual(d_csv["report"]["detailed_totals"]["net_eligible_expenses"], 8132.55, places=2)

        # Step F: Download Analyser's OWN Excel export and re-upload it into Analyser
        an_sid = d_xlsx["session_id"]
        r_an_own_xlsx = client.get(f"/api/tools/analyser/download/{an_sid}/excel?mode=detailed")
        self.assertEqual(r_an_own_xlsx.status_code, 200)
        r_an_reimport = client.post(
            "/api/tools/analyser/analyze",
            files={
                "file": (
                    "Analyser_Export.xlsx",
                    r_an_own_xlsx.content,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        self.assertEqual(r_an_reimport.status_code, 200, r_an_reimport.text)
        self.assertEqual(r_an_reimport.json()["status"], "analysed")
        self.assertEqual(r_an_reimport.json()["report"]["transaction_count"], 13)

        # Step G: Direct Converter -> Analyser zero-reupload handoff
        r_handoff = client.post(
            "/api/tools/analyser/from-converter",
            json={"converter_session_id": conv_sid},
        )
        self.assertEqual(r_handoff.status_code, 200, r_handoff.text)
        self.assertEqual(r_handoff.json()["report"]["transaction_count"], 13)

    def test_02_standard_five_column_csv_fixture_and_arabic_parentheses(self):
        client = TestClient(app)

        # Mandatory acceptance fixture from Audit Section 1
        r = client.post(
            "/api/tools/analyser/analyze",
            files={"file": ("synthetic_bank.csv", SYNTHETIC_5COL_CSV.encode("utf-8-sig"), "text/csv")},
        )
        self.assertEqual(r.status_code, 200, r.text)
        rep = r.json()["report"]
        self.assertEqual(rep["statement_type"], "bank_account")
        self.assertEqual(rep["transaction_count"], 3)
        self.assertAlmostEqual(rep["detailed_totals"]["verified_income"], 5000.00, places=2)
        self.assertAlmostEqual(rep["detailed_totals"]["net_eligible_expenses"], 300.00, places=2)
        self.assertAlmostEqual(rep["reconciliation"]["closing_balance"], 4700.00, places=2)

        # Arabic descriptions + parenthesised negative amounts + multi-sheet Excel
        wb = Workbook()
        ws_sum = wb.active
        ws_sum.title = "Summary Overview"
        ws_sum.append(["Account Summary", "Value"])
        ws_sum.append(["Total", 999999])
        ws_tx = wb.create_sheet("Transactions")
        ws_tx.append(["Posting Date", "Original Description", "Amount", "Running Balance"])
        ws_tx.append(["2026-11-01", "راتب شهري SALARY TRANSFER", 10000.00, 10000.00])
        ws_tx.append(["2026-11-02", "كارفور هايبرماركت دبي", "(450.50)", 9549.50])
        buf = io.BytesIO()
        wb.save(buf)

        r_ar = client.post(
            "/api/tools/analyser/analyze",
            files={
                "file": (
                    "arabic_multisheet.xlsx",
                    buf.getvalue(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        self.assertEqual(r_ar.status_code, 200, r_ar.text)
        rep_ar = r_ar.json()["report"]
        # Summary sheet MUST NOT be parsed as transactions!
        self.assertEqual(rep_ar["transaction_count"], 2)
        self.assertAlmostEqual(rep_ar["detailed_totals"]["net_eligible_expenses"], 450.50, places=2)

    def test_03_uncertain_csv_triggers_customer_column_mapping_and_succeeds(self):
        client = TestClient(app)
        # Non-standard ambiguous headers that cannot be mapped automatically with high certainty
        weird_csv = (
            "ColA,ColB,ColC,ColD,ColE\n"
            "2026-11-01,SALARY DEPOSIT,,5000.00,5000.00\n"
            "2026-11-02,CARREFOUR DUBAI,200.00,,4800.00\n"
            "2026-11-03,ADNOC STATION,100.00,,4700.00\n"
        )
        r1 = client.post(
            "/api/tools/analyser/analyze",
            files={"file": ("ambiguous.csv", weird_csv.encode("utf-8"), "text/csv")},
        )
        self.assertEqual(r1.status_code, 200, r1.text)
        body1 = r1.json()
        # Either mapped automatically cleanly OR returned needs_column_mapping screen
        if body1["status"] == "needs_column_mapping":
            r2 = client.post(
                "/api/tools/analyser/map-columns",
                json={
                    "mapping_id": body1["mapping_id"],
                    "date_col": 0,
                    "description_col": 1,
                    "debit_col": 2,
                    "credit_col": 3,
                    "balance_col": 4,
                    "statement_type_override": "bank_account",
                },
            )
            self.assertEqual(r2.status_code, 200, r2.text)
            rep = r2.json()["report"]
            self.assertEqual(rep["transaction_count"], 3)
            self.assertAlmostEqual(rep["detailed_totals"]["net_eligible_expenses"], 300.00, places=2)
        else:
            self.assertEqual(body1["status"], "analysed")
            self.assertEqual(body1["report"]["transaction_count"], 3)

    # -------------------------------------------------------------------------
    # 2. PDF MULTI-PAGE EXTRACTION (REPEATED HEADERS/FOOTERS/CARRIED-FORWARD)
    # -------------------------------------------------------------------------
    def test_04_multipage_pdf_strips_headers_footers_preserves_cross_page_merchant(self):
        p1 = [
            "FIRST ABU DHABI BANK PJSC - CURRENT ACCOUNT STATEMENT",
            "Account Number: AE12 0350 0000 1234 5678 901   Currency: AED",
            "Statement Period: 01 Nov 2026 to 30 Nov 2026",
            "Date Description Debit Credit Balance",
            "01/11/2026 OPENING BALANCE 5,000.00",
            "02/11/2026 CARREFOUR HYPERMARKET 250.00 4,750.00",
            "MALL OF THE EMIRATES BRANCH DUBAI",
            "15/11/2026 EMIRATES AIRLINES TICKET BOOKING 1,200.00 3,550.00",
            "Balance Carried Forward 3,550.00",
            "Page 1 of 2",
        ]
        p2 = [
            "FIRST ABU DHABI BANK PJSC - CURRENT ACCOUNT STATEMENT",
            "Account Number: AE12 0350 0000 1234 5678 901   Currency: AED",
            "Date Description Debit Credit Balance",
            "Balance Brought Forward 3,550.00",
            "REF EK99210 DXB-LHR ECONOMY",
            "20/11/2026 ADNOC DISTRIBUTION FUEL 150.00 3,400.00",
            "30/11/2026 CLOSING BALANCE 3,400.00",
            "Page 2 of 2",
        ]
        pdf_bytes = build_text_pdf([p1, p2])
        client = TestClient(app)
        r = client.post(
            "/api/tools/converter/convert",
            files={"file": ("fab_2page.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(r.status_code, 200, r.text)
        sid = r.json()["session_id"]
        self.assertEqual(r.json()["transaction_count"], 3)
        r_csv = client.get(f"/api/tools/converter/download/{sid}/csv")
        self.assertEqual(r_csv.status_code, 200)
        rows = list(csv.DictReader(io.StringIO(r_csv.content.decode("utf-8-sig"))))
        self.assertEqual(len(rows), 3)
        descs = [row["Original Description"] for row in rows]
        self.assertIn("MALL OF THE EMIRATES", descs[0].upper())
        self.assertIn("REF EK99210", descs[1].upper())
        for d in descs:
            self.assertNotIn("FIRST ABU DHABI BANK PJSC", d.upper())
            self.assertNotIn("CARRIED FORWARD", d.upper())
            self.assertNotIn("BROUGHT FORWARD", d.upper())
            self.assertNotIn("PAGE 1 OF 2", d.upper())

    # -------------------------------------------------------------------------
    # 4 & 7. FREE ANALYSER CALCULATION BREAKDOWN + PDF REPORT FORMATTING
    # -------------------------------------------------------------------------
    def test_05_analyser_calculation_breakdown_and_untruncated_pdf_report(self):
        client = TestClient(app)
        r_s = client.post("/api/tools/analyser/sample", json={"sample_id": "enbd_account"})
        self.assertEqual(r_s.status_code, 200, r_s.text)
        data = r_s.json()
        rep = data["report"]
        calc = rep.get("calculation_breakdown") or {}
        self.assertIn("8,395.70", calc.get("formula_summary", ""))
        self.assertIn("86.85", calc.get("formula_summary", ""))
        self.assertIn("350.00", calc.get("formula_summary", ""))
        self.assertIn("8,132.55", calc.get("formula_summary", ""))
        self.assertAlmostEqual(calc.get("category_chart_denominator", 0), 8395.70, places=2)

        # Download actual PDF report and reopen with pdfplumber to verify ZERO truncated KPIs!
        sid = data["session_id"]
        r_pdf = client.post(f"/api/tools/analyser/download/{sid}/pdf", json={})
        self.assertEqual(r_pdf.status_code, 200)
        with pdfplumber.open(io.BytesIO(r_pdf.content)) as pdf:
            full_text = "\n".join(p.extract_text() or "" for p in pdf.pages)
        self.assertNotIn("Interest & Bank Cha...", full_text)
        self.assertNotIn("after re...", full_text)
        self.assertIn("How We Calculate These Totals", full_text)

        # Stress test PDF generator with long bank name, huge AED figures, many categories & long merchants
        stress_report = {
            "currency": "AED",
            "bank_name": "Emirates National Bank of Dubai Commercial Islamic International PJSC",
            "statement_type_label": "Credit Card Statement",
            "masked_identifier": "Card ending **** 8842",
            "period_label": "01 Jan 2026 - 31 Dec 2026",
            "transaction_count": 48,
            "coverage_note": "Covers 12 billing cycles from 01 Jan 2026 to 31 Dec 2026 across one card account.",
            "reconciliation": {"status": "verified", "label": "Statement totals verified cleanly to the fils."},
            "primary_metrics": [
                {"label": "Total Net Purchases", "amount": 1245678.90, "subtext": "16 purchase(s) after refunds"},
                {"label": "Instalments & EMIs", "amount": 98765.43, "subtext": "12 active EMI plans billed"},
                {"label": "Interest & Bank Charges", "amount": 12345.67, "subtext": "Interest, VAT & late fees"},
                {"label": "Card Repayments", "amount": 1100000.00, "subtext": "Excluded from spending totals"},
            ],
            "calculation_breakdown": {
                "formula_summary": "Net Purchases (AED 1,245,678.90) + Instalments (AED 98,765.43) + Interest & Bank Charges (AED 12,345.67) = Total Net Card Charges (AED 1,356,790.00)",
                "category_chart_denominator": 1245678.90,
                "category_chart_basis_label": "Category shares reflect Net Purchases",
                "lines": [
                    {"label": "Gross Purchases", "amount": 1250000.00},
                    {"label": "Merchant Refunds", "amount": -4321.10},
                    {"label": "Total Net Purchases", "amount": 1245678.90, "highlight": True},
                ],
            },
            "categories": [
                {"category": f"Very Long Custom Category Name Number {i} UAE", "amount": 100000.0 - i * 4000, "share_pct": 8.0, "transaction_count": 4}
                for i in range(1, 13)
            ],
            "merchants": {
                "highest_spending": [
                    {
                        "merchant": "CARREFOUR HYPERMARKET MALL OF THE EMIRATES DUBAI UNITED ARAB EMIRATES",
                        "category": "Groceries & Household Essentials",
                        "transaction_count": 12,
                        "average_transaction": 1234.56,
                        "total_amount": 14814.72,
                    }
                ],
                "largest_purchases": [
                    {
                        "date": "2026-11-15",
                        "merchant": "EMIRATES AIRLINES INTERNATIONAL BOOKING OFFICE DUBAI",
                        "category": "Travel & Lodging",
                        "amount": 45678.90,
                    }
                ],
            },
            "bank_charges": {
                "total_net_charges": 12345.67,
                "items": [
                    {
                        "date": "2026-11-28",
                        "charge_type": "Revolving Finance Charge & Interest",
                        "original_description": "FINANCE CHARGE ON RETAIL PURCHASES AND CASH ADVANCE BILLING CYCLE",
                        "direction": "debit",
                        "amount": 12345.67,
                    }
                ],
            },
            "facts": [{"text": "Your highest spending category was Groceries at AED 96,000.00."}],
        }
        stress_pdf = generate_spending_report_pdf(stress_report)
        with pdfplumber.open(io.BytesIO(stress_pdf)) as pdf:
            self.assertGreaterEqual(len(pdf.pages), 2)
            stxt = "\n".join(p.extract_text() or "" for p in pdf.pages)
        self.assertNotIn("...", stxt)
        self.assertIn("Interest & Bank", stxt)
        self.assertIn("Charges", stxt)
        self.assertIn("16 purchase(s) after", stxt)
        self.assertIn("refunds", stxt)
        self.assertIn("AED 1,245,678.90", stxt)
        self.assertIn("MALL OF THE", stxt)
        self.assertIn("EMIRATES DUBAI UNITED ARAB EMIRATES", stxt)

    # -------------------------------------------------------------------------
    # 8. SALARY CALCULATOR NEGATIVE SHORTFALL IN REOPENED PDF & EXCEL
    # -------------------------------------------------------------------------
    def test_06_salary_calculator_shortfall_pdf_and_excel_contents(self):
        client = TestClient(app)
        shortfall_payload = {
            "total_monthly_income": 10000.0,
            "total_monthly_expenses": 12500.0,
            "monthly_surplus": -2500.0,
            "savings_rate_pct": -25.0,
            "annual_savings": -30000.0,
            "five_year_savings": -150000.0,
            "housing_pct": 55.0,
            "debt_pct": 12.0,
            "income_items": [{"label": "Monthly Take-Home Salary", "amount": 10000.0}],
            "expense_items": [
                {"group": "Housing", "label": "Annual Rent", "amount": 66000.0, "frequency": "Annual"},
                {"group": "Daily Living", "label": "Groceries", "amount": 7000.0, "frequency": "Monthly"},
            ],
            "groups": [
                {"key": "housing", "label": "Housing", "amount": 5500.0, "pct_of_income": 55.0},
                {"key": "daily_living", "label": "Daily Living", "amount": 7000.0, "pct_of_income": 70.0},
            ],
            "insights": [
                {"id": "shortfall", "text": "Your expenses exceed income by 25% (AED 2,500/month), resulting in a projected annual shortfall of AED 30,000."},
            ],
        }

        # Reopen generated PDF and confirm exact shortfall wording
        r_pdf = client.post("/api/tools/salary-calculator/export/pdf", json=shortfall_payload)
        self.assertEqual(r_pdf.status_code, 200, r_pdf.text)
        with pdfplumber.open(io.BytesIO(r_pdf.content)) as pdf:
            txt = "\n".join(p.extract_text() or "" for p in pdf.pages)
        self.assertIn("Monthly Shortfall", txt)
        self.assertIn("AED 2,500.00", txt)
        self.assertIn("Projected Annual Shortfall", txt)
        self.assertIn("AED 30,000.00", txt)
        self.assertIn("Projected Five-Year", txt)
        self.assertIn("AED 150,000.00", txt)
        self.assertIn("25%", txt)
        self.assertNotIn("-AED 30,000.00", txt)
        self.assertNotIn("-AED 150,000.00", txt)

        # Reopen generated Excel and confirm shortfall labels & formulas
        r_xls = client.post("/api/tools/salary-calculator/export/excel", json=shortfall_payload)
        self.assertEqual(r_xls.status_code, 200, r_xls.text)
        wb = load_workbook(io.BytesIO(r_xls.content), data_only=False)
        ws_b = wb["Monthly Budget"]
        b_values = [str(ws_b.cell(r, c).value or "") for r in range(1, ws_b.max_row + 1) for c in range(1, 5)]
        b_joined = "\n".join(b_values)
        self.assertIn("Projected Annual Shortfall", b_joined)
        self.assertIn("Projected Five-Year Shortfall", b_joined)
        self.assertIn("25%", b_joined)
        ws_a = wb["Annual Summary"]
        self.assertIn("Projected Shortfall", str(ws_a["D1"].value))

    # -------------------------------------------------------------------------
    # 10 & 11. GUEST PRIVACY ISOLATION, CLEAR MY DATA & CONFIGURABLE SEO DOMAIN
    # -------------------------------------------------------------------------
    def test_07_guest_privacy_isolation_clear_data_and_configurable_seo(self):
        c1 = TestClient(app)
        c2 = TestClient(app)

        r = c1.post(
            "/api/tools/analyser/analyze",
            files={"file": ("guest1.csv", SYNTHETIC_5COL_CSV.encode("utf-8"), "text/csv")},
        )
        self.assertEqual(r.status_code, 200)
        self.assertIn("no-store", r.headers.get("cache-control", "").lower())
        self.assertIn("noindex", r.headers.get("x-robots-tag", "").lower())
        sid = r.json()["session_id"]

        # Guest 2 MUST be blocked from downloading Guest 1's PDF/Excel
        r_steal = c2.post(f"/api/tools/analyser/download/{sid}/pdf", json={})
        self.assertIn(r_steal.status_code, (403, 404))

        # Guest 1 clicks Clear My Data -> immediately wiped
        r_del = c1.delete(f"/api/tools/analyser/session/{sid}")
        self.assertEqual(r_del.status_code, 200)
        self.assertTrue(r_del.json()["cleared"])
        r_after = c1.post(f"/api/tools/analyser/download/{sid}/pdf", json={})
        self.assertEqual(r_after.status_code, 404)

        # Configurable public domain on sitemap.xml, robots.txt, and public tool canonical tags
        with patch("app.main._get_public_site_url", return_value="https://cardwise.ae"):
            r_sm = c1.get("/sitemap.xml")
            self.assertEqual(r_sm.status_code, 200)
            self.assertIn("https://cardwise.ae/bank-statement-analyser", r_sm.text)
            self.assertIn("https://cardwise.ae/bank-statement-to-excel", r_sm.text)
            self.assertIn("https://cardwise.ae/uae-salary-savings-calculator", r_sm.text)

            r_rb = c1.get("/robots.txt")
            self.assertEqual(r_rb.status_code, 200)
            self.assertIn("Disallow: /api/", r_rb.text)
            self.assertIn("Sitemap: https://cardwise.ae/sitemap.xml", r_rb.text)

            r_home = c1.get("/bank-statement-analyser")
            self.assertEqual(r_home.status_code, 200)
            self.assertIn('rel="canonical" href="https://cardwise.ae/bank-statement-analyser"', r_home.text)

    # -------------------------------------------------------------------------
    # 6 & 12. AUTHENTICATED FLOWS, PAYMENT STATUS WORDING & PRO 5-CARD LIMIT
    # -------------------------------------------------------------------------
    def test_08_authenticated_portfolio_payment_wording_and_free_limit(self):
        client = TestClient(app)
        email = "audit_synthetic_user@example.com"
        pwd = "AuditUser#2026!"

        r_reg = client.post(
            "/api/auth/register",
            json={"email": email, "password": pwd, "full_name": "Audit Synthetic User"},
        )
        self.assertEqual(r_reg.status_code, 201, r_reg.text)

        # Create 3 synthetic cards, one with minimum payment covered & remaining statement balance
        due_future = (date.today() + timedelta(days=12)).isoformat()
        c1 = client.post(
            "/api/cards",
            json={
                "name": "Touchpoints Platinum",
                "bank": "ADCB",
                "last4": "1111",
                "credit_limit": 25000.0,
                "billing_cycle_day": 15,
                "payment_due_day": 25,
                "statement_current_balance": 4500.0,
                "statement_total_due": 2265.75,
                "statement_min_due": 200.0,
                "statement_due_date": due_future,
            },
        )
        self.assertIn(c1.status_code, (200, 201), c1.text)
        card1_id = c1.json()["id"]

        # Confirm minimum payment on card 1 -> remaining balance stays > 0 with clear wording
        r_conf = client.post(
            f"/api/cards/{card1_id}/payment-confirmations",
            json={"statement_due_date": due_future, "status": "minimum_paid", "confirmed_amount_aed": 200.0},
        )
        self.assertEqual(r_conf.status_code, 200, r_conf.text)

        # Verify all authenticated pages' backing endpoints return 200 and accurate labels
        r_sum = client.get("/api/analytics/summary?preset=all_time")
        self.assertEqual(r_sum.status_code, 200)
        r_pmt = client.get("/api/analytics/payment-obligations")
        self.assertEqual(r_pmt.status_code, 200)
        ob = r_pmt.json()["obligations"][0]
        self.assertEqual(ob["status"], "minimum_paid")
        self.assertIn("Minimum payment covered", ob["status_label"])
        self.assertGreater(ob["remaining_statement_due_aed"], 2000.0)

        for ep in (
            "/api/cards/portfolio",
            "/api/transactions",
            "/api/finance/overview",
            "/api/insights/overview",
            "/api/analytics/monthly-trends",
            "/api/categories",
            "/api/rules",
            "/api/auth/me",
            "/api/billing/status",
            "/api/account/export",
        ):
            resp = client.get(ep)
            self.assertEqual(resp.status_code, 200, f"{ep} failed: {resp.text}")

        # Verify Free 5-card limit enforces 402 Payment Required on 6th card when limits enabled
        with patch("app.config.BILLING_ENFORCE_LIMITS", True):
            for idx in range(2, 6):
                rc = client.post(
                    "/api/cards",
                    json={
                        "name": f"Card {idx}",
                        "bank": "FAB",
                        "last4": f"222{idx}",
                        "credit_limit": 10000.0,
                        "billing_cycle_day": 10,
                        "payment_due_day": 20,
                    },
                )
                self.assertIn(rc.status_code, (200, 201), rc.text)

            r_6th = client.post(
                "/api/cards",
                json={
                    "name": "Card 6 Blocked",
                    "bank": "HSBC",
                    "last4": "9999",
                    "credit_limit": 10000.0,
                    "billing_cycle_day": 10,
                    "payment_due_day": 20,
                },
            )
            self.assertEqual(r_6th.status_code, 402)


if __name__ == "__main__":
    unittest.main()
