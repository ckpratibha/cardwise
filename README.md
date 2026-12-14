# CardVault - Credit Card Management System

**CardVault** is a modern, full-stack personal finance application built to help you track multiple credit cards, import statements in various formats (**CSV**, **Excel**, **PDF**), automatically categorize your expenses using a smart hybrid rule engine, and visualize your financial health with interactive analytics.

---

## 🌟 Key Features

### 1. Multi-Card Portfolio Management
- Add, edit, and track multiple credit cards across various banks (Chase, American Express, Capital One, Citi, Wells Fargo, Apple Card, etc.).
- Realistic visual card components with credit limit, current outstanding balance, available credit, and real-time **utilization percentage** meters.
- Track billing cycle days and payment due dates.

### 2. Multi-Format Statement Import Engine
- **CSV Statements**: Automatic delimiter detection, intelligent header matching (Chase, Amex, Capital One, Citi, Apple Card, or generic CSV).
- **Excel Spreadsheets**: Parses `.xlsx` and `.xls` files directly using `openpyxl`.
- **PDF Statements**: Extracts transaction tables and text lines from standard credit card PDF e-statements using `pdfplumber`.
- **Deduplication Engine**: Uses SHA-256 composite fingerprinting (`card_id + date + amount + description`) to automatically detect and skip duplicate transactions if a statement is re-imported.
- **Interactive Import Preview**: Review parsed transactions, see suggested categories and confidence scores, adjust categories on the fly, and inspect duplicate flags before committing.
- **Statement Import History & Rollback**: View past imports and roll back any import with one click.

### 3. Smart Hybrid Categorization Engine
- **Built-in Merchant Dictionary**: Pre-configured with over 500+ merchants and MCC patterns across 13 major categories:
  - Food & Dining
  - Groceries
  - Shopping & Retail
  - Travel & Lodging
  - Transportation & Gas
  - Bills & Utilities
  - Subscriptions & Tech
  - Entertainment & Leisure
  - Health & Medical
  - Personal Care & Fitness
  - Financial & Fees
  - Payment & Refund
  - Other
- **Custom User Rules**: Define custom matching rules (`contains`, `starts_with`, `exact`, or `regex`) with custom priorities.
- **Auto-Learning ("Remember Merchant")**: Whenever you recategorize a transaction, check "Remember rule" to automatically create a persistent rule for future statement imports.

### 4. Financial Analytics & Dashboards
- **KPI Summary Cards**: Current Balance, Credit Utilization %, Monthly Spend, Month-over-Month change, and Total Payments Made.
- **Spend by Category Donut Chart**: Visual distribution of expenses with category color tags and target monthly budgets.
- **Monthly Trajectory Chart**: 6-to-12-month comparison of spending (debits) vs payments (credits).
- **Card-by-Card Comparison**: Compare balances and utilization side by side.
- **Top 10 Merchants**: Identify top spend merchants and transaction counts.

### 5. Transactions Ledger
- Search by merchant or notes.
- Filter by card, category, transaction type (Debit vs Payment/Refund), and date range.
- Inline category editing.
- Bulk selection & bulk recategorization.
- Export filtered ledger to CSV.

---

## 🚀 Quick Start

### 1. Run the Application
The backend FastAPI server serves both the REST API and the pre-built React frontend:

```powershell
python run.py
```

Open your browser and navigate to:
- **Application UI**: [http://127.0.0.1:8000](http://127.0.0.1:8000)
- **Interactive Swagger API Docs**: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

---

## 📂 Sample Statements Included

Sample statements are provided in `sample_statements/` for testing:
1. `sample_statements/chase_statement_sample.csv` (Chase CSV format)
2. `sample_statements/amex_statement_sample.csv` (American Express CSV format)
3. `sample_statements/capital_one_statement_sample.xlsx` (Capital One Excel format)

In the UI under **Import Statement**, you can also click the quick sample buttons to instantly preview and import sample data.

---

## 🛠️ Architecture & Tech Stack

- **Backend**:
  - Python 3.12 + FastAPI
  - SQLite database with SQLAlchemy ORM
  - `pdfplumber` + `pypdf` for PDF parsing
  - `openpyxl` for Excel parsing
  - `python-dateutil` for flexible date parsing
- **Frontend**:
  - React 19 + Vite
  - Tailwind CSS v4
  - Recharts for responsive financial charts
  - Lucide React for modern iconography
- **Security & Privacy**:
  - 100% local SQLite storage; your statements and credentials never leave your machine.
