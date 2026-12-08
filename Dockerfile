FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MACC_HOST=0.0.0.0 \
    MACC_PORT=8700

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY backend ./backend
COPY scripts ./scripts
COPY integrations ./integrations

RUN pip install --no-cache-dir \
    "fastapi>=0.115" \
    "uvicorn[standard]>=0.32" \
    "pydantic>=2.10" \
    "httpx>=0.28" \
    "websockets>=14" \
    "structlog>=24.4" \
    "sqlalchemy>=2.0"

RUN mkdir -p /app/data

EXPOSE 8700
VOLUME ["/root/.config/macc", "/app/data"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import socket; s=socket.socket(); s.settimeout(3); s.connect(('127.0.0.1', 8700)); s.close()" || exit 1

ENTRYPOINT ["python", "-m", "backend.app.main"]