import os
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from .config import CORS_ORIGINS, APP_ENV
from .database import engine, Base, SessionLocal
from .models import Category, CreditCard, PendingStatement
from .security import encrypt_secret, is_encrypted, shred_file
from .categorization.categories import DEFAULT_CATEGORIES
from .routers import auth, cards, categories, rules, statements, transactions, analytics, inbound, email_sync, issues, billing

# Create database tables (for fresh installs / dev; Alembic manages cloud Postgres migrations)
Base.metadata.create_all(bind=engine)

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
app.include_router(cards.router)
app.include_router(categories.router)
app.include_router(rules.router)
app.include_router(statements.router)
app.include_router(transactions.router)
app.include_router(analytics.router)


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
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
