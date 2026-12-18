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
    billing_cycle_day_verified: bool = False
    payment_due_day: int = 25
    currency: str = "AED"
    is_active: bool = True
    card_status: str = "active"  # active | archived | closed
    official_product_name: Optional[str] = None
    cardholder_display_name: Optional[str] = None
    credit_facility_type: str = "individual"  # individual | shared
    is_supplementary: bool = False
    primary_card_id: Optional[int] = None
    balance_source: Optional[str] = None
    bank_available_credit: Optional[float] = None
    statement_period_start: Optional[date] = None
    statement_period_end: Optional[date] = None
    statement_issue_date: Optional[date] = None
    annual_fee_renewal_date: Optional[date] = None
    statement_password: Optional[str] = None
    statement_due_date: Optional[date] = None
    statement_total_due: Optional[float] = None
    statement_min_due: Optional[float] = None
    statement_current_balance: Optional[float] = None
    shared_limit_group: Optional[str] = None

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
    billing_cycle_day_verified: Optional[bool] = None
    payment_due_day: Optional[int] = None
    currency: Optional[str] = None
    is_active: Optional[bool] = None
    card_status: Optional[str] = None
    official_product_name: Optional[str] = None
    cardholder_display_name: Optional[str] = None
    credit_facility_type: Optional[str] = None
    is_supplementary: Optional[bool] = None
    primary_card_id: Optional[int] = None
    balance_source: Optional[str] = None
    bank_available_credit: Optional[float] = None
    statement_period_start: Optional[date] = None
    statement_period_end: Optional[date] = None
    statement_issue_date: Optional[date] = None
    annual_fee_renewal_date: Optional[date] = None
    statement_password: Optional[str] = None
    statement_due_date: Optional[date] = None
    statement_total_due: Optional[float] = None
    statement_min_due: Optional[float] = None
    statement_current_balance: Optional[float] = None
    shared_limit_group: Optional[str] = None

class CardResponse(BaseModel):
    id: int
    name: str
    bank: str
    last4: str
    card_type: str = "Visa"
    color: str = "linear-gradient(135deg, #1e3a8a 0%, #3b82f6 100%)"
    credit_limit: float = 5000.0
    billing_cycle_day: int = 1
    billing_cycle_day_verified: bool = False
    payment_due_day: int = 25
    currency: str = "AED"
    is_active: bool = True
    card_status: str = "active"
    official_product_name: Optional[str] = None
    cardholder_display_name: Optional[str] = None
    credit_facility_type: str = "individual"
    is_supplementary: bool = False
    primary_card_id: Optional[int] = None
    balance_source: Optional[str] = None
    balance_updated_at: Optional[datetime] = None
    bank_available_credit: Optional[float] = None
    statement_period_start: Optional[date] = None
    statement_period_end: Optional[date] = None
    statement_issue_date: Optional[date] = None
    annual_fee_renewal_date: Optional[date] = None
    statement_due_date: Optional[date] = None
    statement_total_due: Optional[float] = None
    statement_min_due: Optional[float] = None
    statement_current_balance: Optional[float] = None
    shared_limit_group: Optional[str] = None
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
    last_import_at: Optional[datetime] = None
    last_statement_filename: Optional[str] = None
    last_transaction_date: Optional[date] = None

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
    friendly_name: Optional[str] = None

class RuleCreate(RuleBase):
    pass

class RuleUpdate(BaseModel):
    pattern: Optional[str] = None
    match_type: Optional[str] = None
    category_id: Optional[int] = None
    priority: Optional[int] = None
    is_active: Optional[bool] = None
    friendly_name: Optional[str] = None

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
    exclude_from_analysis: Optional[bool] = None
    exclude_from_forecasts: Optional[bool] = None
    spending_attribute: Optional[str] = None  # regular | one_time | recurring | business | reimbursable
    create_rule: bool = False  # If true, save auto-learning rule for this merchant!
    apply_scope: Optional[str] = None  # this_only | matching_past | matching_past_and_future


class TransactionSplitItem(BaseModel):
    category_id: int
    amount: float = Field(..., gt=0)
    notes: Optional[str] = None


class TransactionSplitsRequest(BaseModel):
    splits: List[TransactionSplitItem]


class RecategorizePreviewRequest(BaseModel):
    transaction_ids: List[int] = Field(default_factory=list)
    merchant_pattern: Optional[str] = None
    category_id: int
    scope: str = "matching_past"  # this_only | matching_past | matching_past_and_future

class TransactionBulkUpdate(BaseModel):
    transaction_ids: List[int]
    category_id: int
    create_rule: bool = False

class TransactionBulkDelete(BaseModel):
    transaction_ids: List[int]

class CategorizationReviewApplyRequest(BaseModel):
    transaction_ids: List[int] = Field(default_factory=list)
    category_id: int
    apply_to_future: bool = True
    bulk_apply_matching: bool = True
    merchant_pattern: Optional[str] = None

class PaymentConfirmationRequest(BaseModel):
    statement_due_date: date
    confirmed_amount_aed: Optional[float] = None
    status: str = "fully_paid"  # fully_paid | minimum_paid | partially_paid | confirmed_overdue
    note: Optional[str] = None

class TransactionResponse(TransactionBase):
    id: int
    category_source: str
    statement_id: Optional[int] = None
    hash_fingerprint: str
    is_reviewed: bool
    exclude_from_analysis: bool = False
    exclude_from_forecasts: bool = False
    spending_attribute: str = "regular"
    posting_date: Optional[date] = None
    matched_rule_label: Optional[str] = None
    created_at: datetime
    # Display helpers
    normalized_merchant: Optional[str] = None
    card_name: Optional[str] = None
    card_bank: Optional[str] = None
    card_last4: Optional[str] = None
    card_color: Optional[str] = None
    category_name: Optional[str] = None
    category_color: Optional[str] = None
    category_icon: Optional[str] = None
    financial_type: Optional[str] = None
    splits: List[Dict[str, Any]] = Field(default_factory=list)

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
    card_id: Optional[int] = None
    card_name: Optional[str] = None
    card_bank: Optional[str] = None
    card_last4: Optional[str] = None
    detected_last4: Optional[str] = None
    card_match_confidence: str = "confirmed"  # confirmed | high | needs_confirmation | unmatched
    card_match_reason: Optional[str] = None
    filename: str
    detected_format: str
    detected_bank: Optional[str] = None
    total_parsed: int
    total_debits: float
    total_credits: float
    purchases_total_aed: float = 0.0
    payments_total_aed: float = 0.0
    bank_charges_total_aed: float = 0.0
    duplicate_count: int
    new_count: int
    duplicate_status: str = "none"  # none | partial | all_duplicates
    columns_detected: Dict[str, Any]
    raw_headers: List[str] = []
    raw_rows: List[List[str]] = []
    preview_rows: List[StatementPreviewRow]
    unlocked_with_saved_password: bool = False
    password_saved: bool = False
    statement_period_start: Optional[date] = None
    statement_period_end: Optional[date] = None
    statement_date: Optional[date] = None
    statement_due_date: Optional[date] = None
    statement_total_due: Optional[float] = None
    statement_min_due: Optional[float] = None
    statement_current_balance: Optional[float] = None
    bank_support_tier: str = "generic_import"  # verified_uae_parser | generic_import
    reconciliation_status: str = "not_available"  # matched | variance | not_available
    reconciliation_note: Optional[str] = None
    reconciliation_delta_aed: Optional[float] = None
    needs_column_mapping: bool = False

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
    card_bank: Optional[str] = None
    card_last4: Optional[str] = None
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
    import_status: str = "imported"  # imported | needs_review | duplicate | incomplete | failed
    overlap_warning: Optional[str] = None
    overlapping_import_ids: List[int] = Field(default_factory=list)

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
    # Consistent period & 10-bucket metric breakdown
    period_preset: str = "this_month"
    period_label: str = "This Month"
    period_start: Optional[str] = None
    period_end: Optional[str] = None
    is_partial_period: bool = False
    is_incomplete_month: bool = False
    month_count: int = 1
    comparison_note: Optional[str] = None
    consumer_purchasing_spend: float = 0.0
    total_period_expenditure: float = 0.0
    emi_principal: float = 0.0
    total_debits: float = 0.0
    total_credits: float = 0.0
    card_repayments: float = 0.0
    merchant_refunds: float = 0.0
    cashback_credits: float = 0.0
    reversals: float = 0.0
    other_credits: float = 0.0
    net_card_activity: float = 0.0
    buckets: Dict[str, float] = Field(default_factory=dict)
    bucket_counts: Dict[str, int] = Field(default_factory=dict)
    reconciled_category_total: float = 0.0
    duplicate_import_count: int = 0
    financed_original_excluded_count: int = 0
    latest_import_at: Optional[str] = None
    currency: str = "AED"
    timezone: str = "Asia/Dubai"
    # Shared credit limits, coverage, reconciliation & privacy metadata
    total_unique_credit_limit: float = 0.0
    has_shared_limits: bool = False
    shared_limit_groups: List[Dict[str, Any]] = Field(default_factory=list)
    balance_as_of_date: Optional[str] = None
    balance_source_note: str = "Based on last imported statements"
    top_category_amount: float = 0.0
    uncategorised_count: int = 0
    uncategorised_amount: float = 0.0
    statement_coverage: Dict[str, Any] = Field(default_factory=dict)
    comparison_suppressed: bool = False
    comparison_suppression_reason: Optional[str] = None
    like_for_like_comparison: Optional[Dict[str, Any]] = None

class SpendByCategory(BaseModel):
    category_id: Optional[int]
    category_name: str
    color: str
    icon: str
    total_amount: float
    percentage: float
    transaction_count: int
    monthly_budget: float
    period_budget: float = 0.0
    monthly_average: float = 0.0
    budget_mode: str = "monthly"
    months_in_period: int = 1
    grouped_categories_count: Optional[int] = None
    is_visual_group: bool = False
    is_uncategorised: bool = False
    grouped_category_names: List[str] = Field(default_factory=list)

class MonthlyTrend(BaseModel):
    month_key: Optional[str] = None
    month_label: str # e.g. "Jan 2026"
    bucket_granularity: str = "month"  # day | week | month | year
    has_data: bool = True
    is_incomplete_month: bool = False
    total_debits: float
    total_credits: float
    net_spend: float  # Backward-compatible alias for net_card_activity
    net_card_activity: float = 0.0
    consumer_purchasing_spend: float = 0.0
    total_period_expenditure: float = 0.0
    emi_principal: float = 0.0
    total_finance_and_fees: float = 0.0
    card_repayments: float = 0.0
    merchant_refunds: float = 0.0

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
    consumer_purchasing_spend: float = 0.0
    emi_principal: float = 0.0
    card_repayments: float = 0.0
    last_import_at: Optional[str] = None
    last_statement_filename: Optional[str] = None
    last_transaction_date: Optional[str] = None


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
    in_app_reminders_enabled: bool = True
    email_reminders_enabled: bool = False
    calendar_reminders_enabled: bool = False
    preferred_calendar_provider: Optional[str] = None
    is_admin: bool = False
    created_at: datetime

    class Config:
        from_attributes = True


class UserPreferencesUpdate(BaseModel):
    reminder_days_before: Optional[int] = Field(default=None, ge=1, le=30)
    in_app_reminders_enabled: Optional[bool] = None
    email_reminders_enabled: Optional[bool] = None
    calendar_reminders_enabled: Optional[bool] = None
    preferred_calendar_provider: Optional[str] = None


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
