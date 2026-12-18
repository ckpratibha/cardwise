"""
CardWise — Zero-Loss Local SQLite Migration to Multi-Tenant Schema (Phase 1).

Idempotently upgrades an existing single-user `backend/creditcard.db` to the
multi-tenant schema (`users`, `user_category_budgets`, `user_id` foreign keys,
and per-user composite unique constraints) without losing a single card,
transaction, rule, or encrypted PDF password.

Usage:
    python backend/scripts/migrate_local_to_multitenant.py --email owner@example.com
"""

import argparse
import os
import shutil
import sqlite3
import sys
from datetime import datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(SCRIPT_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.config import DEFAULT_SQLITE_PATH, DEFAULT_OWNER_EMAIL
from app.security import generate_forwarding_token, hash_password


def get_columns(conn: sqlite3.Connection, table: str):
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def get_table_sql(conn: sqlite3.Connection, table: str) -> str:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    return row[0] if row and row[0] else ""


def migrate_sqlite(db_path: str, owner_email: str, owner_name: str, initial_password: str) -> dict:
    if not os.path.isfile(db_path):
        raise FileNotFoundError(f"Database not found at {db_path}")

    backup_path = db_path + ".pre_multitenant.bak"
    if not os.path.isfile(backup_path):
        shutil.copy2(db_path, backup_path)

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys=OFF")

    try:
        # Record pre-migration counts for strict zero-loss verification
        pre_counts = {}
        for tbl in ("credit_cards", "categories", "category_rules", "statement_imports", "transactions", "pending_statements"):
            exists = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (tbl,)
            ).fetchone()
            pre_counts[tbl] = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0] if exists else 0

        # 1. Create users table if missing
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email VARCHAR(255) NOT NULL UNIQUE,
                full_name VARCHAR(150) NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL,
                forwarding_token VARCHAR(64) UNIQUE,
                is_active BOOLEAN DEFAULT 1,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email)")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_forwarding_token ON users (forwarding_token)")

        # 2. Ensure owner user exists
        email_norm = owner_email.strip().lower()
        row = conn.execute("SELECT id FROM users WHERE email = ?", (email_norm,)).fetchone()
        created_owner = False
        if row:
            owner_id = row[0]
        else:
            pw_hash = hash_password(initial_password)
            fwd_token = generate_forwarding_token()
            cur = conn.execute(
                """
                INSERT INTO users (email, full_name, password_hash, forwarding_token, is_active, created_at)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                (email_norm, owner_name, pw_hash, fwd_token, datetime.utcnow().isoformat()),
            )
            owner_id = cur.lastrowid
            created_owner = True

        # 3. Create user_category_budgets table if missing
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_category_budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
                monthly_budget FLOAT DEFAULT 0.0,
                CONSTRAINT uq_user_cat_budget UNIQUE (user_id, category_id)
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS ix_ucb_user_id ON user_category_budgets (user_id)")

        # 4. Add user_id columns to simple tables (credit_cards, category_rules, statement_imports)
        for tbl in ("credit_cards", "category_rules", "statement_imports"):
            cols = get_columns(conn, tbl)
            if "user_id" not in cols:
                conn.execute(f"ALTER TABLE {tbl} ADD COLUMN user_id INTEGER REFERENCES users(id) ON DELETE CASCADE")
            conn.execute(f"UPDATE {tbl} SET user_id = ? WHERE user_id IS NULL", (owner_id,))
            conn.execute(f"CREATE INDEX IF NOT EXISTS ix_{tbl}_user_id ON {tbl} (user_id)")

        # 5. Rebuild `categories` if it lacks user_id or still has global UNIQUE on `name`
        cat_cols = get_columns(conn, "categories")
        cat_sql = get_table_sql(conn, "categories")
        if "user_id" not in cat_cols or "uq_category_user_name" not in cat_sql:
            conn.execute("ALTER TABLE categories RENAME TO categories_old")
            conn.execute(
                """
                CREATE TABLE categories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                    name VARCHAR(100) NOT NULL,
                    color VARCHAR(30) DEFAULT '#6366f1',
                    icon VARCHAR(50) DEFAULT 'Tag',
                    monthly_budget FLOAT DEFAULT 0.0,
                    is_system BOOLEAN DEFAULT 0,
                    CONSTRAINT uq_category_user_name UNIQUE (user_id, name)
                )
                """
            )
            if "user_id" in cat_cols:
                conn.execute(
                    """
                    INSERT INTO categories (id, user_id, name, color, icon, monthly_budget, is_system)
                    SELECT id, user_id, name, color, icon, monthly_budget, is_system FROM categories_old
                    """
                )
            else:
                conn.execute(
                    """
                    INSERT INTO categories (id, user_id, name, color, icon, monthly_budget, is_system)
                    SELECT id, CASE WHEN is_system = 1 THEN NULL ELSE ? END, name, color, icon, monthly_budget, is_system
                    FROM categories_old
                    """,
                    (owner_id,),
                )
            conn.execute("DROP TABLE categories_old")
            conn.execute("CREATE INDEX IF NOT EXISTS ix_categories_user_id ON categories (user_id)")

        # Copy any existing non-zero category budgets into user_category_budgets for owner
        budget_rows = conn.execute(
            "SELECT id, monthly_budget FROM categories WHERE monthly_budget IS NOT NULL AND monthly_budget > 0"
        ).fetchall()
        for cat_id, b_val in budget_rows:
            conn.execute(
                """
                INSERT OR IGNORE INTO user_category_budgets (user_id, category_id, monthly_budget)
                VALUES (?, ?, ?)
                """,
                (owner_id, cat_id, float(b_val)),
            )

        # 6. Rebuild `transactions` to replace global UNIQUE(hash_fingerprint) with UNIQUE(user_id, hash_fingerprint)
        tx_cols = get_columns(conn, "transactions")
        tx_sql = get_table_sql(conn, "transactions")
        if "user_id" not in tx_cols or "uq_tx_user_fingerprint" not in tx_sql:
            conn.execute("ALTER TABLE transactions RENAME TO transactions_old")
            conn.execute(
                """
                CREATE TABLE transactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    card_id INTEGER NOT NULL REFERENCES credit_cards(id) ON DELETE CASCADE,
                    date DATE NOT NULL,
                    description VARCHAR(300) NOT NULL,
                    original_description VARCHAR(500),
                    amount FLOAT NOT NULL,
                    transaction_type VARCHAR(20) DEFAULT 'debit',
                    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
                    category_source VARCHAR(50) DEFAULT 'unassigned',
                    statement_id INTEGER REFERENCES statement_imports(id) ON DELETE SET NULL,
                    hash_fingerprint VARCHAR(64) NOT NULL,
                    notes TEXT,
                    is_reviewed BOOLEAN DEFAULT 0,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    CONSTRAINT uq_tx_user_fingerprint UNIQUE (user_id, hash_fingerprint)
                )
                """
            )
            if "user_id" in tx_cols:
                conn.execute(
                    """
                    INSERT INTO transactions (
                        id, user_id, card_id, date, description, original_description, amount,
                        transaction_type, category_id, category_source, statement_id,
                        hash_fingerprint, notes, is_reviewed, created_at
                    )
                    SELECT
                        id, COALESCE(user_id, ?), card_id, date, description, original_description, amount,
                        transaction_type, category_id, category_source, statement_id,
                        hash_fingerprint, notes, is_reviewed, created_at
                    FROM transactions_old
                    """,
                    (owner_id,),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO transactions (
                        id, user_id, card_id, date, description, original_description, amount,
                        transaction_type, category_id, category_source, statement_id,
                        hash_fingerprint, notes, is_reviewed, created_at
                    )
                    SELECT
                        id, ?, card_id, date, description, original_description, amount,
                        transaction_type, category_id, category_source, statement_id,
                        hash_fingerprint, notes, is_reviewed, created_at
                    FROM transactions_old
                    """,
                    (owner_id,),
                )
            conn.execute("DROP TABLE transactions_old")
            conn.execute("CREATE INDEX IF NOT EXISTS ix_transactions_user_id ON transactions (user_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS ix_transactions_card_id ON transactions (card_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS ix_transactions_date ON transactions (date)")
            conn.execute("CREATE INDEX IF NOT EXISTS ix_transactions_category_id ON transactions (category_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS ix_transactions_hash_fingerprint ON transactions (hash_fingerprint)")

        # 7. Rebuild `pending_statements` to replace global UNIQUE(source_message_id) with UNIQUE(user_id, source_message_id)
        ps_cols = get_columns(conn, "pending_statements")
        ps_sql = get_table_sql(conn, "pending_statements")
        if "user_id" not in ps_cols or "uq_pending_user_msg" not in ps_sql:
            conn.execute("ALTER TABLE pending_statements RENAME TO pending_statements_old")
            conn.execute(
                """
                CREATE TABLE pending_statements (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    card_id INTEGER REFERENCES credit_cards(id) ON DELETE SET NULL,
                    source VARCHAR(30) DEFAULT 'gmail',
                    source_message_id VARCHAR(255),
                    email_subject VARCHAR(300),
                    email_sender VARCHAR(200),
                    email_date VARCHAR(60),
                    filename VARCHAR(255) NOT NULL,
                    file_path VARCHAR(500) NOT NULL,
                    status VARCHAR(30) DEFAULT 'ready',
                    total_parsed INTEGER DEFAULT 0,
                    total_debits FLOAT DEFAULT 0.0,
                    total_credits FLOAT DEFAULT 0.0,
                    statement_due_date DATE,
                    statement_total_due FLOAT,
                    statement_current_balance FLOAT,
                    error_message TEXT,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    CONSTRAINT uq_pending_user_msg UNIQUE (user_id, source_message_id)
                )
                """
            )
            if "user_id" in ps_cols:
                conn.execute(
                    """
                    INSERT INTO pending_statements (
                        id, user_id, card_id, source, source_message_id, email_subject, email_sender,
                        email_date, filename, file_path, status, total_parsed, total_debits, total_credits,
                        statement_due_date, statement_total_due, statement_current_balance, error_message, created_at
                    )
                    SELECT
                        id, COALESCE(user_id, ?), card_id, source, source_message_id, email_subject, email_sender,
                        email_date, filename, file_path, status, total_parsed, total_debits, total_credits,
                        statement_due_date, statement_total_due, statement_current_balance, error_message, created_at
                    FROM pending_statements_old
                    """,
                    (owner_id,),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO pending_statements (
                        id, user_id, card_id, source, source_message_id, email_subject, email_sender,
                        email_date, filename, file_path, status, total_parsed, total_debits, total_credits,
                        statement_due_date, statement_total_due, statement_current_balance, error_message, created_at
                    )
                    SELECT
                        id, ?, card_id, source, source_message_id, email_subject, email_sender,
                        email_date, filename, file_path, status, total_parsed, total_debits, total_credits,
                        statement_due_date, statement_total_due, statement_current_balance, error_message, created_at
                    FROM pending_statements_old
                    """,
                    (owner_id,),
                )
            conn.execute("DROP TABLE pending_statements_old")
            conn.execute("CREATE INDEX IF NOT EXISTS ix_pending_statements_user_id ON pending_statements (user_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS ix_pending_statements_card_id ON pending_statements (card_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS ix_pending_statements_source_msg ON pending_statements (source_message_id)")

        conn.commit()
        conn.execute("PRAGMA foreign_keys=ON")

        # Verify zero data loss
        post_counts = {
            tbl: conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            for tbl in pre_counts
        }
        assert pre_counts == post_counts, f"Row count mismatch! Before={pre_counts}, After={post_counts}"

        return {
            "owner_id": owner_id,
            "owner_email": email_norm,
            "created_owner": created_owner,
            "counts": post_counts,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="Migrate local CardWise SQLite DB to multi-tenant schema")
    parser.add_argument("--db", default=DEFAULT_SQLITE_PATH, help="Path to SQLite DB")
    parser.add_argument("--email", default=DEFAULT_OWNER_EMAIL, help="Owner email address")
    parser.add_argument("--name", default="Account Owner", help="Owner display name")
    parser.add_argument("--password", default="CardWise2026!", help="Initial local password if owner does not exist yet")
    args = parser.parse_args()

    res = migrate_sqlite(args.db, args.email, args.name, args.password)
    print("MIGRATION COMPLETE:", res)


if __name__ == "__main__":
    main()
