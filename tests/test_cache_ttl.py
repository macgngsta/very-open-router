"""Tests for per-model/provider cache TTL overrides."""

from app.cache import (
    ResponseCache,
    _ttl_overrides_cache,
    get_ttl_for_request,
)


class TestGetTtlForRequest:
    def setup_method(self):
        _ttl_overrides_cache["overrides"] = {}

    def test_no_overrides_returns_none(self):
        assert get_ttl_for_request("gpt-4o", "openai") is None

    def test_model_override(self):
        _ttl_overrides_cache["overrides"] = {"model:gpt-4o": 60}
        assert get_ttl_for_request("gpt-4o", "openai") == 60.0

    def test_provider_override(self):
        _ttl_overrides_cache["overrides"] = {"provider:openai": 120}
        assert get_ttl_for_request("gpt-4o", "openai") == 120.0

    def test_model_takes_priority_over_provider(self):
        _ttl_overrides_cache["overrides"] = {
            "model:gpt-4o": 30,
            "provider:openai": 120,
        }
        assert get_ttl_for_request("gpt-4o", "openai") == 30.0

    def test_unmatched_model_falls_to_provider(self):
        _ttl_overrides_cache["overrides"] = {
            "model:claude-3": 30,
            "provider:openai": 120,
        }
        assert get_ttl_for_request("gpt-4o", "openai") == 120.0

    def test_no_provider_id(self):
        _ttl_overrides_cache["overrides"] = {"provider:openai": 120}
        assert get_ttl_for_request("gpt-4o") is None

    def test_empty_overrides(self):
        _ttl_overrides_cache["overrides"] = {}
        assert get_ttl_for_request("gpt-4o", "openai") is None

    def teardown_method(self):
        _ttl_overrides_cache.clear()


class TestCachePutWithTtl:
    def test_custom_ttl_applied(self):
        from app.models.canonical import (
            CanonicalMessage,
            CanonicalRequest,
            CanonicalResponse,
        )

        cache = ResponseCache(default_ttl=300)
        req = CanonicalRequest(
            request_id="r1",
            model="gpt-4o",
            messages=[CanonicalMessage(role="user", content="hi")],
            ingress_protocol="openai_chat",
        )
        resp = CanonicalResponse(
            request_id="r1",
            content="hello",
            model="gpt-4o",
            provider_id="openai",
            tier="mid",
        )
        cache.put(req, resp, ttl=60)
        entry = cache.get_entry(req)
        assert entry is not None
        assert entry.ttl == 60

    def test_default_ttl_when_none(self):
        from app.models.canonical import (
            CanonicalMessage,
            CanonicalRequest,
            CanonicalResponse,
        )

        cache = ResponseCache(default_ttl=300)
        req = CanonicalRequest(
            request_id="r1",
            model="gpt-4o",
            messages=[CanonicalMessage(role="user", content="hi")],
            ingress_protocol="openai_chat",
        )
        resp = CanonicalResponse(
            request_id="r1",
            content="hello",
            model="gpt-4o",
            provider_id="openai",
            tier="mid",
        )
        cache.put(req, resp)
        entry = cache.get_entry(req)
        assert entry is not None
        assert entry.ttl == 300
