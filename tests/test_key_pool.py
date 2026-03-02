"""Tests for API key pool with weights, cooldowns, and auto-disable."""

import time

from app.key_pool import DEFAULT_429_COOLDOWN, KeyPool, _KeyEntry, _ProviderPool


class TestKeyEntry:
    def test_available_by_default(self):
        e = _KeyEntry(key="k1")
        assert e.available is True

    def test_disabled_not_available(self):
        e = _KeyEntry(key="k1", disabled=True)
        assert e.available is False

    def test_cooldown_not_available(self):
        e = _KeyEntry(key="k1", cooldown_until=time.time() + 100)
        assert e.available is False

    def test_expired_cooldown_available(self):
        e = _KeyEntry(key="k1", cooldown_until=time.time() - 1)
        assert e.available is True


class TestProviderPool:
    def test_round_robin(self):
        entries = [_KeyEntry(key="k1"), _KeyEntry(key="k2"), _KeyEntry(key="k3")]
        pool = _ProviderPool(entries)
        assert pool.next() == "k1"
        assert pool.next() == "k2"
        assert pool.next() == "k3"
        assert pool.next() == "k1"

    def test_empty(self):
        pool = _ProviderPool([])
        assert pool.next() is None

    def test_single_key(self):
        pool = _ProviderPool([_KeyEntry(key="only")])
        assert pool.next() == "only"
        assert pool.next() == "only"

    def test_weighted_distribution(self):
        entries = [_KeyEntry(key="heavy", weight=3), _KeyEntry(key="light", weight=1)]
        pool = _ProviderPool(entries)
        # Rotation: heavy, heavy, heavy, light
        results = [pool.next() for _ in range(8)]
        assert results.count("heavy") == 6
        assert results.count("light") == 2

    def test_skip_disabled_key(self):
        entries = [
            _KeyEntry(key="dead", disabled=True),
            _KeyEntry(key="alive"),
        ]
        pool = _ProviderPool(entries)
        assert pool.next() == "alive"
        assert pool.next() == "alive"

    def test_skip_cooled_down_key(self):
        entries = [
            _KeyEntry(key="hot", cooldown_until=time.time() + 100),
            _KeyEntry(key="cool"),
        ]
        pool = _ProviderPool(entries)
        assert pool.next() == "cool"
        assert pool.next() == "cool"

    def test_all_disabled_returns_none(self):
        entries = [
            _KeyEntry(key="k1", disabled=True),
            _KeyEntry(key="k2", disabled=True),
        ]
        pool = _ProviderPool(entries)
        assert pool.next() is None

    def test_all_cooled_returns_soonest(self):
        now = time.time()
        entries = [
            _KeyEntry(key="later", cooldown_until=now + 100),
            _KeyEntry(key="sooner", cooldown_until=now + 10),
        ]
        pool = _ProviderPool(entries)
        assert pool.next() == "sooner"

    def test_report_401_disables_key(self):
        entries = [_KeyEntry(key="k1"), _KeyEntry(key="k2")]
        pool = _ProviderPool(entries)
        pool.report_error("k1", 401)
        assert pool._key_map["k1"].disabled is True
        assert pool._key_map["k1"].disabled_reason is not None

    def test_report_403_disables_key(self):
        entries = [_KeyEntry(key="k1")]
        pool = _ProviderPool(entries)
        pool.report_error("k1", 403)
        assert pool._key_map["k1"].disabled is True

    def test_report_429_sets_cooldown(self):
        entries = [_KeyEntry(key="k1")]
        pool = _ProviderPool(entries)
        pool.report_error("k1", 429, retry_after=30)
        assert pool._key_map["k1"].cooldown_until > time.time()
        assert not pool._key_map["k1"].disabled

    def test_report_429_default_cooldown(self):
        entries = [_KeyEntry(key="k1")]
        pool = _ProviderPool(entries)
        pool.report_error("k1", 429)
        expected_min = time.time() + DEFAULT_429_COOLDOWN - 2
        assert pool._key_map["k1"].cooldown_until >= expected_min

    def test_re_enable(self):
        entries = [_KeyEntry(key="k1", disabled=True, disabled_reason="test")]
        pool = _ProviderPool(entries)
        pool.re_enable("k1")
        assert pool._key_map["k1"].disabled is False
        assert pool._key_map["k1"].disabled_reason is None

    def test_available_count(self):
        entries = [
            _KeyEntry(key="k1"),
            _KeyEntry(key="k2", disabled=True),
            _KeyEntry(key="k3"),
        ]
        pool = _ProviderPool(entries)
        assert pool.available_count == 2

    def test_get_key_statuses(self):
        entries = [_KeyEntry(key="sk-abc123def456", label="prod", weight=2, db_id=1)]
        pool = _ProviderPool(entries)
        statuses = pool.get_key_statuses()
        assert len(statuses) == 1
        s = statuses[0]
        assert s["label"] == "prod"
        assert s["weight"] == 2
        assert s["key_suffix"] == "...f456"
        assert s["available"] is True


class TestKeyPool:
    def test_configure_and_next(self):
        kp = KeyPool()
        kp.configure("openai", [_KeyEntry(key="k1"), _KeyEntry(key="k2")])
        assert kp.next_key("openai") == "k1"
        assert kp.next_key("openai") == "k2"
        assert kp.next_key("openai") == "k1"

    def test_unconfigured_returns_none(self):
        kp = KeyPool()
        assert kp.next_key("nonexistent") is None

    def test_report_key_error_propagates(self):
        kp = KeyPool()
        kp.configure("openai", [_KeyEntry(key="k1"), _KeyEntry(key="k2")])
        kp.report_key_error("openai", "k1", 401)
        assert kp.next_key("openai") == "k2"
        assert kp.next_key("openai") == "k2"

    def test_429_rotates_to_next(self):
        kp = KeyPool()
        kp.configure("openai", [_KeyEntry(key="k1"), _KeyEntry(key="k2")])
        kp.report_key_error("openai", "k1", 429, retry_after=60)
        assert kp.next_key("openai") == "k2"

    def test_stats_include_key_status(self):
        kp = KeyPool()
        kp.configure("openai", [_KeyEntry(key="k1", label="primary")])
        stats = kp.get_stats("openai")
        assert stats["pool_size"] == 1
        assert stats["available"] == 1
        assert len(stats["keys"]) == 1

    def test_all_stats(self):
        kp = KeyPool()
        kp.configure("a", [_KeyEntry(key="1"), _KeyEntry(key="2")])
        kp.configure("b", [_KeyEntry(key="3")])
        all_stats = kp.get_all_stats()
        assert all_stats["a"]["pool_size"] == 2
        assert all_stats["b"]["pool_size"] == 1
