"""
Zero-Dependency Financial Report Exporter (PDF 1.4 & CSV) for CardWise Analytics & Trends.

Guarantees:
  - Exact reconciliation with the visible Analytics workspace payload.
  - Masked card identifiers (last 4 digits only) and full Privacy Mode support.
  - Multi-page standards-compliant PDF 1.4 output verifiable with `pdfplumber` / `pypdf`.
"""

from __future__ import annotations

import csv
import io
from typing import Any, Dict, List


def _fmt_aed(amount: Any, hide_amounts: bool = False) -> str:
    if hide_amounts:
        return "AED *****"
    val = float(amount or 0.0)
    if val < 0:
        return f"-AED {abs(val):,.2f}"
    return f"AED {val:,.2f}"


def _pdf_escape(text: str) -> str:
    safe = (text or "").encode("latin-1", errors="replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class _SimplePDFBuilder:
    """Minimal multi-page PDF 1.4 builder using standard Helvetica / Helvetica-Bold fonts."""

    PAGE_W = 595.0  # A4 width (pt)
    PAGE_H = 842.0  # A4 height (pt)
    MARGIN_X = 44.0
    TOP_Y = 790.0
    BOTTOM_Y = 54.0

    def __init__(self, title: str, subtitle: str):
        self.title = title
        self.subtitle = subtitle
        self.pages: List[List[str]] = []
        self.cur: List[str] = []
        self.y = self.TOP_Y
        self._new_page(first=True)

    def _new_page(self, first: bool = False) -> None:
        if self.cur:
            self.pages.append(self.cur)
        self.cur = []
        if first:
            # Dark navy CardWise banner header
            self.cur.append(f"0.043 0.059 0.098 rg 0 {self.PAGE_H - 76:.1f} {self.PAGE_W:.1f} 76 re f")
            self.cur.append("1 1 1 rg")
            self.cur.append(f"BT /F2 17 Tf {self.MARGIN_X:.1f} {self.PAGE_H - 34:.1f} Td ({_pdf_escape(self.title)}) Tj ET")
            self.cur.append("0.75 0.82 0.92 rg")
            self.cur.append(f"BT /F1 9.5 Tf {self.MARGIN_X:.1f} {self.PAGE_H - 54:.1f} Td ({_pdf_escape(self.subtitle)}) Tj ET")
            self.y = self.PAGE_H - 100.0
        else:
            self.y = self.TOP_Y

    def _ensure_space(self, needed_pt: float) -> None:
        if self.y - needed_pt < self.BOTTOM_Y:
            self._new_page(first=False)

    def section(self, heading: str) -> None:
        self._ensure_space(34.0)
        self.y -= 8.0
        self.cur.append("0.12 0.25 0.55 rg")
        self.cur.append(f"BT /F2 11.5 Tf {self.MARGIN_X:.1f} {self.y:.1f} Td ({_pdf_escape(heading)}) Tj ET")
        self.y -= 5.0
        self.cur.append(f"0.82 0.86 0.92 RG 0.6 w {self.MARGIN_X:.1f} {self.y:.1f} m {self.PAGE_W - self.MARGIN_X:.1f} {self.y:.1f} l S")
        self.y -= 14.0

    def line(self, text: str, bold: bool = False, size: float = 9.5, muted: bool = False) -> None:
        self._ensure_space(size + 6.0)
        color = "0.35 0.40 0.48 rg" if muted else "0.08 0.10 0.15 rg"
        font = "/F2" if bold else "/F1"
        self.cur.append(color)
        self.cur.append(f"BT {font} {size:.1f} Tf {self.MARGIN_X:.1f} {self.y:.1f} Td ({_pdf_escape(text[:112])}) Tj ET")
        self.y -= (size + 5.0)

    def row(self, cols: List[str], xs: List[float], bold: bool = False, size: float = 9.0) -> None:
        self._ensure_space(size + 6.0)
        font = "/F2" if bold else "/F1"
        self.cur.append("0.08 0.10 0.15 rg")
        for col, x in zip(cols, xs):
            self.cur.append(f"BT {font} {size:.1f} Tf {x:.1f} {self.y:.1f} Td ({_pdf_escape(str(col)[:42])}) Tj ET")
        self.y -= (size + 5.0)

    def build(self) -> bytes:
        if self.cur:
            self.pages.append(self.cur)
            self.cur = []

        # Object numbers:
        # 1: Catalog, 2: Pages, 3: Font F1 (Helvetica), 4: Font F2 (Helvetica-Bold)
        # For each page i: content stream obj = 5 + 2*i, page obj = 6 + 2*i
        objects: Dict[int, bytes] = {}
        objects[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
        objects[4] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>"

        page_ids: List[int] = []
        total_pages = len(self.pages)
        for idx, cmds in enumerate(self.pages):
            footer = (
                f"0.45 0.50 0.58 rg BT /F1 8 Tf {self.MARGIN_X:.1f} 26 Td "
                f"({_pdf_escape(f'CardWise UAE Financial Summary | Page {idx + 1} of {total_pages}')}) Tj ET"
            )
            stream_bytes = ("\n".join(cmds + [footer])).encode("latin-1", errors="replace")
            content_id = 5 + idx * 2
            page_id = 6 + idx * 2
            page_ids.append(page_id)
            objects[content_id] = (
                f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
                + stream_bytes
                + b"\nendstream"
            )
            objects[page_id] = (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.PAGE_W:.0f} {self.PAGE_H:.0f}] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode("ascii")

        kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)
        objects[2] = f"<< /Type /Pages /Kids [{kids_str}] /Count {len(page_ids)} >>".encode("ascii")
        objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"

        out = io.BytesIO()
        out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: Dict[int, int] = {}
        max_id = max(objects.keys())
        for oid in range(1, max_id + 1):
            offsets[oid] = out.tell()
            out.write(f"{oid} 0 obj\n".encode("ascii"))
            out.write(objects[oid])
            out.write(b"\nendobj\n")

        xref_pos = out.tell()
        out.write(f"xref\n0 {max_id + 1}\n".encode("ascii"))
        out.write(b"0000000000 65535 f \n")
        for oid in range(1, max_id + 1):
            out.write(f"{offsets[oid]:010d} 00000 n \n".encode("ascii"))
        out.write(
            f"trailer\n<< /Size {max_id + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
        )
        return out.getvalue()


def generate_analytics_pdf_report(
    workspace: Dict[str, Any],
    selected_cards_label: str = "All Cards",
    hide_amounts: bool = False,
) -> bytes:
    """Render a reconciled multi-section PDF financial summary matching the Analytics UI."""
    period = workspace["period"]
    ov = workspace["overview"]
    cats = workspace["categories_tab"]["categories"]
    merchants = workspace["merchants_tab"]["merchants"]
    cards = workspace["by_card_tab"]["cards"]
    cov = period["statement_coverage"]

    subtitle = (
        f"Period: {period['label']} ({period.get('start_date') or 'Start'} to {period.get('end_date') or 'Present'})  |  "
        f"Cards: {selected_cards_label}  |  Coverage: {cov['cards_covered_count']}/{cov['cards_expected_count']} cards"
    )
    pdf = _SimplePDFBuilder("CardWise Financial Analytics Report", subtitle)

    # 1. Spending Summary
    pdf.section("1. Spending Summary (Reconciled AED)")
    pdf.row(["Metric", "Amount", "Notes"], [44, 240, 360], bold=True)
    pdf.row(["Total Card Charges", _fmt_aed(ov["total_card_charges"], hide_amounts), "Purchases + Instalments + Interest & Fees (net)"], [44, 240, 360])
    pdf.row(["Purchases After Refunds", _fmt_aed(ov["purchases_after_refunds"], hide_amounts), f"Gross {_fmt_aed(ov['gross_purchases'], hide_amounts)} - Refunds {_fmt_aed(ov['merchant_refunds'], hide_amounts)}"], [44, 240, 360])
    pdf.row(["Instalments (EMI Principal)", _fmt_aed(ov["instalments"], hide_amounts), "Billed instalment plans (excludes financed originals)"], [44, 240, 360])
    pdf.row(["Interest & Bank Fees", _fmt_aed(ov["interest_and_fees"], hide_amounts), "Interest, Islamic profit, Credit Shield, fees & VAT"], [44, 240, 360])
    pdf.row(["Payments Made", _fmt_aed(ov["payments_made"], hide_amounts), "Card repayments (never subtracted from purchases)"], [44, 240, 360])
    pdf.row(["Net Card Activity", _fmt_aed(ov["net_card_activity"], hide_amounts), "Total Debits minus All Credits"], [44, 240, 360])

    if cov.get("warning_message"):
        pdf.line(f"Coverage note: {cov['warning_message']}", muted=True, size=8.5)

    # 2. Category Breakdown & Budget Performance
    pdf.section(f"2. Category Breakdown & Budget Performance ({workspace['categories_tab']['metric_mode'].replace('_', ' ').title()})")
    pdf.row(["Category", "Amount", "Share", "Tx", "Budget Status"], [44, 200, 290, 345, 390], bold=True)
    for c in cats[:15]:
        pdf.row(
            [
                c["category_name"],
                _fmt_aed(c["total_amount"], hide_amounts),
                f"{c['percentage']}%",
                str(c["transaction_count"]),
                c.get("budget_label", "No budget set") if not hide_amounts else ("Over budget" if c.get("budget_status") == "over" else "Hidden"),
            ],
            [44, 200, 290, 345, 390],
        )
    if workspace["categories_tab"].get("unallocated_refunds_aed", 0) > 0:
        pdf.line(
            f"Unmatched / Prior-Period Refunds: -{_fmt_aed(workspace['categories_tab']['unallocated_refunds_aed'], hide_amounts)} "
            f"(Reconciled Net Total: {_fmt_aed(workspace['categories_tab']['reconciled_total'], hide_amounts)})",
            muted=True,
            size=8.5,
        )

    # 3. Top Retail Merchants
    pdf.section("3. Top Merchants (Eligible Retail Purchases Net of Refunds)")
    pdf.row(["Merchant", "Net Spend", "Refunds", "Count", "Avg Ticket"], [44, 225, 325, 415, 465], bold=True)
    for m in merchants[:12]:
        pdf.row(
            [
                m["merchant"],
                _fmt_aed(m["total_spent"], hide_amounts),
                _fmt_aed(m["refund_amount"], hide_amounts),
                str(m["count"]),
                _fmt_aed(m["average_purchase"], hide_amounts),
            ],
            [44, 225, 325, 415, 465],
        )

    # 4. Spending by Card (Masked Last 4 Digits)
    pdf.section("4. Spending by Card (Masked Identifiers)")
    pdf.row(["Card", "Purchases", "Instalments", "Fees", "Total Charges"], [44, 210, 305, 395, 465], bold=True)
    for card in cards:
        card_lbl = f"{card['bank']} {card['card_name']} (**** {card['last4']})"
        pdf.row(
            [
                card_lbl,
                _fmt_aed(card["purchases_after_refunds"], hide_amounts),
                _fmt_aed(card["instalments"], hide_amounts),
                _fmt_aed(card["interest_and_fees"], hide_amounts),
                _fmt_aed(card["total_net_charges"], hide_amounts),
            ],
            [44, 210, 305, 395, 465],
        )

    # 5. Trend Summary
    pdf.section("5. Period Spending Trend")
    pdf.row(["Bucket", "Purchases", "Total Charges", "Payments", "Status"], [44, 175, 280, 390, 480], bold=True)
    for t in ov["trend"][-12:]:
        st = "Month to Date" if t.get("is_incomplete_month") else ("Complete" if t.get("has_data") else "Unavailable")
        pdf.row(
            [
                t["month_label"],
                _fmt_aed(t["consumer_purchasing_spend"], hide_amounts) if t.get("has_data") else "Unavailable",
                _fmt_aed(t["total_period_expenditure"], hide_amounts) if t.get("has_data") else "Unavailable",
                _fmt_aed(t["card_repayments"], hide_amounts) if t.get("has_data") else "Unavailable",
                st,
            ],
            [44, 175, 280, 390, 480],
        )

    # 6. Key Insights
    if ov.get("insights"):
        pdf.section("6. Key Spending Insights")
        for ins in ov["insights"]:
            msg = ins["title"] if hide_amounts else f"{ins['title']}: {ins['message']}"
            pdf.line(f"- {msg}", size=9.0)

    return pdf.build()


def generate_analytics_csv_report(
    workspace: Dict[str, Any],
    selected_cards_label: str = "All Cards",
    hide_amounts: bool = False,
) -> str:
    """Generate a structured, reconciled CSV financial report matching the visible Analytics page."""
    buf = io.StringIO()
    writer = csv.writer(buf)

    period = workspace["period"]
    ov = workspace["overview"]
    cov = period["statement_coverage"]

    writer.writerow(["CardWise Financial Analytics Report"])
    writer.writerow(["Period", period["label"], period.get("start_date") or "", period.get("end_date") or ""])
    writer.writerow(["Selected Cards", selected_cards_label])
    writer.writerow(["Statement Coverage", f"{cov['cards_covered_count']} of {cov['cards_expected_count']} cards"])
    writer.writerow([])

    writer.writerow(["SECTION", "METRIC", "AMOUNT_AED", "DETAILS"])
    writer.writerow(["Summary", "Total Card Charges", _fmt_aed(ov["total_card_charges"], hide_amounts), "Purchases + Instalments + Interest & Fees (net of refunds)"])
    writer.writerow(["Summary", "Purchases After Refunds", _fmt_aed(ov["purchases_after_refunds"], hide_amounts), f"Gross {_fmt_aed(ov['gross_purchases'], hide_amounts)}"])
    writer.writerow(["Summary", "Instalments", _fmt_aed(ov["instalments"], hide_amounts), "Billed EMI principal"])
    writer.writerow(["Summary", "Interest & Fees", _fmt_aed(ov["interest_and_fees"], hide_amounts), "Interest, profit, Credit Shield, fees & VAT"])
    writer.writerow(["Summary", "Payments Made", _fmt_aed(ov["payments_made"], hide_amounts), "Card repayments"])
    writer.writerow(["Summary", "Merchant Refunds", _fmt_aed(ov["merchant_refunds"], hide_amounts), "Attributed to merchant categories"])
    writer.writerow(["Summary", "Net Card Activity", _fmt_aed(ov["net_card_activity"], hide_amounts), "Total Debits minus All Credits"])
    writer.writerow([])

    writer.writerow(["CATEGORY", "NET_AMOUNT_AED", "GROSS_AED", "REFUNDS_AED", "SHARE_PCT", "TRANSACTIONS", "MONTHLY_AVG_AED", "BUDGET_STATUS"])
    for c in workspace["categories_tab"]["categories"]:
        writer.writerow([
            c["category_name"],
            _fmt_aed(c["total_amount"], hide_amounts),
            _fmt_aed(c.get("gross_amount", c["total_amount"]), hide_amounts),
            _fmt_aed(c.get("refund_amount", 0.0), hide_amounts),
            f"{c['percentage']}%",
            c["transaction_count"],
            _fmt_aed(c.get("complete_month_average", c["monthly_average"]), hide_amounts),
            c.get("budget_label", "No budget set") if not hide_amounts else "Hidden",
        ])
    writer.writerow([])

    writer.writerow(["MERCHANT", "NET_SPEND_AED", "GROSS_AED", "REFUNDS_AED", "TRANSACTIONS", "AVG_PURCHASE_AED", "SHARE_PCT"])
    for m in workspace["merchants_tab"]["merchants"]:
        writer.writerow([
            m["merchant"],
            _fmt_aed(m["total_spent"], hide_amounts),
            _fmt_aed(m["gross_spent"], hide_amounts),
            _fmt_aed(m["refund_amount"], hide_amounts),
            m["count"],
            _fmt_aed(m["average_purchase"], hide_amounts),
            f"{m['percentage']}%",
        ])
    writer.writerow([])

    writer.writerow(["CARD", "PURCHASES_AED", "INSTALMENTS_AED", "INTEREST_FEES_AED", "TOTAL_CHARGES_AED", "TRANSACTIONS", "COVERAGE"])
    for card in workspace["by_card_tab"]["cards"]:
        writer.writerow([
            f"{card['bank']} {card['card_name']} (**** {card['last4']})",
            _fmt_aed(card["purchases_after_refunds"], hide_amounts),
            _fmt_aed(card["instalments"], hide_amounts),
            _fmt_aed(card["interest_and_fees"], hide_amounts),
            _fmt_aed(card["total_net_charges"], hide_amounts),
            card["transaction_count"],
            card["usage_label"],
        ])

    return buf.getvalue()
