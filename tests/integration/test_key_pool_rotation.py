"""Integration tests for API key pool rotation through the full request lifecycle.

Verifies that:
- Pooled keys are used in round-robin order via the Authorization header
- A 429 from the provider puts that key in cooldown and rotates to the next
- A 401 from the provider disables the key permanently
"""

import httpx
import respx

from app.key_pool import _KeyEntry, key_pool
from tests.integration.conftest import (
    OPENAI_BASE_URL,
    OPENAI_CHAT_RESPONSE,
)

CHAT_COMPLETIONS_URL = f"{OPENAI_BASE_URL}/chat/completions"

SIMPLE_CHAT_BODY = {
    "model": "gpt-4o-mini",
    "messages": [{"role": "user", "content": "Say hello"}],
}


def _extract_bearer(call) -> str:
    """Extract the Bearer token from a respx call's Authorization header."""
    auth = call.request.headers.get("authorization", "")
    return auth.replace("Bearer ", "")


class TestKeyPoolRoundRobin:
    """Pool rotates keys across sequential requests."""

    @respx.mock
    def test_requests_use_different_pool_keys(self, integration_client, auth_header):
        """Two sequential requests should use k1 then k2 from the pool."""
        key_pool.configure(
            "openai",
            [_KeyEntry(key="pool-key-AAA"), _KeyEntry(key="pool-key-BBB")],
        )

        route = respx.post(CHAT_COMPLETIONS_URL).respond(json=OPENAI_CHAT_RESPONSE)

        # First request
        resp1 = integration_client.post(
            "/v1/chat/completions", json=SIMPLE_CHAT_BODY, headers=auth_header
        )
        assert resp1.status_code == 200

        # Second request (different message to avoid cache)
        body2 = {**SIMPLE_CHAT_BODY, "messages": [{"role": "user", "content": "Say goodbye"}]}
        resp2 = integration_client.post("/v1/chat/completions", json=body2, headers=auth_header)
        assert resp2.status_code == 200

        assert len(route.calls) == 2
        key1 = _extract_bearer(route.calls[0])
        key2 = _extract_bearer(route.calls[1])
        assert key1 == "pool-key-AAA"
        assert key2 == "pool-key-BBB"

        # Clean up pool
        key_pool.configure("openai", [])


class TestKeyPool429Rotation:
    """When a key gets 429, the pool puts it in cooldown and uses the next key."""

    @respx.mock
    def test_429_rotates_to_next_key(self, integration_client, auth_header):
        """After a 429, the failover retries with the next pool key."""
        key_pool.configure(
            "openai",
            [_KeyEntry(key="key-rate-limited"), _KeyEntry(key="key-backup")],
        )

        call_count = 0

        def side_effect(request):
            nonlocal call_count
            call_count += 1
            bearer = request.headers.get("authorization", "").replace("Bearer ", "")
            if bearer == "key-rate-limited" and call_count == 1:
                return httpx.Response(
                    429,
                    json={
                        "error": {
                            "message": "Rate limit exceeded",
                            "type": "rate_limit_error",
                        }
                    },
                    headers={"Retry-After": "30"},
                )
            return httpx.Response(200, json=OPENAI_CHAT_RESPONSE)

        respx.post(CHAT_COMPLETIONS_URL).mock(side_effect=side_effect)

        # This request should fail with key-rate-limited, then report to pool.
        # In passthrough mode there's no automatic retry, so it will error.
        integration_client.post("/v1/chat/completions", json=SIMPLE_CHAT_BODY, headers=auth_header)

        # The first request will fail (passthrough = single attempt).
        # But the pool should now have key-rate-limited in cooldown.
        # So the NEXT request should use key-backup.
        body2 = {**SIMPLE_CHAT_BODY, "messages": [{"role": "user", "content": "Try again"}]}
        resp2 = integration_client.post("/v1/chat/completions", json=body2, headers=auth_header)
        assert resp2.status_code == 200

        # Verify the second call used the backup key
        last_bearer = _extract_bearer(respx.calls[-1])
        assert last_bearer == "key-backup"

        key_pool.configure("openai", [])


class TestKeyPool401Disable:
    """When a key gets 401, it's permanently disabled."""

    @respx.mock
    def test_401_disables_key_permanently(self, integration_client, auth_header):
        """After a 401, subsequent requests never use the dead key again."""
        key_pool.configure(
            "openai",
            [_KeyEntry(key="key-revoked"), _KeyEntry(key="key-valid")],
        )

        call_count = 0

        def side_effect(request):
            nonlocal call_count
            call_count += 1
            bearer = request.headers.get("authorization", "").replace("Bearer ", "")
            if bearer == "key-revoked":
                return httpx.Response(
                    401,
                    json={
                        "error": {
                            "message": "Invalid API key",
                            "type": "authentication_error",
                        }
                    },
                )
            return httpx.Response(200, json=OPENAI_CHAT_RESPONSE)

        respx.post(CHAT_COMPLETIONS_URL).mock(side_effect=side_effect)

        # First request: uses key-revoked (round-robin order), gets 401
        integration_client.post("/v1/chat/completions", json=SIMPLE_CHAT_BODY, headers=auth_header)
        # Passthrough mode: single attempt, returns error

        # Second request: pool should skip key-revoked, use key-valid
        body2 = {**SIMPLE_CHAT_BODY, "messages": [{"role": "user", "content": "Retry"}]}
        resp2 = integration_client.post("/v1/chat/completions", json=body2, headers=auth_header)
        assert resp2.status_code == 200

        # Third request: should STILL skip key-revoked (permanently disabled)
        body3 = {**SIMPLE_CHAT_BODY, "messages": [{"role": "user", "content": "Another"}]}
        resp3 = integration_client.post("/v1/chat/completions", json=body3, headers=auth_header)
        assert resp3.status_code == 200

        # All successful calls should have used key-valid
        successful_calls = [c for c in respx.calls if c.response.status_code == 200]
        for call in successful_calls:
            assert _extract_bearer(call) == "key-valid"

        # Verify the revoked key is disabled in the pool
        stats = key_pool.get_stats("openai")
        revoked_entry = [k for k in stats["keys"] if k["key_suffix"] == "...oked"]
        assert len(revoked_entry) == 1
        assert revoked_entry[0]["disabled"] is True

        key_pool.configure("openai", [])


class TestKeyPoolWeighting:
    """Weighted keys get proportionally more traffic."""

    @respx.mock
    def test_weighted_key_gets_more_requests(self, integration_client, auth_header):
        """A key with weight=3 should be used 3x as often as weight=1."""
        key_pool.configure(
            "openai",
            [_KeyEntry(key="key-heavy", weight=3), _KeyEntry(key="key-light", weight=1)],
        )

        route = respx.post(CHAT_COMPLETIONS_URL).respond(json=OPENAI_CHAT_RESPONSE)

        # Send 4 requests (3 heavy + 1 light in the rotation)
        for i in range(4):
            body = {**SIMPLE_CHAT_BODY, "messages": [{"role": "user", "content": f"msg {i}"}]}
            resp = integration_client.post("/v1/chat/completions", json=body, headers=auth_header)
            assert resp.status_code == 200

        assert len(route.calls) == 4
        keys_used = [_extract_bearer(c) for c in route.calls]
        assert keys_used.count("key-heavy") == 3
        assert keys_used.count("key-light") == 1

        key_pool.configure("openai", [])
