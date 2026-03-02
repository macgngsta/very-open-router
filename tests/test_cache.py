"""Unit tests for the response cache."""

import time

from app.cache import ResponseCache, _cache_key
from app.models.canonical import (
    CanonicalMessage,
    CanonicalRequest,
    CanonicalResponse,
    CanonicalUsage,
)


def _req(content="Hello", model="gpt-4o-mini", temperature=1.0):
    return CanonicalRequest(
        messages=[CanonicalMessage(role="user", content=content)],
        model=model,
        temperature=temperature,
        ingress_protocol="openai_chat",
    )


def _resp(content="Hi there!", request_id="req-1"):
    return CanonicalResponse(
        request_id=request_id,
        content=content,
        model="gpt-4o-mini",
        provider_id="openai",
        tier="mid",
        finish_reason="stop",
        usage=CanonicalUsage(prompt_tokens=5, completion_tokens=3, total_tokens=8),
    )


class TestCacheKey:
    def test_same_request_same_key(self):
        r1 = _req()
        r2 = _req()
        assert _cache_key(r1) == _cache_key(r2)

    def test_different_content_different_key(self):
        r1 = _req(content="Hello")
        r2 = _req(content="Goodbye")
        assert _cache_key(r1) != _cache_key(r2)

    def test_different_model_different_key(self):
        r1 = _req(model="gpt-4o-mini")
        r2 = _req(model="gpt-4o")
        assert _cache_key(r1) != _cache_key(r2)

    def test_different_temperature_different_key(self):
        r1 = _req(temperature=0.0)
        r2 = _req(temperature=1.0)
        assert _cache_key(r1) != _cache_key(r2)


class TestCacheGetPut:
    def test_miss_on_empty_cache(self):
        cache = ResponseCache()
        assert cache.get(_req()) is None

    def test_hit_after_put(self):
        cache = ResponseCache()
        req = _req()
        resp = _resp()
        cache.put(req, resp)
        hit = cache.get(req)
        assert hit is not None
        assert hit.content == "Hi there!"

    def test_cache_returns_copy(self):
        cache = ResponseCache()
        req = _req()
        resp = _resp()
        cache.put(req, resp)
        hit = cache.get(req)
        assert hit is not resp
        assert hit.routing_metadata["cache_hit"] is True

    def test_error_responses_not_cached(self):
        cache = ResponseCache()
        req = _req()
        err = _resp()
        err.error = "provider timeout"
        cache.put(req, err)
        assert cache.get(req) is None

    def test_stats_tracking(self):
        cache = ResponseCache()
        req = _req()
        cache.get(req)  # miss
        cache.put(req, _resp())
        cache.get(req)  # hit
        cache.get(req)  # hit

        stats = cache.get_stats()
        assert stats["hits"] == 2
        assert stats["misses"] == 1
        assert stats["entries"] == 1
        assert stats["hit_rate"] > 0.6


class TestCacheTTL:
    def test_expired_entry_returns_none(self):
        cache = ResponseCache(default_ttl=0.01)
        req = _req()
        cache.put(req, _resp())
        time.sleep(0.02)
        assert cache.get(req) is None

    def test_custom_ttl_per_put(self):
        cache = ResponseCache(default_ttl=300)
        req = _req()
        cache.put(req, _resp(), ttl=0.01)
        time.sleep(0.02)
        assert cache.get(req) is None


class TestCacheLRU:
    def test_eviction_on_capacity(self):
        cache = ResponseCache(max_entries=2)
        r1, r2, r3 = _req("a"), _req("b"), _req("c")
        cache.put(r1, _resp())
        cache.put(r2, _resp())
        cache.put(r3, _resp())

        # r1 should have been evicted (oldest)
        assert cache.get(r1) is None
        assert cache.get(r2) is not None
        assert cache.get(r3) is not None
        assert cache.stats.evictions == 1

    def test_access_refreshes_lru_position(self):
        cache = ResponseCache(max_entries=2)
        r1, r2, r3 = _req("a"), _req("b"), _req("c")
        cache.put(r1, _resp())
        cache.put(r2, _resp())

        # Access r1 to move it to end
        cache.get(r1)

        # Now adding r3 should evict r2 (least recently used)
        cache.put(r3, _resp())
        assert cache.get(r1) is not None
        assert cache.get(r2) is None


class TestCacheOperations:
    def test_invalidate(self):
        cache = ResponseCache()
        req = _req()
        cache.put(req, _resp())
        assert cache.invalidate(req) is True
        assert cache.get(req) is None

    def test_invalidate_nonexistent(self):
        cache = ResponseCache()
        assert cache.invalidate(_req()) is False

    def test_clear(self):
        cache = ResponseCache()
        cache.put(_req("a"), _resp())
        cache.put(_req("b"), _resp())
        count = cache.clear()
        assert count == 2
        assert cache.get_stats()["entries"] == 0

    def test_bypass_tracking(self):
        cache = ResponseCache()
        cache.record_bypass()
        cache.record_bypass()
        assert cache.get_stats()["bypasses"] == 2
