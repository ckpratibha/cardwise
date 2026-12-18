"""
CardWise — Authentication & Account Privacy Routes.

Endpoints:
  - POST   /api/auth/register     Create account & issue httpOnly JWT session cookie
  - POST   /api/auth/login        Authenticate user with rate-limit protection
  - POST   /api/auth/logout       Clear session cookie
  - GET    /api/auth/me           Return current authenticated user profile
  - PUT    /api/auth/password     Change account password
  - GET    /api/account/export    Export all user-owned data as JSON (excludes all secrets)
  - DELETE /api/account           Password-confirmed permanent account + data deletion & PDF shredding
"""

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session
from .. import config
from ..auth import (
    check_auth_rate_limit,
    clear_session_cookie,
    get_current_user,
    set_session_cookie,
)
from ..config import INBOUND_EMAIL_DOMAIN
from ..database import get_db
from ..mailer import send_password_reset_email
from ..models import (
    Category,
    CategoryRule,
    CreditCard,
    ParsingIssueReport,
    PasswordResetToken,
    PendingStatement,
    StatementImport,
    SubscriptionOverride,
    Transaction,
    User,
    UserCategoryBudget,
    UserSavingsTarget,
)
from ..schemas import (
    AccountDeleteRequest,
    ForgotPasswordRequest,
    PasswordChangeRequest,
    ResetPasswordRequest,
    UserLoginRequest,
    UserPreferencesUpdate,
    UserRegisterRequest,
    UserResponse,
)
from ..security import (
    generate_forwarding_token,
    hash_password,
    shred_file,
    verify_password,
)
from .telemetry import record_conversion_event

router = APIRouter(tags=["Auth & Account"])

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _serialize_user(user: User) -> UserResponse:
    fwd = f"u-{user.forwarding_token}@{INBOUND_EMAIL_DOMAIN}" if user.forwarding_token else None
    is_admin_flag = bool(getattr(user, "is_admin", False)) or (
        (user.email or "").strip().lower() in config.ADMIN_EMAILS
    )
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name or "",
        forwarding_address=fwd,
        plan_tier=user.plan_tier or "free",
        subscription_status=user.subscription_status or "active",
        reminder_days_before=int(user.reminder_days_before or 7),
        in_app_reminders_enabled=bool(getattr(user, "in_app_reminders_enabled", True)),
        email_reminders_enabled=bool(getattr(user, "email_reminders_enabled", False)),
        calendar_reminders_enabled=bool(getattr(user, "calendar_reminders_enabled", False)),
        preferred_calendar_provider=getattr(user, "preferred_calendar_provider", None),
        is_admin=is_admin_flag,
        created_at=user.created_at,
    )


def _client_key(request: Request, email: str) -> str:
    ip = request.client.host if request.client else "unknown"
    return f"{ip}:{email.lower().strip()}"


@router.post("/api/auth/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(
    body: UserRegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    email = body.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")

    check_auth_rate_limit(_client_key(request, "register"))

    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    try:
        pw_hash = hash_password(body.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    user = User(
        email=email,
        full_name=(body.full_name or "").strip() or email.split("@")[0],
        password_hash=pw_hash,
        forwarding_token=generate_forwarding_token(),
        is_active=True,
        created_at=datetime.utcnow(),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    record_conversion_event(db, "registration_completed", source="server_register", commit=True)

    set_session_cookie(response, user)
    return _serialize_user(user)


@router.post("/api/auth/login", response_model=UserResponse)
def login(
    body: UserLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    email = body.email.strip().lower()
    check_auth_rate_limit(_client_key(request, email))

    user = db.query(User).filter(User.email == email, User.is_active == True).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    set_session_cookie(response, user)
    return _serialize_user(user)


@router.post("/api/auth/logout")
def logout(response: Response):
    clear_session_cookie(response)
    return {"status": "success", "message": "Signed out cleanly."}


@router.get("/api/auth/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return _serialize_user(current_user)


@router.put("/api/auth/preferences", response_model=UserResponse)
def update_preferences(
    body: UserPreferencesUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if body.reminder_days_before is not None:
        current_user.reminder_days_before = int(body.reminder_days_before)
    if body.in_app_reminders_enabled is not None:
        current_user.in_app_reminders_enabled = bool(body.in_app_reminders_enabled)
    if body.email_reminders_enabled is not None:
        current_user.email_reminders_enabled = bool(body.email_reminders_enabled)
    if body.calendar_reminders_enabled is not None:
        current_user.calendar_reminders_enabled = bool(body.calendar_reminders_enabled)
    if body.preferred_calendar_provider is not None:
        prov = body.preferred_calendar_provider.strip().lower()
        current_user.preferred_calendar_provider = prov if prov in {"google", "apple", "outlook"} else None
    db.commit()
    db.refresh(current_user)
    return _serialize_user(current_user)


@router.put("/api/auth/password")
def change_password(
    body: PasswordChangeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(body.current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    try:
        current_user.password_hash = hash_password(body.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    db.commit()
    return {"status": "success", "message": "Password updated successfully."}


@router.post("/api/auth/forgot-password")
def forgot_password(
    body: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Request a password reset link. Always returns a generic success message to
    prevent account enumeration. In local dev without a mail provider, includes
    `dev_reset_url` for frictionless local testing.
    """
    email = body.email.strip().lower()
    check_auth_rate_limit(_client_key(request, f"forgot:{email}"))

    generic_msg = "If an account exists for that email, we've sent a password reset link."
    user = db.query(User).filter(User.email == email, User.is_active == True).first()
    if not user:
        return {"status": "success", "message": generic_msg}

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    # Invalidate any previous unused reset tokens for this user
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == user.id,
        PasswordResetToken.used_at.is_(None),
    ).update({"used_at": now}, synchronize_session=False)

    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    expires_at = now + timedelta(minutes=config.PASSWORD_RESET_EXPIRE_MINUTES)

    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=token_hash,
            expires_at=expires_at,
            created_at=now,
        )
    )
    db.commit()

    base_url = config.APP_BASE_URL or str(request.base_url).rstrip("/")
    reset_url = f"{base_url}/?reset_token={raw_token}"
    delivered, provider = send_password_reset_email(user.email, user.full_name or "", reset_url)

    result = {"status": "success", "message": generic_msg}
    if not config.IS_PRODUCTION and not delivered and provider == "dev_console":
        result["dev_reset_url"] = reset_url
        result["dev_note"] = (
            "Development mode: no RESEND_API_KEY / SMTP_HOST configured, so the reset link is shown here."
        )
    return result


@router.post("/api/auth/reset-password")
def reset_password(
    body: ResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Verify a single-use SHA-256 reset token and update the user's password."""
    check_auth_rate_limit(_client_key(request, "reset-password"))

    raw_token = body.token.strip()
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    record = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == token_hash)
        .first()
    )
    if not record or record.used_at is not None or record.expires_at < now:
        raise HTTPException(
            status_code=400,
            detail="This password reset link is invalid or has expired. Please request a new one.",
        )

    user = db.query(User).filter(User.id == record.user_id, User.is_active == True).first()
    if not user:
        raise HTTPException(status_code=400, detail="Account not found or inactive.")

    try:
        user.password_hash = hash_password(body.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    record.used_at = now
    db.commit()
    return {
        "status": "success",
        "message": "Your password has been reset. You can now sign in with your new password.",
    }


@router.get("/api/account/export")
def export_account_data(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Export all user-owned financial data as JSON. Never includes passwords or secrets."""
    cards = db.query(CreditCard).filter(CreditCard.user_id == current_user.id).order_by(CreditCard.id.asc()).all()
    txs = db.query(Transaction).filter(Transaction.user_id == current_user.id).order_by(Transaction.date.desc()).all()
    rules = db.query(CategoryRule).filter(CategoryRule.user_id == current_user.id).order_by(CategoryRule.id.asc()).all()
    imports = db.query(StatementImport).filter(StatementImport.user_id == current_user.id).order_by(StatementImport.id.desc()).all()
    custom_cats = db.query(Category).filter(Category.user_id == current_user.id).all()
    budgets = db.query(UserCategoryBudget).filter(UserCategoryBudget.user_id == current_user.id).all()

    return {
        "exported_at": datetime.utcnow().isoformat() + "Z",
        "account": {
            "email": current_user.email,
            "full_name": current_user.full_name,
            "created_at": current_user.created_at.isoformat() if current_user.created_at else None,
        },
        "cards": [
            {
                "id": c.id,
                "name": c.name,
                "bank": c.bank,
                "last4": c.last4,
                "card_type": c.card_type,
                "credit_limit": c.credit_limit,
                "billing_cycle_day": c.billing_cycle_day,
                "payment_due_day": c.payment_due_day,
                "currency": c.currency,
                "has_saved_password": bool(c.statement_password),
                "statement_due_date": c.statement_due_date.isoformat() if c.statement_due_date else None,
                "statement_total_due": c.statement_total_due,
                "statement_min_due": c.statement_min_due,
                "statement_current_balance": c.statement_current_balance,
            }
            for c in cards
        ],
        "transactions": [
            {
                "id": t.id,
                "card_id": t.card_id,
                "date": t.date.isoformat() if t.date else None,
                "description": t.description,
                "amount": t.amount,
                "transaction_type": t.transaction_type,
                "category_id": t.category_id,
                "category_source": t.category_source,
                "notes": t.notes,
            }
            for t in txs
        ],
        "custom_categories": [
            {"id": cat.id, "name": cat.name, "color": cat.color, "icon": cat.icon}
            for cat in custom_cats
        ],
        "category_budgets": [
            {"category_id": b.category_id, "monthly_budget": b.monthly_budget}
            for b in budgets
        ],
        "rules": [
            {
                "id": r.id,
                "pattern": r.pattern,
                "match_type": r.match_type,
                "category_id": r.category_id,
                "priority": r.priority,
                "is_active": r.is_active,
            }
            for r in rules
        ],
        "statement_imports": [
            {
                "id": imp.id,
                "card_id": imp.card_id,
                "filename": imp.filename,
                "file_format": imp.file_format,
                "imported_count": imp.imported_count,
                "total_debits": imp.total_debits,
                "total_credits": imp.total_credits,
                "import_timestamp": imp.import_timestamp.isoformat() if imp.import_timestamp else None,
            }
            for imp in imports
        ],
    }


@router.delete("/api/account")
def delete_account(
    body: AccountDeleteRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Permanently delete the user account and ALL associated records + shred staged PDFs."""
    if not verify_password(body.password, current_user.password_hash):
        raise HTTPException(status_code=403, detail="Incorrect password. Account deletion canceled.")

    # Shred any staged pending PDF files on disk first
    pendings = db.query(PendingStatement).filter(PendingStatement.user_id == current_user.id).all()
    for p in pendings:
        shred_file(p.file_path)

    # Explicitly delete dependent rows in safe order (works cleanly across SQLite & Postgres)
    db.query(Transaction).filter(Transaction.user_id == current_user.id).delete(synchronize_session=False)
    db.query(PendingStatement).filter(PendingStatement.user_id == current_user.id).delete(synchronize_session=False)
    db.query(ParsingIssueReport).filter(ParsingIssueReport.user_id == current_user.id).delete(synchronize_session=False)
    db.query(PasswordResetToken).filter(PasswordResetToken.user_id == current_user.id).delete(synchronize_session=False)
    db.query(StatementImport).filter(StatementImport.user_id == current_user.id).delete(synchronize_session=False)
    db.query(CategoryRule).filter(CategoryRule.user_id == current_user.id).delete(synchronize_session=False)
    db.query(UserCategoryBudget).filter(UserCategoryBudget.user_id == current_user.id).delete(synchronize_session=False)
    db.query(SubscriptionOverride).filter(SubscriptionOverride.user_id == current_user.id).delete(synchronize_session=False)
    db.query(UserSavingsTarget).filter(UserSavingsTarget.user_id == current_user.id).delete(synchronize_session=False)
    db.query(Category).filter(Category.user_id == current_user.id).delete(synchronize_session=False)
    db.query(CreditCard).filter(CreditCard.user_id == current_user.id).delete(synchronize_session=False)
    db.delete(current_user)
    db.commit()

    clear_session_cookie(response)
    return {"status": "success", "message": "Your account and all CardWise data have been permanently deleted."}
