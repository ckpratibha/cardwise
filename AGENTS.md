# CardWise — Project Rules, Fixes & Conventions

This file preserves all permanent fixes, UAE bank PDF parsing behaviors, UI preferences, and operational rules for **CardWise** (`c:\Users\HP_Home123\Documents\Creditcardmanagement`). Always preserve these behaviors when modifying the codebase.

## 1. Branding, Currency & UI Preferences
- **App Name**: **CardWise** (renamed from CardVault).
- **Currency**: UAE Dirhams (**`AED`**) everywhere.
- **Card Payment Due Banner (`frontend/src/components/CardDueBanner.jsx`)**:
  - Label the payment due amount strictly as **`Total Payment Due`** (NEVER write "Avoid Interest").
  - `Total Payment Due` (`statement_total_due`) MUST reflect the statement's **Total Amount Due (to avoid finance charges)** — NOT `Total Outstanding` (`statement_current_balance`), which includes unbilled installment principal and belongs on the card's **Balance / Limit** bar.
- **Finance & Charges**:
  - Keep both the dedicated **Finance & Charges** page (`frontend/src/pages/FinanceCharges.jsx`, `frontend/src/utils/financeCharges.js`) AND the clickable **Finance & Charges** KPI card in the top row of `Dashboard.jsx` alongside **Current Balance**.
- **Installment Plans & EMIs**:
  - Keep the dedicated purple **Installment Plans & EMIs** section separate from regular spend across `ImportStatement.jsx`, `Transactions.jsx`, and `Dashboard.jsx`, with `(X/Y)` progress badges via `frontend/src/utils/installments.js`.
- **Analytics & Trends**:
  - Default range is **All Time (Till Date)** with quick presets and custom From/To pickers.
- **Deletion Safety**:
  - Maintain 2-step double confirmation (`DoubleConfirmModal.jsx`) for all transaction deletions and statement rollbacks.
- **Reminders & Google Calendar**:
  - 7-day advance payment due reminders in-app (`frontend/src/utils/reminders.js`) and on Google Calendar for `deepakpr91@gmail.com` using concise event titles (e.g., `"Ajman Payment - AED 1,922.50"`).

## 2. UAE Bank PDF Parser Rules (`backend/app/parsers/pdf_parser.py` & `base.py`)
Never regress any of these bank-specific rules:
- **General**:
  - Day-first date parsing (`dayfirst=True` for `DD/MM/YYYY`, `DD/MM/YY`, `DD/MM`, `DD-Mon-YY`, `DD MON YYYY`).
  - Reject bullet/numbered prefixes (`1-`, `2)`, `1.`) and decimals from being parsed as dates (`base.py`).
  - Support unformatted 4+ digit amounts (`9273.88`, `1131.27`) as well as comma-formatted amounts (`9,273.88`).
  - Support trailing minus credit formats (`6,030.00 -` and `6,030.00-`) and `CR` suffixes (`4,090.00CR`).
  - Keep `"Payment Received"` as a valid credit transaction (do NOT filter it as a summary header).
  - Exclude summary rows (`NEW BALANCE OUTSTANDING`, `PREVIOUS BALANCE OUTSTANDING`, etc.), payment allocation memos (`towards Principle`, `Interest:AED`), and illustrative formulas (`Interest = AED 10,000`).
  - Reattach top-wrapped merchant lines above vertically-centered date rows; strip duplicate original-currency columns and trailing 8+ digit Mashreq reference numbers.
- **HSBC UAE (`Live+`)**:
  - Decode `(cid:N)` font glyphs (`decode_cid_text`) across text and tables.
  - Handle multi-line split **CIP** installment rows (`CIP <id> <amt>` above `DD-Mon-YY DD-Mon-YY` above `Nth OF M INSTALLMENT`), international **DCC fee** continuation lines (`STND PROC. FEE FOR DCC TRNX`), standalone `"-"` VAT dash lines, alphanumeric payment reference codes (`T747783583`), and Page 1 multi-line wrapped summary boxes (`Payment Due Date`, `Total Amount payable for this statement`, `Minimum Payment Due`, `Total Outstanding on Statement Date`).
- **ADCB (`Touchpoints` & `Essential`)**:
  - Parse ADCB's vector-labeled Page 1 summary stack right before `PREVIOUS BALANCE OUTSTANDING`:
    - 5-number reconciliation block (`prev - payments + purchases + fees_and_finance == new_balance`) extracts `Fees and Finance Charges (+)` and `Total Outstanding` (`current_balance`).
    - Top header block extracts `Payment Due Date` (2nd date), `Minimum Payment Due` (`top_amts[nb_idx - 2]`), and **`Total Amount Due (to avoid any Finance Charges)`** (`top_amts[nb_idx - 1]`).
  - Extract undated ADCB installment schedule lines (`CREDIT CARD LOAN (XX/YY) <amt>`, `PERSONAL PAYMENT PLAN <merchant>(XX/YY) <amt>`, `BALANCE TRANSFER ... (XX/YY) <amt>`) plus `PENDING INSTALLMENTS - ZZ`, dated to the statement billing date (`NEW BALANCE OUTSTANDING` date).
  - Auto-reconcile unitemized statement finance charges: if ADCB's summary `Fees and Finance Charges (+)` exceeds itemized finance/fee ledger rows by `>= 0.05`, emit `Finance Charges / Interest (Statement Summary)` for the exact difference so CardWise matches the statement summary box to the fils.
- **Standard Chartered (`SimplyCash`)**:
  - Stop parsing immediately upon hitting `- End of Statement -` so back-page T&C disclosures and interest examples are never scanned.
  - Parse 3-token dates (`DD MON YYYY`, e.g., `30 OCT 2026`) cleanly without leaking the year into the merchant description.
- **Mashreq**:
  - Extract **Deal Summary** `EPP` installment rows (`EPP Easy Payment Plan (X/Y) - Booked ... (Exp ...)`).
- **FAB / Ajman / Emirates Islamic**:
  - Extract bordered summary tables (`extract_summary_from_tables`) before text-line fallback.
  - Always exclude consecutive same-date, equal-amount opposite-direction (`Cr` + `Dr` or `Dr` + `Cr`) zero-net contra pairs such as Ajman Bank's `SPECIAL DEPOSIT ACCOUNT PROFIT AND BONUS <amt> Cr` immediately followed by `MURABAHA FINANCE PAYMENT DUE <amt> Dr` (`filter_offsetting_contra_pairs` / `is_offsetting_contra_pair` in `base.py`, applied at parse time in PDF/CSV/Excel parsers and retroactively in `FinancialAggregationService`, `InsightsEngine`, and `/api/transactions`, while preserving EMI/EPP conversion credits and legitimate card repayments).

## 3. Categorization & Installments (`backend/app/categorization/engine.py`, `frontend/src/utils/installments.js`)
- Keep **Installments** regex synced between backend and frontend:
  - Matches `INSTALLMENT(S)`, `INSTALMENT(S)`, `EMI`, `EPP`, `FLEXIPAY`, `EASY PAYMENT PLAN`, `PERSONAL PAYMENT PLAN`, `CREDIT CARD LOAN`, `BALANCE TRANSFER`, `SMART PAY`, `QUICK CASH`, `LOAN ON CARD/PHONE`, `QC/BT/LOC <N>M`, `<N>M @ <rate>%`.
  - Excludes `EMIRATES` (word boundaries) and `Inward/Outward IPP` transfers.
- Keep **Fuel** (`ENOC`, `EPPCO`, `ADNOC`, `EMARAT`), **Financial & Fees** (`CREDIT SHIELD`, `VAT ON `, `FINANCE CHARGE`, `INTEREST`, `PROCESSING FEE`, etc.), **Food & Dining**, **Health & Medical**, **Personal Care & Fitness**, and **Payment & Refund** rules intact.

## 4. Gmail Auto-Sync, Passwords & Pending Review Queue
- **Review Queue First**: Never auto-commit emailed statements directly into `transactions` — always stage them into `pending_statements` (`backend/scripts/sync_gmail_statements.py`) so the user reviews & commits in 1 click inside CardWise.
- **Gmail Read-Only Only**: Never send, modify, or delete emails. Use bare `gmail readonly ...` inside the sandbox (never resolve to uppercase `gmail.EXE` via `shutil.which` on Windows).
- **PDF Passwords & Shredding**: Auto-save per-card PDF passwords encrypted at rest (`enc:v1:` Fernet via `backend/app/security.py`, key in `backend/.cardwise_secret.key` or `CARDWISE_SECRET_KEY` env var); never store or print plaintext passwords. Shred staged PDFs (`shred_file`) immediately on commit or dismiss. On non-401 errors after submitting the password modal in `ImportStatement.jsx`, always close the password modal so the error banner is clearly visible.
- **Card Auto-Matching (`backend/app/routers/statements.py`)**: Includes `bankfab`, `ajmanbank`, `emiratesislamic`, `mashreq`, `hsbc`, `adcb`, `enbd`, `dib`, `cbd`, `rakbank`, and `standard chartered` (`sc.com`, `simplycash`).
- **Scheduled Sync**: `Weekly CardWise Gmail Statement Sync` (`weekly-cardwise-gmail-sync`) runs every Monday at 9:00 AM `Asia/Dubai` time via `python backend/scripts/sync_gmail_statements.py --days 14 --skip-already-imported`.

## 5. Multi-Tenant SaaS Architecture (Phase 1)
- **Authentication & Sessions**: All `/api/*` routes (except `/api/health`, `/api/auth/register`, `/api/auth/login`, `/api/auth/logout`) MUST require `current_user: User = Depends(get_current_user)` (`backend/app/auth.py`). Sessions use `httpOnly` HS256 JWT cookies (`cardwise_session`) + PBKDF2-HMAC-SHA256 (310,000 iterations) password hashing + auth rate limiting.
- **Strict Tenant Isolation**: Every query & mutation on `CreditCard`, `Transaction`, `StatementImport`, `PendingStatement`, `CategoryRule`, and `UserCategoryBudget` MUST filter by `user_id == current_user.id`. `Category.user_id IS NULL` represents shared system categories; per-user budgets live in `UserCategoryBudget`. Never leak `statement_password` in `CardResponse` or `/api/account/export`.
- **Dual-Mode Database**: `backend/app/config.py` reads `DATABASE_URL` (defaulting to local `backend/creditcard.db` SQLite, normalizing `postgres://` / `postgresql://` to `postgresql+psycopg://` for PostgreSQL + Alembic in `backend/alembic/`).
- **Account Privacy Controls**: Keep `GET /api/account/export` (JSON backup excluding secrets) and password-confirmed `DELETE /api/account` (hard-deletes all user rows + shreds staged PDFs).
- **Security Test Suite**: Keep `python -m unittest discover -s backend/tests -v` passing after any backend change.

## 6. SaaS Email Auto-Forwarding & Calendar Feed (Phase 2)
- **Inbound Webhook (`backend/app/routers/inbound.py`)**: `POST /api/inbound/email` supports Postmark JSON, Cloudflare Email Workers JSON, and Mailgun/SendGrid multipart payloads, gated by `INBOUND_WEBHOOK_SECRET` (`X-CardWise-Webhook-Secret`), routes via `u-<forwarding_token>@<INBOUND_EMAIL_DOMAIN>` strictly to that user's Pending Review Queue (`source="email_forward"`), validates PDF magic bytes (`%PDF-`) and 15 MB size limit, and filters non-card attachments (loans, tax invoices, VAT, insurance).
- **User Controls & Testing**: Keep `GET /api/inbound/status`, `POST /api/inbound/rotate-address`, `POST /api/inbound/test-forward`, and `frontend/src/components/EmailForwardingCard.jsx` in `ImportStatement.jsx`.
- **Private Calendar Feed**: `GET /api/calendar/{cal_token}.ics` serves RFC 5545 7-day payment reminders per user with zero Google Calendar OAuth; rotating the forwarding address also rotates the calendar feed URL.
- **Native Manual Email Sync (`backend/app/routers/email_sync.py`, `frontend/src/components/EmailIngestionCard.jsx`)**: Unified tabbed card combining **Auto-Forward** (default) and optional **Manual Inbox Sync** (Gmail App Password, Outlook, iCloud, Yahoo, or custom IMAP over SSL/TLS `readonly=True` + `BODY.PEEK`), with `imap_password_enc` Fernet-encrypted (`enc:v1:`) and never returned in API/export responses.

## 7. UAE Bank Parser Expansion & Hardening (Phase 3)
- **11 UAE Banks Supported**: `ADCB`, `HSBC UAE`, `FAB`, `Emirates Islamic`, `Standard Chartered`, `Mashreq`, `Ajman Bank`, `Emirates NBD (ENBD)`, `Dubai Islamic Bank (DIB)`, `Commercial Bank of Dubai (CBD)`, and `RAKBANK`, with automatic `detected_bank` identification (`detect_uae_bank` in `pdf_parser.py`), Islamic finance charge detection (`MURABAHA PROFIT`, `TAKAFUL`, `MONTHLY SERVICE FEE`), expanded installment detection (`SMART CASH`, `CASH ON CALL`, `CBD EASY PAY`, `SALAM FINANCE`, `0% IPP`), and `School Fees` system category.
- **Report Parsing Issue (`backend/app/routers/issues.py`, `frontend/src/components/ReportParsingIssueModal.jsx`)**: `POST /api/issues/parsing` and `GET /api/issues/parsing` are tenant-scoped and automatically redact card numbers, IBANs, and emails server-side (`redact_pii`) before storing.
- **Automated Regression Suite (`backend/tests/`)**: Keep all 19 tests across `test_multitenant_phase1.py`, `test_phase2_inbound.py`, `test_email_sync.py`, `test_uae_bank_parsers.py`, `test_phase4_billing.py`, `test_custom_categories_and_reminders.py`, and `test_password_reset.py` passing via `python -m unittest discover -s backend/tests -v`.

## 8. SaaS Billing, UAE PDPL Legal & Cloud Packaging (Phase 4)
- **Plans & Stripe Billing (`backend/app/routers/billing.py`, `frontend/src/components/PricingModal.jsx`)**:
  - Public `GET /api/billing/plans` (AED catalog: Free AED 0 / 5 cards vs. CardWise Pro AED 15/mo or AED 100/yr), authenticated `GET /api/billing/status`, `POST /api/billing/checkout`, `POST /api/billing/portal` (via `httpx`, no extra Stripe SDK required), and `POST /api/billing/webhook` (RFC-compliant HMAC-SHA256 `Stripe-Signature` verification).
  - `check_card_limit` enforces the 5-card Free limit (`402 Payment Required`) when `BILLING_ENFORCE_LIMITS=true` (true in production, false in dev); `App.jsx` automatically opens `PricingModal` on card-limit errors.
- **UAE PDPL Legal Pages (`frontend/src/components/LegalModal.jsx`)**: Accessible from `AuthPage.jsx` and `Sidebar.jsx` with UAE PDPL Privacy Policy, Zero-PDF Storage Security Guarantee, and Terms of Service.
- **Cloud Launch Kit**: Multi-stage `Dockerfile` (Node 20 + Python 3.12-slim non-root), `.dockerignore`, `.env.example`, `render.yaml`, `railway.toml`, `infra/cloudflare-email-worker.js`, and `DEPLOYMENT.md`.
- **Pre-Launch Polish**:
  - Public marketing landing page (`frontend/src/pages/LandingPage.jsx`) shown to signed-out visitors with deep-link support for `/?reset_token=...`.
  - Secure single-use Forgot/Reset Password flow (`POST /api/auth/forgot-password`, `POST /api/auth/reset-password`, SHA-256 hashed `PasswordResetToken`, Resend/SMTP/dev mailer in `backend/app/mailer.py`).
  - Custom user categories (`AddCategoryModal.jsx` wired into `RulesSettings.jsx`, `Transactions.jsx`, and `ImportStatement.jsx`) and customizable per-user reminder lead days (`User.reminder_days_before`, `PUT /api/auth/preferences`, synced to Navbar bell, Dashboard banner, and `.ics` feed).

## 9. Public Free Tools — Converter, Expense Analyser & UAE Salary Calculator
- **Free Tools Hub (`/free-tools`)**: `frontend/src/pages/FreeToolsHub.jsx`, central registry in `frontend/src/data/freeTools.js`, shared layout in `frontend/src/components/FreeToolsLayout.jsx`.
- **PDF Bank Statement to Excel Converter (`/bank-statement-to-excel`)**: `frontend/src/pages/BankStatementConverter.jsx`, `backend/app/services/statement_converter.py`, `backend/app/services/excel_exporter.py`, `backend/app/routers/converter.py`.
- **Bank Statement Expense Analyser (`/bank-statement-analyser`)**: `frontend/src/pages/BankStatementAnalyser.jsx`, `frontend/src/components/ShareSpendingSummaryModal.jsx`, `backend/app/services/statement_analyser.py`, `backend/app/services/pdf_report_exporter.py`, `backend/app/routers/analyser.py`.
  - Supports PDF (incl. password-protected), Excel (`.xlsx`), and CSV statements without login, plus zero-reupload cross-tool handoff (`POST /api/tools/analyser/from-converter`) sharing the `httpOnly` `SameSite=Strict` `cw_conv_sid` cookie under `/api/tools`.
  - Maintains exact decimal-safe parity with `FinancialAggregationService` across Dashboard, Transactions, Analytics, and Savings & Insights; separates Verified Income, Eligible Expenses, Transfers, Net Purchases, Instalments, Interest & Bank Charges, Card Repayments, and Refunds; never reads any customer's private `CategoryRule` rows.
- **UAE Salary & Savings Calculator (`/uae-salary-savings-calculator`)**: `frontend/src/pages/UaeSalarySavingsCalculator.jsx`, `frontend/src/utils/salaryCalculator.js`, `frontend/src/components/ShareBudgetSummaryModal.jsx`, `backend/app/services/salary_budget_exporter.py`, `backend/app/routers/salary_calculator.py`.
  - Runs 100% locally in the browser using integer-fils decimal-safe arithmetic (Quick & Detailed synchronized modes, What-If Simulator, Savings Goals, Emergency Fund, UAE Rent Cheque Planner, optional 50/30/20 comparison, live cached AED FX proxy with manual fallback, printable A4 PDF Budget Report, 5-sheet live-formula Excel Budget Planner, privacy-safe PNG Share Summary, and explicit-consent account budget save).
- **Automated Test Suite**: Keep `frontend/tests/salaryCalculator.test.mjs` (`node --test`) and `backend/tests/test_pdf_statement_converter.py`, `test_expense_analyser_tool.py`, `test_salary_savings_calculator.py` passing (all 83 backend tests via `python -m unittest discover -s backend/tests -v`).

## 10. Runtime Notes (Windows)
- FastAPI serves the built React app statically from `frontend/dist` at `http://127.0.0.1:8000` (`python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000`, run outside sandbox so the user's browser can reach it).
- After any frontend edit, run `npm --prefix frontend run build` before testing.
