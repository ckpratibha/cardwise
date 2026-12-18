"""
CardWise SaaS Phase 3 — Automated UAE Bank PDF Parser Regression & Issue Report Suite.

Builds real minimal `%PDF-1.4` statements in-memory (readable by pypdf & pdfplumber)
for every major UAE bank so parser fixes never regress:
  - ADCB (vector-labeled summary stack, Total Amount Due vs Total Outstanding,
    undated CREDIT CARD LOAN / PERSONAL PAYMENT PLAN / BALANCE TRANSFER installments,
    and automatic reconciliation of unitemized Fees & Finance Charges)
  - HSBC UAE ((cid:N) font glyph decoding, split CIP installment rows, DCC fee totals,
    standalone "-" VAT dashes, alphanumeric payment refs, Page 1 wrapped summary boxes)
  - Standard Chartered (DD MON YYYY without year leak, preserving Payment Received,
    stopping at "- End of Statement -", rejecting "1- Interest = AED 10,000")
  - Mashreq (trailing minus credits "6,030.00 -", Deal Summary EPP rows, trailing ref strip)
  - Emirates NBD (ENBD), Dubai Islamic Bank (DIB), CBD, and RAKBANK
    (bank auto-detection, Islamic Murabaha/Takaful finance charges, 0% IPP / Smart Cash /
    CBD Easy Pay / Salam Finance installments, FX info line filtering)
  - Parsing Issue Report API (auth, tenant isolation, automatic PII redaction)
"""

import os
import sys
import tempfile
import unittest
from datetime import date

if "DATABASE_URL" not in os.environ:
    _TMP_DIR = tempfile.mkdtemp(prefix="cardwise_phase3_test_")
    os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP_DIR, 'test_cardwise.db')}"
    os.environ["CARDWISE_SECRET_KEY_PATH"] = os.path.join(_TMP_DIR, "test_secret.key")
    os.environ["CARDWISE_JWT_KEY_PATH"] = os.path.join(_TMP_DIR, "test_jwt.key")
    os.environ["APP_ENV"] = "development"

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi.testclient import TestClient
from app.auth import reset_rate_limits
from app.categorization.engine import CategorizationEngine, INSTALLMENT_REGEX, NON_INSTALLMENT_TRANSFER_REGEX
from app.database import SessionLocal
from app.main import app, startup_populate_defaults
from app.parsers.base import (
    ParsedTransaction,
    filter_offsetting_contra_pairs,
    parse_flexible_date,
)
from app.parsers.csv_parser import CSVStatementParser
from app.parsers.pdf_parser import PDFStatementParser, decode_cid_text, detect_uae_bank
from app.models import CreditCard, Transaction, User
from app.services.financial_aggregation import FinancialAggregationService
from app.services.insights_engine import SavingsInsightsEngine
from app.routers.analytics import FINANCE_CHARGE_RE
from app.routers.issues import redact_pii


def build_synthetic_pdf(pages_lines) -> bytes:
    """Build a valid multi-page %PDF-1.4 document with Helvetica text lines for pdfplumber."""
    objects = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    page_ids = []

    for lines in pages_lines:
        stream_cmds = [b"BT", b"/F1 10 Tf"]
        y = 770
        for ln in lines:
            esc = (
                str(ln)
                .replace("\\", "\\\\")
                .replace("(", "\\(")
                .replace(")", "\\)")
            ).encode("latin-1", errors="ignore")
            stream_cmds.append(f"1 0 0 1 36 {y} Tm (".encode("ascii") + esc + b") Tj")
            y -= 14
        stream_cmds.append(b"ET")
        stream_bytes = b"\n".join(stream_cmds)
        content_id = add_obj(
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )
        # Placeholder for Pages parent id (filled after)
        page_ids.append((content_id, None))

    pages_obj_num = len(objects) + len(page_ids) + 1
    actual_page_ids = []
    for content_id, _ in page_ids:
        pid = add_obj(
            f"<< /Type /Page /Parent {pages_obj_num} 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {content_id} 0 R >>".encode("ascii")
        )
        actual_page_ids.append(pid)

    kids_str = " ".join(f"{pid} 0 R" for pid in actual_page_ids)
    pages_id = add_obj(
        f"<< /Type /Pages /Kids [{kids_str}] /Count {len(actual_page_ids)} >>".encode("ascii")
    )
    assert pages_id == pages_obj_num
    catalog_id = add_obj(f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii"))

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("ascii"))
        out.extend(body)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


class TestUAEBankParsersPhase3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        startup_populate_defaults()

    def setUp(self):
        reset_rate_limits()

    def test_01_adcb_summary_installments_and_finance_reconciliation(self):
        pdf_bytes = build_synthetic_pdf([
            [
                "ADCB CREDIT CARD STATEMENT",
                "XXXXXXXXXXXX3885",
                "05/11/26",
                "CUSTOMER NAME",
                "DUBAI 30/11/26",
                "2,057.36",
                "2,057.36",
                "9,273.88",
                "15,000.00",
                "12,004.56",
                "2,850.00",
                "0.00",
                "119.32",
                "9,273.88",
                "PREVIOUS BALANCE OUTSTANDING 12004.56",
                "22/10/2026 SR46397081 PPP Processing Fee 50.00",
                "22/10/2026 VAT ON SR46397081 PPP Processing Fe 2.50",
                "30/10/2026 PAYMENT RECEIVED, THANK YOU 2850.00 CR",
                "05/11/2026 NEW BALANCE OUTSTANDING 9273.88",
                "CREDIT CARD LOAN (08/12) 552.27",
                "PENDING INSTALLMENTS - 04",
                "PERSONAL PAYMENT PLAN TEJASVI STAR BUSINESS(05/06) 1131.27",
                "PENDING INSTALLMENTS - 01",
                "BALANCE TRANSFER BT from BBME SR 467178(01/06) 750.00",
                "PENDING INSTALLMENTS - 05",
            ]
        ])
        txs, meta = PDFStatementParser(card_id=1).parse(pdf_bytes)
        self.assertEqual(meta["detected_bank"], "ADCB")
        summ = meta["statement_summary"]
        self.assertEqual(summ["payment_due_date"], date(2026, 11, 30))
        self.assertEqual(summ["total_due"], 2057.36)
        self.assertEqual(summ["min_due"], 2057.36)
        self.assertEqual(summ["current_balance"], 9273.88)

        descs = [t.cleaned_description for t in txs]
        # Must NEVER include NEW BALANCE OUTSTANDING as a transaction
        self.assertFalse(any("NEW BALANCE OUTSTANDING" in d.upper() for d in descs))
        # Must extract all 3 ADCB undated installment plans + reconciled 66.82 finance charge
        self.assertTrue(any("CREDIT CARD LOAN (08/12)" in d for d in descs))
        self.assertTrue(any("PERSONAL PAYMENT PLAN TEJASVI STAR BUSINESS (05/06)" in d for d in descs))
        self.assertTrue(any("BALANCE TRANSFER BT from BBME SR 467178 (01/06)" in d for d in descs))
        reconciled = [t for t in txs if "Statement Summary" in t.cleaned_description]
        self.assertEqual(len(reconciled), 1)
        self.assertEqual(reconciled[0].amount, 66.82)

    def test_02_hsbc_cid_decoding_cip_dcc_and_alphanumeric_refs(self):
        self.assertEqual(decode_cid_text("(cid:72)(cid:83)(cid:66)(cid:67)"), "HSBC")

        pdf_bytes = build_synthetic_pdf([
            [
                "HSBC Bank Middle East Limited",
                "HSBC Live+ Credit Card Statement",
                "Total Outstanding",
                "on",
                "Statement Date (1) AED 28,120.78",
                "Payment Due Date",
                "10 December 2026",
                "Total Amount",
                "payable for",
                "this statement ( 2)",
                "AED 1,902.02",
                "Minimum Payment",
                "Due ( 3)",
                "Credit Card Number AED 1,543.74",
            ],
            [
                "Details of your transactions this month",
                "15-Oct-26 16-Oct-26 CASHBACK 36.90 CR 36.90CR",
                "-",
                "09-Nov-26 09-Nov-26 T747783583 5,500.00 CR 5,500.00CR",
                "-",
                "CIP 451000025748 932.69 932.69",
                "14-Nov-26 14-Nov-26",
                "23RD OF 48 INSTALLMENT",
                "-",
                "23-Oct-26 24-Oct-26 LOVABLE LOVABLE.DEV DE 95.00",
                "STND PROC. FEE FOR DCC TRNX 1.09 0.05 97.14",
                "-",
                "08-Nov-26 09-Nov-26 CAREEM FOOD Dubai AE 54.00 54.00",
                "-",
            ],
        ])
        txs, meta = PDFStatementParser(card_id=2).parse(pdf_bytes)
        self.assertEqual(meta["detected_bank"], "HSBC UAE")
        summ = meta["statement_summary"]
        self.assertEqual(summ["payment_due_date"], date(2026, 12, 10))
        self.assertEqual(summ["total_due"], 1902.02)
        self.assertEqual(summ["min_due"], 1543.74)
        self.assertEqual(summ["current_balance"], 28120.78)
        self.assertEqual(len(txs), 5)

        by_amt = {t.amount: t for t in txs}
        self.assertIn(5500.0, by_amt)
        self.assertEqual(by_amt[5500.0].transaction_type, "credit")
        self.assertEqual(by_amt[5500.0].cleaned_description, "T747783583")
        self.assertIn(932.69, by_amt)
        self.assertIn("23RD OF 48 INSTALLMENT", by_amt[932.69].cleaned_description)
        self.assertIn(97.14, by_amt)
        self.assertEqual(by_amt[97.14].cleaned_description, "LOVABLE LOVABLE.DEV DE")

    def test_03_standard_chartered_end_of_statement_and_bullet_guard(self):
        self.assertIsNone(parse_flexible_date("1-"))
        self.assertIsNone(parse_flexible_date("2)"))

        pdf_bytes = build_synthetic_pdf([
            [
                "STANDARD CHARTERED Credit Card Statement",
                "Payment Due Date : 14 DEC 2026",
                "New Balance : AED 15,740.28",
                "Minimum Amount Due : AED 158.00",
                "30 OCT 2026 ASAS GENRAL TRADING LL, DUBAI, AE 2,849.00",
                "13 NOV 2026 Payment Received 4,090.00CR",
                "15 NOV 2026 RAZ*Spardha Learnings Pri, Pune MH, IN AED 60.00 62.48",
                "Exch Rate: 1.000000 AED Amount : 60.00",
                "Mark Up %: 4.14 AED Mark Up Amount: 2.48",
                "- End of Statement -",
            ],
            [
                "Important Information",
                "1- Interest = AED 10,000",
                "15 NOV 2026 FAKE BACK PAGE EXAMPLE 999.00",
            ],
        ])
        txs, meta = PDFStatementParser(card_id=3).parse(pdf_bytes)
        self.assertEqual(meta["detected_bank"], "Standard Chartered")
        self.assertEqual(len(txs), 3)
        # Ensure year "2026" did NOT leak into descriptions and Payment Received survived
        self.assertEqual(txs[0].cleaned_description, "ASAS GENRAL TRADING LL, DUBAI, AE")
        self.assertEqual(txs[1].cleaned_description, "Payment Received")
        self.assertEqual(txs[1].transaction_type, "credit")
        self.assertEqual(txs[2].amount, 62.48)

    def test_04_mashreq_enbd_dib_cbd_rakbank_coverage(self):
        # Mashreq trailing minus + Deal Summary EPP
        mashreq_pdf = build_synthetic_pdf([
            [
                "MASHREQ BANK Credit Card Statement",
                "Payment Due Date 25/12/2026",
                "Total Payment Due AED 4,120.50",
                "10/11/2026 CARREFOUR DUBAI 1728909385 245.50",
                "12/11/2026 PAYMENT RECEIVED THANK YOU 6,030.00 -",
                "DEAL SUMMARY",
                "EPP 23/09/26 18,255.00 0.00 -12,169.96 4 6 -3,042.49 23/02/27",
            ]
        ])
        m_txs, m_meta = PDFStatementParser(card_id=4).parse(mashreq_pdf)
        self.assertEqual(m_meta["detected_bank"], "Mashreq")
        self.assertEqual(len(m_txs), 3)
        self.assertEqual(m_txs[0].cleaned_description, "CARREFOUR DUBAI")
        self.assertEqual(m_txs[1].transaction_type, "credit")
        self.assertEqual(m_txs[1].amount, 6030.0)
        self.assertIn("EPP Easy Payment Plan (2/6)", m_txs[2].cleaned_description)

        # ENBD statement
        enbd_pdf = build_synthetic_pdf([
            [
                "EMIRATES NBD Credit Card Statement",
                "Payment Due Date 20/12/2026",
                "Total Amount Due AED 3,250.00",
                "Minimum Amount Due AED 162.50",
                "02/11/2026 ENOC STATION 1042 DUBAI AE 140.00",
                "05/11/2026 0% IPP AMAZON ELECTRONICS (03/12) 450.00",
                "08/11/2026 INWARD IPP PAYMENT RECEIVED 2,000.00 CR",
            ]
        ])
        e_txs, e_meta = PDFStatementParser(card_id=5).parse(enbd_pdf)
        self.assertEqual(e_meta["detected_bank"], "Emirates NBD")
        self.assertEqual(e_meta["statement_summary"]["payment_due_date"], date(2026, 12, 20))
        self.assertEqual(e_meta["statement_summary"]["total_due"], 3250.0)
        self.assertEqual(len(e_txs), 3)

        # DIB Islamic statement (Murabaha Profit, Takaful, Salam Finance)
        dib_pdf = build_synthetic_pdf([
            [
                "DUBAI ISLAMIC BANK AL ISLAMI CREDIT CARD",
                "Payment Due Date 18/12/2026",
                "Total Due Amount AED 2,180.00",
                "04/11/2026 MURABAHA PROFIT CHARGE 85.40",
                "04/11/2026 TAKAFUL SHIELD FEE 22.10",
                "06/11/2026 SALAM FINANCE INSTALLMENT (02/12) 600.00",
            ]
        ])
        d_txs, d_meta = PDFStatementParser(card_id=6).parse(dib_pdf)
        self.assertEqual(d_meta["detected_bank"], "Dubai Islamic Bank")
        self.assertEqual(d_meta["statement_summary"]["total_due"], 2180.0)
        self.assertTrue(FINANCE_CHARGE_RE.search(d_txs[0].cleaned_description))
        self.assertTrue(FINANCE_CHARGE_RE.search(d_txs[1].cleaned_description))
        self.assertTrue(INSTALLMENT_REGEX.search(d_txs[2].cleaned_description))

        # CBD & RAKBANK bank detection + installment regexes
        self.assertEqual(detect_uae_bank("COMMERCIAL BANK OF DUBAI CBD SUPERSAVER"), "Commercial Bank of Dubai")
        self.assertEqual(detect_uae_bank("RAKBANK RED CREDIT CARD STATEMENT"), "RAKBANK")
        self.assertTrue(INSTALLMENT_REGEX.search("CBD EASY PAY (02/06)"))
        self.assertTrue(INSTALLMENT_REGEX.search("SMART CASH LOAN ON CARD"))
        self.assertTrue(INSTALLMENT_REGEX.search("CASH ON CALL (05/12)"))
        self.assertTrue(NON_INSTALLMENT_TRANSFER_REGEX.search("INWARD IPP PAYMENT"))
        self.assertFalse(INSTALLMENT_REGEX.search("EMIRATES AIRLINES DUBAI"))

    def test_05_parsing_issue_report_api_and_pii_redaction(self):
        # Verify PII redaction helper
        raw = "Card 4183 4899 1474 4392 IBAN AE070331234567890123456 email user@example.com missed EMI"
        red = redact_pii(raw)
        self.assertNotIn("4183", red)
        self.assertNotIn("AE070331234567890123456", red)
        self.assertNotIn("user@example.com", red)
        self.assertIn("[REDACTED-CARD]", red)
        self.assertIn("[REDACTED-IBAN]", red)
        self.assertIn("[REDACTED-EMAIL]", red)

        # Auth + tenant isolation on /api/issues/parsing
        anon = TestClient(app)
        self.assertEqual(anon.get("/api/issues/parsing").status_code, 401)

        user_a = TestClient(app)
        user_a.post("/api/auth/register", json={"email": "p3_a@example.com", "password": "Phase3PassA!", "full_name": "A"})
        user_b = TestClient(app)
        user_b.post("/api/auth/register", json={"email": "p3_b@example.com", "password": "Phase3PassB!", "full_name": "B"})

        created = user_a.post(
            "/api/issues/parsing",
            json={
                "bank_name": "Emirates NBD",
                "filename": "enbd_dec.pdf",
                "issue_type": "missed_installment",
                "notes": "Card 5492 8400 1234 6761 email test@enbd.ae missed 0% IPP row",
                "sample_context": "Headers: Date, Desc, Amount",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        data = created.json()
        self.assertEqual(data["bank_name"], "Emirates NBD")
        self.assertNotIn("5492", data["notes"])
        self.assertNotIn("test@enbd.ae", data["notes"])

        self.assertEqual(len(user_a.get("/api/issues/parsing").json()), 1)
        self.assertEqual(len(user_b.get("/api/issues/parsing").json()), 0)

    def test_06_ajman_offsetting_credit_debit_contra_pair_excluded(self):
        """
        Ajman Bank statements post zero-net consecutive contra pairs:
          10/11/2026 | SPECIAL DEPOSIT ACCOUNT PROFIT AND BONUS | 428.05 Cr
          10/11/2026 | MURABAHA FINANCE PAYMENT DUE             | 428.05 Dr
        Must be excluded at parse time (PDF & CSV) AND retroactively excluded in
        FinancialAggregationService & InsightsEngine for already-imported rows,
        without falsely excluding standalone charges, EPP conversion credits,
        or legitimate card repayments.
        """
        # 1) PDF parser exclusion (exact Ajman Bank pattern)
        ajman_pdf = build_synthetic_pdf([
            [
                "AJMAN BANK Credit Card Statement",
                "Payment Due Date 02/12/2026",
                "Total Payment Due AED 1,922.50",
                "08/11/2026 CARREFOUR HYPERMARKET DUBAI AE 185.00",
                "10/11/2026 10/11/2026 00S0-000000200075549050 SPECIAL DEPOSIT ACCOUNT PROFIT AND BONUS 428.05 Cr",
                "10/11/2026 10/11/2026 00S0-000000200075549050 MURABAHA FINANCE PAYMENT DUE 428.05 Dr",
                "15/11/2026 ENOC STATION 1022 DUBAI AE 120.00",
            ]
        ])
        txs, meta = PDFStatementParser(card_id=10).parse(ajman_pdf)
        self.assertEqual(meta.get("offsetting_pairs_excluded"), 1)
        descs = [t.cleaned_description.upper() for t in txs]
        self.assertEqual(len(txs), 2)
        self.assertFalse(any("SPECIAL DEPOSIT ACCOUNT" in d for d in descs))
        self.assertFalse(any("MURABAHA FINANCE PAYMENT DUE" in d for d in descs))

        # 2) CSV parser exclusion (also test reverse order Dr then Cr)
        csv_bytes = (
            "Date,Description,Amount,Type\n"
            "10/11/2026,MURABAHA FINANCE PAYMENT DUE,428.05,debit\n"
            "10/11/2026,SPECIAL DEPOSIT ACCOUNT PROFIT AND BONUS,428.05,credit\n"
            "11/11/2026,LULU HYPERMARKET,95.50,debit\n"
        ).encode("utf-8")
        csv_txs, csv_meta = CSVStatementParser(card_id=10).parse(csv_bytes)
        self.assertEqual(csv_meta.get("offsetting_pairs_excluded"), 1)
        self.assertEqual(len(csv_txs), 1)
        self.assertIn("LULU", csv_txs[0].cleaned_description.upper())

        # 3) Safety guards in filter_offsetting_contra_pairs
        def _pt(d: date, desc: str, amt: float, tx_type: str) -> ParsedTransaction:
            return ParsedTransaction(
                raw_date=d.strftime("%d/%m/%Y"),
                parsed_date=d,
                raw_description=desc,
                cleaned_description=desc,
                amount=amt,
                transaction_type=tx_type,
                hash_fingerprint=f"test_{d.isoformat()}_{amt}_{tx_type}_{desc[:12]}",
            )

        guard_rows = [
            # Standalone Murabaha charge with no matching credit -> MUST BE KEPT
            _pt(date(2026, 11, 10), "MURABAHA FINANCE PAYMENT DUE", 428.05, "debit"),
            # Same-day EPP conversion credit -> MUST BE KEPT for EMI double-counting logic
            _pt(date(2026, 11, 12), "SHARAF DG ELECTRONICS", 1200.00, "debit"),
            _pt(date(2026, 11, 12), "EPP CONVERSION CREDIT SHARAF DG", 1200.00, "credit"),
            # Legitimate card repayment happening to equal same-day purchase -> MUST BE KEPT
            _pt(date(2026, 11, 14), "CARREFOUR DUBAI", 500.00, "debit"),
            _pt(date(2026, 11, 14), "PAYMENT RECEIVED THANK YOU", 500.00, "credit"),
            # Different dates -> MUST BE KEPT
            _pt(date(2026, 11, 15), "SPECIAL DEPOSIT ACCOUNT PROFIT AND BONUS", 200.00, "credit"),
            _pt(date(2026, 11, 16), "MURABAHA FINANCE PAYMENT DUE", 200.00, "debit"),
            # Different amounts -> MUST BE KEPT
            _pt(date(2026, 11, 17), "SPECIAL DEPOSIT ACCOUNT PROFIT AND BONUS", 200.00, "credit"),
            _pt(date(2026, 11, 17), "MURABAHA FINANCE PAYMENT DUE", 200.50, "debit"),
        ]
        kept, excluded_pairs = filter_offsetting_contra_pairs(guard_rows)
        self.assertEqual(excluded_pairs, 0)
        self.assertEqual(len(kept), len(guard_rows))

        # 4) Retroactive exclusion for already-imported DB rows across Aggregation & Insights
        db = SessionLocal()
        try:
            u = User(email="ajman_contra_test@example.com", password_hash="x", full_name="Ajman User")
            db.add(u)
            db.flush()
            card = CreditCard(user_id=u.id, name="Ajman Ultra Cash", bank="Ajman Bank", last4="7192", credit_limit=15000.0)
            db.add(card)
            db.flush()

            db.add_all([
                Transaction(
                    user_id=u.id,
                    card_id=card.id,
                    date=date(2026, 11, 8),
                    description="CARREFOUR HYPERMARKET DUBAI AE",
                    original_description="CARREFOUR HYPERMARKET DUBAI AE",
                    amount=185.00,
                    transaction_type="debit",
                    hash_fingerprint="ajman_contra_test_1",
                ),
                Transaction(
                    user_id=u.id,
                    card_id=card.id,
                    date=date(2026, 11, 10),
                    description="SPECIAL DEPOSIT ACCOUNT PROFIT AND BONUS",
                    original_description="SPECIAL DEPOSIT ACCOUNT PROFIT AND BONUS",
                    amount=428.05,
                    transaction_type="credit",
                    hash_fingerprint="ajman_contra_test_2",
                ),
                Transaction(
                    user_id=u.id,
                    card_id=card.id,
                    date=date(2026, 11, 10),
                    description="MURABAHA FINANCE PAYMENT DUE",
                    original_description="MURABAHA FINANCE PAYMENT DUE",
                    amount=428.05,
                    transaction_type="debit",
                    hash_fingerprint="ajman_contra_test_3",
                ),
            ])
            db.commit()

            svc = FinancialAggregationService(db=db, user_id=u.id, card_id=card.id)
            self.assertEqual(svc.offsetting_contra_excluded_count, 2)
            active = svc.active_entries()
            self.assertEqual(len(active), 1)
            self.assertEqual(active[0].tx.amount, 185.00)

            summary = svc.aggregate_window()
            self.assertEqual(summary["consumer_purchasing_spend"], 185.00)
            self.assertEqual(summary["total_finance_and_fees"], 0.0)
            self.assertEqual(summary["total_credits"], 0.0)

            engine = SavingsInsightsEngine(db=db, user_id=u.id, card_id=card.id)
            self.assertEqual(len(engine.all_txs), 1)
            self.assertEqual(float(engine.all_txs[0].amount), 185.00)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
