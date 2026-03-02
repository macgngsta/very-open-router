"""Rolling latency tracker for providers.

Maintains a sliding window of health-check latency samples per provider
and computes p50/p95/avg on the fly.  Used by:
- failover.py  to deprioritize slow providers
- scoring.py   to feed latency into smart-mode candidate scoring
- admin API    to expose latency stats in the health dashboard
"""

import time
from collections import deque
from dataclasses import dataclass, field
from threading import Lock
from typing import Dict

WINDOW_SECONDS = 300  # 5-minute rolling window
MAX_SAMPLES = 200  # cap per provider to bound memory


@dataclass
class _ProviderWindow:
    samples: deque = field(default_factory=lambda: deque(maxlen=MAX_SAMPLES))

    def add(self, latency_ms: float, ts: float | None = None):
        self.samples.append((ts or time.time(), latency_ms))

    def _active(self, now: float) -> list[float]:
        cutoff = now - WINDOW_SECONDS
        return [lat for ts, lat in self.samples if ts >= cutoff]

    def stats(self) -> dict:
        now = time.time()
        values = self._active(now)
        if not values:
            return {"p50": None, "p95": None, "avg": None, "samples": 0}
        values.sort()
        n = len(values)
        return {
            "p50": values[n // 2],
            "p95": values[int(n * 0.95)] if n >= 2 else values[-1],
            "avg": round(sum(values) / n, 2),
            "samples": n,
        }


class LatencyTracker:
    """Thread-safe per-provider rolling latency window."""

    def __init__(self):
        self._providers: Dict[str, _ProviderWindow] = {}
        self._lock = Lock()

    def record(self, provider_id: str, latency_ms: float):
        with self._lock:
            if provider_id not in self._providers:
                self._providers[provider_id] = _ProviderWindow()
            self._providers[provider_id].add(latency_ms)

    def get_stats(self, provider_id: str) -> dict:
        with self._lock:
            pw = self._providers.get(provider_id)
            if not pw:
                return {"p50": None, "p95": None, "avg": None, "samples": 0}
            return pw.stats()

    def get_all_stats(self) -> Dict[str, dict]:
        with self._lock:
            return {pid: pw.stats() for pid, pw in self._providers.items()}

    def is_degraded(
        self,
        provider_id: str,
        threshold_ms: float = 5000.0,
    ) -> bool:
        """Return True if p95 latency exceeds *threshold_ms*."""
        stats = self.get_stats(provider_id)
        p95 = stats.get("p95")
        if p95 is None:
            return False
        return p95 > threshold_ms


# Singleton
latency_tracker = LatencyTracker()
