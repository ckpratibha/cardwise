from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session
from ..auth import get_current_user
from ..database import get_db
from ..models import CategoryRule, Category, User
from ..schemas import RuleCreate, RuleUpdate, RuleResponse

router = APIRouter(prefix="/api/rules", tags=["Rules"])


@router.get("", response_model=List[RuleResponse])
def get_rules(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rules = (
        db.query(CategoryRule)
        .filter(CategoryRule.user_id == current_user.id)
        .order_by(CategoryRule.priority.desc(), CategoryRule.id.desc())
        .all()
    )
    results = []
    for r in rules:
        rule_data = RuleResponse.from_orm(r)
        if r.category:
            rule_data.category_name = r.category.name
            rule_data.category_color = r.category.color
        results.append(rule_data)
    return results


@router.post("", response_model=RuleResponse)
def create_rule(
    rule_in: RuleCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cat = (
        db.query(Category)
        .filter(
            Category.id == rule_in.category_id,
            or_(Category.user_id.is_(None), Category.user_id == current_user.id),
        )
        .first()
    )
    if not cat:
        raise HTTPException(status_code=400, detail="Target category does not exist")

    rule_data = rule_in.dict()
    rule_data["user_id"] = current_user.id
    rule_data["pattern"] = rule_data["pattern"].strip().upper()
    rule = CategoryRule(**rule_data)
    db.add(rule)
    db.commit()
    db.refresh(rule)
    res = RuleResponse.from_orm(rule)
    res.category_name = cat.name
    res.category_color = cat.color
    return res


@router.put("/{rule_id}", response_model=RuleResponse)
def update_rule(
    rule_id: int,
    rule_in: RuleUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rule = (
        db.query(CategoryRule)
        .filter(CategoryRule.id == rule_id, CategoryRule.user_id == current_user.id)
        .first()
    )
    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found")

    update_data = rule_in.dict(exclude_unset=True)
    if "category_id" in update_data and update_data["category_id"] is not None:
        cat = (
            db.query(Category)
            .filter(
                Category.id == update_data["category_id"],
                or_(Category.user_id.is_(None), Category.user_id == current_user.id),
            )
            .first()
        )
        if not cat:
            raise HTTPException(status_code=400, detail="Target category does not exist")

    if "pattern" in update_data and update_data["pattern"] is not None:
        update_data["pattern"] = update_data["pattern"].strip().upper()

    for field, val in update_data.items():
        setattr(rule, field, val)

    db.commit()
    db.refresh(rule)
    res = RuleResponse.from_orm(rule)
    if rule.category:
        res.category_name = rule.category.name
        res.category_color = rule.category.color
    return res


@router.delete("/{rule_id}")
def delete_rule(
    rule_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rule = (
        db.query(CategoryRule)
        .filter(CategoryRule.id == rule_id, CategoryRule.user_id == current_user.id)
        .first()
    )
    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found")
    db.delete(rule)
    db.commit()
    return {"status": "success", "message": "Rule deleted"}
