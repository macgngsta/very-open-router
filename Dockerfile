FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml .
COPY app/ ./app/

RUN mkdir -p /data

ENV DATABASE_PATH=/data/router.sqlite \
    METRICS_DATABASE_PATH=/data/metrics.sqlite \
    LOG_LEVEL=INFO \
    PORT=5001

EXPOSE 5001

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:5001/healthz')"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "5001"]
