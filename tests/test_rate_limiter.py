"""Unit tests for the per-provider rate limiter."""

from app.rate_limiter import RateLimiter


class TestRateLimiterBasic:
    def test_unlimited_always_allowed(self):
        rl = RateLimiter()
        for _ in range(100):
            ok, _ = rl.check("openai")
            assert ok is True
            rl.record_request("openai", 100, 50)

    def test_rpm_limit_enforced(self):
        rl = RateLimiter()
        rl.configure("openai", rpm_limit=3)

        for _ in range(3):
            ok, _ = rl.check("openai")
            assert ok is True
            rl.record_request("openai")

        ok, retry_after = rl.check("openai")
        assert ok is False
        assert retry_after > 0

    def test_tpm_limit_enforced(self):
        rl = RateLimiter()
        rl.configure("openai", tpm_limit=100)

        rl.record_request("openai", prompt_tokens=50, completion_tokens=40)
        ok, _ = rl.check("openai")
        assert ok is True

        rl.record_request("openai", prompt_tokens=20, completion_tokens=0)
        ok, retry_after = rl.check("openai")
        assert ok is False
        assert retry_after > 0

    def test_separate_providers(self):
        rl = RateLimiter()
        rl.configure("slow", rpm_limit=1)

        rl.record_request("slow")
        ok, _ = rl.check("slow")
        assert ok is False

        # Different provider unaffected
        ok, _ = rl.check("fast")
        assert ok is True


class TestRateLimiterStats:
    def test_stats_empty(self):
        rl = RateLimiter()
        stats = rl.get_stats("openai")
        assert stats["rpm"] == 0
        assert stats["tpm"] == 0

    def test_stats_after_requests(self):
        rl = RateLimiter()
        rl.configure("openai", rpm_limit=100, tpm_limit=10000)
        rl.record_request("openai", 50, 30)
        rl.record_request("openai", 20, 10)

        stats = rl.get_stats("openai")
        assert stats["rpm"] == 2
        assert stats["tpm"] == 110  # 50+30 + 20+10
        assert stats["rpm_limit"] == 100
        assert stats["tpm_limit"] == 10000

    def test_get_all_stats(self):
        rl = RateLimiter()
        rl.record_request("a")
        rl.record_request("b")
        all_stats = rl.get_all_stats()
        assert "a" in all_stats
        assert "b" in all_stats


class TestRateLimiterConfigure:
    def test_update_limits(self):
        rl = RateLimiter()
        rl.configure("openai", rpm_limit=10)
        assert rl.get_stats("openai")["rpm_limit"] == 10

        rl.configure("openai", rpm_limit=50, tpm_limit=1000)
        stats = rl.get_stats("openai")
        assert stats["rpm_limit"] == 50
        assert stats["tpm_limit"] == 1000
