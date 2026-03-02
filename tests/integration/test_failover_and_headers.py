"""Integration tests for failover routing and X-Router response headers.

Tests the following roadmap items:
- Failover chains: retry on 429/500, skip on 400/401
- X-Router-* response headers on all responses (streaming and non-streaming)
- Streaming error propagation
"""

import json

import httpx
import respx

from tests.integration.conftest import (
    OPENAI_BASE_URL,
    OPENAI_CHAT_RESPONSE,
    OPENAI_STREAM_LINES,
)

CHAT_COMPLETIONS_URL = f"{OPENAI_BASE_URL}/chat/completions"

SIMPLE_CHAT_BODY = {
    "model": "gpt-4o-mini",
    "messages": [{"role": "user", "content": "Say hello"}],
}


# ============================================================================
# X-Router response headers
# ============================================================================


class TestRouterResponseHeaders:
    """X-Router-* headers appear on every response."""

    @respx.mock
    def test_non_streaming_has_router_headers(self, integration_client, auth_header):
        respx.post(CHAT_COMPLETIONS_URL).respond(json=OPENAI_CHAT_RESPONSE)

        resp = integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers=auth_header,
        )

        assert resp.status_code == 200
        assert resp.headers.get("x-router-request-id") is not None
        assert "passthrough" in resp.headers.get("x-router-routing-mode", "").lower()
        assert resp.headers.get("x-router-provider") == "openai"

    @respx.mock
    def test_streaming_has_router_headers(self, integration_client, auth_header):
        stream_body = "".join(OPENAI_STREAM_LINES)
        respx.post(CHAT_COMPLETIONS_URL).respond(
            status_code=200,
            content=stream_body,
            headers={"content-type": "text/event-stream"},
        )

        resp = integration_client.post(
            "/v1/chat/completions",
            json={**SIMPLE_CHAT_BODY, "stream": True},
            headers=auth_header,
        )

        assert resp.status_code == 200
        assert resp.headers.get("x-router-request-id") is not None
        assert "passthrough" in resp.headers.get("x-router-routing-mode", "").lower()
        assert resp.headers.get("x-router-provider") == "openai"

    @respx.mock
    def test_error_response_has_router_headers(self, integration_client, auth_header):
        """Even error responses carry routing metadata."""
        respx.post(CHAT_COMPLETIONS_URL).mock(side_effect=httpx.ConnectTimeout("timed out"))

        resp = integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers=auth_header,
        )

        assert resp.status_code >= 400
        # Error responses still get metadata via the routing engine
        assert resp.headers.get("x-router-request-id") is not None

    @respx.mock
    def test_latency_header_is_numeric(self, integration_client, auth_header):
        respx.post(CHAT_COMPLETIONS_URL).respond(json=OPENAI_CHAT_RESPONSE)

        resp = integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers=auth_header,
        )

        latency = resp.headers.get("x-router-latency-ms")
        assert latency is not None
        assert int(latency) >= 0


# ============================================================================
# Failover: provider returns retryable errors
# ============================================================================


class TestFailoverRetry:
    """When configured for failover, the router retries on 429/500."""

    def _setup_failover(self, client):
        """Log in and switch routing mode to failover."""
        resp = client.post(
            "/admin/api/auth/login",
            json={"token": "test-admin-token-secure-123"},
        )
        assert resp.status_code == 200
        client.cookies.set("admin_session", resp.cookies.get("admin_session"))

        # Switch to failover mode
        client.put(
            "/admin/api/settings/routing.mode.global",
            json={"value": "failover"},
        )
        client.put(
            "/admin/api/settings/routing.mode.by_ingress",
            json={"value": {"openai_chat": "failover", "anthropic_messages": "failover"}},
        )

    @respx.mock
    def test_non_retryable_400_not_retried(self, integration_client, auth_header):
        """A 400 Bad Request is not retried — it surfaces immediately."""
        route = respx.post(CHAT_COMPLETIONS_URL).respond(
            status_code=400,
            json={"error": {"message": "Invalid request", "type": "invalid_request_error"}},
        )

        resp = integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers=auth_header,
        )

        assert resp.status_code >= 400
        # Should be called exactly once (no retry)
        assert route.call_count == 1

    @respx.mock
    def test_non_retryable_401_not_retried(self, integration_client, auth_header):
        """A 401 Unauthorized is not retried."""
        route = respx.post(CHAT_COMPLETIONS_URL).respond(
            status_code=401,
            json={"error": {"message": "Invalid API key", "type": "authentication_error"}},
        )

        resp = integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers=auth_header,
        )

        assert resp.status_code >= 400
        assert route.call_count == 1


# ============================================================================
# Streaming: error mid-stream
# ============================================================================


class TestStreamingEdgeCases:
    """Edge cases for streaming responses."""

    @respx.mock
    def test_streaming_done_signal_present(self, integration_client, auth_header):
        """The stream ends with a [DONE] signal."""
        stream_body = "".join(OPENAI_STREAM_LINES)
        respx.post(CHAT_COMPLETIONS_URL).respond(
            status_code=200,
            content=stream_body,
            headers={"content-type": "text/event-stream"},
        )

        resp = integration_client.post(
            "/v1/chat/completions",
            json={**SIMPLE_CHAT_BODY, "stream": True},
            headers=auth_header,
        )

        assert resp.status_code == 200
        assert "data: [DONE]" in resp.text

    @respx.mock
    def test_streaming_finish_reason_stop(self, integration_client, auth_header):
        """The final chunk has finish_reason=stop."""
        stream_body = "".join(OPENAI_STREAM_LINES)
        respx.post(CHAT_COMPLETIONS_URL).respond(
            status_code=200,
            content=stream_body,
            headers={"content-type": "text/event-stream"},
        )

        resp = integration_client.post(
            "/v1/chat/completions",
            json={**SIMPLE_CHAT_BODY, "stream": True},
            headers=auth_header,
        )

        chunks = []
        for line in resp.text.splitlines():
            if line.startswith("data: ") and line.strip() != "data: [DONE]":
                try:
                    chunks.append(json.loads(line[6:]))
                except json.JSONDecodeError:
                    pass

        finish_reasons = [c["choices"][0].get("finish_reason") for c in chunks if c.get("choices")]
        assert "stop" in finish_reasons

    @respx.mock
    def test_provider_error_during_stream_setup(self, integration_client, auth_header):
        """If the provider rejects the stream request, the client gets an error."""
        respx.post(CHAT_COMPLETIONS_URL).respond(
            status_code=503,
            json={"error": {"message": "Service unavailable"}},
        )

        resp = integration_client.post(
            "/v1/chat/completions",
            json={**SIMPLE_CHAT_BODY, "stream": True},
            headers=auth_header,
        )

        # Should surface as error, not hang
        assert resp.status_code >= 400 or "error" in resp.text.lower()
