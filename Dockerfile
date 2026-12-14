# =============================================================================
# CardWise Multi-Stage Production Dockerfile
# Builds React/Vite frontend and serves it via FastAPI + Uvicorn (Python 3.12)
# =============================================================================

# Stage 1: Build Frontend
FROM node:20-slim AS frontend-builder
WORKDIR /build/frontend

COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./
RUN npm run build

# Stage 2: Python Backend Runtime
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_ENV=production \
    PORT=8000

WORKDIR /app

# Install minimal system dependencies for psycopg/cryptography wheels & healthcheck
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --upgrade pip && pip install -r ./backend/requirements.txt

COPY backend/ ./backend/
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist

# Create non-root runtime user and writable temp staging directory (PDFs are shredded after commit)
RUN addgroup --system cardwise && adduser --system --ingroup cardwise cardwise \
    && mkdir -p /app/backend/pending_uploads \
    && chown -R cardwise:cardwise /app/backend/pending_uploads

USER cardwise

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/api/health', timeout=4)"

CMD ["sh", "-c", "uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
