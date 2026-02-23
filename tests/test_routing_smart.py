"""Tests for v0.2 smart routing mode (app/routing/smart_routing.py)."""

import pytest
from unittest.mock import AsyncMock, patch
from app.routing.smart_routing import route_smart
from app.models.canonical import CanonicalRequest, CanonicalMessage


@pytest.mark.asyncio
class TestSmartRouting:
    """Test smart routing mode functionality."""

    async def test_explicit_tier_request_low(
        self, mock_config_snapshot
    ):
        """Test explicit low tier request skips classifier."""
        request = CanonicalRequest(
            request_id="test-smart-1",
            ingress_protocol="openai_chat",
            model="low",  # Explicit tier
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        settings_snapshot = {
            "routing.default_logical_model.by_ingress": {"openai_chat": "low"},
            "routing.smart.classifier_enabled": True,
            "routing.smart.weights": {"cost": 0.5, "latency": 0.3, "error": 0.2},
            "routing.smart.fallback_tier_when_classifier_down": "mid",
            "routing.smart.tier_fallback_order": ["local", "mid", "premium"]
        }

        health_states = {
            "openai-test": {"ok": True},
            "anthropic-test": {"ok": True}
        }

        logical_model, candidates, classification = await route_smart(
            request, settings_snapshot, mock_config_snapshot, health_states
        )

        assert logical_model == "low"
        assert len(candidates) == 1
        assert candidates[0][0] == "openai-test"
        assert candidates[0][1] == "gpt-3.5-turbo"
        assert classification["explicit_tier"] is True
        assert classification["tier"] == "low"

    async def test_explicit_tier_request_mid(
        self, mock_config_snapshot
    ):
        """Test explicit mid tier request returns multiple candidates."""
        request = CanonicalRequest(
            request_id="test-smart-2",
            ingress_protocol="openai_chat",
            model="mid",
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        settings_snapshot = {
            "routing.default_logical_model.by_ingress": {"openai_chat": "low"},
            "routing.smart.classifier_enabled": True,
            "routing.smart.weights": {"cost": 0.5, "latency": 0.3, "error": 0.2},
            "routing.smart.fallback_tier_when_classifier_down": "mid",
            "routing.smart.tier_fallback_order": ["local", "mid", "premium"]
        }

        health_states = {
            "openai-test": {"ok": True},
            "anthropic-test": {"ok": True}
        }

        logical_model, candidates, classification = await route_smart(
            request, settings_snapshot, mock_config_snapshot, health_states
        )

        assert logical_model == "mid"
        assert len(candidates) == 2  # Both openai and anthropic mid tier
        assert classification["explicit_tier"] is True
        assert classification["tier"] == "mid"

    async def test_explicit_tier_request_high(
        self, mock_config_snapshot
    ):
        """Test explicit high tier request."""
        request = CanonicalRequest(
            request_id="test-smart-3",
            ingress_protocol="openai_chat",
            model="high",
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        settings_snapshot = {
            "routing.default_logical_model.by_ingress": {"openai_chat": "low"},
            "routing.smart.classifier_enabled": True,
            "routing.smart.weights": {"cost": 0.5, "latency": 0.3, "error": 0.2},
            "routing.smart.fallback_tier_when_classifier_down": "mid",
            "routing.smart.tier_fallback_order": ["local", "mid", "premium"]
        }

        health_states = {
            "openai-test": {"ok": True},
            "anthropic-test": {"ok": True}
        }

        logical_model, candidates, classification = await route_smart(
            request, settings_snapshot, mock_config_snapshot, health_states
        )

        assert logical_model == "high"
        assert len(candidates) == 2  # Both openai and anthropic high tier
        assert classification["explicit_tier"] is True

    async def test_classifier_disabled_uses_fallback(
        self, mock_config_snapshot
    ):
        """Test that fallback tier is used when classifier is disabled."""
        request = CanonicalRequest(
            request_id="test-smart-4",
            ingress_protocol="openai_chat",
            model="unknown-model",  # Not a known logical model
            messages=[CanonicalMessage(role="user", content="Complex task")],
            stream=False
        )

        settings_snapshot = {
            "routing.default_logical_model.by_ingress": {"openai_chat": "mid"},
            "routing.smart.classifier_enabled": False,  # Classifier disabled
            "routing.smart.weights": {"cost": 0.5, "latency": 0.3, "error": 0.2},
            "routing.smart.fallback_tier_when_classifier_down": "mid",
            "routing.smart.tier_fallback_order": ["local", "mid", "premium"]
        }

        health_states = {
            "openai-test": {"ok": True},
            "anthropic-test": {"ok": True}
        }

        logical_model, candidates, classification = await route_smart(
            request, settings_snapshot, mock_config_snapshot, health_states
        )

        # Should use fallback tier since classifier disabled
        assert logical_model == "mid"
        assert len(candidates) > 0
        assert classification["used_classifier"] is False
        assert classification["tier"] == "mid"

    async def test_disabled_provider_filtered(
        self, mock_config_snapshot
    ):
        """Test that disabled providers are filtered out."""
        request = CanonicalRequest(
            request_id="test-smart-5",
            ingress_protocol="openai_chat",
            model="mid",
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        settings_snapshot = {
            "routing.default_logical_model.by_ingress": {"openai_chat": "low"},
            "routing.smart.classifier_enabled": False,
            "routing.smart.weights": {"cost": 0.5, "latency": 0.3, "error": 0.2},
            "routing.smart.fallback_tier_when_classifier_down": "mid",
            "routing.smart.tier_fallback_order": ["local", "mid", "premium"]
        }

        # Disable anthropic provider
        mock_config_snapshot.providers["anthropic-test"].enabled = False

        health_states = {
            "openai-test": {"ok": True},
            "anthropic-test": {"ok": True}
        }

        logical_model, candidates, classification = await route_smart(
            request, settings_snapshot, mock_config_snapshot, health_states
        )

        assert logical_model == "mid"
        # Should only have openai candidate since anthropic is disabled
        assert len(candidates) == 1
        assert candidates[0][0] == "openai-test"

    async def test_unhealthy_provider_penalized(
        self, mock_config_snapshot
    ):
        """Test that unhealthy providers get scoring penalty."""
        request = CanonicalRequest(
            request_id="test-smart-6",
            ingress_protocol="openai_chat",
            model="mid",
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        settings_snapshot = {
            "routing.default_logical_model.by_ingress": {"openai_chat": "low"},
            "routing.smart.classifier_enabled": False,
            "routing.smart.weights": {"cost": 0.5, "latency": 0.3, "error": 0.2},
            "routing.smart.fallback_tier_when_classifier_down": "mid",
            "routing.smart.tier_fallback_order": ["local", "mid", "premium"]
        }

        health_states = {
            "openai-test": {"ok": False},  # Unhealthy
            "anthropic-test": {"ok": True}
        }

        logical_model, candidates, classification = await route_smart(
            request, settings_snapshot, mock_config_snapshot, health_states
        )

        assert logical_model == "mid"
        assert len(candidates) == 2

        # Candidates sorted by score (lower is better)
        # Unhealthy provider should be last
        healthy_providers = [c[0] for c in candidates if health_states[c[0]]["ok"]]
        assert candidates[0][0] in healthy_providers

    async def test_no_candidates_raises_error(
        self, mock_config_snapshot
    ):
        """Test that error is raised when no candidates available."""
        request = CanonicalRequest(
            request_id="test-smart-7",
            ingress_protocol="openai_chat",
            model="nonexistent",
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        settings_snapshot = {
            "routing.default_logical_model.by_ingress": {"openai_chat": "nonexistent"},
            "routing.smart.classifier_enabled": False,
            "routing.smart.weights": {"cost": 0.5, "latency": 0.3, "error": 0.2},
            "routing.smart.fallback_tier_when_classifier_down": "mid",
            "routing.smart.tier_fallback_order": ["local", "mid", "premium"]
        }

        health_states = {
            "openai-test": {"ok": True},
            "anthropic-test": {"ok": True}
        }

        with pytest.raises(ValueError, match="No candidates"):
            await route_smart(
                request, settings_snapshot, mock_config_snapshot, health_states
            )
