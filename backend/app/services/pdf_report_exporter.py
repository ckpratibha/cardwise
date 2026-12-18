"""
CardWise — Printable Branded PDF Spending Report Exporter (Pure-Python Vector PDF 1.4).

Generates a clean, professional, multi-page printable PDF report with zero external
system or pip dependencies:
  - CardWise dark navy header banner, blue & emerald visual accents
  - Masked identifiers only (never includes full card or account numbers)
  - Statement period, coverage & reconciliation status
  - 4 Primary Financial Summary KPI cards
  - Spending Categories table + vector horizontal bar chart
  - Top Merchants & Largest Purchases
  - Bank Charges breakdown
  - Personalised Spending Insights
  - Optional Hypothetical Savings Scenarios (honouring user's chosen reductions)
  - Statement coverage & calculation limitations disclaimer + page numbers
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple


UAE_TZ = timezone(timedelta(hours=4))


def _pdf_escape(text: Any) -> str:
    """Escape text for Latin-1 Type1 Helvetica PDF strings cleanly."""
    s = str(text or "")
    # Replace common Unicode punctuation with clean ASCII equivalents
    s = (
        s.replace("–", "-")
        .replace("—", "-")
        .replace("•", "*")
        .replace("••••", "****")
        .replace("’", "'")
        .replace("“", '"')
        .replace("”", '"')
        .replace("\r", " ")
        .replace("\n", " ")
    )
    s = s.encode("latin-1", errors="replace").decode("latin-1")
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _truncate(text: str, max_chars: int) -> str:
    s = str(text or "").strip()
    if len(s) <= max_chars:
        return s
    return s[: max(1, max_chars - 3)] + "..."


def _wrap_text(text: str, max_chars: int) -> List[str]:
    words = str(text or "").split()
    if not words:
        return [""]
    lines: List[str] = []
    cur = words[0]
    for w in words[1:]:
        if len(cur) + 1 + len(w) <= max_chars:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def _fmt_money(amount: Any, currency: str = "AED") -> str:
    try:
        n = float(amount or 0)
        return f"{currency} {n:,.2f}"
    except Exception:
        return f"{currency} 0.00"


class _VectorPDFBuilder:
    """Lightweight A4 vector PDF writer with automatic page breaks and clean typography."""

    PAGE_W = 595.0
    PAGE_H = 842.0
    MARGIN_X = 36.0
    CONTENT_W = 595.0 - 72.0  # 523pt

    def __init__(self):
        self.pages: List[List[str]] = []
        self.cmds: List[str] = []
        self.y: float = self.PAGE_H - 36.0
        self._new_page()

    def _new_page(self) -> None:
        self.cmds = []
        self.pages.append(self.cmds)
        self.y = self.PAGE_H - 42.0

    def ensure_space(self, needed_pt: float) -> None:
        if self.y - needed_pt < 52.0:
            self._new_page()

    def rect(
        self,
        x: float,
        y_bottom: float,
        w: float,
        h: float,
        fill_rgb: Optional[Tuple[float, float, float]] = None,
        stroke_rgb: Optional[Tuple[float, float, float]] = None,
        line_w: float = 0.6,
    ) -> None:
        parts = ["q"]
        if fill_rgb:
            parts.append(f"{fill_rgb[0]:.3f} {fill_rgb[1]:.3f} {fill_rgb[2]:.3f} rg")
        if stroke_rgb:
            parts.append(f"{stroke_rgb[0]:.3f} {stroke_rgb[1]:.3f} {stroke_rgb[2]:.3f} RG {line_w:.2f} w")
        parts.append(f"{x:.2f} {y_bottom:.2f} {w:.2f} {h:.2f} re")
        if fill_rgb and stroke_rgb:
            parts.append("B")
        elif fill_rgb:
            parts.append("f")
        elif stroke_rgb:
            parts.append("S")
        parts.append("Q")
        self.cmds.append(" ".join(parts))

    def text(
        self,
        x: float,
        y: float,
        content: str,
        size: float = 9.5,
        bold: bool = False,
        rgb: Tuple[float, float, float] = (0.06, 0.09, 0.16),
    ) -> None:
        font = "/F2" if bold else "/F1"
        esc = _pdf_escape(content)
        self.cmds.append(
            f"q {rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} rg BT {font} {size:.1f} Tf 1 0 0 1 {x:.2f} {y:.2f} Tm ({esc}) Tj ET Q"
        )

    def right_text(
        self,
        x_right: float,
        y: float,
        content: str,
        size: float = 9.5,
        bold: bool = False,
        rgb: Tuple[float, float, float] = (0.06, 0.09, 0.16),
    ) -> None:
        # Approximate Helvetica width (~0.53 * font_size per char)
        est_w = len(str(content or "")) * size * 0.52
        self.text(max(self.MARGIN_X, x_right - est_w), y, content, size=size, bold=bold, rgb=rgb)

    def section_heading(self, title: str, subtitle: str = "") -> None:
        self.ensure_space(46.0)
        self.y -= 8.0
        self.rect(self.MARGIN_X, self.y - 4.0, 3.5, 14.0, fill_rgb=(0.145, 0.388, 0.922))
        self.text(self.MARGIN_X + 10.0, self.y, title, size=12.0, bold=True, rgb=(0.059, 0.090, 0.165))
        self.y -= 15.0
        if subtitle:
            self.text(self.MARGIN_X + 10.0, self.y, subtitle, size=8.5, bold=False, rgb=(0.39, 0.45, 0.55))
            self.y -= 12.0
        self.rect(self.MARGIN_X, self.y + 3.0, self.CONTENT_W, 0.5, fill_rgb=(0.88, 0.91, 0.94))
        self.y -= 8.0

    def finalize(self) -> bytes:
        # Add page footers with Page X of Y
        total = len(self.pages)
        generated_str = datetime.now(UAE_TZ).strftime("%d %b %Y, %H:%M UAE")
        for idx, page_cmds in enumerate(self.pages, start=1):
            page_cmds.append(
                f"q 0.88 0.91 0.94 rg {self.MARGIN_X:.2f} 34.00 {self.CONTENT_W:.2f} 0.50 re f Q"
            )
            f_left = _pdf_escape(f"CardWise Free Expense Analyser Report | Generated {generated_str}")
            f_right = _pdf_escape(f"Page {idx} of {total}")
            page_cmds.append(
                f"q 0.45 0.50 0.58 rg BT /F1 7.5 Tf 1 0 0 1 {self.MARGIN_X:.2f} 22.00 Tm ({f_left}) Tj ET Q"
            )
            page_cmds.append(
                f"q 0.45 0.50 0.58 rg BT /F1 7.5 Tf 1 0 0 1 {self.PAGE_W - self.MARGIN_X - 52.0:.2f} 22.00 Tm ({f_right}) Tj ET Q"
            )

        objects: List[bytes] = []

        def add_obj(body: bytes) -> int:
            objects.append(body)
            return len(objects)

        f1_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
        f2_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

        content_ids: List[int] = []
        for page_cmds in self.pages:
            stream_bytes = "\n".join(page_cmds).encode("latin-1", errors="replace")
            cid = add_obj(
                f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
                + stream_bytes
                + b"\nendstream"
            )
            content_ids.append(cid)

        pages_obj_num = len(objects) + len(content_ids) + 1
        page_ids: List[int] = []
        for cid in content_ids:
            pid = add_obj(
                f"<< /Type /Page /Parent {pages_obj_num} 0 R /MediaBox [0 0 595 842] "
                f"/Resources << /Font << /F1 {f1_id} 0 R /F2 {f2_id} 0 R >> >> /Contents {cid} 0 R >>".encode("ascii")
            )
            page_ids.append(pid)

        kids = " ".join(f"{pid} 0 R" for pid in page_ids)
        pages_id = add_obj(f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii"))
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


def generate_spending_report_pdf(
    report: Dict[str, Any],
    savings_selections: Optional[Dict[str, float]] = None,
) -> bytes:
    """
    Render a printable, branded CardWise PDF Spending Report containing all sections
    from Specification Section 12.
    """
    pdf = _VectorPDFBuilder()
    currency = report.get("currency") or "AED"

    # --- Top CardWise Dark Navy Banner ---
    banner_h = 74.0
    pdf.rect(0, pdf.PAGE_H - banner_h, pdf.PAGE_W, banner_h, fill_rgb=(0.059, 0.090, 0.165))
    pdf.rect(0, pdf.PAGE_H - banner_h, pdf.PAGE_W, 3.0, fill_rgb=(0.063, 0.725, 0.506))  # Emerald accent line
    pdf.text(pdf.MARGIN_X, pdf.PAGE_H - 30.0, "CardWise", size=17.0, bold=True, rgb=(1.0, 1.0, 1.0))
    pdf.text(pdf.MARGIN_X + 86.0, pdf.PAGE_H - 30.0, "Personal Statement Spending Report", size=12.0, bold=False, rgb=(0.58, 0.77, 0.99))

    masked = report.get("masked_identifier") or "Masked"
    sub_meta = (
        f"{report.get('bank_name', 'Statement')} | {report.get('statement_type_label', '')} "
        f"({masked}) | Period: {report.get('period_label', 'N/A')} | {report.get('transaction_count', 0)} transactions"
    )
    pdf.text(pdf.MARGIN_X, pdf.PAGE_H - 52.0, _truncate(sub_meta, 105), size=8.5, rgb=(0.80, 0.85, 0.92))
    pdf.y = pdf.PAGE_H - banner_h - 18.0

    # --- Reconciliation & Coverage Bar ---
    rec = report.get("reconciliation") or {}
    rec_label = rec.get("label") or "Unable to verify statement totals."
    is_ver = rec.get("status") == "verified"
    pdf.rect(
        pdf.MARGIN_X,
        pdf.y - 22.0,
        pdf.CONTENT_W,
        24.0,
        fill_rgb=(0.93, 0.99, 0.96) if is_ver else (1.0, 0.98, 0.91),
        stroke_rgb=(0.65, 0.95, 0.81) if is_ver else (0.98, 0.85, 0.55),
    )
    pdf.text(
        pdf.MARGIN_X + 10.0,
        pdf.y - 13.0,
        _truncate(f"Status: {rec_label}  |  {report.get('coverage_note', '')}", 102),
        size=8.2,
        bold=True,
        rgb=(0.04, 0.37, 0.27) if is_ver else (0.57, 0.25, 0.05),
    )
    pdf.y -= 34.0

    # --- Section 1: 4 Primary Financial Summary KPI Cards ---
    metrics = (report.get("primary_metrics") or [])[:4]
    if metrics:
        card_gap = 8.0
        card_w = (pdf.CONTENT_W - card_gap * (len(metrics) - 1)) / len(metrics)
        card_h = 56.0
        pdf.ensure_space(card_h + 16.0)
        y_bot = pdf.y - card_h
        for i, m in enumerate(metrics):
            cx = pdf.MARGIN_X + i * (card_w + card_gap)
            pdf.rect(cx, y_bot, card_w, card_h, fill_rgb=(0.97, 0.98, 0.995), stroke_rgb=(0.86, 0.89, 0.94))
            pdf.text(cx + 8.0, y_bot + 40.0, _truncate(m.get("label", ""), 22), size=7.8, bold=True, rgb=(0.39, 0.45, 0.55))
            pdf.text(cx + 8.0, y_bot + 22.0, _fmt_money(m.get("amount"), currency), size=11.0, bold=True, rgb=(0.06, 0.09, 0.16))
            pdf.text(cx + 8.0, y_bot + 9.0, _truncate(m.get("subtext", ""), 26), size=6.8, rgb=(0.45, 0.50, 0.58))
        pdf.y = y_bot - 14.0

    totals = report.get("detailed_totals") or {}
    if float(totals.get("merchant_refunds") or 0) > 0:
        pdf.text(
            pdf.MARGIN_X,
            pdf.y,
            f"Merchant Refunds recorded separately: {_fmt_money(totals.get('merchant_refunds'), currency)}",
            size=8.5,
            bold=True,
            rgb=(0.04, 0.45, 0.32),
        )
        pdf.y -= 14.0

    # --- Section 2: Where Your Money Went (Horizontal Bar Chart + Table) ---
    categories = report.get("categories") or []
    if categories:
        pdf.section_heading("Where Your Money Went", "Spending breakdown by category (reconciled to applicable period spend)")
        max_amt = max((float(c.get("amount") or 0) for c in categories), default=1.0) or 1.0
        bar_max_w = 180.0
        for c in categories[:14]:
            pdf.ensure_space(18.0)
            amt = float(c.get("amount") or 0)
            pct = float(c.get("share_pct") or 0)
            cnt = int(c.get("transaction_count") or 0)
            bw = max(2.0, (amt / max_amt) * bar_max_w)
            pdf.text(pdf.MARGIN_X, pdf.y, _truncate(c.get("category", ""), 22), size=8.8, bold=True)
            pdf.rect(pdf.MARGIN_X + 125.0, pdf.y - 1.5, bar_max_w, 8.5, fill_rgb=(0.93, 0.95, 0.97))
            pdf.rect(pdf.MARGIN_X + 125.0, pdf.y - 1.5, bw, 8.5, fill_rgb=(0.145, 0.388, 0.922))
            pdf.right_text(pdf.MARGIN_X + 415.0, pdf.y, _fmt_money(amt, currency), size=8.6, bold=True)
            pdf.right_text(pdf.MARGIN_X + 465.0, pdf.y, f"{pct:.1f}%", size=8.2, rgb=(0.35, 0.42, 0.52))
            pdf.right_text(pdf.MARGIN_X + pdf.CONTENT_W, pdf.y, f"{cnt} tx", size=8.0, rgb=(0.45, 0.50, 0.58))
            pdf.y -= 16.0

    # --- Section 3: Top Merchants ---
    top_m = (report.get("merchants") or {}).get("highest_spending") or []
    if top_m:
        pdf.section_heading("Top Merchants", "Highest spending merchants (excluding repayments, transfers, fees, and EMI principal)")
        pdf.rect(pdf.MARGIN_X, pdf.y - 3.0, pdf.CONTENT_W, 16.0, fill_rgb=(0.95, 0.96, 0.98))
        pdf.text(pdf.MARGIN_X + 4.0, pdf.y + 2.0, "Merchant", size=8.0, bold=True)
        pdf.text(pdf.MARGIN_X + 195.0, pdf.y + 2.0, "Category", size=8.0, bold=True)
        pdf.right_text(pdf.MARGIN_X + 340.0, pdf.y + 2.0, "Count", size=8.0, bold=True)
        pdf.right_text(pdf.MARGIN_X + 430.0, pdf.y + 2.0, "Average", size=8.0, bold=True)
        pdf.right_text(pdf.MARGIN_X + pdf.CONTENT_W - 4.0, pdf.y + 2.0, "Total", size=8.0, bold=True)
        pdf.y -= 18.0
        for m in top_m[:8]:
            pdf.ensure_space(16.0)
            pdf.text(pdf.MARGIN_X + 4.0, pdf.y, _truncate(m.get("merchant", ""), 32), size=8.4)
            pdf.text(pdf.MARGIN_X + 195.0, pdf.y, _truncate(m.get("category", ""), 18), size=8.0, rgb=(0.39, 0.45, 0.55))
            pdf.right_text(pdf.MARGIN_X + 340.0, pdf.y, str(m.get("transaction_count", 0)), size=8.2)
            pdf.right_text(pdf.MARGIN_X + 430.0, pdf.y, _fmt_money(m.get("average_transaction"), currency), size=8.2)
            pdf.right_text(pdf.MARGIN_X + pdf.CONTENT_W - 4.0, pdf.y, _fmt_money(m.get("total_amount"), currency), size=8.4, bold=True)
            pdf.y -= 14.5

    # --- Section 4: Largest Purchases ---
    largest = (report.get("merchants") or {}).get("largest_purchases") or []
    if largest:
        pdf.section_heading("Largest Single Purchases")
        for tx in largest[:6]:
            pdf.ensure_space(15.0)
            pdf.text(pdf.MARGIN_X + 4.0, pdf.y, str(tx.get("date", "")), size=8.2, rgb=(0.39, 0.45, 0.55))
            pdf.text(pdf.MARGIN_X + 78.0, pdf.y, _truncate(tx.get("merchant", ""), 34), size=8.4, bold=True)
            pdf.text(pdf.MARGIN_X + 290.0, pdf.y, _truncate(tx.get("category", ""), 20), size=8.0, rgb=(0.39, 0.45, 0.55))
            pdf.right_text(pdf.MARGIN_X + pdf.CONTENT_W - 4.0, pdf.y, _fmt_money(tx.get("amount"), currency), size=8.5, bold=True)
            pdf.y -= 14.0

    # --- Section 5: Bank Charges ---
    bc = report.get("bank_charges") or {}
    bc_items = bc.get("items") or []
    pdf.section_heading(
        "How Much Did Your Bank Charge You?",
        f"Total net charges: {_fmt_money(bc.get('total_net_charges'), currency)}",
    )
    if not bc_items:
        pdf.text(pdf.MARGIN_X + 4.0, pdf.y, "No bank fees, interest, insurance, or VAT charges were detected on this statement.", size=8.5, rgb=(0.35, 0.42, 0.52))
        pdf.y -= 16.0
    else:
        for ch in bc_items[:10]:
            pdf.ensure_space(15.0)
            pdf.text(pdf.MARGIN_X + 4.0, pdf.y, str(ch.get("date", "")), size=8.0, rgb=(0.39, 0.45, 0.55))
            pdf.text(pdf.MARGIN_X + 74.0, pdf.y, _truncate(ch.get("charge_type", ""), 24), size=8.2, bold=True)
            pdf.text(pdf.MARGIN_X + 220.0, pdf.y, _truncate(ch.get("original_description", ""), 34), size=7.8, rgb=(0.35, 0.42, 0.52))
            prefix = "-" if ch.get("direction") == "credit" else ""
            pdf.right_text(pdf.MARGIN_X + pdf.CONTENT_W - 4.0, pdf.y, f"{prefix}{_fmt_money(ch.get('amount'), currency)}", size=8.3, bold=True)
            pdf.y -= 14.0

    # --- Section 6: Personalised Spending Facts ---
    facts = report.get("facts") or []
    if facts:
        pdf.section_heading("Interesting Facts About Your Spending")
        for f in facts:
            lines = _wrap_text(f"* {f.get('text', '')}", 95)
            pdf.ensure_space(len(lines) * 13.0 + 4.0)
            for ln in lines:
                pdf.text(pdf.MARGIN_X + 6.0, pdf.y, ln, size=8.6)
                pdf.y -= 12.5
            pdf.y -= 2.0

    # --- Section 7: Optional Hypothetical Savings Scenarios ---
    sc = report.get("savings_calculator") or {}
    elig = sc.get("eligible_categories") or []
    selected_rows = []
    for item in elig:
        cat = item["category"]
        pct = float((savings_selections or {}).get(cat, item.get("default_reduction_pct", 0)) or 0)
        if pct > 0:
            cur = float(item.get("current_spending") or 0)
            red = round(cur * (pct / 100.0), 2)
            selected_rows.append((cat, cur, pct, red))

    if selected_rows:
        pdf.section_heading("Hypothetical Savings Scenarios", sc.get("assumption_note", ""))
        tot_red = sum(r[3] for r in selected_rows)
        for cat, cur, pct, red in selected_rows:
            pdf.ensure_space(15.0)
            pdf.text(pdf.MARGIN_X + 4.0, pdf.y, f"{cat} ({pct:.0f}% hypothetical reduction on {_fmt_money(cur, currency)})", size=8.4)
            pdf.right_text(pdf.MARGIN_X + pdf.CONTENT_W - 4.0, pdf.y, _fmt_money(red, currency), size=8.5, bold=True, rgb=(0.04, 0.45, 0.32))
            pdf.y -= 14.0
        pdf.ensure_space(20.0)
        pdf.text(pdf.MARGIN_X + 4.0, pdf.y, "Total Hypothetical Period Reduction", size=8.8, bold=True)
        pdf.right_text(pdf.MARGIN_X + pdf.CONTENT_W - 4.0, pdf.y, _fmt_money(tot_red, currency), size=9.2, bold=True, rgb=(0.04, 0.45, 0.32))
        pdf.y -= 16.0

    # --- Section 8: Statement Coverage & Calculation Limitations ---
    pdf.section_heading("Statement Coverage & Calculation Notes")
    notes = [
        f"Coverage: {report.get('coverage_note', '')}",
        f"Reconciliation: {rec_label}",
        "Categories are automated suggestions; credit card repayments and internal transfers are excluded from consumer spending.",
        "This report reflects only the uploaded statement and does not represent your complete financial position. Sensitive card and account numbers have been masked.",
    ]
    for n in notes:
        for ln in _wrap_text(n, 98):
            pdf.ensure_space(13.0)
            pdf.text(pdf.MARGIN_X + 4.0, pdf.y, ln, size=7.8, rgb=(0.42, 0.48, 0.56))
            pdf.y -= 11.5

    return pdf.finalize()
