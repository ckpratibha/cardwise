"""
CardWise — Printable Branded PDF Spending Report Exporter (Pure-Python Vector PDF 1.4).

Generates a clean, professional, multi-page printable PDF report with zero external
system or pip dependencies:
  - CardWise dark navy header banner with dynamic height (zero clipped bank/period text)
  - Masked identifiers only (never includes full card or account numbers)
  - Statement period, coverage & reconciliation status with natural wrapping
  - 4 Primary Financial Summary KPI cards with dynamic uniform height (zero truncation)
  - Transparent "How We Calculate These Totals" reconciliation box
  - Spending Categories table + vector horizontal bar chart (wrapped category names)
  - Top Merchants & Largest Purchases (wrapped merchant/category columns, dynamic row heights)
  - Bank Charges breakdown (wrapped charge type & original description)
  - Personalised Spending Insights
  - Optional Hypothetical Savings Scenarios (honouring user's chosen reductions)
  - Statement coverage & calculation limitations disclaimer + page numbers
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional, Tuple


UAE_TZ = timezone(timedelta(hours=4))


def _pdf_escape(text: Any) -> str:
    """Escape text for Latin-1 Type1 Helvetica PDF strings cleanly."""
    s = str(text or "")
    s = (
        s.replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("\u2022", "*")
        .replace("\u2022\u2022\u2022\u2022", "****")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u00a0", " ")
        .replace("\r", " ")
        .replace("\n", " ")
    )
    s = s.encode("latin-1", errors="replace").decode("latin-1")
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _char_width_em(ch: str) -> float:
    """Approximate Helvetica glyph width in ems for accurate wrapping & right alignment."""
    if ch in "ilI|!.,;:'`":
        return 0.28
    if ch in "fjrt()[]{}\\/\"-":
        return 0.35
    if ch == " ":
        return 0.28
    if ch in "MWmw@%":
        return 0.84
    if ch in "ABCDEFGHKNOPQRSTUVXYZ":
        return 0.67
    if ch.isdigit() or ch in "+=<>":
        return 0.56
    return 0.52


def _estimate_width_pt(text: Any, size: float, bold: bool = False) -> float:
    s = str(text or "")
    factor = 1.06 if bold else 1.0
    return sum(_char_width_em(ch) for ch in s) * size * factor


def _wrap_to_width(text: Any, max_width_pt: float, size: float, bold: bool = False) -> List[str]:
    """
    Wrap text cleanly at word boundaries to fit inside `max_width_pt` without truncation.
    If a single unbroken token exceeds `max_width_pt`, split it cleanly across lines.
    """
    raw = " ".join(str(text or "").split())
    if not raw:
        return [""]
    words = raw.split(" ")
    lines: List[str] = []
    cur = ""

    def _split_long_word(word: str) -> List[str]:
        parts: List[str] = []
        buf = ""
        for ch in word:
            cand = buf + ch
            if buf and _estimate_width_pt(cand, size, bold) > max_width_pt:
                parts.append(buf)
                buf = ch
            else:
                buf = cand
        if buf:
            parts.append(buf)
        return parts or [word]

    for w in words:
        if not cur:
            if _estimate_width_pt(w, size, bold) <= max_width_pt:
                cur = w
            else:
                chunks = _split_long_word(w)
                lines.extend(chunks[:-1])
                cur = chunks[-1]
        else:
            cand = f"{cur} {w}"
            if _estimate_width_pt(cand, size, bold) <= max_width_pt:
                cur = cand
            else:
                lines.append(cur)
                if _estimate_width_pt(w, size, bold) <= max_width_pt:
                    cur = w
                else:
                    chunks = _split_long_word(w)
                    lines.extend(chunks[:-1])
                    cur = chunks[-1]
    if cur:
        lines.append(cur)
    return lines or [""]


def _fit_font_size(text: str, max_width_pt: float, preferred: float, minimum: float = 7.2, bold: bool = True) -> float:
    """Step down font size smoothly so large AED figures never overflow KPI card widths."""
    size = preferred
    while size > minimum and _estimate_width_pt(text, size, bold=bold) > max_width_pt:
        size = round(size - 0.5, 1)
    return max(minimum, size)


def _fmt_money(amount: Any, currency: str = "AED") -> str:
    try:
        n = float(amount or 0)
        if n < 0:
            return f"-{currency} {abs(n):,.2f}"
        return f"{currency} {n:,.2f}"
    except Exception:
        return f"{currency} 0.00"


class _VectorPDFBuilder:
    """A4 vector PDF writer with generous margins, dynamic heights, and consistent page breaks."""

    PAGE_W = 595.0
    PAGE_H = 842.0
    MARGIN_X = 40.0
    MARGIN_BOTTOM = 54.0
    CONTENT_W = 595.0 - 80.0  # 515pt

    def __init__(self):
        self.pages: List[List[str]] = []
        self.cmds: List[str] = []
        self.y: float = self.PAGE_H - 40.0
        self._new_page()

    def _new_page(self) -> None:
        self.cmds = []
        self.pages.append(self.cmds)
        self.y = self.PAGE_H - 44.0

    def ensure_space(self, needed_pt: float) -> bool:
        """Start a new page if remaining vertical space is below `needed_pt`. Returns True if broke page."""
        if self.y - needed_pt < self.MARGIN_BOTTOM:
            self._new_page()
            return True
        return False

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
        est_w = _estimate_width_pt(content, size, bold=bold)
        self.text(max(self.MARGIN_X, x_right - est_w), y, content, size=size, bold=bold, rgb=rgb)

    def section_heading(self, title: str, subtitle: str = "") -> None:
        title_lines = _wrap_to_width(title, self.CONTENT_W - 14.0, 12.0, bold=True)
        sub_lines = _wrap_to_width(subtitle, self.CONTENT_W - 14.0, 8.4, bold=False) if subtitle else []
        needed = 12.0 + len(title_lines) * 14.5 + len(sub_lines) * 11.0 + 28.0
        self.ensure_space(needed)
        self.y -= 8.0
        bar_h = max(14.0, len(title_lines) * 14.0)
        self.rect(self.MARGIN_X, self.y - bar_h + 10.0, 3.5, bar_h, fill_rgb=(0.145, 0.388, 0.922))
        for tl in title_lines:
            self.text(self.MARGIN_X + 10.0, self.y, tl, size=12.0, bold=True, rgb=(0.059, 0.090, 0.165))
            self.y -= 14.5
        if sub_lines:
            for sl in sub_lines:
                self.text(self.MARGIN_X + 10.0, self.y, sl, size=8.4, bold=False, rgb=(0.39, 0.45, 0.55))
                self.y -= 11.0
        self.rect(self.MARGIN_X, self.y + 3.0, self.CONTENT_W, 0.6, fill_rgb=(0.86, 0.90, 0.94))
        self.y -= 9.0

    def finalize(self) -> bytes:
        total = len(self.pages)
        generated_str = datetime.now(UAE_TZ).strftime("%d %b %Y, %H:%M UAE")
        for idx, page_cmds in enumerate(self.pages, start=1):
            page_cmds.append(
                f"q 0.86 0.90 0.94 rg {self.MARGIN_X:.2f} 36.00 {self.CONTENT_W:.2f} 0.60 re f Q"
            )
            f_left = _pdf_escape(f"CardWise Free Expense Analyser Report | Generated {generated_str}")
            f_right = f"Page {idx} of {total}"
            f_right_esc = _pdf_escape(f_right)
            f_right_w = _estimate_width_pt(f_right, 7.5, bold=False)
            page_cmds.append(
                f"q 0.45 0.50 0.58 rg BT /F1 7.5 Tf 1 0 0 1 {self.MARGIN_X:.2f} 23.00 Tm ({f_left}) Tj ET Q"
            )
            page_cmds.append(
                f"q 0.45 0.50 0.58 rg BT /F1 7.5 Tf 1 0 0 1 {self.PAGE_W - self.MARGIN_X - f_right_w:.2f} 23.00 Tm ({f_right_esc}) Tj ET Q"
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
    Render a printable, branded CardWise PDF Spending Report with full unwrapped
    headings, dynamic card & row heights, transparent reconciliation notes, and
    clean multi-page breaks.
    """
    pdf = _VectorPDFBuilder()
    currency = report.get("currency") or "AED"

    # --- Top CardWise Dark Navy Banner (Dynamic Height — Zero Clipping) ---
    masked = report.get("masked_identifier") or "Masked"
    sub_meta = (
        f"{report.get('bank_name', 'Statement')} | {report.get('statement_type_label', '')} "
        f"({masked}) | Period: {report.get('period_label', 'N/A')} | {report.get('transaction_count', 0)} transactions"
    )
    meta_lines = _wrap_to_width(sub_meta, pdf.CONTENT_W, 8.6, bold=False)
    banner_h = 54.0 + len(meta_lines) * 12.5 + 10.0

    pdf.rect(0, pdf.PAGE_H - banner_h, pdf.PAGE_W, banner_h, fill_rgb=(0.059, 0.090, 0.165))
    pdf.rect(0, pdf.PAGE_H - banner_h, pdf.PAGE_W, 3.0, fill_rgb=(0.063, 0.725, 0.506))
    pdf.text(pdf.MARGIN_X, pdf.PAGE_H - 30.0, "CardWise", size=17.0, bold=True, rgb=(1.0, 1.0, 1.0))
    pdf.text(
        pdf.MARGIN_X + 86.0,
        pdf.PAGE_H - 30.0,
        "Personal Statement Spending Report",
        size=12.0,
        bold=False,
        rgb=(0.58, 0.77, 0.99),
    )
    meta_y = pdf.PAGE_H - 50.0
    for ml in meta_lines:
        pdf.text(pdf.MARGIN_X, meta_y, ml, size=8.6, rgb=(0.82, 0.87, 0.94))
        meta_y -= 12.5
    pdf.y = pdf.PAGE_H - banner_h - 16.0

    # --- Reconciliation & Coverage Bar (Dynamic Height — Zero Clipping) ---
    rec = report.get("reconciliation") or {}
    rec_label = rec.get("label") or "Unable to verify statement totals."
    is_ver = rec.get("status") == "verified"
    cov_note = str(report.get("coverage_note") or "").strip()
    status_full = f"Status: {rec_label}" + (f"  |  {cov_note}" if cov_note else "")
    status_lines = _wrap_to_width(status_full, pdf.CONTENT_W - 20.0, 8.2, bold=True)
    status_h = 14.0 + len(status_lines) * 11.5
    pdf.ensure_space(status_h + 12.0)
    pdf.rect(
        pdf.MARGIN_X,
        pdf.y - status_h,
        pdf.CONTENT_W,
        status_h,
        fill_rgb=(0.93, 0.99, 0.96) if is_ver else (1.0, 0.98, 0.91),
        stroke_rgb=(0.65, 0.95, 0.81) if is_ver else (0.98, 0.85, 0.55),
    )
    sy = pdf.y - 13.5
    for sl in status_lines:
        pdf.text(
            pdf.MARGIN_X + 10.0,
            sy,
            sl,
            size=8.2,
            bold=True,
            rgb=(0.04, 0.37, 0.27) if is_ver else (0.57, 0.25, 0.05),
        )
        sy -= 11.5
    pdf.y -= status_h + 12.0

    # --- Section 1: 4 Primary Financial Summary KPI Cards (Dynamic Uniform Height, Zero Truncation) ---
    metrics = (report.get("primary_metrics") or [])[:4]
    if metrics:
        card_gap = 8.0
        card_w = (pdf.CONTENT_W - card_gap * (len(metrics) - 1)) / len(metrics)
        inner_w = card_w - 14.0

        prepared_cards = []
        max_label_lines = 1
        max_sub_lines = 1
        for m in metrics:
            lbl_lines = _wrap_to_width(m.get("label", ""), inner_w, 7.8, bold=True)
            amt_str = _fmt_money(m.get("amount"), currency)
            amt_size = _fit_font_size(amt_str, inner_w, preferred=10.8, minimum=7.4, bold=True)
            sub_lines = _wrap_to_width(m.get("subtext", ""), inner_w, 7.0, bold=False)
            max_label_lines = max(max_label_lines, len(lbl_lines))
            max_sub_lines = max(max_sub_lines, len(sub_lines))
            prepared_cards.append((lbl_lines, amt_str, amt_size, sub_lines))

        label_block_h = max_label_lines * 10.0
        amount_block_h = 18.0
        sub_block_h = max_sub_lines * 9.5
        card_h = 10.0 + label_block_h + 4.0 + amount_block_h + 4.0 + sub_block_h + 8.0

        pdf.ensure_space(card_h + 16.0)
        y_top = pdf.y
        y_bot = y_top - card_h

        for i, (lbl_lines, amt_str, amt_size, sub_lines) in enumerate(prepared_cards):
            cx = pdf.MARGIN_X + i * (card_w + card_gap)
            pdf.rect(cx, y_bot, card_w, card_h, fill_rgb=(0.97, 0.98, 0.995), stroke_rgb=(0.86, 0.89, 0.94))

            ly = y_top - 15.0
            for ll in lbl_lines:
                pdf.text(cx + 7.0, ly, ll, size=7.8, bold=True, rgb=(0.35, 0.42, 0.52))
                ly -= 10.0

            ay = y_top - 15.0 - label_block_h - 6.0
            pdf.text(cx + 7.0, ay, amt_str, size=amt_size, bold=True, rgb=(0.06, 0.09, 0.16))

            sub_y = ay - 14.0
            for sl in sub_lines:
                pdf.text(cx + 7.0, sub_y, sl, size=7.0, bold=False, rgb=(0.43, 0.49, 0.57))
                sub_y -= 9.5

        pdf.y = y_bot - 12.0

    # --- Transparent "How We Calculate These Totals" Summary Box ---
    calc = report.get("calculation_breakdown") or {}
    formula_summary = str(calc.get("formula_summary") or "").strip()
    calc_lines_data = calc.get("lines") or []
    if formula_summary or calc_lines_data:
        f_lines = _wrap_to_width(formula_summary, pdf.CONTENT_W - 20.0, 8.2, bold=True) if formula_summary else []
        box_h = 22.0 + len(f_lines) * 11.5 + min(len(calc_lines_data), 10) * 12.0 + 6.0
        pdf.ensure_space(box_h + 12.0)
        y_top = pdf.y
        y_bot = y_top - box_h
        pdf.rect(pdf.MARGIN_X, y_bot, pdf.CONTENT_W, box_h, fill_rgb=(0.96, 0.98, 1.0), stroke_rgb=(0.82, 0.88, 0.96))
        cy = y_top - 14.0
        pdf.text(pdf.MARGIN_X + 10.0, cy, "How We Calculate These Totals", size=8.8, bold=True, rgb=(0.12, 0.25, 0.52))
        cy -= 13.0
        for fl in f_lines:
            pdf.text(pdf.MARGIN_X + 10.0, cy, fl, size=8.1, bold=True, rgb=(0.06, 0.09, 0.16))
            cy -= 11.5
        for item in calc_lines_data[:10]:
            lbl = str(item.get("label") or "")
            amt_txt = _fmt_money(item.get("amount"), currency)
            is_hi = bool(item.get("highlight"))
            pdf.text(
                pdf.MARGIN_X + 10.0,
                cy,
                lbl,
                size=7.9,
                bold=is_hi,
                rgb=(0.06, 0.09, 0.16) if is_hi else (0.33, 0.40, 0.50),
            )
            pdf.right_text(
                pdf.MARGIN_X + pdf.CONTENT_W - 10.0,
                cy,
                amt_txt,
                size=7.9,
                bold=is_hi,
                rgb=(0.06, 0.09, 0.16) if is_hi else (0.20, 0.27, 0.37),
            )
            cy -= 12.0
        pdf.y = y_bot - 10.0
    else:
        totals = report.get("detailed_totals") or {}
        if float(totals.get("merchant_refunds") or 0) > 0:
            pdf.ensure_space(16.0)
            pdf.text(
                pdf.MARGIN_X,
                pdf.y,
                f"Merchant Refunds recorded separately: {_fmt_money(totals.get('merchant_refunds'), currency)}",
                size=8.5,
                bold=True,
                rgb=(0.04, 0.45, 0.32),
            )
            pdf.y -= 14.0

    # --- Section 2: Where Your Money Went (Horizontal Bar Chart + Wrapped Labels) ---
    categories = report.get("categories") or []
    if categories:
        cat_basis = calc.get("category_chart_basis_label") or "Spending breakdown by category"
        cat_denom = calc.get("category_chart_denominator")
        sub_txt = (
            f"{cat_basis} ({_fmt_money(cat_denom, currency)} total across categories)"
            if cat_denom is not None
            else cat_basis
        )
        pdf.section_heading("Where Your Money Went", sub_txt)
        max_amt = max((float(c.get("amount") or 0) for c in categories), default=1.0) or 1.0
        cat_col_w = 132.0
        bar_x = pdf.MARGIN_X + 138.0
        bar_max_w = 152.0
        amt_right_x = pdf.MARGIN_X + 416.0
        pct_right_x = pdf.MARGIN_X + 468.0
        cnt_right_x = pdf.MARGIN_X + pdf.CONTENT_W

        for c in categories:
            cat_lines = _wrap_to_width(c.get("category", ""), cat_col_w, 8.6, bold=True)
            row_h = max(16.5, len(cat_lines) * 11.0 + 5.0)
            pdf.ensure_space(row_h + 4.0)

            amt = float(c.get("amount") or 0)
            pct = float(c.get("share_pct") or 0)
            cnt = int(c.get("transaction_count") or 0)
            bw = max(2.0, (amt / max_amt) * bar_max_w)

            ly = pdf.y
            for cl in cat_lines:
                pdf.text(pdf.MARGIN_X, ly, cl, size=8.6, bold=True)
                ly -= 11.0

            pdf.rect(bar_x, pdf.y - 1.5, bar_max_w, 8.5, fill_rgb=(0.93, 0.95, 0.97))
            pdf.rect(bar_x, pdf.y - 1.5, bw, 8.5, fill_rgb=(0.145, 0.388, 0.922))
            amt_txt = _fmt_money(amt, currency)
            amt_sz = _fit_font_size(amt_txt, 118.0, preferred=8.5, minimum=7.2, bold=True)
            pdf.right_text(amt_right_x, pdf.y, amt_txt, size=amt_sz, bold=True)
            pdf.right_text(pct_right_x, pdf.y, f"{pct:.1f}%", size=8.1, rgb=(0.35, 0.42, 0.52))
            pdf.right_text(cnt_right_x, pdf.y, f"{cnt} tx", size=7.9, rgb=(0.45, 0.50, 0.58))
            pdf.y -= row_h

    # --- Section 3: Top Merchants (Wrapped Columns, Dynamic Row Heights) ---
    top_m = (report.get("merchants") or {}).get("highest_spending") or []
    if top_m:
        pdf.ensure_space(82.0)
        pdf.section_heading(
            "Top Merchants",
            "Highest spending merchants (excluding repayments, transfers, fees, and EMI principal)",
        )

        def _draw_top_merchants_header() -> None:
            pdf.rect(pdf.MARGIN_X, pdf.y - 3.5, pdf.CONTENT_W, 16.5, fill_rgb=(0.94, 0.96, 0.98))
            pdf.text(pdf.MARGIN_X + 4.0, pdf.y + 1.5, "Merchant", size=8.0, bold=True)
            pdf.text(pdf.MARGIN_X + 188.0, pdf.y + 1.5, "Category", size=8.0, bold=True)
            pdf.right_text(pdf.MARGIN_X + 322.0, pdf.y + 1.5, "Count", size=8.0, bold=True)
            pdf.right_text(pdf.MARGIN_X + 418.0, pdf.y + 1.5, "Average", size=8.0, bold=True)
            pdf.right_text(pdf.MARGIN_X + pdf.CONTENT_W - 4.0, pdf.y + 1.5, "Total", size=8.0, bold=True)
            pdf.y -= 18.0

        _draw_top_merchants_header()
        for m in top_m[:10]:
            m_lines = _wrap_to_width(m.get("merchant", ""), 176.0, 8.3, bold=False)
            c_lines = _wrap_to_width(m.get("category", ""), 100.0, 7.9, bold=False)
            row_h = max(15.0, max(len(m_lines), len(c_lines)) * 10.8 + 4.5)
            if pdf.ensure_space(row_h + 18.0):
                _draw_top_merchants_header()

            my = pdf.y
            for ml in m_lines:
                pdf.text(pdf.MARGIN_X + 4.0, my, ml, size=8.3)
                my -= 10.8
            cy = pdf.y
            for cl in c_lines:
                pdf.text(pdf.MARGIN_X + 188.0, cy, cl, size=7.9, rgb=(0.39, 0.45, 0.55))
                cy -= 10.8

            pdf.right_text(pdf.MARGIN_X + 322.0, pdf.y, str(m.get("transaction_count", 0)), size=8.1)
            avg_txt = _fmt_money(m.get("average_transaction"), currency)
            tot_txt = _fmt_money(m.get("total_amount"), currency)
            pdf.right_text(
                pdf.MARGIN_X + 418.0,
                pdf.y,
                avg_txt,
                size=_fit_font_size(avg_txt, 88.0, preferred=8.1, minimum=7.0, bold=False),
            )
            pdf.right_text(
                pdf.MARGIN_X + pdf.CONTENT_W - 4.0,
                pdf.y,
                tot_txt,
                size=_fit_font_size(tot_txt, 90.0, preferred=8.3, minimum=7.0, bold=True),
                bold=True,
            )
            pdf.y -= row_h

    # --- Section 4: Largest Purchases (Wrapped Merchant & Category) ---
    largest = (report.get("merchants") or {}).get("largest_purchases") or []
    if largest:
        pdf.section_heading("Largest Single Purchases")
        for tx in largest[:8]:
            m_lines = _wrap_to_width(tx.get("merchant", ""), 200.0, 8.3, bold=True)
            c_lines = _wrap_to_width(tx.get("category", ""), 110.0, 7.9, bold=False)
            row_h = max(15.0, max(len(m_lines), len(c_lines)) * 10.8 + 4.5)
            pdf.ensure_space(row_h + 4.0)

            pdf.text(pdf.MARGIN_X + 4.0, pdf.y, str(tx.get("date", "")), size=8.1, rgb=(0.39, 0.45, 0.55))
            my = pdf.y
            for ml in m_lines:
                pdf.text(pdf.MARGIN_X + 74.0, my, ml, size=8.3, bold=True)
                my -= 10.8
            cy = pdf.y
            for cl in c_lines:
                pdf.text(pdf.MARGIN_X + 282.0, cy, cl, size=7.9, rgb=(0.39, 0.45, 0.55))
                cy -= 10.8

            amt_txt = _fmt_money(tx.get("amount"), currency)
            pdf.right_text(
                pdf.MARGIN_X + pdf.CONTENT_W - 4.0,
                pdf.y,
                amt_txt,
                size=_fit_font_size(amt_txt, 112.0, preferred=8.4, minimum=7.0, bold=True),
                bold=True,
            )
            pdf.y -= row_h

    # --- Section 5: Bank Charges (Wrapped Charge Type & Description) ---
    bc = report.get("bank_charges") or {}
    bc_items = bc.get("items") or []
    pdf.section_heading(
        "How Much Did Your Bank Charge You?",
        f"Total net charges: {_fmt_money(bc.get('total_net_charges'), currency)}",
    )
    if not bc_items:
        pdf.ensure_space(18.0)
        pdf.text(
            pdf.MARGIN_X + 4.0,
            pdf.y,
            "No bank fees, interest, insurance, or VAT charges were detected on this statement.",
            size=8.5,
            rgb=(0.35, 0.42, 0.52),
        )
        pdf.y -= 16.0
    else:
        for ch in bc_items[:15]:
            t_lines = _wrap_to_width(ch.get("charge_type", ""), 130.0, 8.1, bold=True)
            d_lines = _wrap_to_width(ch.get("original_description", ""), 200.0, 7.7, bold=False)
            row_h = max(15.0, max(len(t_lines), len(d_lines)) * 10.5 + 4.5)
            pdf.ensure_space(row_h + 4.0)

            pdf.text(pdf.MARGIN_X + 4.0, pdf.y, str(ch.get("date", "")), size=8.0, rgb=(0.39, 0.45, 0.55))
            ty = pdf.y
            for tl in t_lines:
                pdf.text(pdf.MARGIN_X + 70.0, ty, tl, size=8.1, bold=True)
                ty -= 10.5
            dy = pdf.y
            for dl in d_lines:
                pdf.text(pdf.MARGIN_X + 208.0, dy, dl, size=7.7, rgb=(0.35, 0.42, 0.52))
                dy -= 10.5

            prefix = "-" if ch.get("direction") == "credit" else ""
            amt_txt = f"{prefix}{_fmt_money(ch.get('amount'), currency)}"
            pdf.right_text(
                pdf.MARGIN_X + pdf.CONTENT_W - 4.0,
                pdf.y,
                amt_txt,
                size=_fit_font_size(amt_txt, 96.0, preferred=8.2, minimum=7.0, bold=True),
                bold=True,
            )
            pdf.y -= row_h

    # --- Section 6: Personalised Spending Facts ---
    facts = report.get("facts") or []
    if facts:
        pdf.section_heading("Interesting Facts About Your Spending")
        for f in facts:
            lines = _wrap_to_width(f"* {f.get('text', '')}", pdf.CONTENT_W - 12.0, 8.5, bold=False)
            pdf.ensure_space(len(lines) * 12.2 + 5.0)
            for ln in lines:
                pdf.text(pdf.MARGIN_X + 6.0, pdf.y, ln, size=8.5)
                pdf.y -= 12.2
            pdf.y -= 2.5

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
            desc_lines = _wrap_to_width(
                f"{cat} ({pct:.0f}% hypothetical reduction on {_fmt_money(cur, currency)})",
                pdf.CONTENT_W - 120.0,
                8.3,
                bold=False,
            )
            row_h = max(14.5, len(desc_lines) * 10.8 + 4.0)
            pdf.ensure_space(row_h + 4.0)
            dy = pdf.y
            for dl in desc_lines:
                pdf.text(pdf.MARGIN_X + 4.0, dy, dl, size=8.3)
                dy -= 10.8
            pdf.right_text(
                pdf.MARGIN_X + pdf.CONTENT_W - 4.0,
                pdf.y,
                _fmt_money(red, currency),
                size=8.4,
                bold=True,
                rgb=(0.04, 0.45, 0.32),
            )
            pdf.y -= row_h
        pdf.ensure_space(20.0)
        pdf.text(pdf.MARGIN_X + 4.0, pdf.y, "Total Hypothetical Period Reduction", size=8.8, bold=True)
        pdf.right_text(
            pdf.MARGIN_X + pdf.CONTENT_W - 4.0,
            pdf.y,
            _fmt_money(tot_red, currency),
            size=9.1,
            bold=True,
            rgb=(0.04, 0.45, 0.32),
        )
        pdf.y -= 16.0

    # --- Section 8: Statement Coverage & Calculation Limitations ---
    pdf.section_heading("Statement Coverage & Calculation Notes")
    notes = [
        f"Reporting Period: {report.get('period_label', 'N/A')} ({report.get('transaction_count', 0)} transactions)",
        f"Coverage: {report.get('coverage_note', '')}",
        f"Reconciliation: {rec_label}",
        "Categories are automated suggestions; credit card repayments and internal transfers are excluded from consumer spending.",
        "This report reflects only the uploaded statement and does not represent your complete financial position. Sensitive card and account numbers have been masked.",
    ]
    for n in notes:
        for ln in _wrap_to_width(n, pdf.CONTENT_W - 8.0, 7.9, bold=False):
            pdf.ensure_space(12.5)
            pdf.text(pdf.MARGIN_X + 4.0, pdf.y, ln, size=7.9, rgb=(0.40, 0.46, 0.54))
            pdf.y -= 11.5

    return pdf.finalize()
