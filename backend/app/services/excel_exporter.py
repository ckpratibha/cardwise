"""
CardWise — Genuine Excel (.xlsx) & Safe CSV Exporter for Statement Converter.

Generates:
  1. Standard Excel (.xlsx):
     - Single clean, flat `Transactions` worksheet ready for sorting, filtering,
       accounting, and pivot tables (zero merged data cells).
  2. Detailed Excel (.xlsx):
     - Sheet 1: Transactions
     - Sheet 2: Statement Summary (Extracted vs Calculated figures, Reconciliation Status,
                subtle optional CardWise attribution footer on this sheet only)
     - Sheet 3: Category Summary (clearly labelled as suggestions; excludes repayments
                from spending totals)
     - Sheet 4: Monthly Summary
     - Sheet 5: Bank Charges (Interest, Islamic Profit, Fees, Insurance, VAT, Waivers)
     - Sheet 6: Review Required (included whenever flagged rows or variances exist)
  3. Safe CSV (.csv):
     - UTF-8 with BOM (`utf-8-sig`) for Excel Arabic & English compatibility.
     - Formula-injection protection on all untrusted bank text & reference cells.
     - Leading zeros preserved on reference numbers.
"""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .statement_converter import ConversionResult, ConvertedTransaction, ZERO, q2

# Formula-trigger leading characters per OWASP CSV/Spreadsheet Injection guidance
_FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")


def sanitize_spreadsheet_text(value: Any, for_csv: bool = False) -> str:
    """
    Protect Excel, LibreOffice, and Google Sheets from formula injection
    (e.g., bank description `=HYPERLINK(...)` or `+cmd|' /C calc'!A0`).
    Always returns a safe string.
    """
    if value is None:
        return ""
    s = str(value).replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    stripped_l = s.lstrip(" ")
    if stripped_l and stripped_l[0] in _FORMULA_TRIGGERS:
        return "'" + s
    if for_csv and s and s[0] in _FORMULA_TRIGGERS:
        return "'" + s
    return s


# ---------------------------------------------------------------------------
# Column Definitions (Sections 8 & 9 of Specification)
# ---------------------------------------------------------------------------

BANK_ACCOUNT_HEADERS = [
    "Transaction Date",
    "Value Date",
    "Original Description",
    "Clean Merchant Name",
    "Reference Number",
    "Debit",
    "Credit",
    "Running Balance",
    "Currency",
    "Suggested Category",
    "Bank",
    "Masked Account",
    "Source Page",
]

CREDIT_CARD_HEADERS = [
    "Transaction Date",
    "Posting Date",
    "Original Description",
    "Clean Merchant Name",
    "Transaction Type",
    "Debit",
    "Credit",
    "Currency",
    "Original Foreign Amount",
    "Original Currency",
    "Suggested Category",
    "EMI Information",
    "Bank",
    "Masked Card Number",
    "Reference Number",
    "Source Page",
]

# Styling palette — clean fintech navy/slate compatible with Excel, LibreOffice & Google Sheets
_FONT_FAMILY = "Calibri"
_NAVY_HEADER_FILL = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
_SUBHEADER_FILL = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
_ZEBRA_FILL = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
_TOTAL_FILL = PatternFill(start_color="EFF6FF", end_color="EFF6FF", fill_type="solid")
_WARN_FILL = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
_VERIFIED_FILL = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")

_HEADER_FONT = Font(name=_FONT_FAMILY, size=11, bold=True, color="FFFFFF")
_SECTION_FONT = Font(name=_FONT_FAMILY, size=11, bold=True, color="0F172A")
_BODY_FONT = Font(name=_FONT_FAMILY, size=10, color="0F172A")
_MUTED_FONT = Font(name=_FONT_FAMILY, size=9, italic=True, color="64748B")
_TOTAL_FONT = Font(name=_FONT_FAMILY, size=10, bold=True, color="0F172A")
_DEBIT_FONT = Font(name=_FONT_FAMILY, size=10, color="991B1B")
_CREDIT_FONT = Font(name=_FONT_FAMILY, size=10, color="065F46")

_THIN_BORDER_SIDE = Side(style="thin", color="E2E8F0")
_CELL_BORDER = Border(bottom=_THIN_BORDER_SIDE)
_TOTAL_BORDER = Border(
    top=Side(style="thin", color="1E3A8A"),
    bottom=Side(style="double", color="1E3A8A"),
)

_NUM_FMT_MONEY = "#,##0.00"
_NUM_FMT_DATE = "DD-MMM-YYYY"
_NUM_FMT_PCT = "0.0%"


def _auto_fit_columns(ws, min_width: int = 10, max_width: int = 48) -> None:
    for col_idx in range(1, ws.max_column + 1):
        col_letter = get_column_letter(col_idx)
        max_len = min_width
        for row_idx in range(1, min(ws.max_row + 1, 500)):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is None:
                continue
            if isinstance(val, date):
                text_len = 13
            elif isinstance(val, (int, float, Decimal)):
                text_len = len(f"{float(val):,.2f}") + 2
            else:
                text_len = len(str(val))
            if text_len > max_len:
                max_len = text_len
        ws.column_dimensions[col_letter].width = min(max_width, max(min_width, max_len + 3))


def _style_header_row(ws, headers: Sequence[str], row_idx: int = 1) -> None:
    ws.row_dimensions[row_idx].height = 24
    for c_idx, title in enumerate(headers, start=1):
        cell = ws.cell(row=row_idx, column=c_idx, value=title)
        cell.font = _HEADER_FONT
        cell.fill = _NAVY_HEADER_FILL
        cell.alignment = Alignment(horizontal="left", vertical="center")


def _write_text_cell(ws, row_idx: int, col_idx: int, val: Any, font=_BODY_FONT, fill=None) -> None:
    safe_val = sanitize_spreadsheet_text(val)
    cell = ws.cell(row=row_idx, column=col_idx, value=safe_val)
    cell.number_format = "@"
    cell.data_type = "s"
    cell.font = font
    if fill:
        cell.fill = fill
    cell.border = _CELL_BORDER
    cell.alignment = Alignment(horizontal="left", vertical="center")


def _write_date_cell(ws, row_idx: int, col_idx: int, val: Optional[date], fill=None) -> None:
    cell = ws.cell(row=row_idx, column=col_idx, value=val if val is not None else "")
    if val is not None:
        cell.number_format = _NUM_FMT_DATE
    cell.font = _BODY_FONT
    if fill:
        cell.fill = fill
    cell.border = _CELL_BORDER
    cell.alignment = Alignment(horizontal="left", vertical="center")


def _write_money_cell(ws, row_idx: int, col_idx: int, val: Optional[Decimal], font=_BODY_FONT, fill=None, border=_CELL_BORDER) -> None:
    cell = ws.cell(row=row_idx, column=col_idx, value=float(q2(val)) if val is not None else None)
    cell.number_format = _NUM_FMT_MONEY
    cell.font = font
    if fill:
        cell.fill = fill
    cell.border = border
    cell.alignment = Alignment(horizontal="right", vertical="center")


# ---------------------------------------------------------------------------
# Sheet 1: Transactions (flat, sortable, filterable, pivot-ready)
# ---------------------------------------------------------------------------

def _build_transactions_sheet(wb: Workbook, result: ConversionResult) -> None:
    ws = wb.active
    ws.title = "Transactions"
    ws.views.sheetView[0].showGridLines = True

    is_acct = result.statement_type == "bank_account"
    headers = BANK_ACCOUNT_HEADERS if is_acct else CREDIT_CARD_HEADERS
    _style_header_row(ws, headers, row_idx=1)

    for idx, tx in enumerate(result.transactions, start=2):
        row_fill = _WARN_FILL if tx.review_flag else (_ZEBRA_FILL if idx % 2 == 1 else None)
        ws.row_dimensions[idx].height = 20

        if is_acct:
            _write_date_cell(ws, idx, 1, tx.transaction_date, fill=row_fill)
            _write_date_cell(ws, idx, 2, tx.value_date, fill=row_fill)
            _write_text_cell(ws, idx, 3, tx.original_description, fill=row_fill)
            _write_text_cell(ws, idx, 4, tx.clean_merchant, fill=row_fill)
            _write_text_cell(ws, idx, 5, tx.reference_number, fill=row_fill)
            _write_money_cell(ws, idx, 6, tx.debit, font=_DEBIT_FONT if tx.debit else _BODY_FONT, fill=row_fill)
            _write_money_cell(ws, idx, 7, tx.credit, font=_CREDIT_FONT if tx.credit else _BODY_FONT, fill=row_fill)
            _write_money_cell(ws, idx, 8, tx.running_balance, fill=row_fill)
            _write_text_cell(ws, idx, 9, tx.currency, fill=row_fill)
            _write_text_cell(ws, idx, 10, tx.suggested_category, fill=row_fill)
            _write_text_cell(ws, idx, 11, tx.bank, fill=row_fill)
            _write_text_cell(ws, idx, 12, tx.masked_identifier, fill=row_fill)
            c_pg = ws.cell(row=idx, column=13, value=int(tx.source_page))
            c_pg.font = _BODY_FONT
            c_pg.border = _CELL_BORDER
            if row_fill:
                c_pg.fill = row_fill
            c_pg.alignment = Alignment(horizontal="right", vertical="center")
        else:
            _write_date_cell(ws, idx, 1, tx.transaction_date, fill=row_fill)
            _write_date_cell(ws, idx, 2, tx.posting_date, fill=row_fill)
            _write_text_cell(ws, idx, 3, tx.original_description, fill=row_fill)
            _write_text_cell(ws, idx, 4, tx.clean_merchant, fill=row_fill)
            _write_text_cell(ws, idx, 5, tx.transaction_type, fill=row_fill)
            _write_money_cell(ws, idx, 6, tx.debit, font=_DEBIT_FONT if tx.debit else _BODY_FONT, fill=row_fill)
            _write_money_cell(ws, idx, 7, tx.credit, font=_CREDIT_FONT if tx.credit else _BODY_FONT, fill=row_fill)
            _write_text_cell(ws, idx, 8, tx.currency, fill=row_fill)
            _write_money_cell(ws, idx, 9, tx.original_foreign_amount, fill=row_fill)
            _write_text_cell(ws, idx, 10, tx.original_currency, fill=row_fill)
            _write_text_cell(ws, idx, 11, tx.suggested_category, fill=row_fill)
            _write_text_cell(ws, idx, 12, tx.emi_info, fill=row_fill)
            _write_text_cell(ws, idx, 13, tx.bank, fill=row_fill)
            _write_text_cell(ws, idx, 14, tx.masked_identifier, fill=row_fill)
            _write_text_cell(ws, idx, 15, tx.reference_number, fill=row_fill)
            c_pg = ws.cell(row=idx, column=16, value=int(tx.source_page))
            c_pg.font = _BODY_FONT
            c_pg.border = _CELL_BORDER
            if row_fill:
                c_pg.fill = row_fill
            c_pg.alignment = Alignment(horizontal="right", vertical="center")

    # Freeze top header & enable AutoFilter across the clean data table (no merged cells!)
    ws.freeze_panes = "A2"
    last_col_letter = get_column_letter(len(headers))
    last_data_row = max(2, len(result.transactions) + 1)
    ws.auto_filter.ref = f"A1:{last_col_letter}{last_data_row}"
    _auto_fit_columns(ws)


# ---------------------------------------------------------------------------
# Sheet 2: Statement Summary
# ---------------------------------------------------------------------------

def _build_statement_summary_sheet(wb: Workbook, result: ConversionResult) -> None:
    ws = wb.create_sheet(title="Statement Summary")
    _style_header_row(ws, ["Field", "Value", "Source"], row_idx=1)

    period_str = ""
    if result.statement_start_date and result.statement_end_date:
        period_str = f"{result.statement_start_date.strftime('%d %b %Y')} to {result.statement_end_date.strftime('%d %b %Y')}"
    elif result.statement_end_date:
        period_str = result.statement_end_date.strftime("%d %b %Y")

    rows: List[tuple] = [
        ("Bank Name", result.bank_name, "Detected from statement"),
        ("Statement Type", "Bank Account" if result.statement_type == "bank_account" else "Credit Card", "Detected from statement"),
        ("Reporting Period", period_str or "Not detected", "Extracted / derived"),
        ("Currency", result.currency, "Detected from statement"),
        ("Masked Account / Card", result.masked_identifier or "Not shown", "Masked for privacy"),
        ("Pages Processed", f"{result.pages_processed} of {result.total_pages}", "Document metadata"),
        ("Number of Transactions", len(result.transactions), "Calculated from transactions"),
        ("Reconciliation Status", result.reconciliation_label, "Financial check"),
    ]

    if result.statement_type == "bank_account":
        if result.extracted_opening_balance is not None:
            rows.append(("Opening Balance", result.extracted_opening_balance, "Extracted from statement"))
        rows.append(("Total Debits", result.calculated_total_debits, "Calculated from transactions"))
        rows.append(("Total Credits", result.calculated_total_credits, "Calculated from transactions"))
        if result.extracted_closing_balance is not None:
            rows.append(("Closing Balance", result.extracted_closing_balance, "Extracted from statement"))
        if result.reconciliation_variance is not None:
            rows.append(("Reconciliation Difference", result.reconciliation_variance, "Calculated vs extracted"))
    else:
        # Credit card breakdown separating extracted statement values vs calculated values
        if result.extracted_opening_balance is not None:
            rows.append(("Previous Statement Balance", result.extracted_opening_balance, "Extracted from statement"))

        # Bucket totals (excluding double counting; repayments never treated as purchases)
        b_totals: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        for tx in result.transactions:
            amt = tx.debit if tx.debit is not None else (tx.credit or ZERO)
            b_totals[tx.raw_bucket] += amt

        rows.extend([
            ("Purchases (Gross)", q2(b_totals["purchase"]), "Calculated from transactions"),
            ("Card Repayments", q2(b_totals["card_repayment"]), "Calculated from transactions"),
            ("Merchant Refunds", q2(b_totals["merchant_refund"]), "Calculated from transactions"),
            ("Instalment Principal", q2(b_totals["emi_principal"]), "Calculated from transactions"),
            ("Interest & Financing Charges", q2(b_totals["interest"]), "Calculated from transactions"),
            ("Bank Fees", q2(b_totals["bank_fee"]), "Calculated from transactions"),
            ("Insurance", q2(b_totals["insurance"]), "Calculated from transactions"),
            ("VAT", q2(b_totals["vat"]), "Calculated from transactions"),
            ("Cashback Credits", q2(b_totals["cashback_credit"]), "Calculated from transactions"),
            ("Reversals & Waivers", q2(b_totals["reversal"]), "Calculated from transactions"),
            ("Total Posted Debits", result.calculated_total_debits, "Calculated from transactions"),
            ("Total Posted Credits", result.calculated_total_credits, "Calculated from transactions"),
        ])
        if result.extracted_closing_balance is not None:
            rows.append(("Closing Statement Balance", result.extracted_closing_balance, "Extracted from statement"))
        if result.extracted_total_due is not None:
            rows.append(("Total Payment Due", result.extracted_total_due, "Extracted from statement"))
        if result.extracted_min_due is not None:
            rows.append(("Minimum Payment Due", result.extracted_min_due, "Extracted from statement"))
        if result.payment_due_date is not None:
            rows.append(("Payment Due Date", result.payment_due_date, "Extracted from statement"))
        if result.reconciliation_variance is not None:
            rows.append(("Reconciliation Difference", result.reconciliation_variance, "Calculated vs extracted"))

    for r_idx, (label, val, src) in enumerate(rows, start=2):
        row_fill = _ZEBRA_FILL if r_idx % 2 == 1 else None
        if label == "Reconciliation Status":
            row_fill = _VERIFIED_FILL if result.reconciliation_status == "verified" else _WARN_FILL
        _write_text_cell(ws, r_idx, 1, label, font=_SECTION_FONT if label == "Reconciliation Status" else _BODY_FONT, fill=row_fill)
        if isinstance(val, Decimal):
            _write_money_cell(ws, r_idx, 2, val, fill=row_fill)
        elif isinstance(val, date):
            _write_date_cell(ws, r_idx, 2, val, fill=row_fill)
        elif isinstance(val, int):
            c = ws.cell(row=r_idx, column=2, value=val)
            c.font = _BODY_FONT
            c.border = _CELL_BORDER
            if row_fill:
                c.fill = row_fill
            c.alignment = Alignment(horizontal="right", vertical="center")
        else:
            _write_text_cell(ws, r_idx, 2, val, fill=row_fill)
        _write_text_cell(ws, r_idx, 3, src, font=_MUTED_FONT, fill=row_fill)

    # Reconciliation notes + subtle CardWise attribution ONLY on Summary worksheet
    note_row = len(rows) + 3
    if result.reconciliation_notes:
        _write_text_cell(ws, note_row, 1, "Reconciliation Notes", font=_SECTION_FONT)
        for n in result.reconciliation_notes:
            note_row += 1
            _write_text_cell(ws, note_row, 1, n, font=_MUTED_FONT)

    footer_row = note_row + 2
    _write_text_cell(
        ws,
        footer_row,
        1,
        "Prepared with CardWise Free PDF Statement Converter (cardwise.ae). Categories are automated suggestions — please verify against your official bank statement.",
        font=_MUTED_FONT,
    )

    ws.freeze_panes = "A2"
    _auto_fit_columns(ws, min_width=16, max_width=56)


# ---------------------------------------------------------------------------
# Sheet 3: Category Summary
# ---------------------------------------------------------------------------

def _build_category_summary_sheet(wb: Workbook, result: ConversionResult) -> None:
    ws = wb.create_sheet(title="Category Summary")
    headers = [
        "Suggested Category",
        "Transaction Count",
        "Total Debits",
        "Total Credits",
        "Net Outflow",
        "Share of Spending",
    ]
    _style_header_row(ws, headers, row_idx=1)

    cat_stats: Dict[str, Dict[str, Any]] = {}
    for tx in result.transactions:
        cat = tx.suggested_category or "Uncategorised"
        if cat not in cat_stats:
            cat_stats[cat] = {"count": 0, "debit": ZERO, "credit": ZERO}
        cat_stats[cat]["count"] += 1
        if tx.debit is not None:
            cat_stats[cat]["debit"] += tx.debit
        if tx.credit is not None:
            cat_stats[cat]["credit"] += tx.credit

    # Exclude card repayments & salary from spending share denominator
    non_spend_cats = {"Card Repayments", "Salary", "Refunds"}
    total_spend_debits = sum(
        (v["debit"] for k, v in cat_stats.items() if k not in non_spend_cats),
        ZERO,
    )

    sorted_cats = sorted(cat_stats.items(), key=lambda kv: (kv[1]["debit"], kv[1]["credit"]), reverse=True)
    r_idx = 2
    sum_count = 0
    sum_dr = ZERO
    sum_cr = ZERO

    for cat_name, st in sorted_cats:
        row_fill = _ZEBRA_FILL if r_idx % 2 == 1 else None
        net_out = q2(st["debit"] - st["credit"])
        share = float(st["debit"] / total_spend_debits) if (total_spend_debits > ZERO and cat_name not in non_spend_cats) else 0.0

        _write_text_cell(ws, r_idx, 1, cat_name, fill=row_fill)
        c_cnt = ws.cell(row=r_idx, column=2, value=st["count"])
        c_cnt.font = _BODY_FONT
        c_cnt.border = _CELL_BORDER
        if row_fill:
            c_cnt.fill = row_fill
        c_cnt.alignment = Alignment(horizontal="right", vertical="center")

        _write_money_cell(ws, r_idx, 3, q2(st["debit"]), fill=row_fill)
        _write_money_cell(ws, r_idx, 4, q2(st["credit"]), fill=row_fill)
        _write_money_cell(ws, r_idx, 5, net_out, fill=row_fill)

        c_sh = ws.cell(row=r_idx, column=6, value=share if cat_name not in non_spend_cats else None)
        c_sh.number_format = _NUM_FMT_PCT
        c_sh.font = _BODY_FONT
        c_sh.border = _CELL_BORDER
        if row_fill:
            c_sh.fill = row_fill
        c_sh.alignment = Alignment(horizontal="right", vertical="center")

        sum_count += st["count"]
        sum_dr += st["debit"]
        sum_cr += st["credit"]
        r_idx += 1

    # Totals row
    _write_text_cell(ws, r_idx, 1, "Total", font=_TOTAL_FONT, fill=_TOTAL_FILL)
    c_tc = ws.cell(row=r_idx, column=2, value=sum_count)
    c_tc.font = _TOTAL_FONT
    c_tc.fill = _TOTAL_FILL
    c_tc.border = _TOTAL_BORDER
    c_tc.alignment = Alignment(horizontal="right", vertical="center")
    _write_money_cell(ws, r_idx, 3, q2(sum_dr), font=_TOTAL_FONT, fill=_TOTAL_FILL, border=_TOTAL_BORDER)
    _write_money_cell(ws, r_idx, 4, q2(sum_cr), font=_TOTAL_FONT, fill=_TOTAL_FILL, border=_TOTAL_BORDER)
    _write_money_cell(ws, r_idx, 5, q2(sum_dr - sum_cr), font=_TOTAL_FONT, fill=_TOTAL_FILL, border=_TOTAL_BORDER)
    c_ts = ws.cell(row=r_idx, column=6, value=1.0 if total_spend_debits > ZERO else None)
    c_ts.number_format = _NUM_FMT_PCT
    c_ts.font = _TOTAL_FONT
    c_ts.fill = _TOTAL_FILL
    c_ts.border = _TOTAL_BORDER
    c_ts.alignment = Alignment(horizontal="right", vertical="center")

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:F{max(2, r_idx - 1)}"
    _auto_fit_columns(ws)


# ---------------------------------------------------------------------------
# Sheet 4: Monthly Summary
# ---------------------------------------------------------------------------

def _build_monthly_summary_sheet(wb: Workbook, result: ConversionResult) -> None:
    ws = wb.create_sheet(title="Monthly Summary")
    headers = [
        "Month",
        "Transaction Count",
        "Total Debits",
        "Total Credits",
        "Bank Charges & Interest",
        "Net Movement",
    ]
    _style_header_row(ws, headers, row_idx=1)

    months: Dict[str, Dict[str, Any]] = {}
    for tx in result.transactions:
        mk = tx.transaction_date.strftime("%Y-%m")
        if mk not in months:
            months[mk] = {"count": 0, "debit": ZERO, "credit": ZERO, "charges": ZERO}
        months[mk]["count"] += 1
        if tx.debit is not None:
            months[mk]["debit"] += tx.debit
            if tx.raw_bucket in ("interest", "bank_fee", "insurance", "vat") or tx.suggested_category in ("Bank Fees", "Interest"):
                months[mk]["charges"] += tx.debit
        if tx.credit is not None:
            months[mk]["credit"] += tx.credit

    r_idx = 2
    tot_cnt = 0
    tot_dr = ZERO
    tot_cr = ZERO
    tot_ch = ZERO
    for mk in sorted(months.keys()):
        st = months[mk]
        row_fill = _ZEBRA_FILL if r_idx % 2 == 1 else None
        _write_text_cell(ws, r_idx, 1, mk, fill=row_fill)
        c_cnt = ws.cell(row=r_idx, column=2, value=st["count"])
        c_cnt.font = _BODY_FONT
        c_cnt.border = _CELL_BORDER
        if row_fill:
            c_cnt.fill = row_fill
        c_cnt.alignment = Alignment(horizontal="right", vertical="center")
        _write_money_cell(ws, r_idx, 3, q2(st["debit"]), fill=row_fill)
        _write_money_cell(ws, r_idx, 4, q2(st["credit"]), fill=row_fill)
        _write_money_cell(ws, r_idx, 5, q2(st["charges"]), fill=row_fill)
        net_mv = q2(st["credit"] - st["debit"]) if result.statement_type == "bank_account" else q2(st["debit"] - st["credit"])
        _write_money_cell(ws, r_idx, 6, net_mv, fill=row_fill)

        tot_cnt += st["count"]
        tot_dr += st["debit"]
        tot_cr += st["credit"]
        tot_ch += st["charges"]
        r_idx += 1

    _write_text_cell(ws, r_idx, 1, "Total", font=_TOTAL_FONT, fill=_TOTAL_FILL)
    c_tc = ws.cell(row=r_idx, column=2, value=tot_cnt)
    c_tc.font = _TOTAL_FONT
    c_tc.fill = _TOTAL_FILL
    c_tc.border = _TOTAL_BORDER
    c_tc.alignment = Alignment(horizontal="right", vertical="center")
    _write_money_cell(ws, r_idx, 3, q2(tot_dr), font=_TOTAL_FONT, fill=_TOTAL_FILL, border=_TOTAL_BORDER)
    _write_money_cell(ws, r_idx, 4, q2(tot_cr), font=_TOTAL_FONT, fill=_TOTAL_FILL, border=_TOTAL_BORDER)
    _write_money_cell(ws, r_idx, 5, q2(tot_ch), font=_TOTAL_FONT, fill=_TOTAL_FILL, border=_TOTAL_BORDER)
    tot_mv = q2(tot_cr - tot_dr) if result.statement_type == "bank_account" else q2(tot_dr - tot_cr)
    _write_money_cell(ws, r_idx, 6, tot_mv, font=_TOTAL_FONT, fill=_TOTAL_FILL, border=_TOTAL_BORDER)

    ws.freeze_panes = "A2"
    _auto_fit_columns(ws)


# ---------------------------------------------------------------------------
# Sheet 5: Bank Charges
# ---------------------------------------------------------------------------

def _build_bank_charges_sheet(wb: Workbook, result: ConversionResult) -> None:
    ws = wb.create_sheet(title="Bank Charges")
    headers = [
        "Date",
        "Charge Type",
        "Original Description",
        "Debit",
        "Credit / Waiver",
        "Currency",
        "Source Page",
    ]
    _style_header_row(ws, headers, row_idx=1)

    charge_rows = [
        tx
        for tx in result.transactions
        if (
            tx.raw_bucket in ("interest", "bank_fee", "insurance", "vat", "reversal")
            or tx.suggested_category in ("Bank Fees", "Interest")
        )
    ]

    r_idx = 2
    tot_dr = ZERO
    tot_cr = ZERO
    for tx in charge_rows:
        row_fill = _ZEBRA_FILL if r_idx % 2 == 1 else None
        _write_date_cell(ws, r_idx, 1, tx.transaction_date, fill=row_fill)
        charge_lbl = tx.transaction_type if result.statement_type == "credit_card" else (tx.suggested_category or "Bank Fee")
        _write_text_cell(ws, r_idx, 2, charge_lbl, fill=row_fill)
        _write_text_cell(ws, r_idx, 3, tx.original_description, fill=row_fill)
        _write_money_cell(ws, r_idx, 4, tx.debit, font=_DEBIT_FONT if tx.debit else _BODY_FONT, fill=row_fill)
        _write_money_cell(ws, r_idx, 5, tx.credit, font=_CREDIT_FONT if tx.credit else _BODY_FONT, fill=row_fill)
        _write_text_cell(ws, r_idx, 6, tx.currency, fill=row_fill)
        c_pg = ws.cell(row=r_idx, column=7, value=int(tx.source_page))
        c_pg.font = _BODY_FONT
        c_pg.border = _CELL_BORDER
        if row_fill:
            c_pg.fill = row_fill
        c_pg.alignment = Alignment(horizontal="right", vertical="center")
        if tx.debit:
            tot_dr += tx.debit
        if tx.credit:
            tot_cr += tx.credit
        r_idx += 1

    if not charge_rows:
        _write_text_cell(ws, 2, 1, "No bank fees, interest, or VAT charges were detected on this statement.", font=_MUTED_FONT)
    else:
        _write_text_cell(ws, r_idx, 1, "Total Bank Charges", font=_TOTAL_FONT, fill=_TOTAL_FILL)
        _write_text_cell(ws, r_idx, 2, f"{len(charge_rows)} item(s)", font=_TOTAL_FONT, fill=_TOTAL_FILL)
        _write_text_cell(ws, r_idx, 3, f"Net charges: {result.currency} {q2(tot_dr - tot_cr):,.2f}", font=_TOTAL_FONT, fill=_TOTAL_FILL)
        _write_money_cell(ws, r_idx, 4, q2(tot_dr), font=_TOTAL_FONT, fill=_TOTAL_FILL, border=_TOTAL_BORDER)
        _write_money_cell(ws, r_idx, 5, q2(tot_cr), font=_TOTAL_FONT, fill=_TOTAL_FILL, border=_TOTAL_BORDER)
        _write_text_cell(ws, r_idx, 6, result.currency, font=_TOTAL_FONT, fill=_TOTAL_FILL)
        _write_text_cell(ws, r_idx, 7, "", font=_TOTAL_FONT, fill=_TOTAL_FILL)

    ws.freeze_panes = "A2"
    _auto_fit_columns(ws)


# ---------------------------------------------------------------------------
# Sheet 6: Review Required (included when applicable)
# ---------------------------------------------------------------------------

def _build_review_required_sheet(wb: Workbook, result: ConversionResult) -> None:
    if not result.review_items:
        return
    ws = wb.create_sheet(title="Review Required")
    headers = ["Source Page", "Date", "Description", "Issue Detected", "Suggested Check"]
    _style_header_row(ws, headers, row_idx=1)

    for r_idx, item in enumerate(result.review_items, start=2):
        c_pg = ws.cell(row=r_idx, column=1, value=int(item.get("source_page") or 1))
        c_pg.font = _BODY_FONT
        c_pg.fill = _WARN_FILL
        c_pg.border = _CELL_BORDER
        c_pg.alignment = Alignment(horizontal="right", vertical="center")
        _write_text_cell(ws, r_idx, 2, item.get("transaction_date", ""), fill=_WARN_FILL)
        _write_text_cell(ws, r_idx, 3, item.get("description", ""), fill=_WARN_FILL)
        _write_text_cell(ws, r_idx, 4, item.get("reason", ""), fill=_WARN_FILL)
        _write_text_cell(ws, r_idx, 5, item.get("suggested_action", ""), fill=_WARN_FILL)

    ws.freeze_panes = "A2"
    _auto_fit_columns(ws, min_width=14, max_width=56)


# ---------------------------------------------------------------------------
# Public Export Functions
# ---------------------------------------------------------------------------

def generate_excel_bytes(result: ConversionResult, mode: str = "detailed") -> bytes:
    """
    Generate a genuine .xlsx workbook in memory using openpyxl.
      - mode == 'standard': Sheet 1 (Transactions) only
      - mode == 'detailed': Transactions + Statement Summary + Category Summary
                            + Monthly Summary + Bank Charges + Review Required (when applicable)
    """
    wb = Workbook()
    _build_transactions_sheet(wb, result)

    if (mode or "detailed").strip().lower() != "standard":
        _build_statement_summary_sheet(wb, result)
        _build_category_summary_sheet(wb, result)
        _build_monthly_summary_sheet(wb, result)
        _build_bank_charges_sheet(wb, result)
        _build_review_required_sheet(wb, result)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_csv_bytes(result: ConversionResult) -> bytes:
    """
    Generate a UTF-8 BOM Excel-compatible CSV file using the exact same verified transactions,
    with spreadsheet formula-injection protection and preserved leading zeros on references.
    """
    buf = io.StringIO()
    writer = csv.writer(buf, quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")

    is_acct = result.statement_type == "bank_account"
    headers = BANK_ACCOUNT_HEADERS if is_acct else CREDIT_CARD_HEADERS
    writer.writerow(headers)

    def _fmt_dec(d: Optional[Decimal]) -> str:
        return f"{q2(d):.2f}" if d is not None else ""

    for tx in result.transactions:
        if is_acct:
            writer.writerow([
                tx.transaction_date.isoformat(),
                tx.value_date.isoformat() if tx.value_date else "",
                sanitize_spreadsheet_text(tx.original_description, for_csv=True),
                sanitize_spreadsheet_text(tx.clean_merchant, for_csv=True),
                sanitize_spreadsheet_text(tx.reference_number, for_csv=True),
                _fmt_dec(tx.debit),
                _fmt_dec(tx.credit),
                _fmt_dec(tx.running_balance),
                tx.currency,
                sanitize_spreadsheet_text(tx.suggested_category, for_csv=True),
                sanitize_spreadsheet_text(tx.bank, for_csv=True),
                sanitize_spreadsheet_text(tx.masked_identifier, for_csv=True),
                str(tx.source_page),
            ])
        else:
            writer.writerow([
                tx.transaction_date.isoformat(),
                tx.posting_date.isoformat() if tx.posting_date else "",
                sanitize_spreadsheet_text(tx.original_description, for_csv=True),
                sanitize_spreadsheet_text(tx.clean_merchant, for_csv=True),
                sanitize_spreadsheet_text(tx.transaction_type, for_csv=True),
                _fmt_dec(tx.debit),
                _fmt_dec(tx.credit),
                tx.currency,
                _fmt_dec(tx.original_foreign_amount),
                tx.original_currency,
                sanitize_spreadsheet_text(tx.suggested_category, for_csv=True),
                sanitize_spreadsheet_text(tx.emi_info, for_csv=True),
                sanitize_spreadsheet_text(tx.bank, for_csv=True),
                sanitize_spreadsheet_text(tx.masked_identifier, for_csv=True),
                sanitize_spreadsheet_text(tx.reference_number, for_csv=True),
                str(tx.source_page),
            ])

    # UTF-8 with BOM ensures Microsoft Excel renders Arabic & special characters cleanly
    return buf.getvalue().encode("utf-8-sig")
