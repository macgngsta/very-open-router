"""Tests for startup credential validation (R5, R6)."""

import importlib

import pytest


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    """Ensure a clean environment for each test."""
    monkeypatch.delenv("ROUTER_ADMIN_TOKEN", raising=False)
    monkeypatch.delenv("ROUTER_COOKIE_SECRET", raising=False)


def _reload_app_module(monkeypatch, admin_token=None, cookie_secret=None):
    """Reload app.main with the given credentials to trigger startup checks."""
    if admin_token is not None:
        monkeypatch.setenv("ROUTER_ADMIN_TOKEN", admin_token)
    if cookie_secret is not None:
        monkeypatch.setenv("ROUTER_COOKIE_SECRET", cookie_secret)

    # Reload config to pick up new env vars
    import app.config

    importlib.reload(app.config)

    # Reload main to trigger the credential check at module level
    import app.main

    importlib.reload(app.main)
    return app.main


class TestPlaceholderTokenRejection:
    """R5: Refuse to start with placeholder admin token."""

    def test_rejects_env_example_placeholder(self, monkeypatch):
        with pytest.raises(RuntimeError, match="placeholder or is too short"):
            _reload_app_module(monkeypatch, admin_token="change-me-to-a-secure-token")

    def test_rejects_change_me(self, monkeypatch):
        with pytest.raises(RuntimeError, match="placeholder or is too short"):
            _reload_app_module(monkeypatch, admin_token="change-me")

    def test_rejects_your_token_here(self, monkeypatch):
        with pytest.raises(RuntimeError, match="placeholder or is too short"):
            _reload_app_module(monkeypatch, admin_token="your-token-here")

    def test_rejects_short_token(self, monkeypatch):
        with pytest.raises(RuntimeError, match="placeholder or is too short"):
            _reload_app_module(monkeypatch, admin_token="short")

    def test_rejects_case_insensitive(self, monkeypatch):
        with pytest.raises(RuntimeError, match="placeholder or is too short"):
            _reload_app_module(monkeypatch, admin_token="CHANGE-ME-TO-A-SECURE-TOKEN")

    def test_accepts_real_token(self, monkeypatch):
        app_main = _reload_app_module(
            monkeypatch,
            admin_token="a-real-secure-token-that-is-long-enough",
            cookie_secret="real-cookie-secret-value-here",
        )
        assert app_main is not None


class TestProxyOnlyMode:
    """R5: Proxy-only mode (no admin token) continues to work."""

    def test_starts_without_admin_token(self, monkeypatch):
        app_main = _reload_app_module(monkeypatch, admin_token=None)
        assert app_main is not None

    def test_no_credential_warnings_in_proxy_mode(self, monkeypatch, caplog):
        import logging

        with caplog.at_level(logging.WARNING):
            _reload_app_module(monkeypatch, admin_token=None)
        # Should not see cookie secret warning in proxy-only mode
        assert "ROUTER_COOKIE_SECRET not set; generated ephemeral" not in caplog.text


class TestEphemeralCookieSecret:
    """R5: Generate ephemeral cookie secret when admin is enabled but secret is missing."""

    def test_generates_ephemeral_when_missing(self, monkeypatch):
        _reload_app_module(
            monkeypatch,
            admin_token="a-real-secure-token-that-is-long-enough",
            cookie_secret=None,
        )

        # Verify the secret was actually set (ephemeral generation)
        from app.config import settings

        assert settings.router_cookie_secret is not None
        assert len(settings.router_cookie_secret) > 0

    def test_uses_provided_cookie_secret(self, monkeypatch):
        _reload_app_module(
            monkeypatch,
            admin_token="a-real-secure-token-that-is-long-enough",
            cookie_secret="my-explicit-cookie-secret-value",
        )

        from app.config import settings

        assert settings.router_cookie_secret == "my-explicit-cookie-secret-value"
