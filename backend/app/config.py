"""
CardWise — Centralized Environment & Security Configuration.

Supports seamless dual-mode operation:
  - Local Dev (default): SQLite at `backend/creditcard.db`, local JWT & Fernet keys.
  - Cloud / SaaS Prod:   PostgreSQL via `DATABASE_URL`, env-injected secrets,
                         strict CORS allowlist, and Secure httpOnly cookies.
"""

import os
import secrets
from typing import List

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SQLITE_PATH = os.path.join(BACKEND_DIR, "creditcard.db")
DEFAULT_JWT_KEY_PATH = os.path.join(BACKEND_DIR, ".cardwise_jwt.key")

APP_ENV = os.environ.get("APP_ENV", "development").strip().lower()
IS_PRODUCTION = APP_ENV in {"production", "prod"}


def _resolve_database_url() -> str:
    raw = os.environ.get("DATABASE_URL", "").strip()
    if not raw:
        return f"sqlite:///{DEFAULT_SQLITE_PATH}"
    # Normalize common cloud Postgres URL prefixes for SQLAlchemy 2 + psycopg3
    if raw.startswith("postgres://"):
        return raw.replace("postgres://", "postgresql+psycopg://", 1)
    if raw.startswith("postgresql://") and "+psycopg" not in raw:
        return raw.replace("postgresql://", "postgresql+psycopg://", 1)
    return raw


def _load_or_create_jwt_secret() -> str:
    env_secret = os.environ.get("JWT_SECRET_KEY", "").strip()
    if env_secret:
        return env_secret

    if IS_PRODUCTION:
        raise RuntimeError("JWT_SECRET_KEY environment variable is required in production.")

    key_path = os.environ.get("CARDWISE_JWT_KEY_PATH", DEFAULT_JWT_KEY_PATH)
    if os.path.isfile(key_path):
        with open(key_path, "r", encoding="utf-8") as f:
            existing = f.read().strip()
            if existing:
                return existing

    generated = secrets.token_urlsafe(48)
    os.makedirs(os.path.dirname(os.path.abspath(key_path)), exist_ok=True)
    with open(key_path, "w", encoding="utf-8") as f:
        f.write(generated)
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass
    return generated


def _parse_cors_origins() -> List[str]:
    raw = os.environ.get("CORS_ORIGINS", "").strip()
    if raw:
        return [o.strip() for o in raw.split(",") if o.strip()]
    return [
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ]


DATABASE_URL = _resolve_database_url()
IS_SQLITE = DATABASE_URL.startswith("sqlite")
JWT_SECRET_KEY = _load_or_create_jwt_secret()
COOKIE_NAME = os.environ.get("CARDWISE_COOKIE_NAME", "cardwise_session")
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "true" if IS_PRODUCTION else "false").strip().lower() == "true"
COOKIE_SAMESITE = os.environ.get("COOKIE_SAMESITE", "lax").strip().lower()
ACCESS_TOKEN_EXPIRE_SECONDS = int(os.environ.get("ACCESS_TOKEN_EXPIRE_SECONDS", str(60 * 60 * 24 * 7)))
CORS_ORIGINS = _parse_cors_origins()
DEFAULT_OWNER_EMAIL = os.environ.get("CARDWISE_OWNER_EMAIL", "deepakpr91@gmail.com").strip().lower()
ADMIN_EMAILS = {
    e.strip().lower()
    for e in os.environ.get("CARDWISE_ADMIN_EMAILS", DEFAULT_OWNER_EMAIL).split(",")
    if e.strip()
}

# Phase 2 — Inbound Email Forwarding & Private Calendar Feed
INBOUND_EMAIL_DOMAIN = os.environ.get("INBOUND_EMAIL_DOMAIN", "import.cardwise.ae").strip().lower()
# Optional local-part prefix for providers like Postmark Free Inbound (`<hash>+u-<token>@inbound.postmarkapp.com`)
INBOUND_EMAIL_PREFIX = os.environ.get("INBOUND_EMAIL_PREFIX", "").strip()
INBOUND_WEBHOOK_SECRET = os.environ.get("INBOUND_WEBHOOK_SECRET", "").strip() or (
    "" if IS_PRODUCTION else "dev-inbound-secret-change-in-prod"
)
MAX_INBOUND_ATTACHMENT_BYTES = int(os.environ.get("MAX_INBOUND_ATTACHMENT_BYTES", str(15 * 1024 * 1024)))

# Phase 4 — SaaS Billing & Plan Enforcement (Stripe-ready)
APP_BASE_URL = os.environ.get("APP_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
_DEFAULT_PUBLIC_SITE = "https://cardwise-production-b72411c3.up.railway.app"
PUBLIC_SITE_URL = (
    os.environ.get("PUBLIC_SITE_URL", "").strip().rstrip("/")
    or (
        APP_BASE_URL
        if (APP_BASE_URL.startswith("https://") and "localhost" not in APP_BASE_URL and "127.0.0.1" not in APP_BASE_URL)
        else _DEFAULT_PUBLIC_SITE
    )
)
BILLING_ENFORCE_LIMITS = (
    os.environ.get("BILLING_ENFORCE_LIMITS", "true" if IS_PRODUCTION else "false").strip().lower() == "true"
)
FREE_PLAN_MAX_CARDS = int(os.environ.get("FREE_PLAN_MAX_CARDS", "5"))
STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "").strip()
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "").strip()
STRIPE_PRICE_ID_MONTHLY = os.environ.get("STRIPE_PRICE_ID_MONTHLY", "").strip()
STRIPE_PRICE_ID_YEARLY = os.environ.get("STRIPE_PRICE_ID_YEARLY", "").strip()

# Transactional Email (Forgot Password / Verification Links — Brevo HTTPS, Resend HTTPS, or SMTP)
BREVO_API_KEY = os.environ.get("BREVO_API_KEY", "").strip()
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "").strip()
MAIL_FROM_ADDRESS = os.environ.get("MAIL_FROM_ADDRESS", "CardWise <noreply@cardwise.ae>").strip()
SMTP_HOST = os.environ.get("SMTP_HOST", "").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "").strip()
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "").strip()
PASSWORD_RESET_EXPIRE_MINUTES = int(os.environ.get("PASSWORD_RESET_EXPIRE_MINUTES", "30"))

# Public Free Tool — PDF Bank Statement to Excel Converter
CONVERTER_MAX_FILE_BYTES = int(os.environ.get("CONVERTER_MAX_FILE_BYTES", str(15 * 1024 * 1024)))
CONVERTER_MAX_PAGES = int(os.environ.get("CONVERTER_MAX_PAGES", "60"))
CONVERTER_SESSION_TTL_SECONDS = int(os.environ.get("CONVERTER_SESSION_TTL_SECONDS", "600"))
CONVERTER_UNLOCK_TTL_SECONDS = int(os.environ.get("CONVERTER_UNLOCK_TTL_SECONDS", "180"))
CONVERTER_RATE_LIMIT_MAX = int(os.environ.get("CONVERTER_RATE_LIMIT_MAX", "20"))
CONVERTER_RATE_LIMIT_WINDOW_SECONDS = int(os.environ.get("CONVERTER_RATE_LIMIT_WINDOW_SECONDS", "600"))
CONVERTER_PARSE_TIMEOUT_SECONDS = int(os.environ.get("CONVERTER_PARSE_TIMEOUT_SECONDS", "25"))
CONVERTER_COOKIE_NAME = os.environ.get("CONVERTER_COOKIE_NAME", "cw_conv_sid")



