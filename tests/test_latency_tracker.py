"""Unit tests for the rolling latency tracker."""

import time

from app.latency_tracker import LatencyTracker


class TestLatencyTracker:
    def test_empty_stats(self):
        t = LatencyTracker()
        stats = t.get_stats("openai")
        assert stats["p50"] is None
        assert stats["samples"] == 0

    def test_record_and_stats(self):
        t = LatencyTracker()
        for ms in [100, 200, 300, 400, 500]:
            t.record("openai", ms)
        stats = t.get_stats("openai")
        assert stats["samples"] == 5
        assert stats["p50"] == 300
        assert stats["avg"] == 300.0

    def test_p95_with_enough_samples(self):
        t = LatencyTracker()
        for i in range(100):
            t.record("openai", float(i + 1))
        stats = t.get_stats("openai")
        assert stats["p95"] == 96  # 95th percentile of 1..100
        assert stats["p50"] == 51

    def test_separate_providers(self):
        t = LatencyTracker()
        t.record("openai", 100.0)
        t.record("anthropic", 500.0)
        assert t.get_stats("openai")["avg"] == 100.0
        assert t.get_stats("anthropic")["avg"] == 500.0

    def test_is_degraded(self):
        t = LatencyTracker()
        for _ in range(5):
            t.record("slow", 6000.0)
        assert t.is_degraded("slow", threshold_ms=5000.0) is True
        assert t.is_degraded("slow", threshold_ms=10000.0) is False

    def test_not_degraded_when_no_data(self):
        t = LatencyTracker()
        assert t.is_degraded("unknown") is False

    def test_get_all_stats(self):
        t = LatencyTracker()
        t.record("a", 100.0)
        t.record("b", 200.0)
        all_stats = t.get_all_stats()
        assert "a" in all_stats
        assert "b" in all_stats
        assert all_stats["a"]["samples"] == 1

    def test_expired_samples_pruned(self):
        from app.latency_tracker import _ProviderWindow

        pw = _ProviderWindow()
        old_ts = time.time() - 600  # 10 min ago — outside 5-min window
        pw.add(100.0, ts=old_ts)
        pw.add(200.0, ts=time.time())
        stats = pw.stats()
        assert stats["samples"] == 1
        assert stats["avg"] == 200.0
