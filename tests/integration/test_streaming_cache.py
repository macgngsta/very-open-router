"""Integration tests for streaming response cache (assemble + replay)."""

import respx
from httpx import Response

from tests.integration.conftest import (
    OPENAI_BASE_URL,
    OPENAI_STREAM_LINES,
)


class TestStreamingCacheOpenAI:
    @respx.mock
    def test_streaming_first_request_is_miss(self, integration_client, auth_header):
        """First streaming request should be a cache miss and yield chunks."""
        route = respx.post(f"{OPENAI_BASE_URL}/chat/completions").mock(
            return_value=Response(
                200,
                content="".join(OPENAI_STREAM_LINES).encode(),
                headers={"content-type": "text/event-stream"},
            )
        )

        resp = integration_client.post(
            "/v1/chat/completions",
            json={
                "model": "gpt-4o-mini",
                "messages": [{"role": "user", "content": "stream cache test"}],
                "stream": True,
            },
            headers=auth_header,
        )

        assert resp.status_code == 200
        assert resp.headers.get("x-router-cache") == "miss"
        body = resp.text
        assert "Hello" in body
        assert "[DONE]" in body
        assert route.called

    @respx.mock
    def test_streaming_second_request_is_cache_hit(self, integration_client, auth_header):
        """Second identical streaming request should be replayed from cache."""
        route = respx.post(f"{OPENAI_BASE_URL}/chat/completions").mock(
            return_value=Response(
                200,
                content="".join(OPENAI_STREAM_LINES).encode(),
                headers={"content-type": "text/event-stream"},
            )
        )

        body = {
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": "stream cache replay"}],
            "stream": True,
        }

        # First request → miss
        resp1 = integration_client.post("/v1/chat/completions", json=body, headers=auth_header)
        assert resp1.status_code == 200
        assert resp1.headers.get("x-router-cache") == "miss"
        assert route.call_count == 1

        # Second request → hit (provider not called again)
        resp2 = integration_client.post("/v1/chat/completions", json=body, headers=auth_header)
        assert resp2.status_code == 200
        assert resp2.headers.get("x-router-cache") == "hit"
        # Provider should NOT be called a second time
        assert route.call_count == 1

        # Replayed stream should contain the assembled text
        text = resp2.text
        assert "[DONE]" in text

    @respx.mock
    def test_streaming_no_cache_header_bypasses(self, integration_client, auth_header):
        """X-Router-No-Cache: true should bypass the streaming cache."""
        route = respx.post(f"{OPENAI_BASE_URL}/chat/completions").mock(
            return_value=Response(
                200,
                content="".join(OPENAI_STREAM_LINES).encode(),
                headers={"content-type": "text/event-stream"},
            )
        )

        body = {
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": "stream bypass test"}],
            "stream": True,
        }

        # First request → miss, populates cache
        resp1 = integration_client.post("/v1/chat/completions", json=body, headers=auth_header)
        assert resp1.status_code == 200
        assert route.call_count == 1

        # Second request with bypass header → provider is called again
        resp2 = integration_client.post(
            "/v1/chat/completions",
            json=body,
            headers={**auth_header, "X-Router-No-Cache": "true"},
        )
        assert resp2.status_code == 200
        assert route.call_count == 2


class TestPrometheusEndpoint:
    @respx.mock
    def test_metrics_endpoint_returns_prometheus_format(self, integration_client):
        """The /metrics endpoint should return Prometheus text format."""
        # init_telemetry mounts /metrics, but since we skip lifespan in
        # integration tests we register it here manually if needed.
        from app.main import app as fastapi_app
        from app.telemetry import init_telemetry

        init_telemetry(fastapi_app)

        resp = integration_client.get("/metrics")
        assert resp.status_code == 200
        assert "router_requests_total" in resp.text
        assert "router_cache_operations_total" in resp.text
        assert "router_providers_healthy" in resp.text
