"""Telemetry for Very Open Router.

Architecture:
  Internal metrics (always on):
    Every record_*() call increments a counter in the metrics_counters SQLite
    table.  Metric names and label keys follow Prometheus naming conventions
    so switching to an external stack later requires zero schema changes.

  Prometheus (opt-in via PROMETHEUS_ENABLED=true):
    Registers prometheus_client counters/histograms/gauges and mounts /metrics.
    Only imported when enabled.

  OpenTelemetry (opt-in via OTEL_EXPORTER_OTLP_ENDPOINT):
    OTLP trace export with per-request spans.  Only imported when endpoint set.
"""

import json
import logging
import os
import time

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Feature flags (resolved once at import time from env / settings)
# ---------------------------------------------------------------------------

_prometheus_enabled: bool = False
_otel_enabled: bool = False
_tracer = None

# Prometheus objects (populated only when enabled)
_prom_request_count = None
_prom_error_count = None
_prom_cache_ops = None
_prom_request_duration = None
_prom_provider_latency = None
_prom_providers_healthy = None
_prom_rate_limit_rejections = None


# ---------------------------------------------------------------------------
# Internal metrics — always-on SQLite counters
# ---------------------------------------------------------------------------


def _increment_counter(name: str, labels: dict, delta: float = 1.0):
    """Increment a named counter in metrics_counters (fire-and-forget)."""
    import asyncio

    try:
        loop = asyncio.get_running_loop()
        loop.create_task(_async_increment(name, labels, delta))
    except RuntimeError:
        pass  # No event loop — skip (e.g. during tests outside async context)


async def _async_increment(name: str, labels: dict, delta: float):
    from app.db import get_db_connection, get_metrics_db_path

    labels_json = json.dumps(labels, sort_keys=True, separators=(",", ":"))
    now = int(time.time() * 1000)
    try:
        async with get_db_connection(get_metrics_db_path()) as db:
            await db.execute(
                """
                INSERT INTO metrics_counters (name, labels_json, value, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(name, labels_json) DO UPDATE SET
                    value = value + excluded.value,
                    updated_at = excluded.updated_at
                """,
                (name, labels_json, delta, now),
            )
            await db.commit()
    except Exception as e:
        logger.debug(f"metrics_counters write failed: {e}")


async def get_internal_metrics() -> list[dict]:
    """Return all internal counters as a list of dicts (admin API)."""
    from app.db import get_db_connection, get_metrics_db_path

    try:
        async with get_db_connection(get_metrics_db_path()) as db:
            cursor = await db.execute(
                "SELECT name, labels_json, value, updated_at FROM metrics_counters ORDER BY name, labels_json"
            )
            rows = await cursor.fetchall()
            return [
                {
                    "name": r[0],
                    "labels": json.loads(r[1]),
                    "value": r[2],
                    "updated_at": r[3],
                }
                for r in rows
            ]
    except Exception as e:
        logger.error(f"Failed to read internal metrics: {e}")
        return []


# ---------------------------------------------------------------------------
# Prometheus helpers (no-op when disabled)
# ---------------------------------------------------------------------------


def _init_prometheus(app):
    """Create Prometheus collectors and mount /metrics."""
    global _prometheus_enabled
    global _prom_request_count, _prom_error_count, _prom_cache_ops
    global _prom_request_duration, _prom_provider_latency
    global _prom_providers_healthy, _prom_rate_limit_rejections

    try:
        from prometheus_client import Counter, Gauge, Histogram

        _prom_request_count = Counter(
            "router_requests_total",
            "Total requests processed",
            ["ingress", "routing_mode", "provider", "model", "status"],
        )
        _prom_error_count = Counter(
            "router_errors_total",
            "Total request errors",
            ["ingress", "provider", "error_type"],
        )
        _prom_cache_ops = Counter(
            "router_cache_operations_total",
            "Cache operations",
            ["operation"],
        )
        _prom_request_duration = Histogram(
            "router_request_duration_seconds",
            "End-to-end request latency",
            ["ingress", "routing_mode"],
            buckets=(0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0),
        )
        _prom_provider_latency = Histogram(
            "router_provider_latency_seconds",
            "Upstream provider latency from health checks",
            ["provider"],
            buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
        )
        _prom_providers_healthy = Gauge(
            "router_providers_healthy",
            "Number of healthy providers",
        )
        _prom_rate_limit_rejections = Counter(
            "router_rate_limit_rejections_total",
            "Rate limit rejections",
            ["provider"],
        )

        from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
        from starlette.requests import Request as StarletteRequest
        from starlette.responses import Response

        @app.get("/metrics", include_in_schema=False)
        async def prometheus_metrics(request: StarletteRequest):
            return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

        _prometheus_enabled = True
        logger.info("Prometheus metrics enabled at /metrics")

    except ImportError:
        logger.warning("prometheus_client not installed — Prometheus metrics disabled")
    except Exception as e:
        logger.warning(f"Failed to initialize Prometheus: {e}")


# ---------------------------------------------------------------------------
# OpenTelemetry tracing setup
# ---------------------------------------------------------------------------


def _init_otel_tracing(app):
    """Configure OTLP trace export if OTEL_EXPORTER_OTLP_ENDPOINT is set."""
    global _tracer, _otel_enabled

    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not endpoint:
        logger.info("OTEL_EXPORTER_OTLP_ENDPOINT not set — tracing disabled")
        return

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        service_name = os.environ.get("OTEL_SERVICE_NAME", "very-open-router")
        resource = Resource.create({"service.name": service_name})
        provider = TracerProvider(resource=resource)
        exporter = OTLPSpanExporter(endpoint=endpoint, insecure=True)
        provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)

        FastAPIInstrumentor.instrument_app(app)
        _tracer = trace.get_tracer("very-open-router")
        _otel_enabled = True

        logger.info(f"OpenTelemetry tracing enabled → {endpoint}")
    except ImportError:
        logger.warning("opentelemetry packages not installed — OTel tracing disabled")
    except Exception as e:
        logger.warning(f"Failed to initialize OpenTelemetry tracing: {e}")


def get_tracer():
    return _tracer


# ---------------------------------------------------------------------------
# Span helpers (no-op safe when tracing is off)
# ---------------------------------------------------------------------------


def start_routing_span(
    request_id: str,
    routing_mode: str,
    model: str,
    ingress: str,
):
    """Start a span for a routing request.  Returns (span, token) or (None, None)."""
    tracer = get_tracer()
    if tracer is None:
        return None, None

    from opentelemetry import context, trace

    span = tracer.start_span(
        "llm.route",
        attributes={
            "router.request_id": request_id,
            "router.routing_mode": str(routing_mode),
            "router.model": model,
            "router.ingress": ingress,
        },
    )
    token = context.attach(trace.set_span_in_context(span))
    return span, token


def finish_routing_span(
    span,
    token,
    *,
    provider_id: str = "",
    model_id: str = "",
    attempt_count: int = 0,
    latency_ms: float = 0,
    status: str = "ok",
    error: str | None = None,
):
    if span is None:
        return
    from opentelemetry import context, trace

    span.set_attribute("router.provider", provider_id)
    span.set_attribute("router.provider_model", model_id)
    span.set_attribute("router.attempt_count", attempt_count)
    span.set_attribute("router.latency_ms", latency_ms)
    span.set_attribute("router.status", status)
    if error:
        span.set_attribute("router.error", error)
        span.set_status(trace.StatusCode.ERROR, error)

    span.end()
    context.detach(token)


# ---------------------------------------------------------------------------
# Metrics recording helpers — always write internal, optionally Prometheus
# ---------------------------------------------------------------------------


def record_request(
    *,
    ingress: str,
    routing_mode: str,
    provider: str,
    model: str,
    status: str,
    duration_s: float,
):
    labels = {
        "ingress": ingress,
        "routing_mode": routing_mode,
        "provider": provider,
        "model": model,
        "status": status,
    }
    _increment_counter("router_requests_total", labels)

    if _prometheus_enabled and _prom_request_count is not None:
        _prom_request_count.labels(**labels).inc()
        if _prom_request_duration is not None:
            _prom_request_duration.labels(ingress=ingress, routing_mode=routing_mode).observe(
                duration_s
            )


def record_error(*, ingress: str, provider: str, error_type: str):
    labels = {"ingress": ingress, "provider": provider, "error_type": error_type}
    _increment_counter("router_errors_total", labels)

    if _prometheus_enabled and _prom_error_count is not None:
        _prom_error_count.labels(**labels).inc()


def record_cache_op(operation: str):
    """operation: 'hit', 'miss', or 'bypass'"""
    _increment_counter("router_cache_operations_total", {"operation": operation})

    if _prometheus_enabled and _prom_cache_ops is not None:
        _prom_cache_ops.labels(operation=operation).inc()


def record_provider_health_latency(provider: str, latency_s: float):
    if _prometheus_enabled and _prom_provider_latency is not None:
        _prom_provider_latency.labels(provider=provider).observe(latency_s)


def set_healthy_providers(count: int):
    if _prometheus_enabled and _prom_providers_healthy is not None:
        _prom_providers_healthy.set(count)


def record_rate_limit_rejection(provider: str):
    _increment_counter("router_rate_limit_rejections_total", {"provider": provider})

    if _prometheus_enabled and _prom_rate_limit_rejections is not None:
        _prom_rate_limit_rejections.labels(provider=provider).inc()


# ---------------------------------------------------------------------------
# Init (called from main.py lifespan)
# ---------------------------------------------------------------------------


def init_telemetry(app):
    """Initialize telemetry subsystems based on configuration."""
    from app.config import settings

    # Always log internal metrics to SQLite (no init needed — writes on demand)
    logger.info("Internal metrics → metrics_counters table (always on)")

    # Prometheus: opt-in
    if settings.prometheus_enabled:
        _init_prometheus(app)
    else:
        logger.info("Prometheus disabled (set PROMETHEUS_ENABLED=true to enable)")

    # OTel tracing: opt-in via endpoint env var
    _init_otel_tracing(app)
