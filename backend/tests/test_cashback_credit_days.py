"""
Automated tests for the lightweight Maximum Credit Days feature inside
Cashback Optimiser → "Which Card Should I Use?" (`POST /api/cashback/recommend-credit-days`).
"""

import os
import sys
import tempfile
import unittest
import uuid
from datetime import date, datetime

if "DATABASE_URL" not in os.environ:
    _TMP_DIR = tempfile.mkdtemp(prefix="cardwise_credit_days_test_")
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
from app.models import CreditCard, StatementImport
from app.services.credit_days_service import CreditDaysService


class TestCashbackCreditDays(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        startup_populate_defaults()

    def setUp(self):
        reset_rate_limits()
        self._orig_enforce = config.BILLING_ENFORCE_LIMITS
        self.client = TestClient(app)
        email = f"creditdays_{uuid.uuid4().hex[:8]}@example.com"
        res = self.client.post(
            "/api/auth/register",
            json={
                "email": email,
                "password": "Password123!",
                "full_name": "Credit Days User",
            },
        )
        self.assertEqual(res.status_code, 201, res.text)
        self.user_id = res.json()["id"]

    def tearDown(self):
        config.BILLING_ENFORCE_LIMITS = self._orig_enforce

    def _add_card(self, db, user_id, **kwargs) -> CreditCard:
        defaults = dict(
            user_id=user_id,
            name="Test Card",
            bank="ADCB",
            last4="1111",
            credit_limit=20000.0,
            billing_cycle_day=1,
            billing_cycle_day_verified=False,
            payment_due_day=25,
            is_active=True,
            card_status="active",
        )
        defaults.update(kwargs)
        card = CreditCard(**defaults)
        db.add(card)
        db.commit()
        db.refresh(card)
        return card

    def test_ranking_flips_before_vs_after_statement_closing_date(self):
        db = SessionLocal()
        try:
            # Card A closes on the 10th, due 25 days later
            self._add_card(
                db,
                self.user_id,
                name="Card A",
                bank="FAB",
                last4="1010",
                statement_period_end=date(2026, 11, 10),
                statement_due_date=date(2026, 12, 5),
            )
            # Card B closes on the 20th, due 25 days later
            self._add_card(
                db,
                self.user_id,
                name="Card B",
                bank="ADCB",
                last4="2020",
                statement_period_end=date(2026, 11, 20),
                statement_due_date=date(2026, 12, 15),
            )

            svc = CreditDaysService(db=db, user_id=self.user_id, as_of=date(2026, 12, 12))

            # On Dec 12: Card A just closed (next close Jan 10 -> due Feb 4 = 54 days)
            #            Card B closes soon (Dec 20 -> due Jan 14 = 33 days)
            res_after_a = svc.recommend_for_purchase_date(purchase_date=date(2026, 12, 12))
            self.assertEqual(res_after_a["eligible_count"], 2)
            self.assertEqual(res_after_a["recommended_card"]["last4"], "1010")
            self.assertEqual(res_after_a["recommended_card"]["estimated_repayment_days"], 54)
            self.assertEqual(res_after_a["recommended_card"]["expected_payment_date"], "2027-02-04")
            self.assertEqual(res_after_a["ranked_cards"][1]["last4"], "2020")
            self.assertEqual(res_after_a["ranked_cards"][1]["estimated_repayment_days"], 33)

            # On Dec 22: Card B just closed (next close Jan 20 -> due Feb 14 = 54 days)
            #            Card A closes Jan 10 -> due Feb 4 = 44 days
            res_after_b = svc.recommend_for_purchase_date(purchase_date=date(2026, 12, 22))
            self.assertEqual(res_after_b["recommended_card"]["last4"], "2020")
            self.assertEqual(res_after_b["recommended_card"]["estimated_repayment_days"], 54)
            self.assertEqual(res_after_b["ranked_cards"][1]["last4"], "1010")
            self.assertEqual(res_after_b["ranked_cards"][1]["estimated_repayment_days"], 44)
        finally:
            db.close()

    def test_month_end_closing_clamping_and_leap_year(self):
        db = SessionLocal()
        try:
            # Card closes on 31st, verified Jan 31 -> Feb 25 (25 days grace)
            self._add_card(
                db,
                self.user_id,
                name="Month End Card",
                bank="HSBC",
                last4="3131",
                statement_period_end=date(2027, 1, 31),
                statement_due_date=date(2027, 2, 25),
            )
            svc = CreditDaysService(db=db, user_id=self.user_id, as_of=date(2027, 2, 10))

            # Non-leap year Feb 10: clamps closing to Feb 28 -> due Mar 25 (43 days)
            r_feb = svc.recommend_for_purchase_date(purchase_date=date(2027, 2, 10))
            rec = r_feb["recommended_card"]
            self.assertEqual(rec["expected_statement_closing_date"], "2027-02-28")
            self.assertEqual(rec["expected_payment_date"], "2027-03-25")
            self.assertEqual(rec["estimated_repayment_days"], 43)
            self.assertTrue(rec["month_end_adjusted"])
            self.assertFalse(rec["posting_near_cutoff"])

            # Non-leap year Feb 28 (exact closing day): conservative due Mar 25 (25 days),
            # near-cutoff flag True, and next cycle restores true closing day Mar 31 -> Apr 25 (56 days)
            r_cutoff = svc.recommend_for_purchase_date(purchase_date=date(2027, 2, 28))
            rec_c = r_cutoff["recommended_card"]
            self.assertEqual(rec_c["estimated_repayment_days"], 25)
            self.assertEqual(rec_c["expected_payment_date"], "2027-03-25")
            self.assertTrue(rec_c["posting_near_cutoff"])
            self.assertEqual(rec_c["possible_next_cycle_payment_date"], "2027-04-25")
            self.assertEqual(rec_c["possible_next_cycle_repayment_days"], 56)

            # Leap year Feb 28, 2028: clamps closing to Feb 29 (1 day away -> near cutoff!)
            r_leap = svc.recommend_for_purchase_date(purchase_date=date(2028, 2, 28))
            rec_l = r_leap["recommended_card"]
            self.assertEqual(rec_l["expected_statement_closing_date"], "2028-02-29")
            self.assertEqual(rec_l["expected_payment_date"], "2028-03-25")
            self.assertEqual(rec_l["estimated_repayment_days"], 26)
            self.assertTrue(rec_l["posting_near_cutoff"])
        finally:
            db.close()

    def test_unverified_cards_never_guessed_and_return_billing_dates_unavailable(self):
        db = SessionLocal()
        try:
            # 1. Default unverified card (billing_cycle_day=1, payment_due_day=25, no statement)
            self._add_card(db, self.user_id, name="Unimported Card", bank="Mashreq", last4="9001")
            # 2. Has closing date only, missing verified payment due date
            self._add_card(
                db,
                self.user_id,
                name="No Due Date Card",
                bank="ENBD",
                last4="9002",
                statement_period_end=date(2026, 11, 15),
                statement_due_date=None,
            )
            # 3. Has due date only, missing verified closing date
            self._add_card(
                db,
                self.user_id,
                name="No Close Date Card",
                bank="DIB",
                last4="9003",
                statement_period_end=None,
                statement_due_date=date(2026, 12, 10),
            )
            # 4. Archived card should be excluded entirely
            self._add_card(
                db,
                self.user_id,
                name="Archived Card",
                bank="CBD",
                last4="9004",
                is_active=False,
                card_status="archived",
                statement_period_end=date(2026, 11, 15),
                statement_due_date=date(2026, 12, 10),
            )

            svc = CreditDaysService(db=db, user_id=self.user_id, as_of=date(2026, 12, 18))
            res = svc.recommend_for_purchase_date()
            self.assertFalse(res["has_eligible_cards"])
            self.assertIsNone(res["recommended_card"])
            self.assertEqual(res["eligible_count"], 0)
            self.assertEqual(res["unavailable_count"], 3)
            for row in res["unavailable_cards"]:
                self.assertEqual(row["status"], "billing_dates_unavailable")
                self.assertEqual(row["status_label"], "Billing dates unavailable")
        finally:
            db.close()

    def test_out_of_order_statement_imports_match_grace_period(self):
        db = SessionLocal()
        try:
            # Card with statement_due_date from Nov statement (Dec 5), while Dec statement was imported earlier
            card = self._add_card(
                db,
                self.user_id,
                name="Ajman Card",
                bank="Ajman",
                last4="7192",
                statement_due_date=date(2026, 12, 5),
            )
            db.add(
                StatementImport(
                    user_id=self.user_id,
                    card_id=card.id,
                    filename="Dec.pdf",
                    file_format="pdf",
                    date_range_start=date(2026, 11, 11),
                    date_range_end=date(2026, 12, 10),
                    import_timestamp=datetime(2026, 12, 14, 6, 0, 0),
                )
            )
            db.add(
                StatementImport(
                    user_id=self.user_id,
                    card_id=card.id,
                    filename="Nov.pdf",
                    file_format="pdf",
                    date_range_start=date(2026, 10, 11),
                    date_range_end=date(2026, 11, 10),
                    import_timestamp=datetime(2026, 12, 16, 6, 0, 0),
                )
            )
            db.commit()

            svc = CreditDaysService(db=db, user_id=self.user_id, as_of=date(2026, 12, 18))
            res = svc.recommend_for_purchase_date(purchase_date=date(2026, 12, 18))
            self.assertEqual(res["eligible_count"], 1)
            rec = res["recommended_card"]
            self.assertEqual(rec["verified_closing_day"], 10)
            self.assertEqual(rec["verified_grace_days"], 25)
            self.assertEqual(rec["expected_payment_date"], "2027-02-04")
            self.assertEqual(rec["estimated_repayment_days"], 48)
        finally:
            db.close()

    def test_api_endpoint_auth_tenant_isolation_entitlement_and_optional_inputs(self):
        db = SessionLocal()
        try:
            self._add_card(
                db,
                self.user_id,
                name="User A Card",
                bank="HSBC",
                last4="4392",
                statement_period_end=date(2026, 11, 14),
                statement_due_date=date(2026, 12, 10),
            )
        finally:
            db.close()

        # Empty body works (defaults purchase_date to today, amount optional)
        res = self.client.post("/api/cashback/recommend-credit-days", json={})
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        self.assertTrue(data["has_eligible_cards"])
        self.assertEqual(data["recommended_card"]["last4"], "4392")
        self.assertIsNone(data["query"]["amount_aed"])
        self.assertIn("do not guarantee", data["warning"].lower())

        # Optional future date + optional amount
        res_future = self.client.post(
            "/api/cashback/recommend-credit-days",
            json={"purchase_date": "2027-01-15", "amount_aed": 1250.5},
        )
        self.assertEqual(res_future.status_code, 200, res_future.text)
        df = res_future.json()
        self.assertEqual(df["query"]["purchase_date"], "2027-01-15")
        self.assertEqual(df["query"]["amount_aed"], 1250.5)
        self.assertEqual(df["recommended_card"]["expected_statement_closing_date"], "2027-02-14")
        self.assertEqual(df["recommended_card"]["expected_payment_date"], "2027-03-12")
        self.assertEqual(df["recommended_card"]["estimated_repayment_days"], 56)

        # Tenant isolation: second user cannot see first user's cards
        client_b = TestClient(app)
        reg_b = client_b.post(
            "/api/auth/register",
            json={
                "email": f"otheruser_{uuid.uuid4().hex[:8]}@example.com",
                "password": "Password123!",
                "full_name": "Other User",
            },
        )
        self.assertEqual(reg_b.status_code, 201)
        res_b = client_b.post("/api/cashback/recommend-credit-days", json={})
        self.assertEqual(res_b.status_code, 200)
        self.assertEqual(res_b.json()["eligible_count"], 0)
        self.assertEqual(res_b.json()["unavailable_count"], 0)

        # Pro entitlement enforcement when enabled
        config.BILLING_ENFORCE_LIMITS = True
        res_locked = self.client.post("/api/cashback/recommend-credit-days", json={})
        self.assertEqual(res_locked.status_code, 402)
        config.BILLING_ENFORCE_LIMITS = self._orig_enforce

        # Unauthenticated request returns 401
        anon_client = TestClient(app)
        res_anon = anon_client.post("/api/cashback/recommend-credit-days", json={})
        self.assertEqual(res_anon.status_code, 401)


if __name__ == "__main__":
    unittest.main()
