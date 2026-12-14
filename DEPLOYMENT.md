# CardWise SaaS — Production Cloud Deployment Guide

CardWise is packaged as a single, hardened multi-stage Docker container (React/Vite frontend + FastAPI backend) that connects to managed PostgreSQL, receives auto-forwarded UAE bank PDFs via Cloudflare Email Workers ($0/mo), and accepts UAE AED subscriptions via Stripe.

---

## Architecture Overview

| Layer | Recommended Service | Purpose |
| :--- | :--- | :--- |
| **App Hosting (HTTPS)** | **Railway** or **Render** | Runs `Dockerfile` with automatic TLS and `/api/health` checks |
| **Database** | **Neon** or **Supabase** (UAE / ME-Central-1 Postgres) | Strict multi-tenant PostgreSQL storage (`DATABASE_URL`) |
| **Inbound Email ($0/mo)** | **Cloudflare Email Routing + Worker** | Routes `u-<token>@import.cardwise.ae` PDFs to `POST /api/inbound/email` |
| **Payments (AED)** | **Stripe Checkout + Billing Portal** | Free (5 cards) vs. CardWise Pro (AED 15/mo or AED 100/yr) |

---

## Step 1: Generate Production Secrets

Run these two Python one-liners locally to generate your production keys:

```bash
# 1. JWT Session Signing Key
python -c "import secrets; print(secrets.token_urlsafe(48))"

# 2. Fernet AES-128 Encryption Key (for card PDF passwords & optional IMAP passwords)
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# 3. Inbound Email Webhook Secret
python -c "import secrets; print(secrets.token_hex(32))"
```

> **Important:** Back up `CARDWISE_SECRET_KEY` securely in your password manager. Losing it means saved encrypted PDF/IMAP passwords cannot be decrypted.

---

## Step 2: Provision Managed PostgreSQL (UAE / Middle East Region)

1. Create a PostgreSQL database on **Neon**, **Supabase**, or **Render Postgres** (choose `me-central-1` / UAE region when available for UAE PDPL data residency).
2. Copy the connection string (e.g., `postgresql://user:pass@host/cardwise?sslmode=require`).
3. CardWise automatically converts `postgres://` and `postgresql://` to `postgresql+psycopg://` at startup and creates/migrates tables cleanly.

---

## Step 3: Deploy CardWise App (Render or Railway)

### Option A — Deploy on Render (1-Click Blueprint)
1. Push this repository to GitHub/GitLab.
2. Open [Render Blueprints](https://dashboard.render.com/blueprints) and connect your repo (`render.yaml` is auto-detected).
3. Fill in the prompted environment variables (`CARDWISE_SECRET_KEY`, `APP_BASE_URL`, `CORS_ORIGINS`, and Stripe keys when ready).
4. Once live, verify `https://your-domain.com/api/health` returns `{"status":"healthy","service":"cardwise-api","env":"production"}`.

### Option B — Deploy on Railway
1. Create a new Railway project from your GitHub repo (`railway.toml` + `Dockerfile` are auto-detected).
2. Add a Railway PostgreSQL plugin (or paste an external Neon `DATABASE_URL`).
3. Set all environment variables listed in [`.env.example`](./.env.example).
4. Attach your custom domain (e.g. `app.cardwise.ae`) and set `APP_BASE_URL=https://app.cardwise.ae` and `CORS_ORIGINS=https://app.cardwise.ae`.

---

## Step 4: Set Up Auto-Forwarding Email Domain ($0/mo via Cloudflare)

1. Add your domain (e.g., `import.cardwise.ae`) to **Cloudflare** and enable **Email Routing**.
2. Create a small Worker directory locally:
   ```bash
   mkdir cardwise-email-worker && cd cardwise-email-worker
   npm init -y
   npm install postal-mime
   cp ../infra/cloudflare-email-worker.js ./src/index.js
   ```
3. Create `wrangler.toml`:
   ```toml
   name = "cardwise-email-worker"
   main = "src/index.js"
   compatibility_date = "2026-01-01"
   ```
4. Set Worker secrets and deploy:
   ```bash
   npx wrangler secret put CARDWISE_WEBHOOK_URL     # https://app.cardwise.ae/api/inbound/email
   npx wrangler secret put CARDWISE_WEBHOOK_SECRET  # Must match INBOUND_WEBHOOK_SECRET on backend
   npx wrangler deploy
   ```
5. In Cloudflare Dashboard -> **Email Routing** -> **Routing Rules** -> **Catch-all address**, set Action = **Send to a Worker** -> `cardwise-email-worker`.
6. Users can now auto-forward UAE bank e-statements directly to their unique `u-<token>@import.cardwise.ae` address shown inside **Import Statement**.

---

## Step 5: Configure Stripe Billing (UAE AED Subscriptions)

1. In [Stripe Dashboard](https://dashboard.stripe.com/), create a Product named **CardWise Pro** with two recurring **AED** prices:
   - **Monthly:** `AED 15.00 / month` -> copy `price_...` into `STRIPE_PRICE_ID_MONTHLY`
   - **Yearly:** `AED 100.00 / year` -> copy `price_...` into `STRIPE_PRICE_ID_YEARLY`
2. Enable the **Stripe Customer Billing Portal** in Stripe Settings so Pro subscribers can manage cards, invoices, and cancellations self-serve.
3. Add a Webhook Endpoint in Stripe Developers -> Webhooks:
   - **Endpoint URL:** `https://app.cardwise.ae/api/billing/webhook`
   - **Events to listen for:**
     - `checkout.session.completed`
     - `customer.subscription.updated`
     - `customer.subscription.deleted`
4. Copy the Signing Secret (`whsec_...`) into `STRIPE_WEBHOOK_SECRET` and your Secret Key (`sk_live_...`) into `STRIPE_SECRET_KEY`.

---

## Step 6: Pre-Launch Security & Compliance Verification

- [ ] `APP_ENV=production` and `COOKIE_SECURE=true` verified over HTTPS
- [ ] `BILLING_ENFORCE_LIMITS=true` verified (Free tier capped at 5 cards, Pro unlimited)
- [ ] Run automated regression suite locally before every release:
  ```bash
  python -m unittest discover -s backend/tests -v
  ```
- [ ] Confirm `/api/account/export` excludes encrypted secrets and `DELETE /api/account` shreds staged PDFs and hard-deletes all tenant data (UAE PDPL compliance).
