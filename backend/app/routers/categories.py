from datetime import date
from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func, or_
from ..auth import get_current_user
from ..database import get_db
from ..models import Category, Transaction, CategoryRule, User, UserCategoryBudget
from ..schemas import CategoryCreate, CategoryUpdate, CategoryResponse

router = APIRouter(prefix="/api/categories", tags=["Categories"])


@router.get("", response_model=List[CategoryResponse])
def get_categories(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    today = date.today()
    first_of_month = date(today.year, today.month, 1)

    categories = (
        db.query(Category)
        .filter(or_(Category.user_id.is_(None), Category.user_id == current_user.id))
        .order_by(Category.name.asc())
        .all()
    )
    user_budgets = {
        b.category_id: float(b.monthly_budget or 0.0)
        for b in db.query(UserCategoryBudget)
        .filter(UserCategoryBudget.user_id == current_user.id)
        .all()
    }
    results = []

    for cat in categories:
        spent = (
            db.query(func.coalesce(func.sum(Transaction.amount), 0.0))
            .filter(
                Transaction.user_id == current_user.id,
                Transaction.category_id == cat.id,
                Transaction.transaction_type == "debit",
                Transaction.date >= first_of_month,
            )
            .scalar()
        )

        rules_count = (
            db.query(func.count(CategoryRule.id))
            .filter(
                CategoryRule.user_id == current_user.id,
                CategoryRule.category_id == cat.id,
            )
            .scalar()
        )

        cat_data = CategoryResponse.from_orm(cat)
        cat_data.monthly_budget = user_budgets.get(
            cat.id,
            float(cat.monthly_budget or 0.0) if cat.user_id == current_user.id else 0.0,
        )
        cat_data.spent_this_month = round(float(spent), 2)
        cat_data.rule_count = rules_count or 0
        results.append(cat_data)

    return results


@router.post("", response_model=CategoryResponse)
def create_category(
    cat_in: CategoryCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    existing = (
        db.query(Category)
        .filter(
            or_(Category.user_id.is_(None), Category.user_id == current_user.id),
            Category.name.ilike(cat_in.name.strip()),
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="Category already exists")

    cat_data = cat_in.dict()
    budget_val = float(cat_data.get("monthly_budget") or 0.0)
    cat = Category(
        user_id=current_user.id,
        name=cat_data["name"].strip(),
        color=cat_data["color"],
        icon=cat_data["icon"],
        monthly_budget=budget_val,
        is_system=False,
    )
    db.add(cat)
    db.flush()

    if budget_val > 0:
        db.add(
            UserCategoryBudget(
                user_id=current_user.id,
                category_id=cat.id,
                monthly_budget=budget_val,
            )
        )

    db.commit()
    db.refresh(cat)
    res = CategoryResponse.from_orm(cat)
    res.monthly_budget = budget_val
    res.spent_this_month = 0.0
    res.rule_count = 0
    return res


@router.put("/{cat_id}", response_model=CategoryResponse)
def update_category(
    cat_id: int,
    cat_in: CategoryUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cat = (
        db.query(Category)
        .filter(
            Category.id == cat_id,
            or_(Category.user_id.is_(None), Category.user_id == current_user.id),
        )
        .first()
    )
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found")

    update_data = cat_in.dict(exclude_unset=True)

    # Per-user monthly budget (works cleanly for both shared system categories & custom categories)
    if "monthly_budget" in update_data and update_data["monthly_budget"] is not None:
        new_budget = float(update_data["monthly_budget"])
        ub = (
            db.query(UserCategoryBudget)
            .filter(
                UserCategoryBudget.user_id == current_user.id,
                UserCategoryBudget.category_id == cat.id,
            )
            .first()
        )
        if ub:
            ub.monthly_budget = new_budget
        else:
            db.add(
                UserCategoryBudget(
                    user_id=current_user.id,
                    category_id=cat.id,
                    monthly_budget=new_budget,
                )
            )
        if cat.user_id == current_user.id:
            cat.monthly_budget = new_budget

    # Only allow renaming / recoloring custom categories owned by this user
    if cat.user_id == current_user.id:
        if "name" in update_data and update_data["name"] is not None:
            cleaned_name = update_data["name"].strip()
            if not cleaned_name:
                raise HTTPException(status_code=400, detail="Category name cannot be empty")
            dup = (
                db.query(Category)
                .filter(
                    Category.id != cat.id,
                    or_(Category.user_id.is_(None), Category.user_id == current_user.id),
                    Category.name.ilike(cleaned_name),
                )
                .first()
            )
            if dup:
                raise HTTPException(status_code=400, detail="Category with this name already exists")
            cat.name = cleaned_name
        for field in ("color", "icon"):
            if field in update_data and update_data[field] is not None:
                setattr(cat, field, update_data[field])

    db.commit()
    db.refresh(cat)

    ub_after = (
        db.query(UserCategoryBudget)
        .filter(
            UserCategoryBudget.user_id == current_user.id,
            UserCategoryBudget.category_id == cat.id,
        )
        .first()
    )
    res = CategoryResponse.from_orm(cat)
    res.monthly_budget = float(ub_after.monthly_budget) if ub_after else 0.0
    return res


@router.delete("/{cat_id}")
def delete_category(
    cat_id: int,
    reassign_to_category_id: int = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cat = (
        db.query(Category)
        .filter(
            Category.id == cat_id,
            or_(Category.user_id.is_(None), Category.user_id == current_user.id),
        )
        .first()
    )
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found")
    if cat.is_system or cat.user_id is None:
        raise HTTPException(status_code=400, detail="System default categories cannot be deleted")

    target_id = None
    if reassign_to_category_id is not None and reassign_to_category_id != cat_id:
        target_cat = (
            db.query(Category)
            .filter(
                Category.id == reassign_to_category_id,
                or_(Category.user_id.is_(None), Category.user_id == current_user.id),
            )
            .first()
        )
        if not target_cat:
            raise HTTPException(status_code=400, detail="Target reassignment category not found")
        target_id = target_cat.id
    else:
        other_cat = db.query(Category).filter(Category.user_id.is_(None), Category.name == "Other").first()
        target_id = other_cat.id if other_cat else None

    reassigned_count = (
        db.query(Transaction)
        .filter(
            Transaction.user_id == current_user.id,
            Transaction.category_id == cat_id,
        )
        .update({"category_id": target_id})
    )

    db.delete(cat)
    db.commit()
    return {
        "status": "success",
        "message": f"Category {cat.name} deleted",
        "reassigned_transactions_count": reassigned_count,
        "reassigned_to_category_id": target_id,
    }
