"""Tests for v0.2 failover routing mode (app/routing/failover.py)."""

import pytest
from app.routing.failover import (
    route_failover,
    build_failover_chain,
    is_retryable_error,
    determine_logical_model
)
from app.models.canonical import CanonicalRequest, CanonicalMessage


@pytest.mark.asyncio
class TestFailoverRouting:
    """Test failover routing mode functionality."""

    async def test_build_failover_chain_ordered_by_priority(
        self, mock_config_snapshot
    ):
        """Test that failover chain is built and ordered by priority."""
        settings_snapshot = {
            "routing.failover.per_attempt_timeout_ms": 120000,
            "routing.failover.max_attempts": 0
        }

        health_states = {
            "openai-test": {"ok": True},
            "anthropic-test": {"ok": True}
        }

        chain = await build_failover_chain(
            "mid", mock_config_snapshot, health_states, settings_snapshot
        )

        # Should have 2 candidates for mid tier
        assert len(chain) == 2

        # Should be ordered by priority (lower priority numbers first - ascending sort)
        # anthropic-test has priority 95, openai-test has priority 100
        assert chain[0][0] == "anthropic-test"
        assert chain[0][1] == "claude-3-haiku"
        assert chain[1][0] == "openai-test"
        assert chain[1][1] == "gpt-4o-mini"

    async def test_build_failover_chain_filters_disabled(
        self, mock_config_snapshot
    ):
        """Test that disabled providers are excluded from chain."""
        settings_snapshot = {
            "routing.failover.per_attempt_timeout_ms": 120000,
            "routing.failover.max_attempts": 0
        }

        # Disable anthropic provider
        mock_config_snapshot.providers["anthropic-test"].enabled = False

        health_states = {
            "openai-test": {"ok": True},
            "anthropic-test": {"ok": True}
        }

        chain = await build_failover_chain(
            "mid", mock_config_snapshot, health_states, settings_snapshot
        )

        # Should only have openai candidate
        assert len(chain) == 1
        assert chain[0][0] == "openai-test"

    async def test_build_failover_chain_includes_unhealthy(
        self, mock_config_snapshot
    ):
        """Test that unhealthy providers are included in chain (failover will try them anyway)."""
        settings_snapshot = {
            "routing.failover.per_attempt_timeout_ms": 120000,
            "routing.failover.max_attempts": 0
        }

        health_states = {
            "openai-test": {"ok": False},  # Unhealthy
            "anthropic-test": {"ok": True}
        }

        chain = await build_failover_chain(
            "mid", mock_config_snapshot, health_states, settings_snapshot
        )

        # Should have both candidates (unhealthy providers included in failover chain)
        assert len(chain) == 2
        # Healthy provider should come first (anthropic has lower priority 95)
        assert chain[0][0] == "anthropic-test"
        assert chain[1][0] == "openai-test"

    async def test_route_failover_returns_chain(
        self, mock_config_snapshot
    ):
        """Test that route_failover returns logical model, first provider, and chain."""
        request = CanonicalRequest(
            request_id="test-failover-1",
            ingress_protocol="openai_chat",
            model="high",
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        settings_snapshot = {
            "routing.default_logical_model.by_ingress": {"openai_chat": "low"},
            "routing.failover.per_attempt_timeout_ms": 120000,
            "routing.failover.max_attempts": 0
        }

        health_states = {
            "openai-test": {"ok": True},
            "anthropic-test": {"ok": True}
        }

        logical_model, first_provider, chain = await route_failover(
            request, settings_snapshot, mock_config_snapshot, health_states
        )

        assert logical_model == "high"
        assert first_provider == "anthropic-test"  # Lower priority, comes first
        assert len(chain) == 2  # Both providers have high tier
        assert all(len(item) == 2 for item in chain)  # Each item is (provider_id, model_id)
        assert chain[0] == (first_provider, "claude-3-opus")

    async def test_determine_logical_model_explicit(
        self, mock_config_snapshot
    ):
        """Test that explicit logical model in request is used."""
        request = CanonicalRequest(
            request_id="test-failover-2",
            ingress_protocol="openai_chat",
            model="high",  # Explicit logical model
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        settings_snapshot = {
            "routing.default_logical_model.by_ingress": {"openai_chat": "low"}
        }

        logical_model = await determine_logical_model(
            request, settings_snapshot, mock_config_snapshot
        )

        assert logical_model == "high"

    async def test_determine_logical_model_default_fallback(
        self, mock_config_snapshot
    ):
        """Test that default logical model is used for unknown models."""
        request = CanonicalRequest(
            request_id="test-failover-3",
            ingress_protocol="openai_chat",
            model="unknown-model",
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        settings_snapshot = {
            "routing.default_logical_model.by_ingress": {"openai_chat": "mid"}
        }

        logical_model = await determine_logical_model(
            request, settings_snapshot, mock_config_snapshot
        )

        assert logical_model == "mid"

    def test_is_retryable_error_network_errors(self):
        """Test that network errors are retryable."""
        settings_snapshot = {
            "routing.failover.retryable_status_codes": [429, 500, 502, 503, 504],
            "routing.failover.non_retryable_status_codes": [400, 401, 403, 404, 422]
        }

        # Network errors should be retryable
        assert is_retryable_error(None, "network_error", settings_snapshot) is True
        assert is_retryable_error(None, "timeout", settings_snapshot) is True
        assert is_retryable_error(None, "connection_error", settings_snapshot) is True

    def test_is_retryable_error_status_codes(self):
        """Test that configured status codes are retryable."""
        settings_snapshot = {
            "routing.failover.retryable_status_codes": [429, 500, 502, 503, 504],
            "routing.failover.non_retryable_status_codes": [400, 401, 403, 404, 422]
        }

        # Retryable status codes
        assert is_retryable_error(429, None, settings_snapshot) is True
        assert is_retryable_error(500, None, settings_snapshot) is True
        assert is_retryable_error(502, None, settings_snapshot) is True
        assert is_retryable_error(503, None, settings_snapshot) is True
        assert is_retryable_error(504, None, settings_snapshot) is True

        # Non-retryable status codes
        assert is_retryable_error(400, None, settings_snapshot) is False
        assert is_retryable_error(401, None, settings_snapshot) is False
        assert is_retryable_error(403, None, settings_snapshot) is False
        assert is_retryable_error(404, None, settings_snapshot) is False
        assert is_retryable_error(422, None, settings_snapshot) is False

    def test_is_retryable_error_default_behavior(self):
        """Test default retryability for unconfigured codes."""
        settings_snapshot = {
            "routing.failover.retryable_status_codes": [429, 500],
            "routing.failover.non_retryable_status_codes": [400, 401]
        }

        # 5xx codes not in list should default to retryable
        assert is_retryable_error(501, None, settings_snapshot) is True
        assert is_retryable_error(505, None, settings_snapshot) is True

        # 4xx codes not in list should default to non-retryable
        assert is_retryable_error(402, None, settings_snapshot) is False
        assert is_retryable_error(405, None, settings_snapshot) is False

    async def test_empty_chain_raises_error(
        self, mock_config_snapshot
    ):
        """Test that error is raised when no failover candidates available."""
        request = CanonicalRequest(
            request_id="test-empty-chain",
            ingress_protocol="openai_chat",
            model="nonexistent",  # Logical model that doesn't exist
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        settings_snapshot = {
            "routing.default_logical_model.by_ingress": {"openai_chat": "nonexistent"},
            "routing.failover.per_attempt_timeout_ms": 120000,
            "routing.failover.max_attempts": 0
        }

        health_states = {
            "openai-test": {"ok": True},
            "anthropic-test": {"ok": True}
        }

        # route_failover should raise ValueError when chain is empty
        with pytest.raises(ValueError, match="No failover candidates"):
            await route_failover(
                request, settings_snapshot, mock_config_snapshot, health_states
            )
