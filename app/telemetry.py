"""OpenTelemetry tracing and Prometheus metrics for Very Open Router.

Tracing:
  - Per-request spans with routing decisions (mode, provider, model, attempts)
  - Automatic FastAPI instrumentation via opentelemetry-instrumentation-fastapi
  - OTLP export configured via standard env vars (OTEL_EXPORTER_OTLP_ENDPOINT)

Prometheus:
  - Counters: router_requests_total, router_errors_total, router_cache_hits_total
  - Histograms: router_request_duration_seconds, router_provider_latency_seconds
  - Gauges: router_providers_healthy
  - Exposed at /metrics
"""

import logging
import os
from typing import Optional

from prometheus_client import Counter, Gauge, Histogram

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Prometheus metrics
# ---------------------------------------------------------------------------

REQUEST_COUNT = Counter(
    "router_requests_total",
    "Total requests processed",
    ["ingress", "routing_mode", "provider", "model", "status"],
)

ERROR_COUNT = Counter(
    "router_errors_total",
    "Total request errors",
    ["ingress", "provider", "error_type"],
)

CACHE_OPS = Counter(
    "router_cache_operations_total",
    "Cache operations",
    ["operation"],  # hit, miss, bypass
)

REQUEST_DURATION = Histogram(
    "router_request_duration_seconds",
    "End-to-end request latency",
    ["ingress", "routing_mode"],
    buckets=(0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0),
)

PROVIDER_LATENCY = Histogram(
    "router_provider_latency_seconds",
    "Upstream provider latency from health checks",
    ["provider"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

PROVIDERS_HEALTHY = Gauge(
    "router_providers_healthy",
    "Number of healthy providers",
)

RATE_LIMIT_REJECTIONS = Counter(
    "router_rate_limit_rejections_total",
    "Rate limit rejections",
    ["provider"],
)


# ---------------------------------------------------------------------------
# OpenTelemetry tracing setup
# ---------------------------------------------------------------------------

_tracer = None


def _init_otel_tracing(app):
    """Configure OTLP trace export if OTEL_EXPORTER_OTLP_ENDPOINT is set."""
    global _tracer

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

        logger.info(f"OpenTelemetry tracing enabled → {endpoint}")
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
    error: Optional[str] = None,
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
# Metrics recording helpers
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
    REQUEST_COUNT.labels(
        ingress=ingress,
        routing_mode=routing_mode,
        provider=provider,
        model=model,
        status=status,
    ).inc()
    REQUEST_DURATION.labels(ingress=ingress, routing_mode=routing_mode).observe(duration_s)


def record_error(*, ingress: str, provider: str, error_type: str):
    ERROR_COUNT.labels(ingress=ingress, provider=provider, error_type=error_type).inc()


def record_cache_op(operation: str):
    """operation: 'hit', 'miss', or 'bypass'"""
    CACHE_OPS.labels(operation=operation).inc()


def record_provider_health_latency(provider: str, latency_s: float):
    PROVIDER_LATENCY.labels(provider=provider).observe(latency_s)


def set_healthy_providers(count: int):
    PROVIDERS_HEALTHY.set(count)


def record_rate_limit_rejection(provider: str):
    RATE_LIMIT_REJECTIONS.labels(provider=provider).inc()


# ---------------------------------------------------------------------------
# Init (called from main.py lifespan)
# ---------------------------------------------------------------------------


def init_telemetry(app):
    """Initialize OpenTelemetry tracing and mount /metrics."""
    from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
    from starlette.requests import Request as StarletteRequest
    from starlette.responses import Response

    _init_otel_tracing(app)

    @app.get("/metrics", include_in_schema=False)
    async def prometheus_metrics(request: StarletteRequest):
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    logger.info("Prometheus metrics endpoint registered at /metrics")
