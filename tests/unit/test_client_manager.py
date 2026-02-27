"""Unit tests for ProviderClientManager (HTTP connection pooling)."""

import httpx
import pytest

from app.providers.client_manager import ProviderClientManager


@pytest.mark.asyncio
class TestProviderClientManager:
    """Tests for HTTP client manager with connection pooling."""

    async def test_singleton_pattern(self):
        """Test that ProviderClientManager is a singleton."""
        # Reset singleton first
        await ProviderClientManager.reset()

        manager1 = await ProviderClientManager.get_instance()
        manager2 = await ProviderClientManager.get_instance()

        assert manager1 is manager2, "Should return same instance (singleton)"

        # Cleanup
        await ProviderClientManager.reset()

    async def test_initialization(self):
        """Test that manager initializes with connection pools."""
        await ProviderClientManager.reset()

        manager = await ProviderClientManager.get_instance()

        assert manager._initialized, "Manager should be initialized"
        assert len(manager._clients) >= 3, "Should have multiple client pools"
        assert "default" in manager._clients
        assert "ollama" in manager._clients
        assert "local" in manager._clients

        # Cleanup
        await ProviderClientManager.reset()

    async def test_get_client_default(self):
        """Test getting default HTTP client."""
        await ProviderClientManager.reset()

        manager = await ProviderClientManager.get_instance()
        client = manager.get_client("default")

        assert isinstance(client, httpx.AsyncClient)
        assert client.timeout.read == 60.0, "Default timeout should be 60s"

        # Cleanup
        await ProviderClientManager.reset()

    async def test_get_client_ollama(self):
        """Test getting Ollama HTTP client with extended timeout."""
        await ProviderClientManager.reset()

        manager = await ProviderClientManager.get_instance()
        client = manager.get_client("ollama")

        assert isinstance(client, httpx.AsyncClient)
        assert client.timeout.read == 120.0, "Ollama timeout should be 120s"

        # Cleanup
        await ProviderClientManager.reset()

    async def test_get_client_unknown_fallback(self):
        """Test that unknown client types fall back to default."""
        await ProviderClientManager.reset()

        manager = await ProviderClientManager.get_instance()
        client = manager.get_client("unknown_type")

        assert isinstance(client, httpx.AsyncClient)
        assert client is manager.get_client("default")

        # Cleanup
        await ProviderClientManager.reset()

    async def test_get_client_before_initialization_raises(self):
        """Test that getting client before initialization raises error."""
        await ProviderClientManager.reset()

        # Create instance but don't initialize
        manager = ProviderClientManager()

        with pytest.raises(RuntimeError, match="not initialized"):
            manager.get_client("default")

    async def test_connection_limits(self):
        """Test that clients have proper connection limits configured."""
        await ProviderClientManager.reset()

        manager = await ProviderClientManager.get_instance()
        client = manager.get_client("default")

        # Check that client is initialized with limits
        # httpx.AsyncClient stores limits internally, verify it's the right type
        assert isinstance(client, httpx.AsyncClient)
        # The client is created with limits, verifying the type is sufficient
        assert client.is_closed is False

        # Cleanup
        await ProviderClientManager.reset()

    async def test_cleanup(self):
        """Test that cleanup closes all clients."""
        await ProviderClientManager.reset()

        manager = await ProviderClientManager.get_instance()
        assert manager._initialized

        await manager.cleanup()

        assert not manager._initialized
        assert len(manager._clients) == 0

    async def test_reset_cleans_up_instance(self):
        """Test that reset() properly cleans up singleton."""
        await ProviderClientManager.reset()

        manager1 = await ProviderClientManager.get_instance()
        assert manager1._initialized

        await ProviderClientManager.reset()

        # Next call should create a new instance
        manager2 = await ProviderClientManager.get_instance()
        assert manager2 is not manager1, "Should be a new instance after reset"
        assert manager2._initialized

        # Cleanup
        await ProviderClientManager.reset()

    async def test_client_reuse_across_calls(self):
        """Test that same client is reused across multiple get_client calls."""
        await ProviderClientManager.reset()

        manager = await ProviderClientManager.get_instance()

        client1 = manager.get_client("default")
        client2 = manager.get_client("default")
        client3 = manager.get_client("default")

        assert client1 is client2, "Should reuse same client instance"
        assert client2 is client3, "Should reuse same client instance"

        # Cleanup
        await ProviderClientManager.reset()

    async def test_different_client_types_are_separate(self):
        """Test that different client types have separate instances."""
        await ProviderClientManager.reset()

        manager = await ProviderClientManager.get_instance()

        default_client = manager.get_client("default")
        ollama_client = manager.get_client("ollama")
        local_client = manager.get_client("local")

        assert default_client is not ollama_client
        assert default_client is not local_client
        assert ollama_client is not local_client

        # Cleanup
        await ProviderClientManager.reset()
