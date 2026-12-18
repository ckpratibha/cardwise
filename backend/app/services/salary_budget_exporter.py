"""
CardWise — UAE Salary & Savings Calculator Export Engines (PDF & Formula-Driven Excel).

Zero permanent storage: builds PDF and Excel workbooks strictly in memory from the
customer's submitted calculation snapshot and discards immediately after streaming.

1. Printable A4 PDF Budget Report (`generate_budget_report_pdf`):
   - Reuses `_VectorPDFBuilder` from `pdf_report_exporter.py`
   - Includes monthly income, monthly expenses, vector expense distribution bar chart,
     monthly surplus or shortfall, annual & 5-year projections, savings goals,
     selected what-if scenarios, personalised insights, and calculation assumptions.

2. Genuine Formula-Driven Excel Budget Planner (`generate_budget_planner_excel`):
   - 5 structured worksheets:
     - Sheet 1: `Monthly Budget` (editable blue-tinted input cells + live Excel formulas:
                =SUM(...), =B11-B12, =IF(B11>0,B13/B11,0), =B13*12, =B13*60)
     - Sheet 2: `Expense Breakdown` (every line item with frequency conversion formula
                `=IF(C2="Annual",B2/12,IF(C2="Quarterly",B2/3,IF(C2="One-Time",0,B2)))`)
     - Sheet 3: `Annual Summary` (12-month & 5-year formula projections linked to Sheet 1)
     - Sheet 4: `Savings Goals` (live remaining, progress %, and ROUNDUP months formulas)
     - Sheet 5: `What-If Scenarios` (current vs simulated live delta formulas)
   - OWASP spreadsheet formula-injection protection on all custom text labels.
"""

from __future__ import annotations

import io
from typing import Any, Dict, List, Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .excel_exporter import sanitize_spreadsheet_text
from .pdf_report_exporter import (
    _VectorPDFBuilder,
    _fit_font_size,
    _fmt_money,
    _wrap_to_width,
)


def _format_pct_clean(val: float) -> str:
    if abs(val - round(val)) < 1e-6:
        return f"{int(round(val))}%"
    return f"{val:.1f}%".replace(".0%", "%")

# Styling palette
_FONT = "Calibri"
_NAVY_FILL = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
_TEAL_FILL = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
_INPUT_FILL = PatternFill(start_color="EFF6FF", end_color="EFF6FF", fill_type="solid")
_ZEBRA_FILL = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
_TOTAL_FILL = PatternFill(start_color="DBEAFE", end_color="DBEAFE", fill_type="solid")
_WARN_FILL = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
_SHORTFALL_FILL = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")

_HDR_FONT = Font(name=_FONT, size=11, bold=True, color="FFFFFF")
_SEC_FONT = Font(name=_FONT, size=11, bold=True, color="0F172A")
_BODY_FONT = Font(name=_FONT, size=10, color="0F172A")
_INPUT_FONT = Font(name=_FONT, size=10, bold=True, color="1D4ED8")
_TOTAL_FONT = Font(name=_FONT, size=10, bold=True, color="0F172A")
_MUTED_FONT = Font(name=_FONT, size=9, italic=True, color="64748B")

_THIN = Side(style="thin", color="CBD5E1")
_BORDER = Border(bottom=_THIN)
_TOTAL_BORDER = Border(top=Side(style="thin", color="1E3A8A"), bottom=Side(style="double", color="1E3A8A"))

_FMT_AED = '#,##0.00'
_FMT_PCT = '0.00%'


def _style_hdr(ws, headers: List[str], row_idx: int = 1, fill=_NAVY_FILL) -> None:
    ws.row_dimensions[row_idx].height = 24
    for i, h in enumerate(headers, start=1):
        c = ws.cell(row=row_idx, column=i, value=h)
        c.font = _HDR_FONT
        c.fill = fill
        c.alignment = Alignment(horizontal="left", vertical="center")


def _fit_cols(ws, min_w: int = 12, max_w: int = 44) -> None:
    for c_idx in range(1, ws.max_column + 1):
        col = get_column_letter(c_idx)
        best = min_w
        for r_idx in range(1, min(ws.max_row + 1, 200)):
            val = ws.cell(row=r_idx, column=c_idx).value
            if val is None:
                continue
            s = str(val)
            # Formula strings shouldn't bloat column width
            length = 14 if s.startswith("=") else len(s)
            if length > best:
                best = length
        ws.column_dimensions[col].width = min(max_w, max(min_w, best + 3))


def generate_budget_planner_excel(payload: Dict[str, Any]) -> bytes:
    """
    Build a 5-sheet editable Excel Budget Planner (.xlsx) with live Excel formulas
    that reconcile exactly with the browser calculator.
    """
    wb = Workbook()

    income_items: List[Dict[str, Any]] = payload.get("income_items") or []
    expense_items: List[Dict[str, Any]] = payload.get("expense_items") or []
    groups: List[Dict[str, Any]] = payload.get("groups") or []
    goal: Optional[Dict[str, Any]] = payload.get("goal")
    scenarios: List[Dict[str, Any]] = payload.get("scenarios") or []
    currency_info: Dict[str, Any] = payload.get("display_currency") or {}
    remittance_savings = float(payload.get("remittance_savings_monthly") or 0.0)
    one_time_total = float(payload.get("one_time_expenses_total") or 0.0)

    # =========================================================================
    # Sheet 2 first in memory? No — create Sheet 1 ("Monthly Budget") and Sheet 2 ("Expense Breakdown")
    # so Sheet 1 formulas reference Sheet 2 cleanly!
    # =========================================================================
    ws_budget = wb.active
    ws_budget.title = "Monthly Budget"
    ws_exp = wb.create_sheet(title="Expense Breakdown")
    ws_annual = wb.create_sheet(title="Annual Summary")
    ws_goals = wb.create_sheet(title="Savings Goals")
    ws_whatif = wb.create_sheet(title="What-If Scenarios")

    # -------------------------------------------------------------------------
    # SHEET 2: Expense Breakdown (editable inputs + frequency conversion formulas)
    # -------------------------------------------------------------------------
    _style_hdr(ws_exp, ["Category Group", "Expense Item", "Entered Amount (AED)", "Frequency", "Monthly Equivalent (AED)", "Annual Equivalent (AED)"])
    exp_row = 2
    if not expense_items:
        # Provide starter editable rows from groups if quick mode passed compact items
        for g in groups:
            if g.get("key") == "remaining_savings":
                continue
            expense_items.append({
                "group": g.get("label", "Other"),
                "label": g.get("label", "Expense"),
                "amount": float(g.get("amount") or 0.0),
                "frequency": "Monthly",
            })

    for item in expense_items:
        freq_raw = str(item.get("frequency") or "Monthly").strip()
        freq_norm = {
            "monthly": "Monthly",
            "quarterly": "Quarterly",
            "yearly": "Annual",
            "annual": "Annual",
            "one_time": "One-Time",
            "one-time": "One-Time",
        }.get(freq_raw.lower(), "Monthly")
        amt = round(max(0.0, float(item.get("amount") or 0.0)), 2)

        c1 = ws_exp.cell(row=exp_row, column=1, value=sanitize_spreadsheet_text(item.get("group", "Other")))
        c2 = ws_exp.cell(row=exp_row, column=2, value=sanitize_spreadsheet_text(item.get("label", "Expense")))
        c3 = ws_exp.cell(row=exp_row, column=3, value=amt)
        c4 = ws_exp.cell(row=exp_row, column=4, value=freq_norm)
        # Live Excel frequency conversion formula!
        c5 = ws_exp.cell(
            row=exp_row,
            column=5,
            value=f'=IF(D{exp_row}="Annual",C{exp_row}/12,IF(D{exp_row}="Quarterly",C{exp_row}/3,IF(D{exp_row}="One-Time",0,C{exp_row})))',
        )
        c6 = ws_exp.cell(
            row=exp_row,
            column=6,
            value=f'=IF(D{exp_row}="One-Time",C{exp_row},E{exp_row}*12)',
        )
        c1.font = _BODY_FONT
        c2.font = _BODY_FONT
        c3.font = _INPUT_FONT
        c3.fill = _INPUT_FILL
        c3.number_format = _FMT_AED
        c4.font = _BODY_FONT
        c5.font = _BODY_FONT
        c5.number_format = _FMT_AED
        c6.font = _BODY_FONT
        c6.number_format = _FMT_AED
        for c in (c1, c2, c3, c4, c5, c6):
            c.border = _BORDER
        exp_row += 1

    last_exp_row = max(2, exp_row - 1)
    # Totals row on Expense Breakdown
    ws_exp.cell(row=exp_row, column=1, value="Total Recurring Monthly Expenses").font = _TOTAL_FONT
    ws_exp.cell(row=exp_row, column=5, value=f"=SUM(E2:E{last_exp_row})").number_format = _FMT_AED
    ws_exp.cell(row=exp_row, column=6, value=f"=SUM(F2:F{last_exp_row})").number_format = _FMT_AED
    for col_i in range(1, 7):
        cell = ws_exp.cell(row=exp_row, column=col_i)
        cell.font = _TOTAL_FONT
        cell.fill = _TOTAL_FILL
        cell.border = _TOTAL_BORDER

    ws_exp.freeze_panes = "A2"
    ws_exp.auto_filter.ref = f"A1:F{last_exp_row}"
    _fit_cols(ws_exp)

    # -------------------------------------------------------------------------
    # SHEET 1: Monthly Budget (Inputs + Live Reconciling Formulas!)
    # -------------------------------------------------------------------------
    _style_hdr(ws_budget, ["Section / Item", "Monthly Amount (AED)", "% of Income", "Notes"])

    r = 2
    ws_budget.cell(row=r, column=1, value="MONTHLY INCOME (Editable blue cells)").font = _SEC_FONT
    r += 1
    inc_start = r
    if not income_items:
        income_items = [{"label": "Monthly Take-Home Salary", "amount": float(payload.get("total_monthly_income") or 0.0)}]
    for inc in income_items:
        c_lbl = ws_budget.cell(row=r, column=1, value=sanitize_spreadsheet_text(inc.get("label", "Income")))
        c_amt = ws_budget.cell(row=r, column=2, value=round(max(0.0, float(inc.get("amount") or 0.0)), 2))
        c_lbl.font = _BODY_FONT
        c_amt.font = _INPUT_FONT
        c_amt.fill = _INPUT_FILL
        c_amt.number_format = _FMT_AED
        c_lbl.border = _BORDER
        c_amt.border = _BORDER
        r += 1
    inc_end = r - 1

    # Total Monthly Income row
    tot_inc_row = r
    ws_budget.cell(row=r, column=1, value="Total Monthly Income").font = _TOTAL_FONT
    c_ti = ws_budget.cell(row=r, column=2, value=f"=SUM(B{inc_start}:B{inc_end})")
    c_ti.number_format = _FMT_AED
    c_tip = ws_budget.cell(row=r, column=3, value=1.0)
    c_tip.number_format = _FMT_PCT
    for ci in range(1, 5):
        cell = ws_budget.cell(row=r, column=ci)
        cell.font = _TOTAL_FONT
        cell.fill = _TOTAL_FILL
        cell.border = _TOTAL_BORDER
    r += 2

    # Expense Group Summary rows (SUMIF referencing Expense Breakdown!)
    ws_budget.cell(row=r, column=1, value="MONTHLY EXPENSES BY CATEGORY (Formula-linked to Expense Breakdown)").font = _SEC_FONT
    r += 1
    exp_grp_start = r
    group_labels = [
        "Housing",
        "Daily Living",
        "Transportation",
        "Family & Education",
        "Financial Commitments",
        "Remittances",
        "Annual Provisions",
    ]
    housing_row = None
    debt_row = None
    for gl in group_labels:
        if gl == "Housing":
            housing_row = r
        if gl == "Financial Commitments":
            debt_row = r
        c1 = ws_budget.cell(row=r, column=1, value=gl)
        c2 = ws_budget.cell(row=r, column=2, value=f"=SUMIF('Expense Breakdown'!$A$2:$A${last_exp_row},A{r},'Expense Breakdown'!$E$2:$E${last_exp_row})")
        c3 = ws_budget.cell(row=r, column=3, value=f"=IF($B${tot_inc_row}>0,B{r}/$B${tot_inc_row},0)")
        c1.font = _BODY_FONT
        c2.font = _BODY_FONT
        c2.number_format = _FMT_AED
        c3.font = _BODY_FONT
        c3.number_format = _FMT_PCT
        for c in (c1, c2, c3):
            c.border = _BORDER
        r += 1
    exp_grp_end = r - 1

    # Total Monthly Expenses row
    tot_exp_row = r
    ws_budget.cell(row=r, column=1, value="Total Monthly Expenses").font = _TOTAL_FONT
    c_te = ws_budget.cell(row=r, column=2, value=f"=SUM(B{exp_grp_start}:B{exp_grp_end})")
    c_te.number_format = _FMT_AED
    c_tep = ws_budget.cell(row=r, column=3, value=f"=IF($B${tot_inc_row}>0,B{r}/$B${tot_inc_row},0)")
    c_tep.number_format = _FMT_PCT
    for ci in range(1, 5):
        cell = ws_budget.cell(row=r, column=ci)
        cell.font = _TOTAL_FONT
        cell.fill = _TOTAL_FILL
        cell.border = _TOTAL_BORDER
    r += 2

    # Key Savings & Ratios Block (100% live Excel formulas with explicit shortfall wording!)
    tot_inc_num = float(payload.get("total_monthly_income") or 0.0)
    tot_exp_num = float(payload.get("total_monthly_expenses") or 0.0)
    surplus_num = float(payload.get("monthly_surplus") if payload.get("monthly_surplus") is not None else (tot_inc_num - tot_exp_num))
    is_shortfall_xls = surplus_num < 0
    excess_pct_xls = (
        round(((tot_exp_num - tot_inc_num) / tot_inc_num) * 100.0, 2)
        if (is_shortfall_xls and tot_inc_num > 0)
        else None
    )
    shortfall_note_xls = (
        f"Monthly Shortfall — expenses exceed income by {_format_pct_clean(excess_pct_xls)}"
        if excess_pct_xls is not None
        else "Monthly Shortfall — no monthly income entered"
        if is_shortfall_xls
        else "Potential monthly savings"
    )

    ws_budget.cell(row=r, column=1, value="KEY FINANCIAL METRICS").font = _SEC_FONT
    r += 1
    surplus_row = r
    ws_budget.cell(
        row=r,
        column=1,
        value="Monthly Shortfall (Expenses Exceed Income)" if is_shortfall_xls else "Monthly Remaining / Potential Savings",
    ).font = _TOTAL_FONT
    c_s = ws_budget.cell(row=r, column=2, value=f"=B{tot_inc_row}-B{tot_exp_row}")
    c_s.number_format = _FMT_AED
    c_sp = ws_budget.cell(row=r, column=3, value=f"=IF(B{tot_inc_row}>0,B{surplus_row}/B{tot_inc_row},0)")
    c_sp.number_format = _FMT_PCT
    ws_budget.cell(
        row=r,
        column=4,
        value=f'=IF(B{surplus_row}<0,"{shortfall_note_xls}","Potential monthly savings")',
    ).font = _MUTED_FONT
    for ci in range(1, 4):
        ws_budget.cell(row=r, column=ci).font = _TOTAL_FONT
        ws_budget.cell(row=r, column=ci).border = _TOTAL_BORDER
        if is_shortfall_xls:
            ws_budget.cell(row=r, column=ci).fill = _SHORTFALL_FILL
    r += 1

    if remittance_savings > 0:
        ws_budget.cell(row=r, column=1, value="Personal Savings / Investment Transfers (Remittances)").font = _BODY_FONT
        c_rs = ws_budget.cell(row=r, column=2, value=round(remittance_savings, 2))
        c_rs.number_format = _FMT_AED
        c_rs.font = _INPUT_FONT
        c_rs.fill = _INPUT_FILL
        ws_budget.cell(row=r, column=4, value="Classified as personal savings/investment — not lost expenditure").font = _MUTED_FONT
        r += 1

    ann_sav_row = r
    ws_budget.cell(
        row=r,
        column=1,
        value="Projected Annual Shortfall (12 Months)" if is_shortfall_xls else "Estimated Annual Savings (12 Months)",
    ).font = _BODY_FONT
    c_as = ws_budget.cell(
        row=r,
        column=2,
        value=f"=ABS(B{surplus_row})*12" if is_shortfall_xls else f"=B{surplus_row}*12",
    )
    c_as.number_format = _FMT_AED
    if is_shortfall_xls:
        c_as.fill = _SHORTFALL_FILL
        ws_budget.cell(row=r, column=4, value=shortfall_note_xls).font = _MUTED_FONT
    r += 1

    five_yr_row = r
    ws_budget.cell(
        row=r,
        column=1,
        value="Projected Five-Year Shortfall (60 Months)" if is_shortfall_xls else "Estimated 5-Year Savings (60 Months)",
    ).font = _BODY_FONT
    c_5y = ws_budget.cell(
        row=r,
        column=2,
        value=f"=ABS(B{surplus_row})*60" if is_shortfall_xls else f"=B{surplus_row}*60",
    )
    c_5y.number_format = _FMT_AED
    if is_shortfall_xls:
        c_5y.fill = _SHORTFALL_FILL
        ws_budget.cell(row=r, column=4, value="Assumes constant monthly shortfall over 60 months").font = _MUTED_FONT
    r += 1

    if housing_row:
        ws_budget.cell(row=r, column=1, value="Housing & Utilities Expense Ratio").font = _BODY_FONT
        c_hr = ws_budget.cell(row=r, column=3, value=f"=IF(B{tot_inc_row}>0,B{housing_row}/B{tot_inc_row},0)")
        c_hr.number_format = _FMT_PCT
        r += 1
    if debt_row:
        ws_budget.cell(row=r, column=1, value="Debt Payment Ratio").font = _BODY_FONT
        c_dr = ws_budget.cell(row=r, column=3, value=f"=IF(B{tot_inc_row}>0,B{debt_row}/B{tot_inc_row},0)")
        c_dr.number_format = _FMT_PCT
        r += 1
    if one_time_total > 0:
        ws_budget.cell(row=r, column=1, value="One-Time Expenses (Excluded from Monthly Recurring)").font = _BODY_FONT
        c_ot = ws_budget.cell(row=r, column=2, value=round(one_time_total, 2))
        c_ot.number_format = _FMT_AED
        r += 1

    if currency_info.get("code") and currency_info.get("code") != "AED" and currency_info.get("rate"):
        code = sanitize_spreadsheet_text(currency_info["code"])
        rate = float(currency_info["rate"])
        r += 1
        ws_budget.cell(row=r, column=1, value=f"Home Currency Conversion ({code})").font = _SEC_FONT
        r += 1
        rate_row = r
        ws_budget.cell(row=r, column=1, value=f"Exchange Rate (1 AED to {code})").font = _BODY_FONT
        c_rt = ws_budget.cell(row=r, column=2, value=rate)
        c_rt.font = _INPUT_FONT
        c_rt.fill = _INPUT_FILL
        c_rt.number_format = "0.0000"
        ws_budget.cell(row=r, column=4, value=sanitize_spreadsheet_text(currency_info.get("source") or "Indicative rate")).font = _MUTED_FONT
        r += 1
        ws_budget.cell(row=r, column=1, value=f"Estimated Monthly Savings ({code})").font = _BODY_FONT
        c_ms_fx = ws_budget.cell(row=r, column=2, value=f"=B{surplus_row}*B{rate_row}")
        c_ms_fx.number_format = _FMT_AED
        r += 1

    r += 1
    ws_budget.cell(
        row=r,
        column=1,
        value="Prepared with CardWise UAE Salary & Savings Calculator (cardwise.ae). Edit any blue cell to recalculate automatically.",
    ).font = _MUTED_FONT
    ws_budget.freeze_panes = "A2"
    _fit_cols(ws_budget)

    # -------------------------------------------------------------------------
    # SHEET 3: Annual Summary (12-Month & 5-Year Linked Projections)
    # -------------------------------------------------------------------------
    proj_col_hdr = "Projected Shortfall (AED)" if is_shortfall_xls else "Projected Potential Savings (AED)"
    _style_hdr(ws_annual, ["Horizon", "Projected Income (AED)", "Projected Expenses (AED)", proj_col_hdr, "Cash Flow Status"])
    horizons = [
        ("Monthly (1 Month)", 1),
        ("Quarterly (3 Months)", 3),
        ("Half-Year (6 Months)", 6),
        ("Annual (12 Months)", 12),
        ("3-Year Projection (36 Months)", 36),
        ("5-Year Projection (60 Months)", 60),
    ]
    for idx, (h_lbl, mult) in enumerate(horizons, start=2):
        ws_annual.cell(row=idx, column=1, value=h_lbl).font = _BODY_FONT
        c_i = ws_annual.cell(row=idx, column=2, value=f"='Monthly Budget'!$B${tot_inc_row}*{mult}")
        c_e = ws_annual.cell(row=idx, column=3, value=f"='Monthly Budget'!$B${tot_exp_row}*{mult}")
        c_s2 = ws_annual.cell(
            row=idx,
            column=4,
            value=f"=ABS(B{idx}-C{idx})" if is_shortfall_xls else f"=B{idx}-C{idx}",
        )
        c_st = ws_annual.cell(
            row=idx,
            column=5,
            value=f'=IF(B{idx}<C{idx},"Projected Shortfall","Projected Savings")',
        )
        c_st.font = _BODY_FONT
        c_st.border = _BORDER
        for c in (c_i, c_e, c_s2):
            c.font = _TOTAL_FONT if mult in (12, 60) else _BODY_FONT
            c.number_format = _FMT_AED
            c.border = _BORDER
        ws_annual.cell(row=idx, column=1).border = _BORDER
    ws_annual.freeze_panes = "A2"
    _fit_cols(ws_annual)

    # -------------------------------------------------------------------------
    # SHEET 4: Savings Goals (Live Goal Completion Formulas)
    # -------------------------------------------------------------------------
    _style_hdr(ws_goals, ["Goal Name", "Target Amount (AED)", "Current Savings (AED)", "Monthly Contribution (AED)", "Remaining Required (AED)", "Progress %", "Estimated Months"])
    g_data = goal or {
        "name": "Emergency Fund",
        "target_amount": 50000.0,
        "current_savings": 5000.0,
        "monthly_contribution": 2000.0,
    }
    ws_goals.cell(row=2, column=1, value=sanitize_spreadsheet_text(g_data.get("name") or "Savings Goal")).font = _BODY_FONT
    c_gt = ws_goals.cell(row=2, column=2, value=round(max(0.0, float(g_data.get("target_amount") or 0.0)), 2))
    c_gc = ws_goals.cell(row=2, column=3, value=round(max(0.0, float(g_data.get("current_savings") or 0.0)), 2))
    c_gm = ws_goals.cell(row=2, column=4, value=round(max(0.0, float(g_data.get("monthly_contribution") or 0.0)), 2))
    for c in (c_gt, c_gc, c_gm):
        c.font = _INPUT_FONT
        c.fill = _INPUT_FILL
        c.number_format = _FMT_AED
    c_gr = ws_goals.cell(row=2, column=5, value="=MAX(0,B2-C2)")
    c_gr.number_format = _FMT_AED
    c_gp = ws_goals.cell(row=2, column=6, value="=IF(B2>0,MIN(1,C2/B2),1)")
    c_gp.number_format = _FMT_PCT
    c_gmo = ws_goals.cell(row=2, column=7, value='=IF(E2<=0,0,IF(D2>0,ROUNDUP(E2/D2,0),"N/A"))')
    for ci in range(1, 8):
        ws_goals.cell(row=2, column=ci).border = _BORDER
    ws_goals.freeze_panes = "A2"
    _fit_cols(ws_goals)

    # -------------------------------------------------------------------------
    # SHEET 5: What-If Scenarios (Live Before vs After Formulas)
    # -------------------------------------------------------------------------
    _style_hdr(ws_whatif, ["Scenario Name", "Income Change (AED/mo)", "Expense Change (AED/mo)", "New Monthly Savings (AED)", "Monthly Difference (AED)", "Annual Difference (AED)", "5-Year Difference (AED)"])
    if not scenarios:
        scenarios = [
            {"name": "Salary Increase (+AED 2,000)", "income_delta": 2000.0, "expense_delta": 0.0},
            {"name": "Rent Reduction (-AED 500/mo)", "income_delta": 0.0, "expense_delta": -500.0},
        ]
    for s_idx, sc in enumerate(scenarios, start=2):
        ws_whatif.cell(row=s_idx, column=1, value=sanitize_spreadsheet_text(sc.get("name", "Scenario"))).font = _BODY_FONT
        c_id = ws_whatif.cell(row=s_idx, column=2, value=round(float(sc.get("income_delta") or 0.0), 2))
        c_ed = ws_whatif.cell(row=s_idx, column=3, value=round(float(sc.get("expense_delta") or 0.0), 2))
        for c in (c_id, c_ed):
            c.font = _INPUT_FONT
            c.fill = _INPUT_FILL
            c.number_format = _FMT_AED
        c_ns = ws_whatif.cell(row=s_idx, column=4, value=f"='Monthly Budget'!$B${surplus_row}+B{s_idx}-C{s_idx}")
        c_md = ws_whatif.cell(row=s_idx, column=5, value=f"=D{s_idx}-'Monthly Budget'!$B${surplus_row}")
        c_ad = ws_whatif.cell(row=s_idx, column=6, value=f"=E{s_idx}*12")
        c_5d = ws_whatif.cell(row=s_idx, column=7, value=f"=E{s_idx}*60")
        for c in (c_ns, c_md, c_ad, c_5d):
            c.font = _BODY_FONT
            c.number_format = _FMT_AED
        for ci in range(1, 8):
            ws_whatif.cell(row=s_idx, column=ci).border = _BORDER
    ws_whatif.freeze_panes = "A2"
    _fit_cols(ws_whatif)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_budget_report_pdf(payload: Dict[str, Any]) -> bytes:
    """
    Generate a clean, printable A4 CardWise PDF Budget Report from the calculator state.
    Contains zero unnecessary personal info and states assumptions transparently.
    """
    pdf = _VectorPDFBuilder()

    tot_inc = float(payload.get("total_monthly_income") or 0.0)
    tot_exp = float(payload.get("total_monthly_expenses") or 0.0)
    surplus = float(payload.get("monthly_surplus") or (tot_inc - tot_exp))
    savings_rate = float(payload.get("savings_rate_pct") or 0.0)
    ann_sav = float(payload.get("annual_savings") or (surplus * 12.0))
    five_yr = float(payload.get("five_year_savings") or (surplus * 60.0))
    housing_pct = float(payload.get("housing_pct") or 0.0)
    debt_pct = float(payload.get("debt_pct") or 0.0)
    is_shortfall = surplus < 0
    groups: List[Dict[str, Any]] = payload.get("groups") or []
    insights: List[Dict[str, Any]] = payload.get("insights") or []
    goal: Optional[Dict[str, Any]] = payload.get("goal")
    scenarios: List[Dict[str, Any]] = payload.get("scenarios") or []
    fx = payload.get("display_currency") or {}

    # Top CardWise Navy Banner
    banner_h = 72.0
    pdf.rect(0, pdf.PAGE_H - banner_h, pdf.PAGE_W, banner_h, fill_rgb=(0.059, 0.090, 0.165))
    pdf.rect(0, pdf.PAGE_H - banner_h, pdf.PAGE_W, 3.0, fill_rgb=(0.078, 0.722, 0.651))  # Teal accent
    pdf.text(pdf.MARGIN_X, pdf.PAGE_H - 30.0, "CardWise", size=17.0, bold=True, rgb=(1.0, 1.0, 1.0))
    pdf.text(pdf.MARGIN_X + 86.0, pdf.PAGE_H - 30.0, "UAE Monthly Salary & Savings Budget Report", size=11.5, rgb=(0.58, 0.77, 0.99))
    pdf.text(
        pdf.MARGIN_X,
        pdf.PAGE_H - 52.0,
        "Personal Planning Summary | Currency: AED | Generated locally without account registration",
        size=8.3,
        rgb=(0.80, 0.85, 0.92),
    )
    pdf.y = pdf.PAGE_H - banner_h - 18.0

    # Status Banner (Surplus vs Shortfall — dynamic height, zero truncation)
    is_shortfall = surplus < 0
    shortfall_amt = abs(surplus) if is_shortfall else 0.0
    ann_shortfall = abs(ann_sav) if is_shortfall else 0.0
    five_yr_shortfall = abs(five_yr) if is_shortfall else 0.0
    excess_pct = (
        round(((tot_exp - tot_inc) / tot_inc) * 100.0, 2)
        if (is_shortfall and tot_inc > 0)
        else None
    )
    excess_phrase = (
        f"Expenses exceed income by {_format_pct_clean(excess_pct)}."
        if excess_pct is not None
        else "No monthly income entered; expenses exceed recorded income."
    )

    status_line = (
        f"Monthly Shortfall: {_fmt_money(shortfall_amt, 'AED')} - {excess_phrase} "
        f"Projected Annual Shortfall: {_fmt_money(ann_shortfall, 'AED')} | "
        f"Projected Five-Year Shortfall: {_fmt_money(five_yr_shortfall, 'AED')}"
        if is_shortfall
        else f"Potential Monthly Savings: {_fmt_money(surplus, 'AED')} ({savings_rate:.2f}% savings rate) | Annual Savings: {_fmt_money(ann_sav, 'AED')}"
    )
    status_lines = _wrap_to_width(status_line, pdf.CONTENT_W - 20.0, 8.6, bold=True)
    status_h = 14.0 + len(status_lines) * 12.0
    pdf.rect(
        pdf.MARGIN_X,
        pdf.y - status_h,
        pdf.CONTENT_W,
        status_h,
        fill_rgb=(0.99, 0.92, 0.92) if is_shortfall else (0.93, 0.99, 0.96),
        stroke_rgb=(0.96, 0.65, 0.65) if is_shortfall else (0.60, 0.93, 0.80),
    )
    sy = pdf.y - 14.0
    for sl in status_lines:
        pdf.text(
            pdf.MARGIN_X + 10.0,
            sy,
            sl,
            size=8.6,
            bold=True,
            rgb=(0.68, 0.11, 0.11) if is_shortfall else (0.04, 0.37, 0.27),
        )
        sy -= 12.0
    pdf.y -= status_h + 12.0

    # 4 Primary Summary KPI Cards (Dynamic Uniform Height — Zero Truncation)
    kpis = [
        ("Monthly Income", _fmt_money(tot_inc, "AED"), f"Housing & Utilities: {housing_pct:.1f}%"),
        ("Monthly Expenses", _fmt_money(tot_exp, "AED"), f"Debt ratio: {debt_pct:.1f}%"),
        (
            "Monthly Shortfall" if is_shortfall else "Potential Monthly Savings",
            _fmt_money(shortfall_amt if is_shortfall else surplus, "AED"),
            excess_phrase if is_shortfall else f"Savings rate: {savings_rate:.2f}%",
        ),
        (
            "Projected Five-Year Shortfall" if is_shortfall else "5-Year Projection",
            _fmt_money(five_yr_shortfall if is_shortfall else five_yr, "AED"),
            (
                f"Projected annual shortfall: {_fmt_money(ann_shortfall, 'AED')}"
                if is_shortfall
                else f"Annual savings: {_fmt_money(ann_sav, 'AED')}"
            ),
        ),
    ]
    gap = 8.0
    cw = (pdf.CONTENT_W - gap * 3) / 4.0
    inner_w = cw - 14.0
    prepared = []
    max_lbl = 1
    max_sub = 1
    for lbl, val, sub in kpis:
        ll = _wrap_to_width(lbl, inner_w, 7.6, bold=True)
        sl = _wrap_to_width(sub, inner_w, 6.9, bold=False)
        vs = _fit_font_size(val, inner_w, preferred=10.2, minimum=7.2, bold=True)
        max_lbl = max(max_lbl, len(ll))
        max_sub = max(max_sub, len(sl))
        prepared.append((ll, val, vs, sl))

    ch = 10.0 + max_lbl * 9.8 + 4.0 + 17.0 + 4.0 + max_sub * 9.2 + 8.0
    pdf.ensure_space(ch + 14.0)
    yt = pdf.y
    yb = yt - ch
    for i, (ll, val, vs, sl) in enumerate(prepared):
        cx = pdf.MARGIN_X + i * (cw + gap)
        pdf.rect(cx, yb, cw, ch, fill_rgb=(0.97, 0.98, 0.995), stroke_rgb=(0.86, 0.89, 0.94))
        ly = yt - 14.5
        for line in ll:
            pdf.text(cx + 7.0, ly, line, size=7.6, bold=True, rgb=(0.35, 0.42, 0.52))
            ly -= 9.8
        ay = yt - 14.5 - max_lbl * 9.8 - 5.5
        pdf.text(cx + 7.0, ay, val, size=vs, bold=True, rgb=(0.68, 0.11, 0.11) if (is_shortfall and i >= 2) else (0.06, 0.09, 0.16))
        sub_y = ay - 13.5
        for line in sl:
            pdf.text(cx + 7.0, sub_y, line, size=6.9, rgb=(0.43, 0.49, 0.57))
            sub_y -= 9.2
    pdf.y = yb - 12.0

    if fx.get("code") and fx.get("code") != "AED" and fx.get("rate"):
        fx_code = fx["code"]
        fx_rate = float(fx["rate"])
        fx_txt = (
            f"Home Currency View ({fx_code} @ 1 AED = {fx_rate:.4f} {fx_code}): "
            + (
                f"Monthly Shortfall {_fmt_money(shortfall_amt * fx_rate, fx_code)} | Projected Annual Shortfall {_fmt_money(ann_shortfall * fx_rate, fx_code)}"
                if is_shortfall
                else f"Monthly Savings {_fmt_money(surplus * fx_rate, fx_code)} | Annual Savings {_fmt_money(ann_sav * fx_rate, fx_code)}"
            )
        )
        for fl in _wrap_to_width(fx_txt, pdf.CONTENT_W, 8.2, bold=True):
            pdf.ensure_space(13.0)
            pdf.text(pdf.MARGIN_X, pdf.y, fl, size=8.2, bold=True, rgb=(0.09, 0.35, 0.65))
            pdf.y -= 12.0
        pdf.y -= 4.0

    # Expense Distribution Vector Bar Chart (Wrapped Labels, Zero Truncation)
    if groups:
        pdf.section_heading("Salary & Expense Distribution", "Share of monthly income across each planning group")
        max_v = max((float(g.get("amount") or 0) for g in groups), default=1.0) or 1.0
        bar_w_max = 165.0
        for g in groups:
            amt = float(g.get("amount") or 0)
            if amt <= 0:
                continue
            lbl_lines = _wrap_to_width(g.get("label", ""), 132.0, 8.5, bold=True)
            row_h = max(16.5, len(lbl_lines) * 11.0 + 5.0)
            pdf.ensure_space(row_h + 4.0)
            pct = float(g.get("pct_of_income") or 0)
            bw = max(2.0, (amt / max_v) * bar_w_max)
            is_sav = g.get("key") == "remaining_savings"
            bar_rgb = (0.078, 0.722, 0.651) if is_sav else (0.145, 0.388, 0.922)
            ly = pdf.y
            for line in lbl_lines:
                pdf.text(pdf.MARGIN_X, ly, line, size=8.5, bold=True)
                ly -= 11.0
            pdf.rect(pdf.MARGIN_X + 138.0, pdf.y - 1.5, bar_w_max, 8.5, fill_rgb=(0.93, 0.95, 0.97))
            pdf.rect(pdf.MARGIN_X + 138.0, pdf.y - 1.5, bw, 8.5, fill_rgb=bar_rgb)
            pdf.right_text(pdf.MARGIN_X + 438.0, pdf.y, _fmt_money(amt, "AED"), size=8.4, bold=True)
            pdf.right_text(pdf.MARGIN_X + pdf.CONTENT_W, pdf.y, f"{pct:.1f}%", size=8.1, rgb=(0.35, 0.42, 0.52))
            pdf.y -= row_h

    # Savings Goal Summary
    if goal and float(goal.get("target_amount") or 0) > 0:
        pdf.section_heading("Savings Goal Plan", f"Goal: {goal.get('name', 'Savings Goal')}")
        g_lines = [
            f"Target Amount: {_fmt_money(goal.get('target_amount'), 'AED')}  |  Current Savings: {_fmt_money(goal.get('current_savings'), 'AED')}  |  Remaining: {_fmt_money(goal.get('remaining_amount'), 'AED')}",
            f"Planned Monthly Contribution: {_fmt_money(goal.get('monthly_contribution'), 'AED')}  |  Progress: {float(goal.get('progress_pct') or 0):.1f}%  |  Estimated Timeline: {goal.get('timeline_label', 'N/A')}",
        ]
        for gl in g_lines:
            for line in _wrap_to_width(gl, pdf.CONTENT_W - 8.0, 8.4, bold=False):
                pdf.ensure_space(13.5)
                pdf.text(pdf.MARGIN_X + 4.0, pdf.y, line, size=8.4)
                pdf.y -= 12.5

    # Selected What-If Scenarios
    if scenarios:
        pdf.section_heading("What-If Scenarios", "Impact on monthly, annual, and 5-year net cash flow")
        for sc in scenarios[:5]:
            sc_line = (
                f"* {sc.get('name', 'Scenario')}: New Monthly {_fmt_money(sc.get('new_monthly_savings'), 'AED')} "
                f"(Diff: {_fmt_money(sc.get('monthly_diff'), 'AED')}/mo, {_fmt_money(sc.get('annual_diff'), 'AED')}/yr)"
            )
            for line in _wrap_to_width(sc_line, pdf.CONTENT_W - 8.0, 8.3, bold=False):
                pdf.ensure_space(13.5)
                pdf.text(pdf.MARGIN_X + 4.0, pdf.y, line, size=8.3)
                pdf.y -= 12.5

    # Personalised Insights
    if insights:
        pdf.section_heading("Key Planning Insights")
        for ins in insights[:4]:
            for ln in _wrap_to_width(f"* {ins.get('text', '')}", pdf.CONTENT_W - 12.0, 8.4, bold=False):
                pdf.ensure_space(13.0)
                pdf.text(pdf.MARGIN_X + 6.0, pdf.y, ln, size=8.4)
                pdf.y -= 12.2

    # Calculation Assumptions
    pdf.section_heading("Calculation Assumptions & Disclaimer")
    assumptions = [
        "All projections assume constant monthly income and expenses with 0% investment return unless explicitly modelled separately.",
        "Annual and quarterly expenses are converted to monthly provisions (/12 and /3). One-time expenses are excluded from recurring monthly totals.",
        "This planning report is for personal budgeting only and does not constitute regulated financial advice or an official credit assessment.",
    ]
    for a in assumptions:
        for ln in _wrap_to_width(a, pdf.CONTENT_W - 8.0, 7.9, bold=False):
            pdf.ensure_space(12.5)
            pdf.text(pdf.MARGIN_X + 4.0, pdf.y, ln, size=7.9, rgb=(0.40, 0.46, 0.54))
            pdf.y -= 11.5

    return pdf.finalize()
