"""Tests for v0.2 routing mode detection (app/routing/modes.py)."""

import pytest
from app.routing.modes import determine_routing_mode, RoutingMode
from app.models.canonical import CanonicalRequest, CanonicalMessage


@pytest.mark.asyncio
class TestRoutingModeDetection:
    """Test routing mode detection with precedence."""

    async def test_global_default_mode(self):
        """Test that global default mode is used when no overrides present."""
        request = CanonicalRequest(
            request_id="test-1",
            ingress_protocol="openai_chat",
            model="low",
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        settings_snapshot = {
            "routing.mode.global": "smart",
            "routing.mode.by_ingress": {}
        }

        mode = await determine_routing_mode(request, settings_snapshot)
        assert mode == RoutingMode.SMART

    async def test_per_ingress_mode_override(self):
        """Test that per-ingress mode overrides global default."""
        request = CanonicalRequest(
            request_id="test-2",
            ingress_protocol="openai_chat",
            model="low",
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        settings_snapshot = {
            "routing.mode.global": "smart",
            "routing.mode.by_ingress": {
                "openai_chat": "failover"
            }
        }

        mode = await determine_routing_mode(request, settings_snapshot)
        assert mode == RoutingMode.FAILOVER

    async def test_per_request_mode_override(self):
        """Test that per-request mode override takes highest precedence."""
        request = CanonicalRequest(
            request_id="test-3",
            ingress_protocol="openai_chat",
            model="low",
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False,
            forced_mode="passthrough"  # Per-request override
        )

        settings_snapshot = {
            "routing.mode.global": "smart",
            "routing.mode.by_ingress": {
                "openai_chat": "failover"
            }
        }

        mode = await determine_routing_mode(request, settings_snapshot)
        assert mode == RoutingMode.PASSTHROUGH

    async def test_invalid_mode_falls_back_to_global(self):
        """Test that invalid mode falls back to global default."""
        request = CanonicalRequest(
            request_id="test-4",
            ingress_protocol="openai_chat",
            model="low",
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False,
            forced_mode="invalid_mode"
        )

        settings_snapshot = {
            "routing.mode.global": "smart",
            "routing.mode.by_ingress": {}
        }

        mode = await determine_routing_mode(request, settings_snapshot)
        assert mode == RoutingMode.SMART

    async def test_mode_precedence_order(self):
        """Test complete precedence: per-request > per-ingress > global."""
        # Test per-ingress overrides global
        request = CanonicalRequest(
            request_id="test-5a",
            ingress_protocol="anthropic_messages",
            model="mid",
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        settings_snapshot = {
            "routing.mode.global": "smart",
            "routing.mode.by_ingress": {
                "anthropic_messages": "passthrough"
            }
        }

        mode = await determine_routing_mode(request, settings_snapshot)
        assert mode == RoutingMode.PASSTHROUGH

        # Test per-request overrides both
        request.forced_mode = "failover"
        mode = await determine_routing_mode(request, settings_snapshot)
        assert mode == RoutingMode.FAILOVER
