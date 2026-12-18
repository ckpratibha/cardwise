"""
CardWise — Backend Verification Suite for UAE Salary & Savings Calculator.

Verifies:
  1. Genuine 5-sheet Excel Budget Planner (.xlsx) with live editable Excel formulas
     (=SUM, =SUMIF, =IF, =ROUNDUP, *12, *60) & OWASP formula-injection protection
  2. Printable A4 CardWise PDF Budget Report (%PDF-1.4 verified via pypdf) with
     mandatory benchmark figures (15,000 / 12,500 / 2,500 / 30,000 / 150,000 / 16.67%)
  3. FX rates proxy graceful fallback when offline (never invents fake exchange rates!)
  4. Explicit-consent Save Budget for authenticated users (never overwrites without approval)
  5. Strict privacy headers (Cache-Control: no-store, X-Robots-Tag: noindex)
  6. Server-side SEO metadata on /uae-salary-savings-calculator & /free-tools.
"""

import io
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

if "DATABASE_URL" not in os.environ:
    _TMP_DIR = tempfile.mkdtemp(prefix="cardwise_salary_calc_test_")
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
from app.main import app, startup_populate_defaults
from app.routers.salary_calculator import reset_fx_cache
from app.routers.telemetry import reset_telemetry_rate_limits


BENCHMARK_PAYLOAD = {
    "total_monthly_income": 15000.0,
    "total_monthly_expenses": 12500.0,
    "monthly_surplus": 2500.0,
    "savings_rate_pct": 16.67,
    "annual_savings": 30000.0,
    "five_year_savings": 150000.0,
    "housing_pct": 36.67,
    "debt_pct": 8.0,
    "remittance_savings_monthly": 0.0,
    "one_time_expenses_total": 0.0,
    "income_items": [
        {"label": "Monthly Take-Home Salary", "amount": 15000.0},
    ],
    "expense_items": [
        {"group": "Housing", "label": "Annual Rent", "amount": 54000.0, "frequency": "Annual"},
        {"group": "Housing", "label": "DEWA / SEWA / ADDC Utilities", "amount": 650.0, "frequency": "Monthly"},
        {"group": "Housing", "label": "Home Internet", "amount": 350.0, "frequency": "Monthly"},
        {"group": "Daily Living", "label": "Groceries", "amount": 1600.0, "frequency": "Monthly"},
        {"group": "Daily Living", "label": "=HYPERLINK(\"http://evil\",\"Dining\")", "amount": 1700.0, "frequency": "Monthly"},
        {"group": "Transportation", "label": "Car Loan & Fuel", "amount": 1900.0, "frequency": "Monthly"},
        {"group": "Remittances", "label": "Monthly Money Sent Home", "amount": 1500.0, "frequency": "Monthly"},
        {"group": "Annual Provisions", "label": "Annual Flights", "amount": 3600.0, "frequency": "Annual"},
    ],
    "groups": [
        {"key": "housing", "label": "Housing", "amount": 5500.0, "pct_of_income": 36.67},
        {"key": "daily_living", "label": "Daily Living", "amount": 3300.0, "pct_of_income": 22.0},
        {"key": "transportation", "label": "Transportation", "amount": 1900.0, "pct_of_income": 12.67},
        {"key": "remittances", "label": "Remittances", "amount": 1500.0, "pct_of_income": 10.0},
        {"key": "annual_provisions", "label": "Annual Expense Provisions", "amount": 300.0, "pct_of_income": 2.0},
        {"key": "remaining_savings", "label": "Remaining Potential Savings", "amount": 2500.0, "pct_of_income": 16.67},
    ],
    "insights": [
        {"id": "annual_savings", "text": "You could potentially save AED 30,000.00 annually if your income and expenses remain unchanged."},
    ],
    "goal": {
        "name": "Emergency Fund",
        "target_amount": 30000.0,
        "current_savings": 5000.0,
        "monthly_contribution": 2500.0,
        "remaining_amount": 25000.0,
        "progress_pct": 16.67,
        "timeline_label": "10 months",
    },
    "scenarios": [
        {
            "name": "Salary Increase (+AED 2,000)",
            "income_delta": 2000.0,
            "expense_delta": 0.0,
            "new_monthly_savings": 4500.0,
            "monthly_diff": 2000.0,
            "annual_diff": 24000.0,
        }
    ],
    "display_currency": {"code": "INR", "rate": 22.85, "source": "Manual rate"},
}


class TestUAESalarySavingsCalculator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        startup_populate_defaults()

    def setUp(self):
        reset_rate_limits()
        reset_telemetry_rate_limits()
        reset_fx_cache()

    def test_01_excel_budget_planner_5_sheets_formulas_and_injection_protection(self):
        client = TestClient(app)
        res = client.post("/api/tools/salary-calculator/export/excel", json=BENCHMARK_PAYLOAD)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(
            res.headers["content-type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.assertIn("no-store", res.headers.get("cache-control", "").lower())
        self.assertIn("noindex", res.headers.get("x-robots-tag", "").lower())

        wb = load_workbook(io.BytesIO(res.content), data_only=False)
        self.assertEqual(
            wb.sheetnames,
            ["Monthly Budget", "Expense Breakdown", "Annual Summary", "Savings Goals", "What-If Scenarios"],
        )

        # Verify live formulas in Monthly Budget
        ws_b = wb["Monthly Budget"]
        formulas_b = [
            str(ws_b.cell(r, c).value)
            for r in range(1, ws_b.max_row + 1)
            for c in range(1, 5)
            if isinstance(ws_b.cell(r, c).value, str) and ws_b.cell(r, c).value.startswith("=")
        ]
        self.assertTrue(any("=SUM(" in f for f in formulas_b))
        self.assertTrue(any("=SUMIF('Expense Breakdown'!" in f for f in formulas_b))
        self.assertTrue(any("*12" in f for f in formulas_b))
        self.assertTrue(any("*60" in f for f in formulas_b))

        # Verify formula-injection protection on custom label in Expense Breakdown
        ws_e = wb["Expense Breakdown"]
        labels = [str(ws_e.cell(r, 2).value or "") for r in range(2, ws_e.max_row)]
        injected = [l for l in labels if "HYPERLINK" in l]
        self.assertEqual(len(injected), 1)
        self.assertTrue(injected[0].startswith("'="))
        # Verify frequency conversion formula exists
        self.assertIn('=IF(D2="Annual"', str(ws_e["E2"].value))

        # Verify Savings Goals ROUNDUP formula & What-If Scenarios delta formulas
        ws_g = wb["Savings Goals"]
        self.assertIn("ROUNDUP", str(ws_g["G2"].value))
        ws_w = wb["What-If Scenarios"]
        self.assertIn("'Monthly Budget'!", str(ws_w["D2"].value))
        self.assertEqual(str(ws_w["F2"].value), "=E2*12")
        self.assertEqual(str(ws_w["G2"].value), "=E2*60")

    def test_02_pdf_budget_report_benchmark_and_privacy_headers(self):
        client = TestClient(app)
        res = client.post("/api/tools/salary-calculator/export/pdf", json=BENCHMARK_PAYLOAD)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.headers["content-type"], "application/pdf")
        self.assertIn("no-store", res.headers.get("cache-control", "").lower())
        self.assertIn("noindex", res.headers.get("x-robots-tag", "").lower())

        reader = pypdf.PdfReader(io.BytesIO(res.content))
        self.assertGreaterEqual(len(reader.pages), 1)
        txt = "\n".join(p.extract_text() or "" for p in reader.pages)
        self.assertIn("CardWise", txt)
        self.assertIn("AED 15,000.00", txt)
        self.assertIn("AED 12,500.00", txt)
        self.assertIn("AED 2,500.00", txt)
        self.assertIn("AED 30,000.00", txt)
        self.assertIn("AED 150,000.00", txt)
        self.assertIn("16.67%", txt)
        self.assertIn("Emergency Fund", txt)

    def test_03_fx_rates_graceful_fallback_never_invents_rates(self):
        client = TestClient(app)
        with patch("app.routers.salary_calculator._fetch_live_aed_rates", return_value=None):
            res = client.get("/api/tools/salary-calculator/fx-rates")
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertFalse(data["available"])
            self.assertEqual(data["rates"], {"AED": 1.0})
            self.assertNotIn("INR", data["rates"])

    def test_04_explicit_consent_save_budget_and_seo_routes(self):
        guest = TestClient(app)
        # Unauthenticated save -> 401
        self.assertEqual(
            guest.post("/api/tools/salary-calculator/save-budget", json={"items": [{"category_name": "groceries", "monthly_budget": 1600}]}).status_code,
            401,
        )

        # Authenticated user: first save succeeds; second save requires confirm_overwrite!
        authed = TestClient(app)
        authed.post("/api/auth/register", json={"email": "sal_calc_user@example.com", "password": "StrongPassword1!", "full_name": "Sal"})
        s1 = authed.post(
            "/api/tools/salary-calculator/save-budget",
            json={"items": [{"category_name": "groceries", "monthly_budget": 1600}], "confirm_overwrite": False},
        )
        self.assertEqual(s1.status_code, 200, s1.text)
        self.assertEqual(s1.json()["status"], "saved")

        # Attempt to overwrite existing Groceries budget without approval -> confirmation_required!
        s2 = authed.post(
            "/api/tools/salary-calculator/save-budget",
            json={"items": [{"category_name": "groceries", "monthly_budget": 2000}], "confirm_overwrite": False},
        )
        self.assertEqual(s2.status_code, 200)
        self.assertEqual(s2.json()["status"], "confirmation_required")
        self.assertEqual(len(s2.json()["conflicts"]), 1)

        # Explicit confirm_overwrite=True -> saves cleanly
        s3 = authed.post(
            "/api/tools/salary-calculator/save-budget",
            json={"items": [{"category_name": "groceries", "monthly_budget": 2000}], "confirm_overwrite": True},
        )
        self.assertEqual(s3.status_code, 200)
        self.assertEqual(s3.json()["status"], "saved")

        # SEO HTML metadata on /uae-salary-savings-calculator & /free-tools
        seo1 = guest.get("/uae-salary-savings-calculator")
        self.assertEqual(seo1.status_code, 200)
        self.assertIn("UAE Salary & Savings Calculator | Dubai Monthly Budget Calculator", seo1.text)
        self.assertIn("/uae-salary-savings-calculator", seo1.text)

        seo2 = guest.get("/free-tools")
        self.assertEqual(seo2.status_code, 200)
        self.assertIn("Free UAE Personal Finance Tools | CardWise", seo2.text)


if __name__ == "__main__":
    unittest.main()
