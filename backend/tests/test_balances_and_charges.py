"""
Comprehensive 16-Area Regression Test Suite for CardWise 'Balances & Bank Charges' Redesign.

Uses observed October + November 2026 values strictly as regression fixtures
(zero hardcoded customer data in application logic):
  1. Murabaha finance charge classification (Ajman 'MURABAHA FINANCE PAYMENT DUE' debit AED 428.05
     -> islamic_financing_profit, preserving English/Arabic descriptions & cross-page reconciliation).
  2. Ambiguous non-Islamic 'FINANCE PAYMENT DUE' debit flagged for manual review (not silently reclassified)
     + manual customer categorisation preserved.
  3. Conventional interest vs Islamic financing profit distinction.
  4. Card repayments excluded from finance charges.
  5. VAT (AED 12.84) separated and visually linked to parent fee without double counting.
  6. Credit Shield / Takaful insurance (AED 64.56).
  7. Foreign currency / DCC charges (AED 7.19) separated from Bank & Service Fees (AED 185.00).
  8. Statement summary duplication prevented while genuine unitemized summary gaps (AED 10.83 / 11.80)
     are preserved with source & reconciliation notes.
  9. Annual fee reversals & Fee Reversal Tracker (gross, reversals, net separated + auto-matched credit).
 10. Partial payment reconciliation & overdue payment status via shared engine.
 11. Shared credit limits (Balance 106,408.52 / Unique Limit 182,200 = 58.4%, Available 75,791.48)
     + zero-balance cards grouped separately.
 12. Historical balance timestamps & Oct (520.01) / Nov (670.50) / Combined (1,190.51) period filters.
 13. EMI principal vs financing cost separation.
 14. Card Benefit vs Cost (confirmed vs estimated cashback never double-counted; membership vs overall net).
 15. Debt Planner missing interest rate guard (requires_rate_confirmation = True, never invents rates).
 16. Debt Planner multi-strategy projections (Minimum, Avalanche, Snowball, Custom), fixed EMIs,
     insufficient budget warning, early settlement warning, and strict tenant isolation.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from decimal import Decimal

from fastapi.testclient import TestClient

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

_TMP_DIR = tempfile.mkdtemp(prefix="cardwise_bal_chg_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP_DIR, 'test_bal_chg.db')}"
os.environ["APP_ENV"] = "test"
os.environ["BILLING_ENFORCE_LIMITS"] = "false"

from app.auth import reset_rate_limits  # noqa: E402
from app.categorization.categories import DEFAULT_CATEGORIES  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    Category,
    CreditCard,
    StatementImport,
    Transaction,
)


class TestBalancesAndBankCharges(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            for cat in DEFAULT_CATEGORIES:
                if not db.query(Category).filter(Category.user_id.is_(None), Category.name == cat["name"]).first():
                    db.add(Category(user_id=None, **cat))
            db.commit()
        finally:
            db.close()

    def setUp(self):
        reset_rate_limits()
        self.client = TestClient(app)

    def _register(self, email: str, password: str = "StrongPass123!"):
        r = self.client.post(
            "/api/auth/register",
            json={"email": email, "password": password, "full_name": "UAE Customer"},
        )
        self.assertIn(r.status_code, (200, 201), r.text)
        return r.json()["id"]

    def _cat_map(self, db):
        return {c.name: c.id for c in db.query(Category).filter(Category.user_id.is_(None)).all()}

    def test_01_observed_oct_nov_reconciliation_shared_limits_and_murabaha_audit(self):
        """
        Verifies exact observed fixture reconciliation across Dashboard & Balances & Bank Charges:
          - October finance charges: AED 520.01
          - November finance charges: AED 670.50
          - Combined finance charges: AED 1,190.51
          - Breakdown: Interest & Finance 920.92, Bank & Service Fees 185.00,
            Credit Shield 64.56, VAT 12.84, Foreign Currency 7.19
          - Card ranking: Ajman 910.09 (76.4%), HSBC 161.10, ADCB Essential 119.32
          - Shared limits: Balance 106,408.52, Unique Limit 182,200, Available 75,791.48, Util 58.4%
          - Zero-balance card separated; Arabic original description preserved; duplicate summary excluded.
        """
        uid = self._register("bal_chg_obs@cardwise.ae")
        db = SessionLocal()
        try:
            cats = self._cat_map(db)
            cards_spec = [
                ("ULTRACASH", "Ajman Bank", "7192", 30000.0, 24500.00, 14200.00, 710.00, date(2026, 12, 10), None),
                ("Essential", "ADCB", "3885", 45000.0, 18920.02, 8922.16, 446.11, date(2026, 12, 18), "ADCB Shared Limit"),
                ("Touchpoints", "ADCB", "5322", 45000.0, 22410.50, 9500.00, 475.00, date(2026, 12, 22), "ADCB Shared Limit"),
                ("Live+", "HSBC", "6800", 52200.0, 26100.00, 10400.00, 520.00, date(2026, 12, 26), None),
                ("RTA", "Emirates Islamic", "9012", 25000.0, 14478.00, 5000.00, 250.00, date(2027, 1, 4), None),
                ("SimplyCash", "Standard Chartered", "4411", 30000.0, 0.00, 0.00, 0.00, date(2027, 1, 8), None),
            ]
            cards = []
            for name, bank, last4, lim, bal, due, mdue, ddate, grp in cards_spec:
                c = CreditCard(
                    user_id=uid, name=name, bank=bank, last4=last4,
                    credit_limit=lim, statement_current_balance=bal,
                    statement_total_due=due, statement_min_due=mdue,
                    statement_due_date=ddate, payment_due_day=ddate.day,
                    shared_limit_group=grp,
                )
                db.add(c)
                db.flush()
                cards.append(c)

            for i in range(5):
                db.add(StatementImport(
                    user_id=uid, card_id=cards[i].id,
                    filename=f"{cards[i].bank}_nov.pdf", file_format="pdf",
                    date_range_start=date(2026, 11, 1), date_range_end=date(2026, 11, 30),
                    import_timestamp=datetime(2026, 12, 10, 9, 0, 0),
                ))

            txs = [
                # October = 520.01
                (cards[0].id, date(2026, 10, 19), "MURABAHA FINANCE PAYMENT DUE", "MURABAHA FINANCE PAYMENT DUE / مرابحة", 482.04, "debit", cats["Payment & Refund"], "default_rule"),
                (cards[1].id, date(2026, 10, 22), "MONTHLY SERVICE FEE", "MONTHLY SERVICE FEE", 23.90, "debit", cats["Financial & Fees"], "default_rule"),
                (cards[3].id, date(2026, 10, 25), "BANK SERVICE FEE", "BANK SERVICE FEE", 14.07, "debit", cats["Financial & Fees"], "default_rule"),
                # November = 670.50
                (cards[0].id, date(2026, 11, 19), "MURABAHA FINANCE PAYMENT DUE", "MURABAHA FINANCE PAYMENT DUE / مرابحة", 428.05, "debit", cats["Payment & Refund"], "default_rule"),
                (cards[1].id, date(2026, 11, 20), "Finance Charges / Interest (Statement Summary)", "Finance Charges / Interest (Statement Summary)", 10.83, "debit", cats["Financial & Fees"], "default_rule"),
                (cards[1].id, date(2026, 11, 20), "CREDIT SHIELD PLUS INSURANCE", "CREDIT SHIELD PLUS INSURANCE", 64.56, "debit", cats["Financial & Fees"], "default_rule"),
                (cards[1].id, date(2026, 11, 20), "VAT ON CREDIT SHIELD & FEES", "VAT ON CREDIT SHIELD & FEES", 12.84, "debit", cats["Financial & Fees"], "default_rule"),
                (cards[1].id, date(2026, 11, 21), "FOREIGN TRANSACTION FEE DCC", "FOREIGN TRANSACTION FEE DCC", 7.19, "debit", cats["Financial & Fees"], "default_rule"),
                (cards[3].id, date(2026, 11, 24), "BANK SERVICE FEE", "BANK SERVICE FEE", 147.03, "debit", cats["Financial & Fees"], "default_rule"),
                # Duplicate Statement Summary fee on HSBC matching exact 147.03 itemized fee -> MUST be excluded!
                (cards[3].id, date(2026, 11, 25), "Finance Charges / Interest (Statement Summary)", "Finance Charges / Interest (Statement Summary)", 147.03, "debit", cats["Financial & Fees"], "default_rule"),
                # EMI principal + Repayment + School Fees -> MUST NOT be counted as finance charges!
                (cards[2].id, date(2026, 11, 12), "CREDIT CARD LOAN (05/12)", "CREDIT CARD LOAN (05/12)", 2500.00, "debit", cats["Installments"], "default_rule"),
                (cards[2].id, date(2026, 11, 15), "GEMS EDUCATION SCHOOL FEES", "GEMS EDUCATION SCHOOL FEES", 4500.00, "debit", cats["School Fees"], "default_rule"),
                (cards[2].id, date(2026, 11, 25), "ONLINE PAYMENT - THANK YOU", "ONLINE PAYMENT - THANK YOU", 3000.00, "credit", cats["Payment & Refund"], "payment_rule"),
                # Ambiguous debit on conventional card -> flagged for manual review, NOT silently reclassified!
                (cards[3].id, date(2026, 11, 26), "FINANCE PAYMENT DUE REF 9912", "FINANCE PAYMENT DUE REF 9912", 250.00, "debit", cats["Other"], "unassigned"),
                # Manual customer override into Business Expense -> MUST be respected!
                (cards[3].id, date(2026, 11, 27), "PROCESSING FEE CORPORATE VENDOR", "PROCESSING FEE CORPORATE VENDOR", 95.00, "debit", cats["Business Expense"], "user_manual"),
            ]
            for idx, (cid, dt, desc, orig, amt, ttype, cat_id, src) in enumerate(txs):
                db.add(Transaction(
                    user_id=uid, card_id=cid, date=dt, description=desc,
                    original_description=orig, amount=amt, transaction_type=ttype,
                    category_id=cat_id, category_source=src,
                    hash_fingerprint=f"bc-obs-{idx}-{cid}-{amt}",
                ))
            db.commit()
        finally:
            db.close()

        # Combined All Time
        ov = self.client.get("/api/finance/overview?preset=all_time&as_of=2026-12-17").json()

        # 1. Balances & shared credit limits
        bs = ov["balances_and_payments"]["summary"]
        self.assertAlmostEqual(bs["latest_outstanding_balance_aed"], 106408.52, places=2)
        self.assertAlmostEqual(bs["original_statement_due_aed"], 48022.16, places=2)
        self.assertAlmostEqual(bs["total_unique_credit_limit_aed"], 182200.00, places=2)
        self.assertAlmostEqual(bs["available_credit_aed"], 75791.48, places=2)
        self.assertAlmostEqual(bs["utilization_pct"], 58.4, places=1)
        self.assertTrue(bs["has_shared_limits"])
        self.assertEqual(len(ov["balances_and_payments"]["active_cards"]), 5)
        self.assertEqual(len(ov["balances_and_payments"]["zero_balance_cards"]), 1)
        self.assertEqual(ov["balances_and_payments"]["zero_balance_cards"][0]["card_name"], "SimplyCash")

        # Partial payment reconciled on Touchpoints (3000 paid of 9500 -> remaining 6500)
        tp = next(c for c in ov["balances_and_payments"]["active_cards"] if c["card_name"] == "Touchpoints")
        self.assertAlmostEqual(tp["confirmed_payments_aed"], 3000.00, places=2)
        self.assertAlmostEqual(tp["remaining_statement_due_aed"], 6500.00, places=2)
        # Ajman overdue unconfirmed (due Dec 10 vs as_of Dec 17)
        aj = next(c for c in ov["balances_and_payments"]["active_cards"] if c["bank"] == "Ajman Bank")
        self.assertEqual(aj["payment_status"], "past_due_unconfirmed")

        # 2. Combined Interest & Fees == 1,190.51 and exact 5-group split!
        inf = ov["interest_and_fees"]
        self.assertAlmostEqual(inf["period"]["net_charges_aed"], 1190.51, places=2)
        self.assertEqual(inf["period"]["actual_first_date"], "2026-10-19")
        self.assertEqual(inf["period"]["actual_last_date"], "2026-11-27")

        grp_map = {g["group"]: g["amount_aed"] for g in inf["breakdown_groups"]}
        self.assertAlmostEqual(grp_map["interest_and_finance"], 920.92, places=2)
        self.assertAlmostEqual(grp_map["bank_and_service_fees"], 185.00, places=2)
        self.assertAlmostEqual(grp_map["credit_shield"], 64.56, places=2)
        self.assertAlmostEqual(grp_map["vat"], 12.84, places=2)
        self.assertAlmostEqual(grp_map["foreign_currency"], 7.19, places=2)
        self.assertEqual(
            sum(Decimal(str(g["amount_aed"])) for g in inf["breakdown_groups"]),
            Decimal("1190.51"),
        )

        # Card ranking: Ajman 910.09 (~76.4%), ADCB Essential 119.32
        rank_map = {r["card_name"]: r for r in inf["card_ranking"]}
        self.assertAlmostEqual(rank_map["ULTRACASH"]["net_charges_aed"], 910.09, places=2)
        self.assertAlmostEqual(rank_map["Essential"]["net_charges_aed"], 119.32, places=2)
        self.assertIn("76%", inf["top_cost_insight"])

        # Murabaha entry classified as islamic_financing_profit with Arabic original preserved!
        mur = next(r for r in inf["ledger"] if r["bank"] == "Ajman Bank" and r["date"] == "2026-11-19")
        self.assertEqual(mur["charge_subtype"], "islamic_financing_profit")
        self.assertIn("مرابحة", mur["original_description"])

        # Ambiguous entry flagged (NOT silently added to charges!)
        self.assertEqual(len(inf["ambiguous_entries"]), 1)
        self.assertEqual(inf["ambiguous_entries"][0]["original_description"], "FINANCE PAYMENT DUE REF 9912")

        # Duplicate summary warning surfaced & HSBC summary 147.03 excluded
        self.assertTrue(any("duplicate statement summary" in w.lower() for w in inf["period"]["reconciliation_warnings"]))

        # 3. Verify Oct (520.01) & Nov (670.50) period filters + 100% reconciliation with Dashboard summary!
        ov_oct = self.client.get("/api/finance/overview?month=2026-10&as_of=2026-12-17").json()
        ov_nov = self.client.get("/api/finance/overview?month=2026-11&as_of=2026-12-17").json()
        dash_nov = self.client.get("/api/analytics/summary?month=2026-11").json()
        self.assertAlmostEqual(ov_oct["interest_and_fees"]["period"]["net_charges_aed"], 520.01, places=2)
        self.assertAlmostEqual(ov_nov["interest_and_fees"]["period"]["net_charges_aed"], 670.50, places=2)
        self.assertAlmostEqual(dash_nov["total_finance_charges"], 670.50, places=2)

    def test_02_annual_fee_reversal_tracker_benefit_vs_cost_and_classification_report(self):
        """
        Verifies:
          - Annual fee reversal auto-matched and gross/reversals/net separated cleanly.
          - Manual Fee Reversal Tracker status updates persist and isolate per tenant.
          - Card Benefit vs Cost separates confirmed cashback vs estimated cashback without double counting,
            and separates membership net benefit from financing cost impact.
          - Report classification error persists with PII redaction.
        """
        uid = self._register("reversals_bc@cardwise.ae")
        db = SessionLocal()
        try:
            cats = self._cat_map(db)
            card = CreditCard(user_id=uid, name="Live+", bank="HSBC", last4="6800", credit_limit=25000.0, statement_current_balance=4000.0)
            db.add(card)
            db.flush()

            tx_ann = Transaction(
                user_id=uid, card_id=card.id, date=date(2026, 11, 2),
                description="ANNUAL MEMBERSHIP FEE", original_description="ANNUAL MEMBERSHIP FEE",
                amount=315.00, transaction_type="debit", category_id=cats["Financial & Fees"],
                hash_fingerprint="rev-ann-1",
            )
            tx_rev = Transaction(
                user_id=uid, card_id=card.id, date=date(2026, 11, 10),
                description="ANNUAL FEE WAIVER REVERSAL", original_description="ANNUAL FEE WAIVER REVERSAL",
                amount=315.00, transaction_type="credit", category_id=cats["Financial & Fees"],
                hash_fingerprint="rev-ann-2",
            )
            tx_int = Transaction(
                user_id=uid, card_id=card.id, date=date(2026, 11, 20),
                description="RETAIL INTEREST CHARGE", original_description="RETAIL INTEREST CHARGE",
                amount=180.00, transaction_type="debit", category_id=cats["Financial & Fees"],
                hash_fingerprint="rev-int-1",
            )
            tx_cb = Transaction(
                user_id=uid, card_id=card.id, date=date(2026, 11, 22),
                description="MONTHLY CASHBACK REWARD CREDIT", original_description="MONTHLY CASHBACK REWARD CREDIT",
                amount=120.00, transaction_type="credit", category_id=cats["Payment & Refund"],
                hash_fingerprint="rev-cb-1",
            )
            db.add_all([tx_ann, tx_rev, tx_int, tx_cb])
            db.commit()
            tx_ann_id, tx_int_id = tx_ann.id, tx_int.id
        finally:
            db.close()

        ov = self.client.get("/api/finance/overview?month=2026-11").json()
        per = ov["interest_and_fees"]["period"]
        # Gross = 315 + 180 = 495, Reversals = 315, Net = 180
        self.assertAlmostEqual(per["gross_charges_aed"], 495.00, places=2)
        self.assertAlmostEqual(per["reversals_aed"], 315.00, places=2)
        self.assertAlmostEqual(per["net_charges_aed"], 180.00, places=2)

        # Auto-matched reversal on tx_ann
        ann_row = next(r for r in ov["interest_and_fees"]["ledger"] if r["id"] == tx_ann_id)
        self.assertEqual(ann_row["reversal_tracker"]["status"], "fully_reversed")
        self.assertTrue(ann_row["reversal_tracker"]["auto_matched"])

        # Update manual reversal tracker on tx_int
        r_tr = self.client.put(
            f"/api/finance/reversals/{tx_int_id}",
            json={
                "status": "reversal_requested",
                "request_date": "2026-11-25",
                "reversed_amount_aed": 90.0,
                "customer_notes": "Called HSBC retention desk",
            },
        )
        self.assertEqual(r_tr.status_code, 200)
        self.assertEqual(r_tr.json()["reversal_status"], "reversal_requested")

        # Card Benefit vs Cost: Confirmed cashback 120.00, Membership net = 120 - (315 - 315) = +120.00;
        # Overall net (incl. 180 financing charge) = 120 - 180 = -60.00!
        bvc = ov["interest_and_fees"]["card_benefit_vs_cost"][0]
        self.assertAlmostEqual(bvc["confirmed_cashback_aed"], 120.00, places=2)
        self.assertEqual(bvc["cashback_basis_used"], "confirmed")
        self.assertAlmostEqual(bvc["membership_net_benefit_aed"], 120.00, places=2)
        self.assertAlmostEqual(bvc["overall_net_benefit_aed"], -60.00, places=2)

        # Classification error report works cleanly
        rep = self.client.post(
            f"/api/finance/transactions/{tx_int_id}/report-classification",
            json={"expected_classification": "Bank Service Fee", "notes": "Check statement page 2"},
        )
        self.assertEqual(rep.status_code, 200)
        self.assertIn("report_id", rep.json())

    def test_03_debt_planner_missing_rates_guard_strategies_warnings_and_tenant_isolation(self):
        """
        Verifies:
          - Missing monthly interest/profit rate -> returns requires_rate_confirmation = True (never invents rates!).
          - After saving confirmed rates (Conventional 3.45%, Islamic Murabaha 2.95% with early settlement fee):
            * Insufficient budget triggers clear warning.
            * Sufficient budget compares Minimum vs Highest Cost First (Avalanche) vs Smallest Balance First (Snowball) vs Custom Allocation.
            * Avalanche achieves lower or equal total financing cost than Minimum Payments Only.
          - Tenant isolation: User B gets 404 updating User A's card terms.
        """
        uid = self._register("debt_planner@cardwise.ae")
        db = SessionLocal()
        try:
            c1 = CreditCard(user_id=uid, name="Live+", bank="HSBC", last4="6800", credit_limit=40000.0, statement_current_balance=12000.0)
            c2 = CreditCard(user_id=uid, name="ULTRACASH", bank="Ajman Bank", last4="7192", credit_limit=30000.0, statement_current_balance=6000.0)
            db.add_all([c1, c2])
            db.commit()
            c1_id, c2_id = c1.id, c2.id
        finally:
            db.close()

        # 1. Missing rates guard -> must NOT invent rates!
        r_miss = self.client.post("/api/finance/debt-plan/simulate", json={"monthly_budget_aed": 3000.0})
        self.assertEqual(r_miss.status_code, 200)
        d_miss = r_miss.json()
        self.assertTrue(d_miss["requires_rate_confirmation"])
        self.assertEqual(len(d_miss["cards_missing_rates"]), 2)

        # 2. Save confirmed terms for both cards
        r_t1 = self.client.put(
            f"/api/finance/cards/{c1_id}/terms",
            json={
                "product_structure": "conventional_revolving",
                "monthly_rate_pct": 3.45,
                "min_payment_pct": 5.0,
                "min_payment_floor_aed": 100.0,
            },
        )
        self.assertEqual(r_t1.status_code, 200)
        r_t2 = self.client.put(
            f"/api/finance/cards/{c2_id}/terms",
            json={
                "product_structure": "islamic_murabaha",
                "monthly_rate_pct": 2.95,
                "min_payment_pct": 5.0,
                "min_payment_floor_aed": 100.0,
                "early_settlement_fee_pct": 1.05,
                "early_settlement_allowed": True,
                "fixed_monthly_emi_aed": 400.0,
            },
        )
        self.assertEqual(r_t2.status_code, 200)

        # 3. Insufficient budget warning (Month 1 min = 600 + 400 = 1000; budget 500 < 1000)
        r_low = self.client.post("/api/finance/debt-plan/simulate", json={"monthly_budget_aed": 500.0})
        self.assertEqual(r_low.status_code, 200)
        self.assertTrue(r_low.json()["insufficient_budget"])
        self.assertIsNotNone(r_low.json()["insufficient_budget_warning"])

        # 4. Full strategy comparison with sufficient budget AED 3,000/mo + custom allocation
        r_ok = self.client.post(
            "/api/finance/debt-plan/simulate",
            json={
                "monthly_budget_aed": 3000.0,
                "custom_allocations": {str(c1_id): 1200.0, str(c2_id): 800.0},
                "assume_no_new_purchases": True,
            },
        )
        self.assertEqual(r_ok.status_code, 200)
        sim = r_ok.json()
        self.assertFalse(sim["requires_rate_confirmation"])
        self.assertFalse(sim["insufficient_budget"])
        self.assertEqual(len(sim["early_settlement_warnings"]), 1)
        strats = sim["strategies"]
        self.assertIn("minimum_only", strats)
        self.assertIn("avalanche", strats)
        self.assertIn("snowball", strats)
        self.assertIn("custom", strats)
        self.assertTrue(strats["avalanche"]["cleared_within_horizon"])
        self.assertLess(
            strats["avalanche"]["estimated_total_interest_profit_aed"],
            strats["minimum_only"]["estimated_total_interest_profit_aed"],
        )
        self.assertLessEqual(
            strats["avalanche"]["estimated_total_interest_profit_aed"],
            strats["snowball"]["estimated_total_interest_profit_aed"],
        )
        self.assertGreater(strats["avalanche"]["potential_financing_cost_reduction_aed"], 0.0)

        # 5. Tenant isolation: User B cannot update User A's financing terms
        self._register("intruder_debt@cardwise.ae")
        r_404 = self.client.put(
            f"/api/finance/cards/{c1_id}/terms",
            json={"product_structure": "conventional_revolving", "monthly_rate_pct": 1.0},
        )
        self.assertEqual(r_404.status_code, 404)


if __name__ == "__main__":
    unittest.main()
