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
    payment_due_day = Column(Integer, default=25)
    currency = Column(String(10), default="AED")
    is_active = Column(Boolean, default=True)
    statement_password = Column(Text, nullable=True)  # Encrypted PDF statement password (enc:v1:...)
    statement_due_date = Column(Date, nullable=True)  # Payment due date from latest statement
    statement_total_due = Column(Float, nullable=True)  # Total payment due (to avoid finance charges)
    statement_min_due = Column(Float, nullable=True)  # Minimum payment due from latest statement
    statement_current_balance = Column(Float, nullable=True)  # Total outstanding/current balance (incl. installment principal)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="cards")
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
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="transactions")
    card = relationship("CreditCard", back_populates="transactions")
    category = relationship("Category", back_populates="transactions")
    statement = relationship("StatementImport", back_populates="transactions")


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

