"""Integration tests for core request flows.

Exercises the full lifecycle:  client -> FastAPI route -> routing engine ->
provider adapter -> httpx call (mocked by respx) -> response formatting.

No real API keys or external services needed.
"""

import json

import httpx
import pytest
import respx

from tests.integration.conftest import (
    OPENAI_BASE_URL,
    OPENAI_CHAT_RESPONSE,
    OPENAI_ERROR_RESPONSE,
    OPENAI_MODELS_RESPONSE,
    OPENAI_STREAM_LINES,
)

CHAT_COMPLETIONS_URL = f"{OPENAI_BASE_URL}/chat/completions"
MODELS_URL = f"{OPENAI_BASE_URL}/models"

SIMPLE_CHAT_BODY = {
    "model": "gpt-4o-mini",
    "messages": [{"role": "user", "content": "Say hello"}],
}


# ============================================================================
# Passthrough: non-streaming
# ============================================================================


class TestPassthroughNonStreaming:
    """Passthrough mode forwards the request to the provider and returns the response."""

    @respx.mock
    def test_chat_completion_returns_200(self, integration_client, auth_header):
        """A basic chat completion request returns a well-formed OpenAI response."""
        respx.post(CHAT_COMPLETIONS_URL).respond(json=OPENAI_CHAT_RESPONSE)

        resp = integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers=auth_header,
        )

        assert resp.status_code == 200
        body = resp.json()
        assert body["object"] == "chat.completion"
        assert len(body["choices"]) == 1
        assert body["choices"][0]["message"]["content"] == "Hello from mock OpenAI!"
        assert body["usage"]["total_tokens"] == 18

    @respx.mock
    def test_chat_completion_forwards_model(self, integration_client, auth_header):
        """The model name from the request is forwarded to the upstream provider."""
        route = respx.post(CHAT_COMPLETIONS_URL).respond(json=OPENAI_CHAT_RESPONSE)

        integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers=auth_header,
        )

        assert route.called
        sent_body = json.loads(route.calls.last.request.content)
        assert sent_body["model"] == "gpt-4o-mini"

    @respx.mock
    def test_chat_completion_sends_auth_header(self, integration_client, auth_header):
        """The adapter sends the API key as a Bearer token to the provider."""
        route = respx.post(CHAT_COMPLETIONS_URL).respond(json=OPENAI_CHAT_RESPONSE)

        integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers=auth_header,
        )

        assert route.called
        sent_auth = route.calls.last.request.headers.get("authorization")
        assert sent_auth is not None
        assert sent_auth.startswith("Bearer ")

    @respx.mock
    def test_missing_api_key_returns_403(self, integration_client):
        """Requests without a bearer token are rejected."""
        respx.post(CHAT_COMPLETIONS_URL).respond(json=OPENAI_CHAT_RESPONSE)

        resp = integration_client.post("/v1/chat/completions", json=SIMPLE_CHAT_BODY)
        assert resp.status_code in (401, 403)

    @respx.mock
    def test_system_message_forwarded(self, integration_client, auth_header):
        """System messages are preserved in the upstream request."""
        route = respx.post(CHAT_COMPLETIONS_URL).respond(json=OPENAI_CHAT_RESPONSE)

        integration_client.post(
            "/v1/chat/completions",
            json={
                "model": "gpt-4o-mini",
                "messages": [
                    {"role": "system", "content": "You are a pirate."},
                    {"role": "user", "content": "Hello"},
                ],
            },
            headers=auth_header,
        )

        assert route.called
        sent_body = json.loads(route.calls.last.request.content)
        roles = [m["role"] for m in sent_body["messages"]]
        assert "system" in roles

    @respx.mock
    def test_max_tokens_forwarded(self, integration_client, auth_header):
        """max_tokens is passed through to the provider."""
        route = respx.post(CHAT_COMPLETIONS_URL).respond(json=OPENAI_CHAT_RESPONSE)

        integration_client.post(
            "/v1/chat/completions",
            json={**SIMPLE_CHAT_BODY, "max_tokens": 256},
            headers=auth_header,
        )

        assert route.called
        sent_body = json.loads(route.calls.last.request.content)
        assert sent_body["max_tokens"] == 256


# ============================================================================
# Passthrough: streaming
# ============================================================================


class TestPassthroughStreaming:
    """Streaming passthrough returns SSE chunks that reconstruct the full response."""

    @respx.mock
    def test_streaming_returns_sse_chunks(self, integration_client, auth_header):
        """A streaming request returns text/event-stream with data lines."""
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
        assert "text/event-stream" in resp.headers.get("content-type", "")

        # Collect SSE data lines
        data_lines = []
        for line in resp.text.splitlines():
            if line.startswith("data: "):
                payload = line[len("data: "):]
                if payload.strip() != "[DONE]":
                    data_lines.append(json.loads(payload))

        assert len(data_lines) >= 1

    @respx.mock
    def test_streaming_content_reassembles(self, integration_client, auth_header):
        """Concatenating stream deltas produces the full message."""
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

        # The router re-formats the response as SSE; collect all content deltas
        full_content = ""
        for line in resp.text.splitlines():
            if not line.startswith("data: "):
                continue
            payload = line[len("data: "):]
            if payload.strip() == "[DONE]":
                break
            try:
                chunk = json.loads(payload)
            except json.JSONDecodeError:
                continue
            choices = chunk.get("choices", [])
            if choices:
                delta = choices[0].get("delta", {})
                full_content += delta.get("content", "")

        # At minimum the stream must have produced some content
        assert len(full_content) > 0


# ============================================================================
# Error handling
# ============================================================================


class TestErrorHandling:
    """Verify that provider errors are surfaced correctly."""

    @respx.mock
    def test_provider_429_surfaces_as_error(self, integration_client, auth_header):
        """A 429 from the provider results in an error response to the client."""
        respx.post(CHAT_COMPLETIONS_URL).respond(
            status_code=429,
            json=OPENAI_ERROR_RESPONSE,
        )

        resp = integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers=auth_header,
        )

        # Router should surface an error (not 200)
        assert resp.status_code >= 400

    @respx.mock
    def test_provider_500_surfaces_as_error(self, integration_client, auth_header):
        """A 500 from the provider results in an error response."""
        respx.post(CHAT_COMPLETIONS_URL).respond(
            status_code=500,
            json={"error": {"message": "Internal server error"}},
        )

        resp = integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers=auth_header,
        )

        assert resp.status_code >= 400

    @respx.mock
    def test_provider_timeout_surfaces_as_error(self, integration_client, auth_header):
        """A connection timeout results in an error response."""
        respx.post(CHAT_COMPLETIONS_URL).mock(side_effect=httpx.ConnectTimeout("timed out"))

        resp = integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers=auth_header,
        )

        assert resp.status_code >= 400


# ============================================================================
# Health & info endpoints
# ============================================================================


class TestHealthAndInfo:
    """Basic liveness and info endpoints that don't require provider calls."""

    def test_healthz(self, integration_client):
        resp = integration_client.get("/healthz")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_root_info(self, integration_client):
        resp = integration_client.get("/")
        assert resp.status_code == 200
        body = resp.json()
        assert body["name"] == "Very Open Router"
        assert "version" in body
        assert "endpoints" in body


# ============================================================================
# Admin API: provider CRUD
# ============================================================================


class TestAdminProviderCRUD:
    """Admin API for managing providers."""

    def _login(self, client):
        resp = client.post(
            "/admin/api/auth/login",
            json={"token": "test-admin-token-secure-123"},
        )
        assert resp.status_code == 200
        cookie = resp.cookies.get("admin_session")
        assert cookie is not None
        client.cookies.set("admin_session", cookie)

    def test_list_providers(self, integration_client):
        self._login(integration_client)
        resp = integration_client.get("/admin/api/providers")
        assert resp.status_code == 200
        providers = resp.json()["providers"]
        assert any(p["provider_id"] == "openai" for p in providers)

    def test_get_single_provider(self, integration_client):
        self._login(integration_client)
        resp = integration_client.get("/admin/api/providers/openai")
        assert resp.status_code == 200
        p = resp.json()
        assert p["provider_id"] == "openai"
        assert p["provider_type"] == "openai"
        assert p["api_key"] is not None

    def test_create_and_delete_provider(self, integration_client):
        self._login(integration_client)

        # Create
        resp = integration_client.post(
            "/admin/api/providers",
            json={
                "provider_id": "test-new-provider",
                "provider_type": "openai",
                "display_name": "Test Provider",
                "base_url": "https://test.example.com/v1",
                "api_key": "sk-test-new",
            },
        )
        assert resp.status_code == 200

        # Verify
        resp = integration_client.get("/admin/api/providers/test-new-provider")
        assert resp.status_code == 200
        assert resp.json()["display_name"] == "Test Provider"
        assert resp.json()["api_key"] == "sk-test-new"

        # Delete
        resp = integration_client.delete("/admin/api/providers/test-new-provider")
        assert resp.status_code in (200, 204)

        # Verify deleted
        resp = integration_client.get("/admin/api/providers/test-new-provider")
        assert resp.status_code == 404

    def test_update_provider(self, integration_client):
        self._login(integration_client)

        resp = integration_client.put(
            "/admin/api/providers/openai",
            json={"display_name": "OpenAI Updated"},
        )
        assert resp.status_code == 200

        resp = integration_client.get("/admin/api/providers/openai")
        assert resp.json()["display_name"] == "OpenAI Updated"

    def test_toggle_provider(self, integration_client):
        self._login(integration_client)

        # Disable
        resp = integration_client.post("/admin/api/providers/openai/toggle")
        assert resp.status_code == 200
        assert resp.json()["enabled"] is False

        # Re-enable
        resp = integration_client.post("/admin/api/providers/openai/toggle")
        assert resp.status_code == 200
        assert resp.json()["enabled"] is True


# ============================================================================
# Admin API: settings
# ============================================================================


class TestAdminSettings:
    """Admin API for reading and updating settings."""

    def _login(self, client):
        resp = client.post(
            "/admin/api/auth/login",
            json={"token": "test-admin-token-secure-123"},
        )
        assert resp.status_code == 200
        client.cookies.set("admin_session", resp.cookies.get("admin_session"))

    def test_get_settings(self, integration_client):
        self._login(integration_client)
        resp = integration_client.get("/admin/api/settings")
        assert resp.status_code == 200
        body = resp.json()
        # Response may be wrapped in {"settings": {...}} or flat
        settings = body.get("settings", body)
        assert "routing.mode.global" in settings

    def test_update_setting(self, integration_client):
        self._login(integration_client)

        resp = integration_client.put(
            "/admin/api/settings/routing.mode.global",
            json={"value": "failover"},
        )
        assert resp.status_code == 200

        resp = integration_client.get("/admin/api/settings")
        body = resp.json()
        settings = body.get("settings", body)
        assert settings["routing.mode.global"]["value"] == "failover"


# ============================================================================
# Models endpoint
# ============================================================================


class TestModelsEndpoint:
    """The /v1/models endpoint lists available models."""

    def test_models_endpoint_returns_list(self, integration_client, auth_header):
        resp = integration_client.get("/v1/models", headers=auth_header)
        assert resp.status_code == 200
        body = resp.json()
        assert body["object"] == "list"
        assert isinstance(body["data"], list)
