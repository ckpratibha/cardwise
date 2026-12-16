import os
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect, text
from .config import CORS_ORIGINS, APP_ENV
from .database import engine, Base, SessionLocal
from .models import Category, CreditCard, PendingStatement
from .security import encrypt_secret, is_encrypted, shred_file
from .categorization.categories import DEFAULT_CATEGORIES
from .services.uae_reward_seed import seed_verified_uae_reward_products
from .routers import auth, cards, categories, rules, statements, transactions, analytics, inbound, email_sync, issues, billing, telemetry, insights, cashback

def _ensure_additive_columns() -> None:
    """Idempotently add new nullable/defaulted columns on existing SQLite/Postgres databases."""
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        if "users" in existing_tables:
            user_cols = {c["name"] for c in inspector.get_columns("users")}
            if "is_admin" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN is_admin BOOLEAN NOT NULL DEFAULT FALSE"))
        if "credit_cards" in existing_tables:
            card_cols = {c["name"] for c in inspector.get_columns("credit_cards")}
            if "reward_product_id" not in card_cols:
                conn.execute(text("ALTER TABLE credit_cards ADD COLUMN reward_product_id INTEGER"))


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
if os.path.isdir(FRONTEND_DIST):
    @app.get("/demo", include_in_schema=False)
    def serve_demo_spa():
        return FileResponse(os.path.join(FRONTEND_DIST, "index.html"))

    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
