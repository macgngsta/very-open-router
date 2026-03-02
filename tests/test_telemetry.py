"""Unit tests for telemetry module (Prometheus metrics + OTel helpers)."""

from app.telemetry import (
    CACHE_OPS,
    ERROR_COUNT,
    PROVIDERS_HEALTHY,
    REQUEST_COUNT,
    record_cache_op,
    record_error,
    record_request,
    set_healthy_providers,
)


class TestPrometheusMetrics:
    def test_record_request_increments_counter(self):
        before = REQUEST_COUNT.labels(
            ingress="openai_chat",
            routing_mode="passthrough",
            provider="openai",
            model="gpt-4o",
            status="success",
        )._value.get()

        record_request(
            ingress="openai_chat",
            routing_mode="passthrough",
            provider="openai",
            model="gpt-4o",
            status="success",
            duration_s=0.5,
        )

        after = REQUEST_COUNT.labels(
            ingress="openai_chat",
            routing_mode="passthrough",
            provider="openai",
            model="gpt-4o",
            status="success",
        )._value.get()

        assert after == before + 1

    def test_record_error_increments_counter(self):
        before = ERROR_COUNT.labels(
            ingress="openai_chat", provider="openai", error_type="provider_error"
        )._value.get()

        record_error(ingress="openai_chat", provider="openai", error_type="provider_error")

        after = ERROR_COUNT.labels(
            ingress="openai_chat", provider="openai", error_type="provider_error"
        )._value.get()

        assert after == before + 1

    def test_record_cache_op(self):
        before_hit = CACHE_OPS.labels(operation="hit")._value.get()
        before_miss = CACHE_OPS.labels(operation="miss")._value.get()

        record_cache_op("hit")
        record_cache_op("miss")
        record_cache_op("miss")

        assert CACHE_OPS.labels(operation="hit")._value.get() == before_hit + 1
        assert CACHE_OPS.labels(operation="miss")._value.get() == before_miss + 2

    def test_set_healthy_providers(self):
        set_healthy_providers(5)
        assert PROVIDERS_HEALTHY._value.get() == 5
        set_healthy_providers(3)
        assert PROVIDERS_HEALTHY._value.get() == 3


class TestOtelHelpers:
    def test_start_routing_span_returns_none_when_no_tracer(self):
        from app.telemetry import start_routing_span

        span, token = start_routing_span("req-1", "passthrough", "gpt-4o", "openai_chat")
        assert span is None
        assert token is None

    def test_finish_routing_span_noop_with_none(self):
        from app.telemetry import finish_routing_span

        # Should not raise
        finish_routing_span(None, None, provider_id="test", status="ok")
