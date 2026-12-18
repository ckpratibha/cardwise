"""
CardWise — 100% Fictional Sample Statement PDF Builder for the Free Converter.

Generates valid, real multi-page %PDF-1.4 files in memory using completely fictional
UAE customer & transaction data so guests can test "Try a Sample Statement" end-to-end
through the real PDF parser, reconciler, Excel workbook generator, and CSV exporter.
"""

from __future__ import annotations

from typing import Dict, List, Sequence


def build_text_pdf(pages_lines: Sequence[Sequence[str]]) -> bytes:
    """Build a valid multi-page %PDF-1.4 document with Helvetica text lines for pdfplumber & pypdf."""
    objects: List[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    page_ids = []

    for lines in pages_lines:
        stream_cmds = [b"BT", b"/F1 9.5 Tf"]
        y = 770
        for ln in lines:
            esc = (
                str(ln)
                .replace("\\", "\\\\")
                .replace("(", "\\(")
                .replace(")", "\\)")
            ).encode("latin-1", errors="ignore")
            stream_cmds.append(f"1 0 0 1 32 {y} Tm (".encode("ascii") + esc + b") Tj")
            y -= 14
        stream_cmds.append(b"ET")
        stream_bytes = b"\n".join(stream_cmds)
        content_id = add_obj(
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )
        page_ids.append(content_id)

    pages_obj_num = len(objects) + len(page_ids) + 1
    actual_page_ids = []
    for content_id in page_ids:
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


def build_sample_enbd_account_pdf() -> bytes:
    """
    100% fictional 2-page Emirates NBD Current Account Statement.
    Exact decimal reconciliation:
      Opening Balance:  AED 14,250.00
      Total Credits:    AED 22,850.00 (Salary 22,500.00 + Merchant Refund 350.00)
      Total Debits:     AED 11,482.55
      Closing Balance:  AED 25,617.45
    """
    page_1 = [
        "EMIRATES NBD BANK PJSC - CURRENT ACCOUNT STATEMENT",
        "Account Holder: SAMPLE CUSTOMER (FICTIONAL DATA)",
        "IBAN: AE450260001015555504821",
        "Account Currency: AED",
        "Statement Period: 01/11/2026 to 30/11/2026",
        "Statement Issue Date: 01/12/2026",
        "Opening Balance: AED 14,250.00",
        "Closing Balance: AED 25,617.45",
        "Date Value Date Description Debit Credit Balance",
        "01/11/2026 01/11/2026 WPS SALARY CREDIT ACME TECH FZCO REF00048102 0.00 22,500.00 36,750.00",
        "03/11/2026 03/11/2026 EMAAR PROPERTIES RENT CHQ009124 6,500.00 0.00 30,250.00",
        "05/11/2026 05/11/2026 DEWA ELECTRICITY WATER BILL FT2630900112 685.40 0.00 29,564.60",
        "07/11/2026 07/11/2026 CARREFOUR HYPERMARKET DUBAI AE 412.80 0.00 29,151.80",
        "09/11/2026 09/11/2026 ENOC STATION 1042 DUBAI AE 185.00 0.00 28,966.80",
        "11/11/2026 11/11/2026 ETISALAT HOME INTERNET BILL 399.00 0.00 28,567.80",
        "Page 1 of 2",
    ]
    page_2 = [
        "EMIRATES NBD BANK PJSC - CURRENT ACCOUNT STATEMENT",
        "Date Value Date Description Debit Credit Balance",
        "14/11/2026 14/11/2026 CREDIT CARD PAYMENT ENBD VISA 2,500.00 0.00 26,067.80",
        "17/11/2026 17/11/2026 CAREEM FOOD DUBAI AE 142.50 0.00 25,925.30",
        "19/11/2026 19/11/2026 REFUND AMAZON.AE MARKETPLACE 0.00 350.00 26,275.30",
        "22/11/2026 22/11/2026 ATM CASH WITHDRAWAL DUBAI MALL 500.00 0.00 25,775.30",
        "25/11/2026 25/11/2026 NETFLIX.COM SUBSCRIPTION 71.00 0.00 25,704.30",
        "28/11/2026 28/11/2026 SWIFT REMITTANCE SERVICE FEE 82.71 0.00 25,621.59",
        "28/11/2026 28/11/2026 VAT ON BANK SERVICE FEE 4.14 0.00 25,617.45",
        "Closing Balance: AED 25,617.45",
        "Page 2 of 2",
        "End of Statement",
    ]
    return build_text_pdf([page_1, page_2])


def build_sample_adcb_card_pdf() -> bytes:
    """
    100% fictional ADCB Credit Card Statement.
    Exact decimal reconciliation:
      Previous Balance: AED 3,200.00
      Posted Debits:    AED 2,415.75 (Purchases + EMI + Fee + VAT)
      Posted Credits:   AED 3,345.00 (Payment Received 3,200.00 + Refund 120.00 + Cashback 25.00)
      Closing Balance:  AED 2,270.75
    """
    page_1 = [
        "ADCB CREDIT CARD STATEMENT",
        "Cardholder: SAMPLE CUSTOMER (FICTIONAL DATA)",
        "Card Number: XXXXXXXXXXXX6800",
        "Statement Period: 01/11/2026 to 30/11/2026",
        "Statement Issue Date: 01/12/2026",
        "Payment Due Date: 25/12/2026",
        "Previous Balance: AED 3,200.00",
        "New Balance: AED 2,270.75",
        "Total Amount Due: AED 2,270.75",
        "Minimum Amount Due: AED 113.54",
        "Transaction Date Posting Date Description Amount",
        "02/11/2026 03/11/2026 LULU HYPERMARKET DUBAI AE 345.50",
        "05/11/2026 06/11/2026 ZOMATO DINING DUBAI AE 186.00",
        "08/11/2026 09/11/2026 ENOC FUEL STATION DUBAI AE 160.00",
        "10/11/2026 10/11/2026 PAYMENT RECEIVED THANK YOU 3,200.00 CR",
        "12/11/2026 13/11/2026 AMAZON.COM SEATTLE USD 100.00 368.50",
        "Exch Rate: 3.6850",
        "15/11/2026 16/11/2026 PERSONAL PAYMENT PLAN ELECTRONICS (04/12) 850.00",
        "18/11/2026 19/11/2026 ORIENT INSURANCE PJSC DUBAI AE 420.00",
        "20/11/2026 21/11/2026 REFUND AMAZON.AE 120.00 CR",
        "24/11/2026 24/11/2026 CASHBACK CREDIT REWARD 25.00 CR",
        "28/11/2026 28/11/2026 FOREIGN TRANSACTION FEE 33.25",
        "28/11/2026 28/11/2026 CREDIT SHIELD PLUS INSURANCE 50.00",
        "28/11/2026 28/11/2026 VAT ON FEES 2.50",
        "End of Statement",
    ]
    return build_text_pdf([page_1])


SAMPLE_CATALOG: Dict[str, Dict[str, str]] = {
    "enbd_account": {
        "id": "enbd_account",
        "label": "Emirates NBD Current Account (Sample)",
        "statement_type": "bank_account",
        "bank": "Emirates NBD",
        "description": "2-page fictional UAE current account statement with salary, rent, DEWA, groceries, refund, ATM, and bank fees.",
    },
    "adcb_card": {
        "id": "adcb_card",
        "label": "ADCB Credit Card (Sample)",
        "statement_type": "credit_card",
        "bank": "ADCB",
        "description": "Fictional UAE credit card statement with purchases, USD foreign transaction, EMI plan, refund, cashback, and fees.",
    },
}


def get_sample_pdf_bytes(sample_id: str) -> bytes:
    if sample_id == "adcb_card":
        return build_sample_adcb_card_pdf()
    return build_sample_enbd_account_pdf()
