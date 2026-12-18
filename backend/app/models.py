from datetime import datetime, date
from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from .database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    full_name = Column(String(150), nullable=False, default="")
    password_hash = Column(Text, nullable=False)
    forwarding_token = Column(String(64), unique=True, index=True, nullable=True)
    imap_host = Column(String(150), nullable=True)
    imap_port = Column(Integer, default=993)
    imap_email = Column(String(255), nullable=True)
    imap_password_enc = Column(Text, nullable=True)  # Encrypted IMAP App Password (enc:v1:...)
    imap_last_sync_at = Column(DateTime, nullable=True)
    plan_tier = Column(String(20), default="free", nullable=False)  # free | pro
    subscription_status = Column(String(30), default="active", nullable=False)  # active, trialing, past_due, canceled
    stripe_customer_id = Column(String(100), nullable=True, index=True)
    stripe_subscription_id = Column(String(100), nullable=True, index=True)
    plan_expires_at = Column(DateTime, nullable=True)
    reminder_days_before = Column(Integer, default=7, nullable=False)
    in_app_reminders_enabled = Column(Boolean, default=True, nullable=False)
    email_reminders_enabled = Column(Boolean, default=False, nullable=False)
    calendar_reminders_enabled = Column(Boolean, default=False, nullable=False)
    preferred_calendar_provider = Column(String(30), nullable=True)  # google | apple | outlook
    forwarding_verification_status = Column(String(30), default="not_started", nullable=False)  # not_started | waiting | verification_received | verified
    forwarding_verification_code = Column(String(32), nullable=True)
    forwarding_verification_url = Column(Text, nullable=True)
    forwarding_verification_received_at = Column(DateTime, nullable=True)
    forwarding_verified_at = Column(DateTime, nullable=True)
    forwarding_setup_mode = Column(String(20), default="none", nullable=False)  # none | manual | automatic
    is_admin = Column(Boolean, default=False, nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    cards = relationship("CreditCard", back_populates="user", cascade="all, delete-orphan")
    categories = relationship("Category", back_populates="user", cascade="all, delete-orphan")
    category_budgets = relationship("UserCategoryBudget", back_populates="user", cascade="all, delete-orphan")
    rules = relationship("CategoryRule", back_populates="user", cascade="all, delete-orphan")
    statements = relationship("StatementImport", back_populates="user", cascade="all, delete-orphan")
    transactions = relationship("Transaction", back_populates="user", cascade="all, delete-orphan")
    pending_statements = relationship("PendingStatement", back_populates="user", cascade="all, delete-orphan")


class CreditCard(Base):
    __tablename__ = "credit_cards"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    bank = Column(String(100), nullable=False)
    last4 = Column(String(4), nullable=False)
    card_type = Column(String(50), default="Visa")  # Visa, Mastercard, Amex, Discover, Other
    color = Column(String(100), default="linear-gradient(135deg, #1e3a8a 0%, #3b82f6 100%)")
    credit_limit = Column(Float, default=5000.0)
    billing_cycle_day = Column(Integer, default=1)
    billing_cycle_day_verified = Column(Boolean, default=False)
    payment_due_day = Column(Integer, default=25)
    currency = Column(String(10), default="AED")
    is_active = Column(Boolean, default=True)
    card_status = Column(String(20), default="active")  # active | archived | closed
    official_product_name = Column(String(140), nullable=True)  # e.g. 'Live+', 'Essential', 'RTA'
    cardholder_display_name = Column(String(120), nullable=True)
    credit_facility_type = Column(String(20), default="individual")  # individual | shared
    is_supplementary = Column(Boolean, default=False)
    primary_card_id = Column(Integer, nullable=True)
    balance_source = Column(String(30), nullable=True)  # statement | manual | unknown
    balance_updated_at = Column(DateTime, nullable=True)
    bank_available_credit = Column(Float, nullable=True)
    statement_period_start = Column(Date, nullable=True)
    statement_period_end = Column(Date, nullable=True)
    statement_issue_date = Column(Date, nullable=True)
    annual_fee_renewal_date = Column(Date, nullable=True)
    statement_password = Column(Text, nullable=True)  # Encrypted PDF statement password (enc:v1:...)
    statement_due_date = Column(Date, nullable=True)  # Payment due date from latest statement
    statement_total_due = Column(Float, nullable=True)  # Total payment due (to avoid finance charges)
    statement_min_due = Column(Float, nullable=True)  # Minimum payment due from latest statement
    statement_current_balance = Column(Float, nullable=True)  # Total outstanding/current balance (incl. installment principal)
    shared_limit_group = Column(String(80), nullable=True)  # Optional shared credit limit group name (e.g. 'ADCB Shared Limit')
    reward_product_id = Column(Integer, ForeignKey("uae_reward_products.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="cards")
    reward_product = relationship("UAERewardProduct")
    transactions = relationship("Transaction", back_populates="card", cascade="all, delete-orphan")
    statements = relationship("StatementImport", back_populates="card", cascade="all, delete-orphan")
    pending_statements = relationship("PendingStatement", back_populates="card")


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_category_user_name"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)  # NULL = shared system category
    name = Column(String(100), nullable=False)
    color = Column(String(30), default="#6366f1")
    icon = Column(String(50), default="Tag")
    monthly_budget = Column(Float, default=0.0)
    is_system = Column(Boolean, default=False)

    user = relationship("User", back_populates="categories")
    transactions = relationship("Transaction", back_populates="category")
    rules = relationship("CategoryRule", back_populates="category", cascade="all, delete-orphan")
    user_budgets = relationship("UserCategoryBudget", back_populates="category", cascade="all, delete-orphan")


class UserCategoryBudget(Base):
    __tablename__ = "user_category_budgets"
    __table_args__ = (
        UniqueConstraint("user_id", "category_id", name="uq_user_cat_budget"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="CASCADE"), nullable=False, index=True)
    monthly_budget = Column(Float, default=0.0)
    status = Column(String(20), default="active", nullable=False)  # active | paused | intentional_zero
    repeat_monthly = Column(Boolean, default=True, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User", back_populates="category_budgets")
    category = relationship("Category", back_populates="user_budgets")


class CategoryRule(Base):
    __tablename__ = "category_rules"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    pattern = Column(String(200), nullable=False)
    match_type = Column(String(20), default="contains")  # contains, exact, regex, starts_with
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="CASCADE"), nullable=False)
    priority = Column(Integer, default=10)
    is_active = Column(Boolean, default=True)
    friendly_name = Column(String(160), nullable=True)
    aliases_json = Column(Text, nullable=True)  # JSON array of merged variation patterns
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="rules")
    category = relationship("Category", back_populates="rules")


class StatementImport(Base):
    __tablename__ = "statement_imports"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    card_id = Column(Integer, ForeignKey("credit_cards.id", ondelete="CASCADE"), nullable=False)
    filename = Column(String(255), nullable=False)
    file_format = Column(String(20), nullable=False)  # csv, xlsx, pdf
    total_rows = Column(Integer, default=0)
    imported_count = Column(Integer, default=0)
    skipped_duplicates = Column(Integer, default=0)
    total_debits = Column(Float, default=0.0)
    total_credits = Column(Float, default=0.0)
    date_range_start = Column(Date, nullable=True)
    date_range_end = Column(Date, nullable=True)
    import_timestamp = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="statements")
    card = relationship("CreditCard", back_populates="statements")
    transactions = relationship("Transaction", back_populates="statement")


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("user_id", "hash_fingerprint", name="uq_tx_user_fingerprint"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    card_id = Column(Integer, ForeignKey("credit_cards.id", ondelete="CASCADE"), nullable=False, index=True)
    date = Column(Date, nullable=False, index=True)
    description = Column(String(300), nullable=False)
    original_description = Column(String(500), nullable=True)
    amount = Column(Float, nullable=False)  # positive number
    transaction_type = Column(String(20), default="debit")  # debit (expense) or credit (payment/refund)
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True, index=True)
    category_source = Column(String(50), default="unassigned")  # rule, default_rule, user_manual, auto_learned
    statement_id = Column(Integer, ForeignKey("statement_imports.id", ondelete="SET NULL"), nullable=True)
    hash_fingerprint = Column(String(64), index=True, nullable=False)
    notes = Column(Text, nullable=True)
    is_reviewed = Column(Boolean, default=False)
    exclude_from_analysis = Column(Boolean, default=False, nullable=False)
    exclude_from_forecasts = Column(Boolean, default=False, nullable=False)
    spending_attribute = Column(String(30), default="regular", nullable=False)  # regular | one_time | recurring | business | reimbursable
    posting_date = Column(Date, nullable=True)
    matched_rule_label = Column(String(120), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="transactions")
    card = relationship("CreditCard", back_populates="transactions")
    category = relationship("Category", back_populates="transactions")
    statement = relationship("StatementImport", back_populates="transactions")
    splits = relationship("TransactionSplit", back_populates="transaction", cascade="all, delete-orphan")


class PendingStatement(Base):
    __tablename__ = "pending_statements"
    __table_args__ = (
        UniqueConstraint("user_id", "source_message_id", name="uq_pending_user_msg"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    card_id = Column(Integer, ForeignKey("credit_cards.id", ondelete="SET NULL"), nullable=True, index=True)
    source = Column(String(30), default="gmail")  # gmail, folder, upload
    source_message_id = Column(String(255), nullable=True, index=True)
    email_subject = Column(String(300), nullable=True)
    email_sender = Column(String(200), nullable=True)
    email_date = Column(String(60), nullable=True)
    filename = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    status = Column(String(30), default="ready")  # ready, needs_password, needs_card, approved, dismissed
    total_parsed = Column(Integer, default=0)
    total_debits = Column(Float, default=0.0)
    total_credits = Column(Float, default=0.0)
    statement_due_date = Column(Date, nullable=True)
    statement_total_due = Column(Float, nullable=True)
    statement_current_balance = Column(Float, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="pending_statements")
    card = relationship("CreditCard", back_populates="pending_statements")


class ParsingIssueReport(Base):
    __tablename__ = "parsing_issue_reports"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    card_id = Column(Integer, ForeignKey("credit_cards.id", ondelete="SET NULL"), nullable=True)
    bank_name = Column(String(120), nullable=False, default="Unknown")
    filename = Column(String(255), nullable=False, default="")
    detected_format = Column(String(30), nullable=True)
    issue_type = Column(String(50), nullable=False, default="other")
    notes = Column(Text, nullable=False, default="")
    redacted_sample = Column(Text, nullable=True)  # Strictly PII-redacted metadata/sample
    status = Column(String(30), default="open")  # open, reviewed, resolved
    created_at = Column(DateTime, default=datetime.utcnow)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(64), unique=True, index=True, nullable=False)  # SHA-256 hex digest only
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class ConversionEvent(Base):
    """
    Privacy-conscious conversion funnel telemetry.
    Structurally incapable of storing PII, user IDs, emails, IP addresses,
    filenames, PDF passwords, merchant descriptions, or financial amounts.
    """
    __tablename__ = "conversion_events"

    id = Column(Integer, primary_key=True, index=True)
    event_name = Column(String(50), nullable=False, index=True)
    source = Column(String(50), nullable=False, default="web")
    plan_interval = Column(String(20), nullable=True)
    viewport_bucket = Column(String(20), nullable=True)
    session_hash = Column(String(64), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class SubscriptionOverride(Base):
    """
    User confirmation, dismissal, or correction for detected recurring subscriptions.
    Strictly tenant-isolated by user_id.
    """
    __tablename__ = "subscription_overrides"
    __table_args__ = (
        UniqueConstraint("user_id", "merchant_key", name="uq_sub_override_user_merchant"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    merchant_key = Column(String(120), nullable=False, index=True)
    display_name = Column(String(180), nullable=True)
    status = Column(String(20), nullable=False, default="confirmed")  # confirmed | dismissed
    cadence = Column(String(20), nullable=True)  # monthly | quarterly | annual
    expected_amount = Column(Float, nullable=True)
    category_name = Column(String(100), nullable=True)
    notes = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class UserSavingsTarget(Base):
    """
    Per-user monthly savings target tracked across future statement imports.
    Strictly tenant-isolated by user_id.
    """
    __tablename__ = "user_savings_targets"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    monthly_target_aed = Column(Float, nullable=False)
    baseline_monthly_spend_aed = Column(Float, nullable=False)
    start_month = Column(String(7), nullable=False)  # YYYY-MM
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)




class TransactionClassification(Base):
    """
    User-assigned classification for irregular or one-time transactions
    (e.g., one_time, annual_insurance, medical, education, travel, business, reimbursable).
    Keeps transactions in historical spending while allowing exclusion from recurring forecasts
    and adjustable savings calculations. Strictly tenant-isolated by user_id.
    """
    __tablename__ = "transaction_classifications"
    __table_args__ = (
        UniqueConstraint("user_id", "transaction_id", name="uq_tx_class_user_tx"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    transaction_id = Column(Integer, ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False, index=True)
    classification = Column(String(32), nullable=False, default="one_time")
    exclude_from_recurring = Column(Boolean, nullable=False, default=True)
    notes = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class InsightAlertDismissal(Base):
    """
    Remembers dismissed, expected, or confirmed-correct alerts per user so they
    are not repeatedly surfaced across refreshes or statement imports.
    """
    __tablename__ = "insight_alert_dismissals"
    __table_args__ = (
        UniqueConstraint("user_id", "alert_key", name="uq_alert_dismissal_user_key"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    alert_key = Column(String(200), nullable=False, index=True)
    alert_type = Column(String(40), nullable=False, default="general")
    resolution = Column(String(32), nullable=False, default="dismissed")  # dismissed | both_correct | expected
    created_at = Column(DateTime, default=datetime.utcnow)


class UserSavingsPlan(Base):
    """
    Interactive Savings Simulator plan storing user-chosen savings opportunities,
    discretionary reduction percentages, and excluded essential categories.
    Strictly separated from actual measured spending reductions.
    """
    __tablename__ = "user_savings_plans"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    monthly_target_aed = Column(Float, nullable=False, default=0.0)
    selected_items_json = Column(Text, nullable=False, default="[]")
    excluded_categories_json = Column(Text, nullable=False, default="[]")
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)




class UAERewardProduct(Base):
    """
    Maintainable database of UAE credit card reward products & issuer terms.
    Only products with `verification_status == 'verified'`, an `official_source_url`,
    and `last_verified_date` may be activated (`is_active == True`).
    Commercial referral fields are strictly isolated from recommendation rankings.
    """
    __tablename__ = "uae_reward_products"

    id = Column(Integer, primary_key=True, index=True)
    slug = Column(String(120), unique=True, index=True, nullable=False)
    bank = Column(String(100), nullable=False, index=True)
    product_name = Column(String(180), nullable=False)
    reward_type = Column(String(30), nullable=False, default="cashback")  # cashback | points | miles
    base_domestic_rate_pct = Column(Float, nullable=False, default=0.0)
    base_international_rate_pct = Column(Float, nullable=False, default=0.0)
    below_min_spend_rate_pct = Column(Float, nullable=False, default=0.0)
    min_monthly_spend_aed = Column(Float, nullable=False, default=0.0)
    monthly_cashback_cap_aed = Column(Float, nullable=True)  # None = unlimited / credit-limit cap
    annual_fee_aed = Column(Float, nullable=False, default=0.0)
    annual_fee_waiver_note = Column(Text, nullable=True)
    merchant_exclusions_json = Column(Text, nullable=True)  # JSON list of excluded merchant types/keywords
    domestic_conditions = Column(Text, nullable=True)
    international_conditions = Column(Text, nullable=True)
    promo_valid_from = Column(Date, nullable=True)
    promo_valid_until = Column(Date, nullable=True)
    official_source_url = Column(String(500), nullable=True)
    last_verified_date = Column(Date, nullable=True)
    verification_status = Column(String(20), nullable=False, default="draft")  # verified | draft | archived
    is_active = Column(Boolean, nullable=False, default=False)
    # Commercial separation fields — NEVER used in recommendation scoring or sorting
    is_referral_partner = Column(Boolean, nullable=False, default=False)
    referral_url = Column(String(500), nullable=True)
    referral_disclosure = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)



    category_rules = relationship(
        "UAERewardCategoryRule",
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="UAERewardCategoryRule.rate_pct.desc()",
    )


class UAERewardCategoryRule(Base):
    """Per-category cashback/reward rate, monthly cap, scope, and MCC eligibility for a UAE card product."""
    __tablename__ = "uae_reward_category_rules"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("uae_reward_products.id", ondelete="CASCADE"), nullable=False, index=True)
    category_name = Column(String(100), nullable=False)
    rate_pct = Column(Float, nullable=False)
    monthly_cap_aed = Column(Float, nullable=True)  # None = subject only to product total cap
    spend_scope = Column(String(20), nullable=False, default="both")  # both | domestic | international
    mcc_codes_json = Column(Text, nullable=True)  # JSON list of eligible 4-digit MCC codes
    mcc_notes = Column(Text, nullable=True)
    merchant_keywords_json = Column(Text, nullable=True)  # Optional merchant hints (e.g. SALIK, RTA)
    promo_valid_from = Column(Date, nullable=True)
    promo_valid_until = Column(Date, nullable=True)

    product = relationship("UAERewardProduct", back_populates="category_rules")


class CardPaymentConfirmation(Base):
    """
    Tenant-scoped manual payment confirmation or overdue confirmation for a card statement due date.
    Never creates duplicate financial transactions; supports full Undo via DELETE.
    """
    __tablename__ = "card_payment_confirmations"
    __table_args__ = (
        UniqueConstraint("user_id", "card_id", "statement_due_date", name="uq_card_payment_conf"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    card_id = Column(Integer, ForeignKey("credit_cards.id", ondelete="CASCADE"), nullable=False, index=True)
    statement_due_date = Column(Date, nullable=False, index=True)
    confirmed_amount_aed = Column(Float, nullable=True)
    status = Column(String(30), nullable=False, default="fully_paid")  # fully_paid | minimum_paid | partially_paid | confirmed_overdue
    note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)




class FeeReversalTracker(Base):
    """
    Tenant-scoped bank fee reversal / waiver request tracker attached to a specific charge transaction.
    Tracks: original_charge | reversal_requested | awaiting_credit | partially_reversed | fully_reversed | rejected.
    """
    __tablename__ = "fee_reversal_trackers"
    __table_args__ = (
        UniqueConstraint("user_id", "transaction_id", name="uq_fee_reversal_user_tx"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    transaction_id = Column(Integer, ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False, index=True)
    card_id = Column(Integer, ForeignKey("credit_cards.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(30), nullable=False, default="original_charge")
    request_date = Column(Date, nullable=True)
    reversed_amount_aed = Column(Float, nullable=True)
    matched_credit_tx_id = Column(Integer, nullable=True)
    customer_notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)




class CardFinancingTerms(Base):
    """
    Customer-confirmed per-card financing terms used by Debt Planner.
    CardWise NEVER invents missing interest/profit rates; NULL rates prompt confirmation.
    """
    __tablename__ = "card_financing_terms"
    __table_args__ = (
        UniqueConstraint("user_id", "card_id", name="uq_card_financing_terms"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    card_id = Column(Integer, ForeignKey("credit_cards.id", ondelete="CASCADE"), nullable=False, index=True)
    product_structure = Column(String(30), nullable=False, default="conventional_revolving")  # conventional_revolving | islamic_murabaha | fixed_instalment
    monthly_rate_pct = Column(Float, nullable=True)  # Monthly interest or profit rate % (e.g. 3.25); NULL = unconfirmed
    min_payment_pct = Column(Float, nullable=False, default=5.0)
    min_payment_floor_aed = Column(Float, nullable=False, default=100.0)
    promo_rate_pct = Column(Float, nullable=True)
    promo_until_date = Column(Date, nullable=True)
    early_settlement_fee_pct = Column(Float, nullable=True)
    early_settlement_allowed = Column(Boolean, nullable=False, default=True)
    fixed_monthly_emi_aed = Column(Float, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PaymentReminderLog(Base):
    """Deduplication log ensuring payment reminders are sent once per card/due-date/lead-window."""
    __tablename__ = "payment_reminder_logs"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "card_id",
            "statement_due_date",
            "channel",
            "reminder_days_before",
            name="uq_payment_reminder_dedup",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    card_id = Column(Integer, ForeignKey("credit_cards.id", ondelete="CASCADE"), nullable=False, index=True)
    statement_due_date = Column(Date, nullable=False)
    channel = Column(String(20), nullable=False, default="email")  # email | in_app
    reminder_days_before = Column(Integer, nullable=False, default=7)
    delivery_status = Column(String(30), nullable=False, default="sent")  # sent | dev_logged | skipped_settled
    sent_at = Column(DateTime, default=datetime.utcnow)


class TransactionSplit(Base):
    """Category split allocations for a single parent transaction (exact decimal reconciliation)."""
    __tablename__ = "transaction_splits"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    transaction_id = Column(Integer, ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False, index=True)
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True, index=True)
    amount = Column(Float, nullable=False)
    notes = Column(String(200), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    transaction = relationship("Transaction", back_populates="splits")
    category = relationship("Category")


class TransactionAuditLog(Base):
    """Audit trail enabling undo & transparency for category, attribute, exclusion, and split changes."""
    __tablename__ = "transaction_audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    transaction_id = Column(Integer, ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False, index=True)
    batch_id = Column(String(64), nullable=True, index=True)
    action = Column(String(50), nullable=False)  # category_change | bulk_recategorize | attribute_change | exclusion_change | split_update | note_update
    previous_state_json = Column(Text, nullable=True)
    new_state_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class MonthlyBudgetHistory(Base):
    """Per-month budget snapshots preserving historical budget targets without retroactive overwrites."""
    __tablename__ = "monthly_budget_history"
    __table_args__ = (
        UniqueConstraint("user_id", "month_key", "category_id", "is_overall_target", name="uq_budget_hist_month_cat"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    month_key = Column(String(7), nullable=False, index=True)  # YYYY-MM
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="CASCADE"), nullable=True, index=True)
    is_overall_target = Column(Boolean, default=False, nullable=False)
    budget_amount = Column(Float, nullable=False, default=0.0)
    status = Column(String(20), default="active", nullable=False)  # active | paused | intentional_zero | removed
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class UserBudgetPreferences(Base):
    """Per-user independent overall monthly spending target, alert thresholds, and reminder master settings."""
    __tablename__ = "user_budget_preferences"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    overall_monthly_target_aed = Column(Float, nullable=True)
    overall_target_status = Column(String(20), default="active", nullable=False)  # active | paused | none
    budget_alerts_enabled = Column(Boolean, default=True, nullable=False)
    alert_thresholds_json = Column(Text, default="[80, 100]", nullable=False)
    daily_allowance_enabled = Column(Boolean, default=True, nullable=False)
    reminders_master_enabled = Column(Boolean, default=True, nullable=False)
    reminder_days_list_json = Column(Text, default="[7]", nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class BudgetAlertLog(Base):
    """Deduplication log preventing repeated notifications for the same budget threshold and month."""
    __tablename__ = "budget_alert_logs"
    __table_args__ = (
        UniqueConstraint("user_id", "month_key", "category_id", "threshold_pct", name="uq_budget_alert_dedup"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    month_key = Column(String(7), nullable=False, index=True)
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="CASCADE"), nullable=True)
    threshold_pct = Column(Integer, nullable=False)
    triggered_amount_aed = Column(Float, nullable=False, default=0.0)
    budget_amount_aed = Column(Float, nullable=False, default=0.0)
    created_at = Column(DateTime, default=datetime.utcnow)


class AnnualExpensePlan(Base):
    """Optional annual / irregular expense planner (informational reserve guide — never transfers real funds)."""
    __tablename__ = "annual_expense_plans"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(160), nullable=False)
    category_name = Column(String(80), nullable=False, default="Other Annual Expense")
    expected_amount_aed = Column(Float, nullable=False)
    expected_date = Column(Date, nullable=False)
    amount_set_aside_aed = Column(Float, nullable=False, default=0.0)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)






