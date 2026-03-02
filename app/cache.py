"""In-memory response cache for identical LLM requests.

Keyed on (model, messages, temperature, max_tokens, tools) — the fields that
deterministically influence the response. Cache is process-local and backed
by an LRU dict so memory stays bounded.

Usage from route handlers:

    from app.cache import response_cache

    hit = response_cache.get(canonical_request)
    if hit:
        return hit  # CanonicalResponse with cache_hit=True metadata

    response = await execute_with_v02_routing(...)
    response_cache.put(canonical_request, response)
"""

import hashlib
import json
import logging
import time
from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock

from app.models.canonical import (
    CanonicalRequest,
    CanonicalResponse,
)

logger = logging.getLogger(__name__)

DEFAULT_MAX_ENTRIES = 1024
DEFAULT_TTL_SECONDS = 300  # 5 minutes


@dataclass
class CacheEntry:
    response: CanonicalResponse
    created_at: float
    ttl: float
    hit_count: int = 0

    @property
    def expired(self) -> bool:
        return (time.time() - self.created_at) > self.ttl


@dataclass
class CacheStats:
    hits: int = 0
    misses: int = 0
    evictions: int = 0
    bypasses: int = 0
    entries: int = 0

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return self.hits / total if total > 0 else 0.0

    def to_dict(self) -> dict:
        return {
            "hits": self.hits,
            "misses": self.misses,
            "evictions": self.evictions,
            "bypasses": self.bypasses,
            "entries": self.entries,
            "hit_rate": round(self.hit_rate, 4),
        }


def _cache_key(request: CanonicalRequest) -> str:
    """Build a deterministic hash from the request fields that affect output."""
    key_parts = {
        "model": request.model,
        "messages": [
            {"role": m.role, "content": m.content, "name": m.name} for m in request.messages
        ],
        "temperature": request.temperature,
        "max_tokens": request.max_tokens,
        "top_p": request.top_p,
    }
    if request.system:
        key_parts["system"] = request.system
    if request.tools:
        key_parts["tools"] = [t.model_dump() for t in request.tools]
    if request.stop_sequences:
        key_parts["stop_sequences"] = request.stop_sequences

    raw = json.dumps(key_parts, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


class ResponseCache:
    """Thread-safe LRU response cache with TTL expiry."""

    def __init__(
        self,
        max_entries: int = DEFAULT_MAX_ENTRIES,
        default_ttl: float = DEFAULT_TTL_SECONDS,
    ):
        self._store: OrderedDict[str, CacheEntry] = OrderedDict()
        self._lock = Lock()
        self.max_entries = max_entries
        self.default_ttl = default_ttl
        self.stats = CacheStats()

    def get(self, request: CanonicalRequest) -> CanonicalResponse | None:
        key = _cache_key(request)
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self.stats.misses += 1
                return None

            if entry.expired:
                del self._store[key]
                self.stats.entries = len(self._store)
                self.stats.misses += 1
                return None

            # LRU: move to end
            self._store.move_to_end(key)
            entry.hit_count += 1
            self.stats.hits += 1

            # Return a copy with cache metadata
            cached = entry.response.model_copy()
            meta = dict(cached.routing_metadata or {})
            meta["cache_hit"] = True
            meta["cache_age_ms"] = int((time.time() - entry.created_at) * 1000)
            cached.routing_metadata = meta
            return cached

    def put(
        self,
        request: CanonicalRequest,
        response: CanonicalResponse,
        ttl: float | None = None,
    ) -> None:
        if response.error:
            return

        key = _cache_key(request)
        with self._lock:
            # Evict oldest if at capacity
            while len(self._store) >= self.max_entries:
                self._store.popitem(last=False)
                self.stats.evictions += 1

            self._store[key] = CacheEntry(
                response=response.model_copy(),
                created_at=time.time(),
                ttl=ttl if ttl is not None else self.default_ttl,
            )
            self.stats.entries = len(self._store)

    def invalidate(self, request: CanonicalRequest) -> bool:
        key = _cache_key(request)
        with self._lock:
            if key in self._store:
                del self._store[key]
                self.stats.entries = len(self._store)
                return True
            return False

    def clear(self) -> int:
        with self._lock:
            count = len(self._store)
            self._store.clear()
            self.stats.entries = 0
            return count

    def get_entry(self, request: CanonicalRequest) -> CacheEntry | None:
        """Get a raw cache entry (used by streaming replay)."""
        key = _cache_key(request)
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self.stats.misses += 1
                return None
            if entry.expired:
                del self._store[key]
                self.stats.entries = len(self._store)
                self.stats.misses += 1
                return None
            self._store.move_to_end(key)
            entry.hit_count += 1
            self.stats.hits += 1
            return entry

    def record_bypass(self):
        with self._lock:
            self.stats.bypasses += 1

    def get_stats(self) -> dict:
        with self._lock:
            return self.stats.to_dict()


def get_ttl_for_request(model: str, provider_id: str = "") -> float | None:
    """Resolve a TTL override for a model or provider.

    Checks the ``cache.ttl_overrides`` setting (JSON dict) with keys:
      - ``model:<name>``  → TTL in seconds for a specific model
      - ``provider:<id>`` → TTL in seconds for a specific provider

    Model-level overrides take priority.  Returns None to use the default.
    """
    overrides = _ttl_overrides_cache.get("overrides")
    if not overrides:
        return None
    # Model-specific first
    model_ttl = overrides.get(f"model:{model}")
    if model_ttl is not None:
        return float(model_ttl)
    # Provider-level fallback
    if provider_id:
        provider_ttl = overrides.get(f"provider:{provider_id}")
        if provider_ttl is not None:
            return float(provider_ttl)
    return None


# In-memory cache of the TTL overrides dict (reloaded via load_ttl_overrides)
_ttl_overrides_cache: dict = {}


async def load_ttl_overrides():
    """Load TTL overrides from the database into memory."""
    try:
        from app.db import get_setting

        raw = await get_setting("cache.ttl_overrides")
        if raw and isinstance(raw, str):
            import json as _json

            _ttl_overrides_cache["overrides"] = _json.loads(raw)
        elif isinstance(raw, dict):
            _ttl_overrides_cache["overrides"] = raw
        else:
            _ttl_overrides_cache["overrides"] = {}
    except Exception:
        _ttl_overrides_cache["overrides"] = {}


async def save_ttl_overrides(overrides: dict):
    """Persist TTL overrides to the database and refresh memory cache."""
    from app.db import set_setting

    await set_setting(
        "cache.ttl_overrides", overrides, description="Per-model/provider cache TTL overrides"
    )
    _ttl_overrides_cache["overrides"] = overrides


# Singleton instance used by route handlers
response_cache = ResponseCache()
