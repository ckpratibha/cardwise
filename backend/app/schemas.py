from datetime import date, datetime
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

# --- Card Schemas ---
class CardBase(BaseModel):
    name: str
    bank: str
    last4: str = Field(..., min_length=4, max_length=4)
    card_type: str = "Visa"
    color: str = "linear-gradient(135deg, #1e3a8a 0%, #3b82f6 100%)"
    credit_limit: float = 5000.0
    billing_cycle_day: int = 1
    payment_due_day: int = 25
    currency: str = "AED"
    is_active: bool = True
    statement_password: Optional[str] = None
    statement_due_date: Optional[date] = None
    statement_total_due: Optional[float] = None
    statement_min_due: Optional[float] = None
    statement_current_balance: Optional[float] = None

class CardCreate(CardBase):
    pass

class CardUpdate(BaseModel):
    name: Optional[str] = None
    bank: Optional[str] = None
    last4: Optional[str] = None
    card_type: Optional[str] = None
    color: Optional[str] = None
    credit_limit: Optional[float] = None
    billing_cycle_day: Optional[int] = None
    payment_due_day: Optional[int] = None
    currency: Optional[str] = None
    is_active: Optional[bool] = None
    statement_password: Optional[str] = None
    statement_due_date: Optional[date] = None
    statement_total_due: Optional[float] = None
    statement_min_due: Optional[float] = None
    statement_current_balance: Optional[float] = None

class CardResponse(BaseModel):
    id: int
    name: str
    bank: str
    last4: str
    card_type: str = "Visa"
    color: str = "linear-gradient(135deg, #1e3a8a 0%, #3b82f6 100%)"
    credit_limit: float = 5000.0
    billing_cycle_day: int = 1
    payment_due_day: int = 25
    currency: str = "AED"
    is_active: bool = True
    statement_due_date: Optional[date] = None
    statement_total_due: Optional[float] = None
    statement_min_due: Optional[float] = None
    statement_current_balance: Optional[float] = None
    reward_product_id: Optional[int] = None
    created_at: datetime
    # Calculated fields (statement_password is intentionally NEVER returned in API responses)
    current_balance: float = 0.0
    total_spent_this_month: float = 0.0
    utilization_percentage: float = 0.0
    transaction_count: int = 0
    has_saved_password: bool = False
    next_due_date: Optional[date] = None
    amount_due_to_avoid_interest: float = 0.0
    due_source: str = "estimated"

    class Config:
        from_attributes = True

# --- Category Schemas ---
class CategoryBase(BaseModel):
    name: str
    color: str = "#6366f1"
    icon: str = "Tag"
    monthly_budget: float = 0.0

class CategoryCreate(CategoryBase):
    pass

class CategoryUpdate(BaseModel):
    name: Optional[str] = None
    color: Optional[str] = None
    icon: Optional[str] = None
    monthly_budget: Optional[float] = None

class CategoryResponse(CategoryBase):
    id: int
    is_system: bool = False
    spent_this_month: float = 0.0
    rule_count: int = 0

    class Config:
        from_attributes = True

# --- Rule Schemas ---
class RuleBase(BaseModel):
    pattern: str
    match_type: str = "contains" # contains, exact, regex, starts_with
    category_id: int
    priority: int = 10
    is_active: bool = True

class RuleCreate(RuleBase):
    pass

class RuleUpdate(BaseModel):
    pattern: Optional[str] = None
    match_type: Optional[str] = None
    category_id: Optional[int] = None
    priority: Optional[int] = None
    is_active: Optional[bool] = None

class RuleResponse(RuleBase):
    id: int
    category_name: Optional[str] = None
    category_color: Optional[str] = None

    class Config:
        from_attributes = True

# --- Transaction Schemas ---
class TransactionBase(BaseModel):
    card_id: int
    date: date
    description: str
    original_description: Optional[str] = None
    amount: float
    transaction_type: str = "debit"
    category_id: Optional[int] = None
    notes: Optional[str] = None

class TransactionCreate(TransactionBase):
    pass

class TransactionUpdate(BaseModel):
    category_id: Optional[int] = None
    category_source: Optional[str] = None
    description: Optional[str] = None
    notes: Optional[str] = None
    is_reviewed: Optional[bool] = None
    create_rule: bool = False # If true, save auto-learning rule for this merchant!

class TransactionBulkUpdate(BaseModel):
    transaction_ids: List[int]
    category_id: int
    create_rule: bool = False

class TransactionBulkDelete(BaseModel):
    transaction_ids: List[int]

class TransactionResponse(TransactionBase):
    id: int
    category_source: str
    statement_id: Optional[int] = None
    hash_fingerprint: str
    is_reviewed: bool
    created_at: datetime
    # Display helpers
    card_name: Optional[str] = None
    card_last4: Optional[str] = None
    card_color: Optional[str] = None
    category_name: Optional[str] = None
    category_color: Optional[str] = None
    category_icon: Optional[str] = None

    class Config:
        from_attributes = True

# --- Statement & Import Schemas ---
class StatementPreviewRow(BaseModel):
    raw_date: str
    parsed_date: Optional[date] = None
    raw_description: str
    cleaned_description: str
    raw_amount: str
    parsed_amount: float
    transaction_type: str # debit or credit
    suggested_category_id: Optional[int] = None
    suggested_category_name: Optional[str] = None
    confidence: float = 0.0
    matched_rule: Optional[str] = None
    is_duplicate: bool = False
    hash_fingerprint: str

class StatementPreviewResponse(BaseModel):
    card_id: int
    card_name: str
    filename: str
    detected_format: str
    detected_bank: Optional[str] = None
    total_parsed: int
    total_debits: float
    total_credits: float
    duplicate_count: int
    new_count: int
    columns_detected: Dict[str, Any]
    raw_headers: List[str] = []
    raw_rows: List[List[str]] = []
    preview_rows: List[StatementPreviewRow]
    unlocked_with_saved_password: bool = False
    password_saved: bool = False
    statement_due_date: Optional[date] = None
    statement_total_due: Optional[float] = None
    statement_min_due: Optional[float] = None
    statement_current_balance: Optional[float] = None

class StatementCommitRow(BaseModel):
    date: date
    description: str
    original_description: Optional[str] = None
    amount: float
    transaction_type: str
    category_id: Optional[int] = None
    category_source: str = "rule"
    hash_fingerprint: str
    notes: Optional[str] = None

class StatementCommitRequest(BaseModel):
    card_id: int
    filename: str
    file_format: str
    transactions: List[StatementCommitRow]
    statement_due_date: Optional[date] = None
    statement_total_due: Optional[float] = None
    statement_min_due: Optional[float] = None
    statement_current_balance: Optional[float] = None
    pending_statement_id: Optional[int] = None

class PendingStatementResponse(BaseModel):
    id: int
    card_id: Optional[int] = None
    card_name: Optional[str] = None
    card_bank: Optional[str] = None
    card_last4: Optional[str] = None
    source: str
    source_message_id: Optional[str] = None
    email_subject: Optional[str] = None
    email_sender: Optional[str] = None
    email_date: Optional[str] = None
    filename: str
    status: str
    total_parsed: int = 0
    total_debits: float = 0.0
    total_credits: float = 0.0
    statement_due_date: Optional[date] = None
    statement_total_due: Optional[float] = None
    statement_current_balance: Optional[float] = None
    error_message: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True

class StatementImportResponse(BaseModel):
    id: int
    card_id: int
    card_name: Optional[str] = None
    filename: str
    file_format: str
    total_rows: int
    imported_count: int
    skipped_duplicates: int
    total_debits: float
    total_credits: float
    date_range_start: Optional[date] = None
    date_range_end: Optional[date] = None
    import_timestamp: datetime

    class Config:
        from_attributes = True

# --- Analytics Schemas ---
class DashboardSummary(BaseModel):
    total_cards: int
    total_credit_limit: float
    total_current_balance: float
    total_available_credit: float = 0.0
    overall_utilization: float
    total_spent_this_month: float
    total_spent_last_month: float
    month_over_month_change_pct: float
    total_payments_this_month: float
    total_finance_charges: float = 0.0
    finance_charges_count: int = 0
    top_category: Optional[str] = None
    unreviewed_transactions_count: int

class SpendByCategory(BaseModel):
    category_id: Optional[int]
    category_name: str
    color: str
    icon: str
    total_amount: float
    percentage: float
    transaction_count: int
    monthly_budget: float

class MonthlyTrend(BaseModel):
    month_label: str # e.g. "2026-01" or "Jan 2026"
    total_debits: float
    total_credits: float
    net_spend: float

class CardComparison(BaseModel):
    card_id: int
    card_name: str
    bank: str
    last4: str
    color: str
    credit_limit: float
    current_balance: float
    utilization_percentage: float
    total_spent_current_month: float


# --- Authentication & Account Schemas ---
class UserRegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=150)


class UserLoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class UserResponse(BaseModel):
    id: int
    email: str
    full_name: str
    forwarding_address: Optional[str] = None
    plan_tier: str = "free"
    subscription_status: str = "active"
    reminder_days_before: int = 7
    is_admin: bool = False
    created_at: datetime

    class Config:
        from_attributes = True


class UserPreferencesUpdate(BaseModel):
    reminder_days_before: int = Field(..., ge=1, le=30)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class AccountDeleteRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=128)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=128)
