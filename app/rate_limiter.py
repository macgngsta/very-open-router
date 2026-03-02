"""Per-provider rate limiter with sliding-window RPM / TPM tracking.

Tracks requests-per-minute (RPM) and tokens-per-minute (TPM) per provider.
When a provider is near its limit the executor can:
  - pick an alternate key from a pool  (round-robin)
  - signal backpressure to the caller   (HTTP 429 with Retry-After)

Usage from the routing executor:

    from app.rate_limiter import rate_limiter

    ok, retry_after = rate_limiter.check(provider_id)
    if not ok:
        return 429, {"Retry-After": str(retry_after)}

    # … execute request …

    rate_limiter.record_request(provider_id, prompt_tokens=12, completion_tokens=30)
"""

import time
from collections import deque
from dataclasses import dataclass, field
from threading import Lock
from typing import Dict, Tuple

WINDOW_SECONDS = 60  # 1-minute sliding window


@dataclass
class _ProviderBucket:
    """Sliding-window counters for a single provider."""

    rpm_limit: int = 0  # 0 = unlimited
    tpm_limit: int = 0
    requests: deque = field(default_factory=deque)
    tokens: deque = field(default_factory=deque)

    def _prune(self, now: float):
        cutoff = now - WINDOW_SECONDS
        while self.requests and self.requests[0][0] < cutoff:
            self.requests.popleft()
        while self.tokens and self.tokens[0][0] < cutoff:
            self.tokens.popleft()

    def record(self, prompt_tokens: int = 0, completion_tokens: int = 0):
        now = time.time()
        self.requests.append((now,))
        total = prompt_tokens + completion_tokens
        if total > 0:
            self.tokens.append((now, total))

    def current_rpm(self) -> int:
        self._prune(time.time())
        return len(self.requests)

    def current_tpm(self) -> int:
        self._prune(time.time())
        return sum(t for _, t in self.tokens)

    def check(self) -> Tuple[bool, int]:
        """Return (allowed, retry_after_seconds).

        Returns (True, 0) if the request is within limits.
        """
        now = time.time()
        self._prune(now)

        if self.rpm_limit > 0 and len(self.requests) >= self.rpm_limit:
            oldest = self.requests[0][0]
            retry_after = max(1, int(oldest + WINDOW_SECONDS - now) + 1)
            return False, retry_after

        if self.tpm_limit > 0 and self.current_tpm() >= self.tpm_limit:
            oldest = self.tokens[0][0] if self.tokens else now
            retry_after = max(1, int(oldest + WINDOW_SECONDS - now) + 1)
            return False, retry_after

        return True, 0

    def stats(self) -> dict:
        self._prune(time.time())
        return {
            "rpm": len(self.requests),
            "rpm_limit": self.rpm_limit,
            "tpm": self.current_tpm(),
            "tpm_limit": self.tpm_limit,
            "rpm_pct": round(len(self.requests) / self.rpm_limit * 100, 1) if self.rpm_limit else 0,
            "tpm_pct": round(self.current_tpm() / self.tpm_limit * 100, 1) if self.tpm_limit else 0,
        }


class RateLimiter:
    """Thread-safe per-provider rate limiter."""

    def __init__(self):
        self._buckets: Dict[str, _ProviderBucket] = {}
        self._lock = Lock()

    def configure(
        self,
        provider_id: str,
        rpm_limit: int = 0,
        tpm_limit: int = 0,
    ):
        """Set or update limits for a provider.  0 = unlimited."""
        with self._lock:
            bucket = self._buckets.get(provider_id)
            if bucket is None:
                bucket = _ProviderBucket()
                self._buckets[provider_id] = bucket
            bucket.rpm_limit = rpm_limit
            bucket.tpm_limit = tpm_limit

    def check(self, provider_id: str) -> Tuple[bool, int]:
        """Check whether a request to *provider_id* is allowed."""
        with self._lock:
            bucket = self._buckets.get(provider_id)
            if bucket is None:
                return True, 0
            return bucket.check()

    def record_request(
        self,
        provider_id: str,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
    ):
        with self._lock:
            bucket = self._buckets.get(provider_id)
            if bucket is None:
                bucket = _ProviderBucket()
                self._buckets[provider_id] = bucket
            bucket.record(prompt_tokens, completion_tokens)

    def get_stats(self, provider_id: str) -> dict:
        with self._lock:
            bucket = self._buckets.get(provider_id)
            if not bucket:
                return {
                    "rpm": 0,
                    "rpm_limit": 0,
                    "tpm": 0,
                    "tpm_limit": 0,
                    "rpm_pct": 0,
                    "tpm_pct": 0,
                }
            return bucket.stats()

    def get_all_stats(self) -> Dict[str, dict]:
        with self._lock:
            return {pid: b.stats() for pid, b in self._buckets.items()}


# Singleton
rate_limiter = RateLimiter()
