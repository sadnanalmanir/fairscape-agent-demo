FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

# Staged install avoids long dependency resolution hangs between
# fastapi pins and fairscape-cli's pydantic-ai tree.
RUN pip install --no-cache-dir -U pip setuptools wheel \
    && pip install --no-cache-dir fastapi 'uvicorn[standard]' python-dotenv 'openai>=1.40.0,<3.0.0' pandas \
    && pip install --no-cache-dir fairscape-cli \
    && pip install --no-cache-dir -U 'pydantic-ai>=2.0.0' \
    && pip install --no-cache-dir -U fastapi 'uvicorn[standard]'

COPY . .

RUN mkdir -p /app/workspace

ENV FAIRSCAPE_WORKSPACE=/app/workspace
ENV PYTHONUNBUFFERED=1
ENV PORT=8000

EXPOSE 8000

# Honor $PORT for cloud platforms even in the backend-only image
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
