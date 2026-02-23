"""Tests for v0.2 passthrough routing mode (app/routing/passthrough.py)."""

import pytest
from app.routing.passthrough import (
    route_passthrough,
    get_passthrough_provider,
    map_passthrough_model
)
from app.models.canonical import CanonicalRequest, CanonicalMessage


@pytest.mark.asyncio
class TestPassthroughRouting:
    """Test passthrough routing mode functionality."""

    async def test_route_passthrough_returns_provider_and_model(
        self
    ):
        """Test that passthrough returns provider, model, and None for logical model."""
        request = CanonicalRequest(
            request_id="test-pass-1",
            ingress_protocol="openai_chat",
            model="gpt-4",
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        settings_snapshot = {
            "routing.passthrough.provider_by_ingress": {
                "openai_chat": "openai-test"
            },
            "routing.passthrough.model_map.by_ingress": {
                "openai_chat": {}
            }
        }

        config_snapshot = None  # Not used in passthrough

        provider_id, model_id, logical_model = await route_passthrough(
            request, settings_snapshot, config_snapshot
        )

        assert provider_id == "openai-test"
        assert model_id == "gpt-4"  # No mapping, so same as requested
        assert logical_model is None

    async def test_get_passthrough_provider_configured(
        self
    ):
        """Test that configured provider is returned."""
        settings_snapshot = {
            "routing.passthrough.provider_by_ingress": {
                "openai_chat": "openai-test",
                "anthropic_messages": "anthropic-test"
            }
        }

        provider = await get_passthrough_provider("openai_chat", settings_snapshot)
        assert provider == "openai-test"

        provider = await get_passthrough_provider("anthropic_messages", settings_snapshot)
        assert provider == "anthropic-test"

    async def test_get_passthrough_provider_not_configured(
        self
    ):
        """Test that None is returned when provider not configured for ingress."""
        settings_snapshot = {
            "routing.passthrough.provider_by_ingress": {}
        }

        provider = await get_passthrough_provider("openai_chat", settings_snapshot)
        assert provider is None

    async def test_map_passthrough_model_no_mapping(
        self
    ):
        """Test that requested model is returned when no mapping exists."""
        settings_snapshot = {
            "routing.passthrough.model_map.by_ingress": {
                "openai_chat": {}
            }
        }

        mapped_model = await map_passthrough_model(
            "openai_chat", "gpt-4", settings_snapshot
        )

        assert mapped_model == "gpt-4"

    async def test_map_passthrough_model_with_mapping(
        self
    ):
        """Test that model is mapped when mapping exists."""
        settings_snapshot = {
            "routing.passthrough.model_map.by_ingress": {
                "openai_chat": {
                    "gpt-4": "gpt-4-turbo",
                    "gpt-3.5": "gpt-3.5-turbo"
                }
            }
        }

        mapped_model = await map_passthrough_model(
            "openai_chat", "gpt-4", settings_snapshot
        )

        assert mapped_model == "gpt-4-turbo"

        mapped_model = await map_passthrough_model(
            "openai_chat", "gpt-3.5", settings_snapshot
        )

        assert mapped_model == "gpt-3.5-turbo"

    async def test_map_passthrough_model_unmapped_falls_through(
        self
    ):
        """Test that unmapped models fall through to original name."""
        settings_snapshot = {
            "routing.passthrough.model_map.by_ingress": {
                "openai_chat": {
                    "gpt-4": "gpt-4-turbo"
                }
            }
        }

        # Request model not in mapping
        mapped_model = await map_passthrough_model(
            "openai_chat", "gpt-3.5", settings_snapshot
        )

        assert mapped_model == "gpt-3.5"

    async def test_passthrough_preserves_model_name(
        self
    ):
        """Test that passthrough mode preserves exact model name."""
        request = CanonicalRequest(
            request_id="test-pass-2",
            ingress_protocol="anthropic_messages",
            model="claude-3-opus-20240229",  # Specific version
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        settings_snapshot = {
            "routing.passthrough.provider_by_ingress": {
                "anthropic_messages": "anthropic-test"
            },
            "routing.passthrough.model_map.by_ingress": {
                "anthropic_messages": {}
            }
        }

        config_snapshot = None

        provider_id, model_id, logical_model = await route_passthrough(
            request, settings_snapshot, config_snapshot
        )

        assert provider_id == "anthropic-test"
        assert model_id == "claude-3-opus-20240229"  # Exact name preserved
        assert logical_model is None

    async def test_passthrough_different_ingress_protocols(
        self
    ):
        """Test that passthrough works with different ingress protocols."""
        settings_snapshot = {
            "routing.passthrough.provider_by_ingress": {
                "openai_chat": "openai-test",
                "anthropic_messages": "anthropic-test"
            },
            "routing.passthrough.model_map.by_ingress": {
                "openai_chat": {},
                "anthropic_messages": {}
            }
        }

        # OpenAI Chat request
        request_openai = CanonicalRequest(
            request_id="test-pass-3a",
            ingress_protocol="openai_chat",
            model="gpt-4",
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        provider_id, model_id, _ = await route_passthrough(
            request_openai, settings_snapshot, None
        )
        assert provider_id == "openai-test"
        assert model_id == "gpt-4"

        # Anthropic Messages request
        request_anthropic = CanonicalRequest(
            request_id="test-pass-3b",
            ingress_protocol="anthropic_messages",
            model="claude-3-opus",
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        provider_id, model_id, _ = await route_passthrough(
            request_anthropic, settings_snapshot, None
        )
        assert provider_id == "anthropic-test"
        assert model_id == "claude-3-opus"
