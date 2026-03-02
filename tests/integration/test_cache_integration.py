"""Integration tests for response caching through the full HTTP flow."""

import respx

from app.cache import response_cache
from tests.integration.conftest import (
    OPENAI_BASE_URL,
    OPENAI_CHAT_RESPONSE,
)

CHAT_COMPLETIONS_URL = f"{OPENAI_BASE_URL}/chat/completions"

SIMPLE_CHAT_BODY = {
    "model": "gpt-4o-mini",
    "messages": [{"role": "user", "content": "Say hello"}],
}


class TestResponseCacheHTTP:
    """Cache integrates with the OpenAI /v1/chat/completions endpoint."""

    def setup_method(self):
        response_cache.clear()

    @respx.mock
    def test_first_request_is_cache_miss(self, integration_client, auth_header):
        respx.post(CHAT_COMPLETIONS_URL).respond(json=OPENAI_CHAT_RESPONSE)

        resp = integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers=auth_header,
        )
        assert resp.status_code == 200
        assert resp.headers.get("x-router-cache") == "miss"

    @respx.mock
    def test_second_identical_request_is_cache_hit(self, integration_client, auth_header):
        route = respx.post(CHAT_COMPLETIONS_URL).respond(json=OPENAI_CHAT_RESPONSE)

        # First request — miss, provider called
        resp1 = integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers=auth_header,
        )
        assert resp1.status_code == 200
        assert resp1.headers.get("x-router-cache") == "miss"
        assert route.call_count == 1

        # Second request — hit, provider NOT called again
        resp2 = integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers=auth_header,
        )
        assert resp2.status_code == 200
        assert resp2.headers.get("x-router-cache") == "hit"
        assert route.call_count == 1  # still 1

        # Response body matches
        assert resp2.json()["choices"][0]["message"]["content"] == "Hello from mock OpenAI!"

    @respx.mock
    def test_bypass_header_skips_cache(self, integration_client, auth_header):
        route = respx.post(CHAT_COMPLETIONS_URL).respond(json=OPENAI_CHAT_RESPONSE)

        # Populate cache
        integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers=auth_header,
        )
        assert route.call_count == 1

        # Bypass cache with header
        resp = integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers={**auth_header, "X-Router-No-Cache": "true"},
        )
        assert resp.status_code == 200
        # Provider should be called again
        assert route.call_count == 2

    @respx.mock
    def test_different_models_cached_separately(self, integration_client, auth_header):
        route = respx.post(CHAT_COMPLETIONS_URL).respond(json=OPENAI_CHAT_RESPONSE)

        # Request with model A
        integration_client.post(
            "/v1/chat/completions",
            json={**SIMPLE_CHAT_BODY, "model": "gpt-4o-mini"},
            headers=auth_header,
        )

        # Request with model B — should NOT hit cache
        integration_client.post(
            "/v1/chat/completions",
            json={**SIMPLE_CHAT_BODY, "model": "gpt-4o"},
            headers=auth_header,
        )

        assert route.call_count == 2

    @respx.mock
    def test_different_messages_cached_separately(self, integration_client, auth_header):
        route = respx.post(CHAT_COMPLETIONS_URL).respond(json=OPENAI_CHAT_RESPONSE)

        integration_client.post(
            "/v1/chat/completions",
            json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "Hello"}]},
            headers=auth_header,
        )

        integration_client.post(
            "/v1/chat/completions",
            json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "Goodbye"}]},
            headers=auth_header,
        )

        assert route.call_count == 2


class TestCacheAdminAPI:
    """Admin endpoints for cache management."""

    def setup_method(self):
        response_cache.clear()

    def _login(self, client):
        resp = client.post(
            "/admin/api/auth/login",
            json={"token": "test-admin-token-secure-123"},
        )
        assert resp.status_code == 200
        client.cookies.set("admin_session", resp.cookies.get("admin_session"))

    def test_cache_stats_endpoint(self, integration_client):
        self._login(integration_client)
        resp = integration_client.get("/admin/api/cache/stats")
        assert resp.status_code == 200
        stats = resp.json()
        assert "hits" in stats
        assert "misses" in stats
        assert "hit_rate" in stats

    @respx.mock
    def test_cache_clear_endpoint(self, integration_client, auth_header):
        self._login(integration_client)
        respx.post(CHAT_COMPLETIONS_URL).respond(json=OPENAI_CHAT_RESPONSE)

        # Populate cache
        integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers=auth_header,
        )

        # Verify entries exist
        stats = integration_client.get("/admin/api/cache/stats").json()
        assert stats["entries"] > 0

        # Clear
        resp = integration_client.post("/admin/api/cache/clear")
        assert resp.status_code == 200
        assert resp.json()["entries_cleared"] > 0

        # Verify empty
        stats = integration_client.get("/admin/api/cache/stats").json()
        assert stats["entries"] == 0

    def test_ttl_overrides_get_default_empty(self, integration_client):
        self._login(integration_client)
        resp = integration_client.get("/admin/api/cache/ttl-overrides")
        assert resp.status_code == 200
        assert isinstance(resp.json(), dict)

    def test_ttl_overrides_put_and_get(self, integration_client):
        self._login(integration_client)
        overrides = {"model:gpt-4o": 60, "provider:openai": 120}
        resp = integration_client.put(
            "/admin/api/cache/ttl-overrides",
            json=overrides,
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

        resp = integration_client.get("/admin/api/cache/ttl-overrides")
        assert resp.status_code == 200
        data = resp.json()
        assert data.get("model:gpt-4o") == 60
        assert data.get("provider:openai") == 120
