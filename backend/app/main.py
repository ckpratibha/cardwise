import os
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect, text
from . import config as app_config
from .config import CORS_ORIGINS, APP_ENV
from .database import engine, Base, SessionLocal
from .models import Category, CreditCard, PendingStatement
from .security import encrypt_secret, is_encrypted, shred_file
from .categorization.categories import DEFAULT_CATEGORIES
from .services.uae_reward_seed import seed_verified_uae_reward_products
from .routers import auth, cards, categories, rules, statements, transactions, analytics, inbound, email_sync, issues, billing, telemetry, insights, cashback, finance, budgets, converter, analyser, salary_calculator
from .routers.statements import cleanup_abandoned_pending_statements

def _ensure_additive_columns() -> None:
    """Idempotently add new nullable/defaulted columns on existing SQLite/Postgres databases."""
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        if "users" in existing_tables:
            user_cols = {c["name"] for c in inspector.get_columns("users")}
            additive_user_cols = [
                ("is_admin", "BOOLEAN NOT NULL DEFAULT FALSE"),
                ("in_app_reminders_enabled", "BOOLEAN NOT NULL DEFAULT TRUE"),
                ("email_reminders_enabled", "BOOLEAN NOT NULL DEFAULT FALSE"),
                ("calendar_reminders_enabled", "BOOLEAN NOT NULL DEFAULT FALSE"),
                ("preferred_calendar_provider", "VARCHAR(30)"),
                ("forwarding_verification_status", "VARCHAR(30) NOT NULL DEFAULT 'not_started'"),
                ("forwarding_verification_code", "VARCHAR(32)"),
                ("forwarding_verification_url", "TEXT"),
                ("forwarding_verification_received_at", "TIMESTAMP"),
                ("forwarding_verified_at", "TIMESTAMP"),
                ("forwarding_setup_mode", "VARCHAR(20) NOT NULL DEFAULT 'none'"),
            ]
            for col_name, col_ddl in additive_user_cols:
                if col_name not in user_cols:
                    conn.execute(text(f"ALTER TABLE users ADD COLUMN {col_name} {col_ddl}"))
        if "credit_cards" in existing_tables:
            card_cols = {c["name"] for c in inspector.get_columns("credit_cards")}
            additive_card_cols = [
                ("reward_product_id", "INTEGER"),
                ("shared_limit_group", "VARCHAR(80)"),
                ("billing_cycle_day_verified", "BOOLEAN NOT NULL DEFAULT FALSE"),
                ("card_status", "VARCHAR(20) NOT NULL DEFAULT 'active'"),
                ("official_product_name", "VARCHAR(140)"),
                ("cardholder_display_name", "VARCHAR(120)"),
                ("credit_facility_type", "VARCHAR(20) NOT NULL DEFAULT 'individual'"),
                ("is_supplementary", "BOOLEAN NOT NULL DEFAULT FALSE"),
                ("primary_card_id", "INTEGER"),
                ("balance_source", "VARCHAR(30)"),
                ("balance_updated_at", "TIMESTAMP"),
                ("bank_available_credit", "FLOAT"),
                ("statement_period_start", "DATE"),
                ("statement_period_end", "DATE"),
                ("statement_issue_date", "DATE"),
                ("annual_fee_renewal_date", "DATE"),
            ]
            for col_name, col_ddl in additive_card_cols:
                if col_name not in card_cols:
                    conn.execute(text(f"ALTER TABLE credit_cards ADD COLUMN {col_name} {col_ddl}"))
        if "transactions" in existing_tables:
            tx_cols = {c["name"] for c in inspector.get_columns("transactions")}
            additive_tx_cols = [
                ("exclude_from_analysis", "BOOLEAN NOT NULL DEFAULT FALSE"),
                ("exclude_from_forecasts", "BOOLEAN NOT NULL DEFAULT FALSE"),
                ("spending_attribute", "VARCHAR(30) NOT NULL DEFAULT 'regular'"),
                ("posting_date", "DATE"),
                ("matched_rule_label", "VARCHAR(120)"),
            ]
            for col_name, col_ddl in additive_tx_cols:
                if col_name not in tx_cols:
                    conn.execute(text(f"ALTER TABLE transactions ADD COLUMN {col_name} {col_ddl}"))
        if "user_category_budgets" in existing_tables:
            ub_cols = {c["name"] for c in inspector.get_columns("user_category_budgets")}
            for col_name, col_ddl in [
                ("status", "VARCHAR(20) NOT NULL DEFAULT 'active'"),
                ("repeat_monthly", "BOOLEAN NOT NULL DEFAULT TRUE"),
                ("updated_at", "TIMESTAMP"),
            ]:
                if col_name not in ub_cols:
                    conn.execute(text(f"ALTER TABLE user_category_budgets ADD COLUMN {col_name} {col_ddl}"))
        if "category_rules" in existing_tables:
            cr_cols = {c["name"] for c in inspector.get_columns("category_rules")}
            for col_name, col_ddl in [
                ("friendly_name", "VARCHAR(160)"),
                ("aliases_json", "TEXT"),
            ]:
                if col_name not in cr_cols:
                    conn.execute(text(f"ALTER TABLE category_rules ADD COLUMN {col_name} {col_ddl}"))


# Create database tables (for fresh installs / dev; Alembic manages cloud Postgres migrations)
Base.metadata.create_all(bind=engine)
_ensure_additive_columns()

app = FastAPI(
    title="CardWise API",
    description="Multi-tenant UAE credit card statement parser, installment & finance-charge tracker",
    version="2.0.0",
)

# Strict CORS allowlist (required for httpOnly session cookies)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


# Register routers
app.include_router(auth.router)
app.include_router(inbound.router)
app.include_router(email_sync.router)
app.include_router(issues.router)
app.include_router(billing.router)
app.include_router(telemetry.router)
app.include_router(cards.router)
app.include_router(categories.router)
app.include_router(rules.router)
app.include_router(statements.router)
app.include_router(transactions.router)
app.include_router(analytics.router)
app.include_router(insights.router)
app.include_router(cashback.router)
app.include_router(finance.router)
app.include_router(budgets.router)
app.include_router(converter.router)
app.include_router(analyser.router)
app.include_router(salary_calculator.router)


@app.on_event("startup")
def startup_populate_defaults():
    """Ensure shared system categories exist, encrypt any legacy passwords, and shred finalized PDFs."""
    db = SessionLocal()
    try:
        existing_system_names = {
            c.name.lower()
            for c in db.query(Category).filter(Category.user_id.is_(None)).all()
        }
        added_cats = 0
        for cat_data in DEFAULT_CATEGORIES:
            if cat_data["name"].lower() not in existing_system_names:
                c = Category(user_id=None, **cat_data)
                db.add(c)
                added_cats += 1
        if added_cats:
            db.commit()

        # Security hardening: encrypt any legacy plaintext PDF passwords & shred finalized pending PDFs
        migrated_pw = 0
        for c in db.query(CreditCard).filter(CreditCard.statement_password.isnot(None)).all():
            if c.statement_password and not is_encrypted(c.statement_password):
                c.statement_password = encrypt_secret(c.statement_password)
                migrated_pw += 1

        shredded_files = 0
        for p in db.query(PendingStatement).filter(
            PendingStatement.status.in_(["approved", "dismissed"])
        ).all():
            if p.file_path:
                if shred_file(p.file_path):
                    shredded_files += 1
                p.file_path = ""

        if migrated_pw or shredded_files:
            db.commit()

        # Shred abandoned pending statement PDFs older than 7 days
        cleanup_abandoned_pending_statements(db, max_age_days=7)

        # Seed verified UAE credit card reward rules (idempotent by slug)
        seed_verified_uae_reward_products(db)
    finally:
        db.close()


@app.get("/api/health")
def health_check():
    return {"status": "healthy", "service": "cardwise-api", "env": APP_ENV}


# Mount sample statements for quick demo download
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SAMPLE_DIR = os.path.join(PROJECT_ROOT, "sample_statements")
if os.path.isdir(SAMPLE_DIR):
    app.mount("/sample_statements", StaticFiles(directory=SAMPLE_DIR), name="sample_statements")

# Mount frontend production dist if built
FRONTEND_DIST = os.path.join(PROJECT_ROOT, "frontend", "dist")


def _get_public_site_url() -> str:
    return (app_config.PUBLIC_SITE_URL or "https://cardwise-production-b72411c3.up.railway.app").rstrip("/")


@app.get("/sitemap.xml", include_in_schema=False)
def serve_dynamic_sitemap():
    """Serve sitemap.xml using the configured PUBLIC_SITE_URL (never listing private/unavailable routes)."""
    from fastapi.responses import Response as _Resp

    base = _get_public_site_url()
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"  <url><loc>{base}/</loc><changefreq>weekly</changefreq><priority>1.0</priority></url>\n"
        f"  <url><loc>{base}/free-tools</loc><changefreq>weekly</changefreq><priority>0.9</priority></url>\n"
        f"  <url><loc>{base}/bank-statement-to-excel</loc><changefreq>weekly</changefreq><priority>0.9</priority></url>\n"
        f"  <url><loc>{base}/bank-statement-analyser</loc><changefreq>weekly</changefreq><priority>0.9</priority></url>\n"
        f"  <url><loc>{base}/uae-salary-savings-calculator</loc><changefreq>weekly</changefreq><priority>0.9</priority></url>\n"
        f"  <url><loc>{base}/demo</loc><changefreq>monthly</changefreq><priority>0.8</priority></url>\n"
        "</urlset>\n"
    )
    return _Resp(content=xml, media_type="application/xml; charset=utf-8")


@app.get("/robots.txt", include_in_schema=False)
def serve_dynamic_robots():
    """Serve robots.txt keeping all API endpoints & private financial reports out of search indexes."""
    from fastapi.responses import Response as _Resp

    base = _get_public_site_url()
    txt = (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /api/\n"
        "Disallow: /sample_statements/\n"
        f"Sitemap: {base}/sitemap.xml\n"
    )
    return _Resp(content=txt, media_type="text/plain; charset=utf-8")


if os.path.isdir(FRONTEND_DIST):
    _HOME_SEO_TITLE = "CardWise | UAE Credit Card Statement Analyser & Expense Tracker"
    _HOME_SEO_DESC = (
        "Upload your UAE credit card statements from 11 supported banks and discover where you spend, "
        "what your bank charges you in interest and fees, active EMIs, and upcoming payment dates in AED."
    )
    _DEMO_SEO_TITLE = "CardWise Interactive Demo | Explore UAE Credit Card Analytics"
    _DEMO_SEO_DESC = (
        "Explore CardWise interactively with fictional UAE credit card sample data: monthly spend, "
        "EMIs, finance charges, subscriptions, and payment dates with no registration required."
    )
    _CONVERTER_SEO_TITLE = "Free PDF Bank Statement to Excel Converter UAE | CardWise"
    _CONVERTER_SEO_DESC = (
        "Convert supported UAE bank and credit card statement PDFs to Excel or CSV for free. "
        "Organised transactions and expense categories. No registration required."
    )
    _ANALYSER_SEO_TITLE = "Free Bank Statement Analyser UAE | Expense Tracker & Spending Report | CardWise"
    _ANALYSER_SEO_DESC = (
        "Upload your bank or credit card statement and discover your spending categories, "
        "top merchants and bank charges. Free analysis without registration."
    )
    _SALARY_SEO_TITLE = "UAE Salary & Savings Calculator | Dubai Monthly Budget Calculator"
    _SALARY_SEO_DESC = (
        "Calculate your monthly expenses, savings and future financial goals in the UAE. "
        "Free salary, rent and budget calculator for UAE residents."
    )
    _TOOLS_HUB_SEO_TITLE = "Free UAE Personal Finance Tools | CardWise"
    _TOOLS_HUB_SEO_DESC = (
        "Free UAE financial tools with no registration required: PDF Bank Statement to Excel Converter, "
        "Bank Statement Expense Analyser, and UAE Salary & Savings Calculator."
    )

    def _render_seo_spa(title: str, desc: str, path: str):
        index_path = os.path.join(FRONTEND_DIST, "index.html")
        base = _get_public_site_url()
        canonical = f"{base}/" if path in ("", "/") else f"{base}/{path.lstrip('/')}"
        try:
            with open(index_path, "r", encoding="utf-8") as f:
                html = f.read()
            import re as _re
            html = html.replace("https://cardwise-production-b72411c3.up.railway.app", base)
            html = _re.sub(r"<title>.*?</title>", f"<title>{title}</title>", html, count=1, flags=_re.S)
            html = _re.sub(
                r'<meta\s+name="description"\s+content="[^"]*"\s*/?>',
                f'<meta name="description" content="{desc}" />',
                html,
                count=1,
            )
            html = _re.sub(
                r'<link\s+rel="canonical"\s+href="[^"]*"\s*/?>',
                f'<link rel="canonical" href="{canonical}" />',
                html,
                count=1,
            )
            html = _re.sub(
                r'<meta\s+property="og:url"\s+content="[^"]*"\s*/?>',
                f'<meta property="og:url" content="{canonical}" />',
                html,
                count=1,
            )
            html = _re.sub(
                r'<meta\s+property="og:title"\s+content="[^"]*"\s*/?>',
                f'<meta property="og:title" content="{title}" />',
                html,
                count=1,
            )
            html = _re.sub(
                r'<meta\s+property="og:description"\s+content="[^"]*"\s*/?>',
                f'<meta property="og:description" content="{desc}" />',
                html,
                count=1,
            )
            return HTMLResponse(content=html, status_code=200)
        except Exception:
            return FileResponse(index_path)

    @app.get("/", include_in_schema=False)
    def serve_home_spa():
        return _render_seo_spa(_HOME_SEO_TITLE, _HOME_SEO_DESC, "/")

    @app.get("/demo", include_in_schema=False)
    def serve_demo_spa():
        return _render_seo_spa(_DEMO_SEO_TITLE, _DEMO_SEO_DESC, "/demo")

    @app.get("/bank-statement-to-excel", include_in_schema=False)
    def serve_converter_spa():
        return _render_seo_spa(_CONVERTER_SEO_TITLE, _CONVERTER_SEO_DESC, "/bank-statement-to-excel")

    @app.get("/bank-statement-analyser", include_in_schema=False)
    def serve_analyser_spa():
        return _render_seo_spa(_ANALYSER_SEO_TITLE, _ANALYSER_SEO_DESC, "/bank-statement-analyser")

    @app.get("/uae-salary-savings-calculator", include_in_schema=False)
    def serve_salary_calc_spa():
        return _render_seo_spa(_SALARY_SEO_TITLE, _SALARY_SEO_DESC, "/uae-salary-savings-calculator")

    @app.get("/free-tools", include_in_schema=False)
    def serve_free_tools_hub_spa():
        return _render_seo_spa(_TOOLS_HUB_SEO_TITLE, _TOOLS_HUB_SEO_DESC, "/free-tools")

    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
