"""Tests for API key pool."""

from app.key_pool import KeyPool, _ProviderPool


class TestProviderPool:
    def test_round_robin(self):
        pool = _ProviderPool(["k1", "k2", "k3"])
        assert pool.next() == "k1"
        assert pool.next() == "k2"
        assert pool.next() == "k3"
        assert pool.next() == "k1"

    def test_empty(self):
        pool = _ProviderPool([])
        assert pool.next() is None

    def test_single_key(self):
        pool = _ProviderPool(["only"])
        assert pool.next() == "only"
        assert pool.next() == "only"

    def test_size(self):
        pool = _ProviderPool(["a", "b"])
        assert pool.size == 2


class TestKeyPool:
    def test_configure_and_next(self):
        kp = KeyPool()
        kp.configure("openai", ["k1", "k2"])
        assert kp.next_key("openai") == "k1"
        assert kp.next_key("openai") == "k2"
        assert kp.next_key("openai") == "k1"

    def test_unconfigured_returns_none(self):
        kp = KeyPool()
        assert kp.next_key("nonexistent") is None

    def test_multiple_providers(self):
        kp = KeyPool()
        kp.configure("openai", ["ok1", "ok2"])
        kp.configure("anthropic", ["ak1"])
        assert kp.next_key("openai") == "ok1"
        assert kp.next_key("anthropic") == "ak1"
        assert kp.next_key("openai") == "ok2"
        assert kp.next_key("anthropic") == "ak1"

    def test_reconfigure_resets(self):
        kp = KeyPool()
        kp.configure("openai", ["k1", "k2"])
        kp.next_key("openai")  # k1
        kp.configure("openai", ["new1", "new2", "new3"])
        assert kp.next_key("openai") == "new1"

    def test_stats(self):
        kp = KeyPool()
        kp.configure("openai", ["k1", "k2"])
        stats = kp.get_stats("openai")
        assert stats["pool_size"] == 2

    def test_all_stats(self):
        kp = KeyPool()
        kp.configure("a", ["1", "2"])
        kp.configure("b", ["3"])
        all_stats = kp.get_all_stats()
        assert all_stats["a"]["pool_size"] == 2
        assert all_stats["b"]["pool_size"] == 1
