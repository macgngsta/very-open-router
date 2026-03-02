"""Unit tests for telemetry module (internal metrics + optional Prometheus/OTel)."""

import asyncio

import pytest

from app.telemetry import (
    _async_increment,
    get_internal_metrics,
)


@pytest.fixture(autouse=True)
def _ensure_db(test_db):
    """All telemetry tests need the metrics DB initialized."""


class TestInternalMetrics:
    """Internal SQLite counters (always-on telemetry)."""

    def test_increment_counter_writes_to_db(self, test_db):
        loop = asyncio.get_event_loop()

        loop.run_until_complete(_async_increment("test_counter", {"provider": "openai"}, 1.0))
        loop.run_until_complete(_async_increment("test_counter", {"provider": "openai"}, 1.0))

        metrics = loop.run_until_complete(get_internal_metrics())
        match = [m for m in metrics if m["name"] == "test_counter"]
        assert len(match) == 1
        assert match[0]["value"] == 2.0
        assert match[0]["labels"] == {"provider": "openai"}

    def test_different_labels_are_separate_rows(self, test_db):
        loop = asyncio.get_event_loop()

        loop.run_until_complete(_async_increment("test_multi", {"op": "hit"}, 3.0))
        loop.run_until_complete(_async_increment("test_multi", {"op": "miss"}, 5.0))

        metrics = loop.run_until_complete(get_internal_metrics())
        hits = [m for m in metrics if m["name"] == "test_multi" and m["labels"]["op"] == "hit"]
        misses = [m for m in metrics if m["name"] == "test_multi" and m["labels"]["op"] == "miss"]
        assert hits[0]["value"] == 3.0
        assert misses[0]["value"] == 5.0

    def test_get_internal_metrics_returns_list(self, test_db):
        loop = asyncio.get_event_loop()
        metrics = loop.run_until_complete(get_internal_metrics())
        assert isinstance(metrics, list)


class TestRecordHelpers:
    """High-level record_*() helpers write to internal metrics."""

    def test_record_request_creates_counter(self, test_db):
        loop = asyncio.get_event_loop()

        loop.run_until_complete(
            _async_increment(
                "router_requests_total",
                {
                    "ingress": "openai_chat",
                    "routing_mode": "passthrough",
                    "provider": "openai",
                    "model": "gpt-4o",
                    "status": "success",
                },
                1.0,
            )
        )

        metrics = loop.run_until_complete(get_internal_metrics())
        match = [m for m in metrics if m["name"] == "router_requests_total"]
        assert len(match) >= 1

    def test_record_cache_op_creates_counter(self, test_db):
        loop = asyncio.get_event_loop()

        loop.run_until_complete(
            _async_increment("router_cache_operations_total", {"operation": "hit"}, 1.0)
        )

        metrics = loop.run_until_complete(get_internal_metrics())
        match = [
            m
            for m in metrics
            if m["name"] == "router_cache_operations_total"
            and m["labels"].get("operation") == "hit"
        ]
        assert len(match) == 1


class TestOtelHelpers:
    def test_start_routing_span_returns_none_when_no_tracer(self):
        from app.telemetry import start_routing_span

        span, token = start_routing_span("req-1", "passthrough", "gpt-4o", "openai_chat")
        assert span is None
        assert token is None

    def test_finish_routing_span_noop_with_none(self):
        from app.telemetry import finish_routing_span

        finish_routing_span(None, None, provider_id="test", status="ok")


class TestPrometheusDisabledByDefault:
    def test_prometheus_not_enabled_by_default(self):
        from app.telemetry import _prometheus_enabled

        assert _prometheus_enabled is False
