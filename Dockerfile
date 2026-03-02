FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-editable

COPY app/ ./app/

RUN mkdir -p /data

ENV DATABASE_PATH=/data/router.sqlite \
    METRICS_DATABASE_PATH=/data/metrics.sqlite \
    LOG_LEVEL=INFO \
    PORT=6001

EXPOSE 6001

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:6001/healthz')"]

CMD ["uv", "run", "--no-dev", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "6001"]
