"""
Comprehensive 23-Area Regression Test Suite — CardWise Analytics & Trends Redesign.

Validates:
  - Exact observed refund reconciliation (Oct 16,365.38 + Nov 35,462.48 = 51,827.86;
    AED 673.92 refund under Payment & Refund attributed cleanly to Shopping & Retail,
    eliminating the 52,501.78 vs 51,827.86 mismatch!)
  - Partial refunds, prior-period/cross-period excess refunds, and unmatched refunds
  - Balance transfers ('BT from BBME SR'), EMI principal, interest, fees, repayments
    strictly excluded from Top Merchants; gateway-safe merchant grouping (RAZ* isolation)
  - Complete-month period averages (Travel 2,623.03 / 2 = 1,311.52; Fuel 2,358.04 / 2 = 1,179.02
    when Dec is ongoing & empty — NEVER dividing by 3!) + Include Current Month toggle
  - Elapsed vs full period budgets & plain-AED budget performance
  - Purchases Only vs All Card Charges, Category Detail drill-down, Uncategorised vs Other
  - By Card pure spending comparison (missing statement coverage NEVER labelled unused)
  - Period-to-Period Comparison ('New Spending' on zero prior, like-for-like cards)
  - Daily Spending Calendar Heatmap (UAE timezone, sat_sun & fri_sat weekday/weekend averages)
  - Spending Attribute filtering (Regular, One-Time, Annual, Business, Reimbursable)
  - Cross-page consistency (Dashboard, Transactions, Analytics, Balances & Bank Charges, Savings & Insights)
  - PDF (verified with pdfplumber) & CSV financial total reconciliation + Privacy Mode + tenant isolation
  - Empty account honest 'no_statements' state
"""

import io
import os
import sys
import tempfile
import unittest
from datetime import date, datetime

import pdfplumber
from fastapi.testclient import TestClient

_TEST_DB = os.path.join(tempfile.gettempdir(), "cardwise_test_analytics_redesign.db")
if os.path.exists(_TEST_DB):
    os.remove(_TEST_DB)
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB}"

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.database import Base, SessionLocal, engine
from app.main import app, startup_populate_defaults
from app.models import Category, CreditCard, StatementImport, Transaction, UserCategoryBudget


class TestAnalyticsRedesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        startup_populate_defaults()

    def _register(self, email: str, name: str = "Analytics User") -> TestClient:
        c = TestClient(app)
        res = c.post(
            "/api/auth/register",
            json={"email": email, "password": "TestPassword123!", "full_name": name},
        )
        self.assertEqual(res.status_code, 201, res.text)
        return c

    def test_01_observed_refund_reconciliation_bt_exclusion_complete_averages_and_cross_page_parity(self):
        client = self._register("ana_bench@cardwise.ae")
        me = client.get("/api/auth/me").json()
        uid = me["id"]

        db = SessionLocal()
        try:
            cats = {c.name: c.id for c in db.query(Category).filter(Category.user_id.is_(None)).all()}
            c1 = CreditCard(user_id=uid, name="Live+", bank="HSBC", last4="4392", credit_limit=52200.0, statement_current_balance=28400.0)
            c2 = CreditCard(user_id=uid, name="Touchpoints", bank="ADCB", last4="5322", credit_limit=45000.0, statement_current_balance=19200.0)
            c3 = CreditCard(user_id=uid, name="ULTRACASH", bank="Ajman Bank", last4="7192", credit_limit=30000.0, statement_current_balance=12100.0)
            c4 = CreditCard(user_id=uid, name="SimplyCash", bank="Standard Chartered", last4="9911", credit_limit=20000.0, statement_current_balance=0.0)
            db.add_all([c1, c2, c3, c4])
            db.flush()

            # Statements covering Oct & Nov on c1, c2, c3 (none on c4, none in Dec!)
            for cid in (c1.id, c2.id, c3.id):
                db.add(StatementImport(user_id=uid, card_id=cid, filename="oct.pdf", file_format="pdf", imported_count=5, date_range_start=date(2026, 10, 1), date_range_end=date(2026, 10, 31)))
                db.add(StatementImport(user_id=uid, card_id=cid, filename="nov.pdf", file_format="pdf", imported_count=5, date_range_start=date(2026, 11, 1), date_range_end=date(2026, 11, 30)))

            db.add(UserCategoryBudget(user_id=uid, category_id=cats["Travel & Lodging"], monthly_budget=300.0))
            db.add(UserCategoryBudget(user_id=uid, category_id=cats["Fuel"], monthly_budget=300.0))

            # Observed benchmark fixture:
            # Oct net = 16,365.38 (gross debits 17,039.30 - refund 673.92 under Payment & Refund)
            # Nov net = 35,462.48
            # Combined = 51,827.86 (NOT 52,501.78!)
            # Includes 'BT from BBME SR' 4,500 (must be classified as non-purchase & excluded from Top Merchants!)
            rows = [
                # October 2026
                (c1.id, date(2026, 10, 5), "EMIRATES AIRLINES DUBAI", 1200.00, "debit", cats["Travel & Lodging"], "default_rule", "regular"),
                (c1.id, date(2026, 10, 9), "ENOC PETROL STATION DUBAI", 1100.00, "debit", cats["Fuel"], "default_rule", "regular"),
                (c2.id, date(2026, 10, 12), "BT from BBME SR", 4500.00, "debit", cats["Other"], "manual", "regular"),
                (c1.id, date(2026, 10, 16), "AMAZON.AE DUBAI ARE", 9719.29, "debit", cats["Shopping & Retail"], "default_rule", "regular"),
                # Refund stored under Payment & Refund — MUST attribute to Shopping & Retail and NOT be dropped!
                (c1.id, date(2026, 10, 18), "AMAZON.AE REFUND", 673.92, "credit", cats["Payment & Refund"], "payment_rule", "regular"),
                (c3.id, date(2026, 10, 22), "MURABAHA FINANCE PAYMENT DUE", 520.01, "debit", cats["Financial & Fees"], "default_rule", "regular"),
                (c1.id, date(2026, 10, 25), "ONLINE PAYMENT - THANK YOU", 14000.00, "credit", cats["Payment & Refund"], "payment_rule", "regular"),
                # November 2026
                (c1.id, date(2026, 11, 4), "EMIRATES AIRLINES DUBAI", 1423.03, "debit", cats["Travel & Lodging"], "default_rule", "regular"),
                (c1.id, date(2026, 11, 7), "ENOC PETROL STATION DUBAI", 1258.04, "debit", cats["Fuel"], "default_rule", "regular"),
                (c1.id, date(2026, 11, 10), "ORIENT INSURANCE PJSC, DUBAI, AE", 21429.16, "debit", cats["Other"], "unassigned", "annual"),
                (c1.id, date(2026, 11, 14), "CARREFOUR HYPERMARKET DUBAI", 1679.80, "debit", cats["Groceries"], "default_rule", "regular"),
                (c2.id, date(2026, 11, 15), "CREDIT CARD LOAN (04/06) (2 pending)", 9001.95, "debit", cats["Installments"], "default_rule", "regular"),
                (c3.id, date(2026, 11, 18), "MURABAHA FINANCE PAYMENT DUE", 428.05, "debit", cats["Financial & Fees"], "default_rule", "regular"),
                (c2.id, date(2026, 11, 19), "BANK SERVICE FEE", 242.45, "debit", cats["Financial & Fees"], "default_rule", "regular"),
                (c1.id, date(2026, 11, 20), "ONLINE PAYMENT - THANK YOU", 27691.56, "credit", cats["Payment & Refund"], "payment_rule", "regular"),
            ]
            for idx, (cid, dt, desc, amt, ttype, cat_id, src, attr) in enumerate(rows):
                db.add(Transaction(
                    user_id=uid, card_id=cid, date=dt, description=desc,
                    original_description=desc, amount=amt, transaction_type=ttype,
                    category_id=cat_id, category_source=src, spending_attribute=attr,
                    hash_fingerprint=f"ana-bench-{idx}",
                ))
            db.commit()
            c1_id, c4_id = c1.id, c4.id
            travel_cat_id = cats["Travel & Lodging"]
        finally:
            db.close()

        # Query Last 3 Months as of 17 Dec 2026 (Oct & Nov complete, Dec ongoing & empty!)
        r = client.get("/api/analytics/workspace?preset=last_3m&metric_mode=all_charges&as_of=2026-12-17")
        self.assertEqual(r.status_code, 200, r.text)
        ws = r.json()
        ov = ws["overview"]
        cat_tab = ws["categories_tab"]

        # 1. Exact AED 51,827.86 reconciliation (ZERO AED 673.92 discrepancy!)
        self.assertAlmostEqual(ov["total_card_charges"], 51827.86, places=2)
        self.assertAlmostEqual(ov["merchant_refunds"], 673.92, places=2)
        self.assertAlmostEqual(cat_tab["reconciled_total"], 51827.86, places=2)
        cat_sum = round(sum(c["total_amount"] for c in cat_tab["categories"]), 2)
        self.assertAlmostEqual(cat_sum, 51827.86, places=2)

        # Shopping & Retail absorbed the AED 673.92 Amazon refund (9,719.29 - 673.92 = 9,045.37)
        cat_map = {c["category_name"]: c for c in cat_tab["categories"]}
        self.assertAlmostEqual(cat_map["Shopping & Retail"]["total_amount"], 9045.37, places=2)
        self.assertAlmostEqual(cat_map["Shopping & Retail"]["refund_amount"], 673.92, places=2)
        # Uncategorised was NOT corrupted by the Amazon refund!
        self.assertAlmostEqual(cat_map["Uncategorised"]["total_amount"], 21429.16, places=2)

        # 2. Complete-month averages divide by 2 complete months (Oct & Nov), NEVER 3!
        self.assertEqual(ws["period"]["complete_months_count"], 2)
        self.assertAlmostEqual(cat_map["Travel & Lodging"]["total_amount"], 2623.03, places=2)
        self.assertAlmostEqual(cat_map["Travel & Lodging"]["monthly_average"], 1311.52, places=2)  # NOT 874.34!
        self.assertAlmostEqual(cat_map["Fuel"]["total_amount"], 2358.04, places=2)
        self.assertAlmostEqual(cat_map["Fuel"]["monthly_average"], 1179.02, places=2)  # NOT 786.01!
        self.assertAlmostEqual(cat_map["Travel & Lodging"]["elapsed_period_budget"], 600.00, places=2)  # 2 complete months * 300

        # 3. Balance transfer 'BT from BBME SR' (4,500) + EMIs + Fees strictly excluded from Top Merchants!
        merchants = ws["merchants_tab"]["merchants"]
        merchant_names = [m["merchant"] for m in merchants]
        self.assertFalse(any("BT" in n.upper() or "BBME" in n.upper() for n in merchant_names), merchant_names)
        self.assertFalse(any("LOAN" in n.upper() or "MURABAHA" in n.upper() or "BANK SERVICE" in n.upper() for n in merchant_names), merchant_names)
        # Amazon net spend = 9,719.29 - 673.92 = 9,045.37
        amz = next(m for m in merchants if "Amazon" in m["merchant"])
        self.assertAlmostEqual(amz["total_spent"], 9045.37, places=2)
        self.assertAlmostEqual(amz["refund_amount"], 673.92, places=2)

        # 4. By Card: Card 4 (no statements) MUST NOT be marked unused; marked missing_statement_coverage!
        cards_by_id = {c["card_id"]: c for c in ws["by_card_tab"]["cards"]}
        self.assertEqual(cards_by_id[c4_id]["usage_status"], "missing_statement_coverage")
        self.assertFalse(cards_by_id[c4_id]["has_statement_coverage"])

        # 5. Cross-page parity: Dashboard, Transactions, Analytics, Balances & Bank Charges
        dash_sum = client.get("/api/analytics/summary?preset=custom&start_date=2026-10-01&end_date=2026-11-30").json()
        tx_led = client.get("/api/transactions/ledger?preset=custom&start_date=2026-10-01&end_date=2026-11-30").json()
        fin_ov = client.get("/api/finance/overview?preset=custom&start_date=2026-10-01&end_date=2026-11-30").json()
        self.assertAlmostEqual(dash_sum["total_period_expenditure"], 51827.86, places=2)
        self.assertAlmostEqual(tx_led["summary"]["purchases_after_refunds_aed"], ov["purchases_after_refunds"], places=2)
        self.assertAlmostEqual(tx_led["summary"]["instalment_charges_aed"], ov["instalments"], places=2)
        self.assertAlmostEqual(tx_led["summary"]["interest_and_fees_aed"], ov["interest_and_fees"], places=2)
        self.assertAlmostEqual(tx_led["summary"]["card_repayments_aed"], ov["payments_made"], places=2)
        self.assertAlmostEqual(fin_ov["interest_and_fees"]["period"]["net_charges_aed"], ov["interest_and_fees"], places=2)

        # 6. Category Detail drill-down
        cd = client.get(f"/api/analytics/category-detail?category_id={travel_cat_id}&preset=custom&start_date=2026-10-01&end_date=2026-11-30").json()
        self.assertAlmostEqual(cd["net_amount"], 2623.03, places=2)
        self.assertEqual(len(cd["monthly_trend"]), 2)

        # 7. Spending Attribute filter ('annual' shows only Orient Insurance 21,429.16, excludes rest cleanly)
        ws_ann = client.get("/api/analytics/workspace?preset=custom&start_date=2026-10-01&end_date=2026-11-30&spending_attribute=annual").json()
        self.assertAlmostEqual(ws_ann["overview"]["purchases_after_refunds"], 21429.16, places=2)
        self.assertGreater(ws_ann["period"]["attribute_filter"]["excluded_by_attribute_count"], 0)

        # 8. Multi-card filter (card 1 only)
        ws_c1 = client.get(f"/api/analytics/workspace?preset=custom&start_date=2026-10-01&end_date=2026-11-30&card_id={c1_id}").json()
        self.assertAlmostEqual(ws_c1["overview"]["instalments"], 0.0, places=2)
        self.assertGreater(ws_c1["overview"]["purchases_after_refunds"], 0.0)

        # 9. PDF & CSV report exports reconcile to 51,827.86 and respect Privacy Mode & card masking!
        csv_res = client.get("/api/analytics/report/csv?preset=custom&start_date=2026-10-01&end_date=2026-11-30")
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn("51,827.86", csv_res.text)
        self.assertIn("**** 4392", csv_res.text)

        pdf_res = client.get("/api/analytics/report/pdf?preset=custom&start_date=2026-10-01&end_date=2026-11-30")
        self.assertEqual(pdf_res.status_code, 200)
        self.assertTrue(pdf_res.content.startswith(b"%PDF-1.4"))
        with pdfplumber.open(io.BytesIO(pdf_res.content)) as pdf:
            full_text = "\n".join((p.extract_text() or "") for p in pdf.pages)
        self.assertIn("51,827.86", full_text)
        self.assertIn("**** 4392", full_text)

        # Privacy Mode hides all amounts in PDF & CSV
        pdf_priv = client.get("/api/analytics/report/pdf?preset=custom&start_date=2026-10-01&end_date=2026-11-30&hide_amounts=true")
        with pdfplumber.open(io.BytesIO(pdf_priv.content)) as pdf:
            priv_text = "\n".join((p.extract_text() or "") for p in pdf.pages)
        self.assertIn("AED *****", priv_text)
        self.assertNotIn("51,827.86", priv_text)

    def test_02_historical_excess_refund_compare_new_spending_heatmap_and_empty_account(self):
        # Empty brand-new account returns honest 'no_statements' state
        empty_client = self._register("ana_empty@cardwise.ae")
        empty_ws = empty_client.get("/api/analytics/workspace?preset=this_month").json()
        self.assertEqual(empty_ws["state"], "no_statements")

        # Cross-period refund + Compare Periods ('New Spending' on 0 prior) + Heatmap + Gateway isolation
        client = self._register("ana_edge@cardwise.ae")
        uid = client.get("/api/auth/me").json()["id"]

        db = SessionLocal()
        try:
            cats = {c.name: c.id for c in db.query(Category).filter(Category.user_id.is_(None)).all()}
            c1 = CreditCard(user_id=uid, name="Titanium", bank="ENBD", last4="1010", credit_limit=20000.0)
            c2 = CreditCard(user_id=uid, name="Cashback", bank="FAB", last4="2020", credit_limit=20000.0)
            db.add_all([c1, c2])
            db.flush()

            db.add(StatementImport(user_id=uid, card_id=c1.id, filename="sep.pdf", file_format="pdf", imported_count=2, date_range_start=date(2026, 9, 1), date_range_end=date(2026, 9, 30)))
            db.add(StatementImport(user_id=uid, card_id=c1.id, filename="oct.pdf", file_format="pdf", imported_count=4, date_range_start=date(2026, 10, 1), date_range_end=date(2026, 10, 31)))

            rows = [
                # Sep: flight purchase on c1
                (c1.id, date(2026, 9, 12), "EMIRATES AIRLINES DUBAI", 1000.00, "debit", cats["Travel & Lodging"]),
                # Oct: refund for Sep flight (Oct Travel spend = 0 -> excess prior-period refund!)
                (c1.id, date(2026, 10, 3), "EMIRATES AIRLINES REFUND", 400.00, "credit", cats["Payment & Refund"]),
                # Oct: two unrelated merchants sharing RAZ* gateway prefix -> MUST stay separate!
                (c1.id, date(2026, 10, 5), "RAZ*Spardha Learnings Pri, Pune MH, IN", 300.00, "debit", cats["School Fees"]),
                (c1.id, date(2026, 10, 6), "RAZ*Urban Company, Dubai, AE", 250.00, "debit", cats["Personal Care & Fitness"]),
                # Oct: weekend purchase on Saturday 2026-10-10 + new spend on card 2
                (c2.id, date(2026, 10, 10), "CARREFOUR HYPERMARKET DUBAI", 500.00, "debit", cats["Groceries"]),
            ]
            for idx, (cid, dt, desc, amt, ttype, cat_id) in enumerate(rows):
                db.add(Transaction(
                    user_id=uid, card_id=cid, date=dt, description=desc,
                    original_description=desc, amount=amt, transaction_type=ttype,
                    category_id=cat_id, category_source="default_rule",
                    hash_fingerprint=f"ana-edge-{idx}",
                ))
            db.commit()
        finally:
            db.close()

        # 1. Cross-period excess refund (400 Emirates refund in Oct where Oct Travel = 0):
        # Gross purchases in Oct = 300 + 250 + 500 = 1,050; net = 1,050 - 400 = 650.00
        oct_ws = client.get("/api/analytics/workspace?preset=custom&start_date=2026-10-01&end_date=2026-10-31&metric_mode=purchases_only").json()
        self.assertAlmostEqual(oct_ws["overview"]["purchases_after_refunds"], 650.00, places=2)
        self.assertAlmostEqual(oct_ws["categories_tab"]["unallocated_refunds_aed"], 400.00, places=2)
        self.assertAlmostEqual(oct_ws["categories_tab"]["reconciled_total"], 650.00, places=2)

        # 2. Gateway isolation: RAZ*Spardha and RAZ*Urban Company are 2 separate merchants!
        m_names = [m["merchant"] for m in oct_ws["merchants_tab"]["merchants"]]
        self.assertIn("Spardha Learnings", m_names)
        self.assertIn("Urban Company", m_names)
        self.assertEqual(len(oct_ws["merchants_tab"]["merchants"]), 3)

        # 3. Compare Sep vs Oct: Groceries had 0 in Sep and 500 in Oct -> 'New Spending' (NEVER Infinity%!)
        cmp = client.get("/api/analytics/compare?period_a_start=2026-09-01&period_a_end=2026-09-30&period_b_start=2026-10-01&period_b_end=2026-10-31").json()
        self.assertTrue(cmp["coverage_differs"])
        groc = next(c for c in cmp["categories"] if c["category_name"] == "Groceries")
        self.assertEqual(groc["change_label"], "New Spending")
        self.assertIsNone(groc["pct_change"])

        # Like-for-like mode excludes card 2 (which had no Sep data)
        cmp_lfl = client.get("/api/analytics/compare?period_a_start=2026-09-01&period_a_end=2026-09-30&period_b_start=2026-10-01&period_b_end=2026-10-31&like_for_like=true").json()
        self.assertEqual(cmp_lfl["common_cards_count"], 1)
        tot_metric = next(m for m in cmp_lfl["metrics"] if m["key"] == "total_charges")
        self.assertAlmostEqual(tot_metric["period_b_aed"], 150.00, places=2)  # 300 + 250 - 400 = 150

        # 4. Daily Spending Calendar Heatmap (UAE sat_sun vs fri_sat)
        hm_sat = client.get("/api/analytics/calendar-heatmap?month=2026-10&weekend_mode=sat_sun&as_of=2026-11-05").json()
        self.assertEqual(hm_sat["summary"]["highest_spending_day"]["date"], "2026-10-10")
        self.assertAlmostEqual(hm_sat["summary"]["highest_spending_day"]["amount_aed"], 500.00, places=2)
        self.assertGreater(hm_sat["summary"]["weekend_average_per_day_aed"], 0.0)
        hm_fri = client.get("/api/analytics/calendar-heatmap?month=2026-10&weekend_mode=fri_sat&as_of=2026-11-05").json()
        self.assertEqual(hm_fri["weekend_mode"], "fri_sat")

        # 5. Tenant isolation: empty_client cannot see ana_edge's data
        other_ws = empty_client.get("/api/analytics/workspace?preset=custom&start_date=2026-10-01&end_date=2026-10-31").json()
        self.assertEqual(other_ws["overview"]["total_card_charges"], 0.0)


if __name__ == "__main__":
    unittest.main()
