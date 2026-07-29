# syntax=docker/dockerfile:1
# Single-service production image: React SPA + FastAPI + fairscape-cli
# Recommended for Render / Railway / Fly.io

# ---------- Frontend build ----------
FROM node:20-alpine AS frontend-build
WORKDIR /frontend
COPY frontend/package.json ./
RUN npm install
COPY frontend/ ./
# Same-origin /api in production (no VITE_API_BASE needed)
RUN npm run build

# ---------- Backend runtime ----------
FROM python:3.12-slim AS runtime

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --shell /bin/bash appuser

# Staged pip install (fairscape-cli + modern pydantic-ai)
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -U pip setuptools wheel \
    && pip install --no-cache-dir fastapi 'uvicorn[standard]' python-dotenv 'openai>=1.40.0,<3.0.0' pandas \
    && pip install --no-cache-dir fairscape-cli \
    && pip install --no-cache-dir -U 'pydantic-ai>=2.0.0' \
    && pip install --no-cache-dir -U fastapi 'uvicorn[standard]' \
    && pip install --no-cache-dir -r /tmp/requirements.txt || true

COPY backend/ /app/
COPY --from=frontend-build /frontend/dist /app/static

RUN mkdir -p /app/workspace \
    && chown -R appuser:appuser /app

ENV APP_ENV=production \
    PYTHONUNBUFFERED=1 \
    FAIRSCAPE_WORKSPACE=/app/workspace \
    STATIC_DIR=/app/static \
    DISABLE_DOCS=true \
    PORT=8000

USER appuser
EXPOSE 8000

# Platforms set $PORT dynamically (Render/Railway)
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/health')"

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
