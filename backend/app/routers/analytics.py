import re
from datetime import date, datetime, timedelta
from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, desc
from ..auth import get_current_user
from ..database import get_db
from ..models import CreditCard, Transaction, Category, User, UserCategoryBudget
from ..schemas import (
    DashboardSummary,
    SpendByCategory,
    MonthlyTrend,
    CardComparison,
)

router = APIRouter(prefix="/api/analytics", tags=["Analytics"])

FINANCE_CHARGE_RE = re.compile(
    r'\b(interest|finance\s+charge|profit\s+charge|murabaha\s+(?:finance|profit)|takaful|credit\s+shield|'
    r'annual\s+(?:membership\s+)?fee|monthly\s+service\s+fee|late\s+(?:payment\s+)?fee|over\s*limit\s+fee|'
    r'processing\s+fee|cash\s+advance\s+fee|foreign\s+transaction\s+fee|overdraft\s+fee|'
    r'bank\s+fee|service\s+charge|installment\s+fee|penalty|vat\s+on)\b',
    re.IGNORECASE,
)

@router.get("/summary", response_model=DashboardSummary)
def get_dashboard_summary(
    card_id: Optional[int] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    today = date.today()
    first_of_this_month = date(today.year, today.month, 1)

    # Calculate last month first day and end day
    if today.month == 1:
        first_of_last_month = date(today.year - 1, 12, 1)
        end_of_last_month = date(today.year, 1, 1) - timedelta(days=1)
    else:
        first_of_last_month = date(today.year, today.month - 1, 1)
        end_of_last_month = first_of_this_month - timedelta(days=1)

    # Base card query (strictly scoped to current_user)
    card_query = db.query(CreditCard).filter(CreditCard.user_id == current_user.id)
    if card_id:
        card_query = card_query.filter(CreditCard.id == card_id)
    cards = card_query.all()
    total_cards = len(cards)
    total_credit_limit = sum(c.credit_limit for c in cards)

    # Balances: sum each card's effective current balance (preferring actual statement balance when available)
    tx_query = db.query(Transaction).filter(Transaction.user_id == current_user.id)
    if card_id:
        tx_query = tx_query.filter(Transaction.card_id == card_id)

    total_current_balance = 0.0
    for c in cards:
        if c.statement_current_balance is not None:
            c_bal = max(0.0, float(c.statement_current_balance))
        elif c.statement_total_due is not None:
            c_bal = max(0.0, float(c.statement_total_due))
        else:
            c_deb = db.query(func.coalesce(func.sum(Transaction.amount), 0.0))\
                .filter(Transaction.card_id == c.id, Transaction.transaction_type == "debit").scalar()
            c_cred = db.query(func.coalesce(func.sum(Transaction.amount), 0.0))\
                .filter(Transaction.card_id == c.id, Transaction.transaction_type == "credit").scalar()
            c_bal = max(0.0, float(c_deb - c_cred))
        total_current_balance += c_bal

    total_available_credit = max(0.0, float(total_credit_limit - total_current_balance))
    overall_utilization = round((total_current_balance / total_credit_limit * 100), 1) if total_credit_limit > 0 else 0.0

    # This month spend & last month spend
    has_this_month = tx_query.filter(
        Transaction.transaction_type == "debit",
        Transaction.date >= first_of_this_month
    ).first()

    if has_this_month:
        this_month_spent = tx_query.filter(
            Transaction.transaction_type == "debit",
            Transaction.date >= first_of_this_month
        ).with_entities(func.coalesce(func.sum(Transaction.amount), 0.0)).scalar()

        last_month_spent = tx_query.filter(
            Transaction.transaction_type == "debit",
            Transaction.date >= first_of_last_month,
            Transaction.date <= end_of_last_month
        ).with_entities(func.coalesce(func.sum(Transaction.amount), 0.0)).scalar()

        payments_this_month = tx_query.filter(
            Transaction.transaction_type == "credit",
            Transaction.date >= first_of_this_month
        ).with_entities(func.coalesce(func.sum(Transaction.amount), 0.0)).scalar()

        top_cat_filter_date = first_of_this_month
    else:
        # Fallback to the latest active month in the transactions (e.g. October 2026)
        latest_date = tx_query.filter(Transaction.transaction_type == "debit")\
            .with_entities(func.max(Transaction.date)).scalar()
        if latest_date:
            active_m_start = date(latest_date.year, latest_date.month, 1)
            prev_m = latest_date.month - 1 if latest_date.month > 1 else 12
            prev_y = latest_date.year if latest_date.month > 1 else latest_date.year - 1
            prev_m_start = date(prev_y, prev_m, 1)
            prev_m_end = active_m_start - timedelta(days=1)

            this_month_spent = tx_query.filter(
                Transaction.transaction_type == "debit",
                Transaction.date >= active_m_start
            ).with_entities(func.coalesce(func.sum(Transaction.amount), 0.0)).scalar()

            last_month_spent = tx_query.filter(
                Transaction.transaction_type == "debit",
                Transaction.date >= prev_m_start,
                Transaction.date <= prev_m_end
            ).with_entities(func.coalesce(func.sum(Transaction.amount), 0.0)).scalar()

            payments_this_month = tx_query.filter(
                Transaction.transaction_type == "credit",
                Transaction.date >= active_m_start
            ).with_entities(func.coalesce(func.sum(Transaction.amount), 0.0)).scalar()

            top_cat_filter_date = active_m_start
        else:
            this_month_spent = 0.0
            last_month_spent = 0.0
            payments_this_month = 0.0
            top_cat_filter_date = first_of_this_month

    # MoM change
    if last_month_spent > 0:
        mom_change = round(((this_month_spent - last_month_spent) / last_month_spent) * 100, 1)
    else:
        mom_change = 0.0

    # Top category this month / active period
    top_cat_row = db.query(Category.name, func.sum(Transaction.amount).label("total"))\
        .join(Transaction, Transaction.category_id == Category.id)\
        .filter(
            Transaction.user_id == current_user.id,
            Transaction.transaction_type == "debit",
            Transaction.date >= top_cat_filter_date
        )
    if card_id:
        top_cat_row = top_cat_row.filter(Transaction.card_id == card_id)

    top_cat = top_cat_row.group_by(Category.name).order_by(desc("total")).first()
    top_category_name = top_cat[0] if top_cat else None

    # Unreviewed count
    unreviewed_q = tx_query.filter(Transaction.is_reviewed == False)
    unreviewed_count = unreviewed_q.count()

    # Finance & Charges total across displayed cards (all debit interest / finance / shield / VAT / bank fee rows)
    debit_rows_q = db.query(Transaction.amount, Transaction.description, Category.name)\
        .outerjoin(Category, Transaction.category_id == Category.id)\
        .filter(
            Transaction.user_id == current_user.id,
            Transaction.transaction_type == "debit",
        )
    if card_id:
        debit_rows_q = debit_rows_q.filter(Transaction.card_id == card_id)
    total_finance_charges = 0.0
    finance_charges_count = 0
    for amt, desc_txt, cat_name in debit_rows_q.all():
        cat_low = (cat_name or "").lower()
        if "financial" in cat_low or "fees" in cat_low or FINANCE_CHARGE_RE.search(desc_txt or ""):
            total_finance_charges += float(amt or 0.0)
            finance_charges_count += 1

    return DashboardSummary(
        total_cards=total_cards,
        total_credit_limit=round(total_credit_limit, 2),
        total_current_balance=round(total_current_balance, 2),
        total_available_credit=round(total_available_credit, 2),
        overall_utilization=overall_utilization,
        total_spent_this_month=round(float(this_month_spent), 2),
        total_spent_last_month=round(float(last_month_spent), 2),
        month_over_month_change_pct=mom_change,
        total_payments_this_month=round(float(payments_this_month), 2),
        total_finance_charges=round(total_finance_charges, 2),
        finance_charges_count=finance_charges_count,
        top_category=top_category_name,
        unreviewed_transactions_count=unreviewed_count,
    )

@router.get("/date-bounds")
def get_date_bounds(
    card_id: Optional[int] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(
        func.min(Transaction.date),
        func.max(Transaction.date),
        func.count(Transaction.id)
    ).filter(Transaction.user_id == current_user.id)
    if card_id:
        query = query.filter(Transaction.card_id == card_id)
    min_d, max_d, count = query.first()
    return {
        "min_date": min_d.isoformat() if min_d else None,
        "max_date": max_d.isoformat() if max_d else None,
        "total_transactions": count or 0,
    }

@router.get("/category-breakdown", response_model=List[SpendByCategory])
def get_category_breakdown(
    card_id: Optional[int] = Query(None),
    month: Optional[str] = Query(None), # YYYY-MM
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    user_budgets = {
        b.category_id: float(b.monthly_budget or 0.0)
        for b in db.query(UserCategoryBudget)
        .filter(UserCategoryBudget.user_id == current_user.id)
        .all()
    }
    query = db.query(
        Category.id,
        func.coalesce(Category.name, "Other").label("category_name"),
        func.coalesce(Category.color, "#94a3b8").label("color"),
        func.coalesce(Category.icon, "Tag").label("icon"),
        func.coalesce(Category.monthly_budget, 0.0).label("monthly_budget"),
        func.sum(Transaction.amount).label("total"),
        func.count(Transaction.id).label("count")
    ).select_from(Transaction)\
     .outerjoin(Category, Transaction.category_id == Category.id)\
     .filter(
         Transaction.user_id == current_user.id,
         Transaction.transaction_type == "debit",
     )

    if card_id:
        query = query.filter(Transaction.card_id == card_id)

    if month:
        parts = month.split("-")
        if len(parts) == 2:
            y, m = int(parts[0]), int(parts[1])
            start_d = date(y, m, 1)
            next_m = m + 1 if m < 12 else 1
            next_y = y if m < 12 else y + 1
            end_d = date(next_y, next_m, 1) - timedelta(days=1)
            query = query.filter(Transaction.date >= start_d, Transaction.date <= end_d)
    elif start_date or end_date:
        if start_date:
            query = query.filter(Transaction.date >= start_date)
        if end_date:
            query = query.filter(Transaction.date <= end_date)
    # Default when no date range / month is specified: include complete record till date!

    rows = query.group_by(Category.id, Category.name, Category.color, Category.icon, Category.monthly_budget)\
                 .order_by(desc("total")).all()

    grand_total = sum(r[5] or 0.0 for r in rows)

    results = []
    for r in rows:
        amount = float(r[5] or 0.0)
        percentage = round((amount / grand_total * 100), 1) if grand_total > 0 else 0.0
        results.append(SpendByCategory(
            category_id=r[0],
            category_name=r[1],
            color=r[2] or "#6366f1",
            icon=r[3] or "Tag",
            monthly_budget=user_budgets.get(r[0], 0.0),
            total_amount=round(amount, 2),
            percentage=percentage,
            transaction_count=r[6] or 0,
        ))

    return results

@router.get("/monthly-trends", response_model=List[MonthlyTrend])
def get_monthly_trends(
    card_id: Optional[int] = Query(None),
    months: Optional[int] = Query(None, le=36),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    today = date.today()
    base_tx_q = db.query(Transaction).filter(Transaction.user_id == current_user.id)
    if card_id:
        base_tx_q = base_tx_q.filter(Transaction.card_id == card_id)

    # Determine month window to display
    if start_date or end_date:
        min_db_d, max_db_d = base_tx_q.with_entities(
            func.min(Transaction.date), func.max(Transaction.date)
        ).first()
        range_start = start_date or min_db_d or date(today.year, today.month, 1)
        range_end = end_date or max_db_d or today
        if range_start > range_end:
            range_start, range_end = range_end, range_start
    elif months:
        # Explicit rolling N-months window ending at latest activity or today
        max_db_d = base_tx_q.with_entities(func.max(Transaction.date)).scalar()
        anchor = max(today, max_db_d) if max_db_d else today
        y = anchor.year
        m = anchor.month - (months - 1)
        while m <= 0:
            m += 12
            y -= 1
        range_start = date(y, m, 1)
        range_end = anchor
    else:
        # Default: complete record till date (earliest transaction month through latest transaction or today)
        min_db_d, max_db_d = base_tx_q.with_entities(
            func.min(Transaction.date), func.max(Transaction.date)
        ).first()
        if min_db_d and max_db_d:
            range_start = date(min_db_d.year, min_db_d.month, 1)
            range_end = max(max_db_d, today)
        else:
            y = today.year
            m = today.month - 5
            while m <= 0:
                m += 12
                y -= 1
            range_start = date(y, m, 1)
            range_end = today

    # Build list of (year, month) tuples from range_start to range_end
    month_slots = []
    cur_y, cur_m = range_start.year, range_start.month
    end_y, end_m = range_end.year, range_end.month
    while (cur_y, cur_m) <= (end_y, end_m) and len(month_slots) < 48:
        month_slots.append((cur_y, cur_m))
        cur_m += 1
        if cur_m > 12:
            cur_m = 1
            cur_y += 1

    results = []
    for y, m in month_slots:
        m_start = date(y, m, 1)
        next_m = m + 1 if m < 12 else 1
        next_y = y if m < 12 else y + 1
        m_end = date(next_y, next_m, 1) - timedelta(days=1)

        # Clamp to explicit start_date / end_date if provided
        eff_start = max(m_start, start_date) if start_date else m_start
        eff_end = min(m_end, end_date) if end_date else m_end
        label = m_start.strftime("%b %Y")

        tx_q = db.query(Transaction).filter(
            Transaction.user_id == current_user.id,
            Transaction.date >= eff_start,
            Transaction.date <= eff_end
        )
        if card_id:
            tx_q = tx_q.filter(Transaction.card_id == card_id)

        debits = tx_q.filter(Transaction.transaction_type == "debit")\
            .with_entities(func.coalesce(func.sum(Transaction.amount), 0.0)).scalar()

        credits = tx_q.filter(Transaction.transaction_type == "credit")\
            .with_entities(func.coalesce(func.sum(Transaction.amount), 0.0)).scalar()

        results.append(MonthlyTrend(
            month_label=label,
            total_debits=round(float(debits), 2),
            total_credits=round(float(credits), 2),
            net_spend=round(float(debits - credits), 2),
        ))

    return results

@router.get("/cards-comparison", response_model=List[CardComparison])
def get_cards_comparison(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    cards = db.query(CreditCard).filter(CreditCard.user_id == current_user.id).all()
    results = []

    for card in cards:
        if card.statement_current_balance is not None:
            current_balance = max(0.0, float(card.statement_current_balance))
        elif card.statement_total_due is not None:
            current_balance = max(0.0, float(card.statement_total_due))
        else:
            debits_all = db.query(func.coalesce(func.sum(Transaction.amount), 0.0))\
                .filter(Transaction.card_id == card.id, Transaction.transaction_type == "debit").scalar()
            credits_all = db.query(func.coalesce(func.sum(Transaction.amount), 0.0))\
                .filter(Transaction.card_id == card.id, Transaction.transaction_type == "credit").scalar()
            current_balance = max(0.0, float(debits_all - credits_all))
        utilization = round((current_balance / card.credit_limit * 100), 1) if card.credit_limit > 0 else 0.0

        period_q = db.query(func.coalesce(func.sum(Transaction.amount), 0.0))\
            .filter(
                Transaction.card_id == card.id,
                Transaction.transaction_type == "debit"
            )
        if start_date:
            period_q = period_q.filter(Transaction.date >= start_date)
        if end_date:
            period_q = period_q.filter(Transaction.date <= end_date)
        spent_in_period = period_q.scalar()

        results.append(CardComparison(
            card_id=card.id,
            card_name=card.name,
            bank=card.bank,
            last4=card.last4,
            color=card.color,
            credit_limit=card.credit_limit,
            current_balance=round(current_balance, 2),
            utilization_percentage=utilization,
            total_spent_current_month=round(float(spent_in_period), 2),
        ))

    return results

@router.get("/top-merchants")
def get_top_merchants(
    card_id: Optional[int] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    limit: int = Query(10, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(
        Transaction.description,
        func.sum(Transaction.amount).label("total_spent"),
        func.count(Transaction.id).label("count")
    ).filter(
        Transaction.user_id == current_user.id,
        Transaction.transaction_type == "debit",
    )

    if card_id:
        query = query.filter(Transaction.card_id == card_id)
    if start_date:
        query = query.filter(Transaction.date >= start_date)
    if end_date:
        query = query.filter(Transaction.date <= end_date)

    rows = query.group_by(Transaction.description).order_by(desc("total_spent")).limit(limit).all()

    return [
        {
            "merchant": r[0],
            "total_spent": round(float(r[1]), 2),
            "count": r[2]
        }
        for r in rows
    ]
