"""
CardWise — Public Free Tool API: UAE Salary & Savings Calculator Support Endpoints.

Privacy-First Architecture:
  - Core salary, expense, savings, goal, emergency fund, rent cheque, and what-if
    calculations run 100% locally in the customer's browser.
  - This router provides strictly zero-storage helper endpoints:
      1. GET  /api/tools/salary-calculator/fx-rates
         Cached public AED exchange-rate lookup (never transmits any user salary or
         amount; never exposes API keys; gracefully degrades if unreachable).
      2. POST /api/tools/salary-calculator/export/pdf
         Streams a printable A4 CardWise PDF Budget Report in memory (no-store, noindex).
      3. POST /api/tools/salary-calculator/export/excel
         Streams a genuine 5-sheet formula-driven Excel Budget Planner in memory.
      4. POST /api/tools/salary-calculator/save-budget
         Optional explicit-consent endpoint for authenticated CardWise users to apply
         their planned category budgets into their account (never overwrites without approval).
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import Category, User, UserCategoryBudget
from ..routers.telemetry import record_conversion_event
from ..services.salary_budget_exporter import generate_budget_planner_excel, generate_budget_report_pdf

router = APIRouter(prefix="/api/tools/salary-calculator", tags=["Free Tools - UAE Salary Calculator"])

SUPPORTED_FX_CODES = [
    ("AED", "UAE Dirham"),
    ("INR", "Indian Rupee"),
    ("PKR", "Pakistani Rupee"),
    ("PHP", "Philippine Peso"),
    ("BDT", "Bangladeshi Taka"),
    ("NPR", "Nepalese Rupee"),
    ("LKR", "Sri Lankan Rupee"),
    ("EGP", "Egyptian Pound"),
    ("USD", "US Dollar"),
    ("EUR", "Euro"),
    ("GBP", "British Pound"),
    ("SAR", "Saudi Riyal"),
    ("JOD", "Jordanian Dinar"),
    ("LBP", "Lebanese Pound"),
    ("CAD", "Canadian Dollar"),
    ("AUD", "Australian Dollar"),
]

_fx_lock = threading.Lock()
_fx_cache: Dict[str, Any] = {
    "fetched_at": 0.0,
    "data": None,
}
_FX_CACHE_TTL_SECONDS = 6 * 3600  # 6 hours


def reset_fx_cache() -> None:
    """Test helper to clear cached exchange rates."""
    with _fx_lock:
        _fx_cache["fetched_at"] = 0.0
        _fx_cache["data"] = None


def _apply_private_headers(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"


def _fetch_live_aed_rates() -> Optional[Dict[str, Any]]:
    """
    Fetch public AED exchange rates from ExchangeRate-API Open Access endpoint.
    Never sends any customer financial values. Returns None on network/timeout errors
    so the UI cleanly falls back to AED or manual user rate (never invents rates!).
    """
    try:
        with httpx.Client(timeout=4.0) as client:
            res = client.get("https://open.er-api.com/v6/latest/AED")
            if res.status_code != 200:
                return None
            payload = res.json()
            if payload.get("result") != "success" or not isinstance(payload.get("rates"), dict):
                return None
            raw_rates = payload["rates"]
            filtered = {"AED": 1.0}
            for code, _ in SUPPORTED_FX_CODES:
                if code in raw_rates and raw_rates[code]:
                    filtered[code] = float(raw_rates[code])
            return {
                "available": True,
                "base": "AED",
                "rates": filtered,
                "last_updated": payload.get("time_last_update_utc") or datetime.now(timezone.utc).strftime("%Y-%m-%d UTC"),
                "source": "ExchangeRate-API (open.er-api.com)",
                "disclaimer": "Indicative mid-market rates for planning only. Actual bank and remittance exchange rates and transfer fees may differ.",
            }
    except Exception:
        return None


@router.get("/fx-rates")
def get_aed_fx_rates():
    """
    Return cached public AED exchange rates without ever exposing API credentials
    or transmitting customer amounts. Gracefully returns available=False if unreachable.
    """
    now = time.time()
    with _fx_lock:
        if _fx_cache["data"] and (now - _fx_cache["fetched_at"]) < _FX_CACHE_TTL_SECONDS:
            return _fx_cache["data"]

    live = _fetch_live_aed_rates()
    if live:
        with _fx_lock:
            _fx_cache["fetched_at"] = now
            _fx_cache["data"] = live
        return live

    return {
        "available": False,
        "base": "AED",
        "rates": {"AED": 1.0},
        "last_updated": None,
        "source": None,
        "disclaimer": "Live exchange rates are temporarily unavailable. Continue in AED or enter your preferred exchange rate manually.",
    }


class BudgetExportPayload(BaseModel):
    total_monthly_income: float = 0.0
    total_monthly_expenses: float = 0.0
    monthly_surplus: float = 0.0
    savings_rate_pct: float = 0.0
    annual_savings: float = 0.0
    five_year_savings: float = 0.0
    housing_pct: float = 0.0
    debt_pct: float = 0.0
    remittance_savings_monthly: float = 0.0
    one_time_expenses_total: float = 0.0
    income_items: List[Dict[str, Any]] = Field(default_factory=list)
    expense_items: List[Dict[str, Any]] = Field(default_factory=list)
    groups: List[Dict[str, Any]] = Field(default_factory=list)
    insights: List[Dict[str, Any]] = Field(default_factory=list)
    goal: Optional[Dict[str, Any]] = None
    scenarios: List[Dict[str, Any]] = Field(default_factory=list)
    display_currency: Optional[Dict[str, Any]] = None


@router.post("/export/pdf")
def export_budget_pdf(
    body: BudgetExportPayload,
    db: Session = Depends(get_db),
):
    """Stream printable A4 CardWise PDF Budget Report in memory (zero persistence, zero PII logging)."""
    pdf_bytes = generate_budget_report_pdf(body.model_dump())
    record_conversion_event(db, "salary_calc_pdf_downloaded", source="salary_calculator", commit=True)
    resp = Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="CardWise_UAE_Budget_Report.pdf"'},
    )
    _apply_private_headers(resp)
    return resp


@router.post("/export/excel")
def export_budget_excel(
    body: BudgetExportPayload,
    db: Session = Depends(get_db),
):
    """Stream genuine 5-sheet formula-driven Excel Budget Planner (.xlsx) in memory."""
    xlsx_bytes = generate_budget_planner_excel(body.model_dump())
    record_conversion_event(db, "salary_calc_excel_downloaded", source="salary_calculator", commit=True)
    resp = Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="CardWise_UAE_Budget_Planner.xlsx"'},
    )
    _apply_private_headers(resp)
    return resp


class SaveCalculatedBudgetItem(BaseModel):
    category_name: str = Field(..., min_length=1, max_length=80)
    monthly_budget: float = Field(..., ge=0.0, le=10_000_000)


class SaveCalculatedBudgetRequest(BaseModel):
    items: List[SaveCalculatedBudgetItem] = Field(..., min_length=1, max_length=40)
    confirm_overwrite: bool = False


_CALC_TO_CARDWISE_CAT = {
    "groceries": "Groceries",
    "dining": "Food & Dining",
    "fuel": "Fuel",
    "utilities": "Bills & Utilities",
    "rent": "Rent & Housing",
    "telecommunications": "Telecommunications",
    "transportation": "Transportation & Gas",
    "education": "School Fees",
    "healthcare": "Health & Medical",
    "insurance": "Insurance",
    "subscriptions": "Subscriptions & Tech",
    "shopping": "Shopping & Retail",
    "travel": "Travel & Lodging",
    "remittances": "Remittances",
}


@router.post("/save-budget")
def save_calculated_budget_to_account(
    body: SaveCalculatedBudgetRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Optional authenticated endpoint allowing a signed-in CardWise user to save
    their planned budgets into their account. NEVER overwrites existing configured
    budgets unless `confirm_overwrite=True` is explicitly provided!
    """
    _apply_private_headers(response)
    cats = (
        db.query(Category)
        .filter(or_(Category.user_id.is_(None), Category.user_id == current_user.id))
        .all()
    )
    by_low = {c.name.strip().lower(): c for c in cats}

    existing_budgets = {
        ub.category_id: ub
        for ub in db.query(UserCategoryBudget)
        .filter(UserCategoryBudget.user_id == current_user.id)
        .all()
    }

    conflicts = []
    resolved = []
    for item in body.items:
        if item.monthly_budget <= 0:
            continue
        low = item.category_name.strip().lower()
        target_name = _CALC_TO_CARDWISE_CAT.get(low, item.category_name.strip())
        cat = by_low.get(target_name.lower()) or by_low.get(low)
        if not cat:
            continue
        existing = existing_budgets.get(cat.id)
        if existing and float(existing.monthly_budget or 0) > 0 and not body.confirm_overwrite:
            conflicts.append({
                "category": cat.name,
                "existing_budget": float(existing.monthly_budget),
                "proposed_budget": round(float(item.monthly_budget), 2),
            })
        resolved.append((cat, round(float(item.monthly_budget), 2)))

    if conflicts and not body.confirm_overwrite:
        return {
            "status": "confirmation_required",
            "message": "Some categories already have saved monthly budgets. Confirm to overwrite them.",
            "conflicts": conflicts,
        }

    saved = 0
    for cat, amt in resolved:
        ub = existing_budgets.get(cat.id)
        if ub:
            ub.monthly_budget = amt
            ub.status = "active"
        else:
            db.add(
                UserCategoryBudget(
                    user_id=current_user.id,
                    category_id=cat.id,
                    monthly_budget=amt,
                    status="active",
                    repeat_monthly=True,
                )
            )
        saved += 1

    db.commit()
    return {"status": "saved", "saved_count": saved}
