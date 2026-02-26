"""HTTP client manager for provider adapters with connection pooling."""
import asyncio
import logging
from typing import Dict, Optional
import httpx

logger = logging.getLogger(__name__)


class ProviderClientManager:
    """
    Singleton manager for shared httpx.AsyncClient instances.

    Provides connection pooling to eliminate per-request client creation overhead.
    Each provider type gets a dedicated client with appropriate timeout and connection limits.
    """

    _instance: Optional['ProviderClientManager'] = None
    _lock = asyncio.Lock()

    def __init__(self):
        """Initialize the client manager."""
        self._clients: Dict[str, httpx.AsyncClient] = {}
        self._initialized = False

    @classmethod
    async def get_instance(cls) -> 'ProviderClientManager':
        """Get or create the singleton instance (thread-safe)."""
        if cls._instance is None:
            async with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
                    await cls._instance.initialize()
        return cls._instance

    async def initialize(self):
        """Initialize shared HTTP clients with connection pooling."""
        if self._initialized:
            return

        logger.info("Initializing ProviderClientManager with connection pooling")

        # Default connection limits for most providers
        default_limits = httpx.Limits(
            max_connections=100,
            max_keepalive_connections=20
        )

        # Standard timeout for most providers (60s)
        standard_timeout = httpx.Timeout(60.0)

        # Extended timeout for local/slow providers (120s)
        extended_timeout = httpx.Timeout(120.0)

        # Create shared clients for different provider types
        self._clients['default'] = httpx.AsyncClient(
            timeout=standard_timeout,
            limits=default_limits,
            follow_redirects=True
        )

        self._clients['ollama'] = httpx.AsyncClient(
            timeout=extended_timeout,
            limits=default_limits,
            follow_redirects=True
        )

        self._clients['local'] = httpx.AsyncClient(
            timeout=extended_timeout,
            limits=default_limits,
            follow_redirects=True
        )

        self._initialized = True
        logger.info(f"ProviderClientManager initialized with {len(self._clients)} client pools")

    def get_client(self, provider_type: str = 'default') -> httpx.AsyncClient:
        """
        Get the appropriate HTTP client for a provider type.

        Args:
            provider_type: Provider type ('default', 'ollama', 'local')

        Returns:
            Shared httpx.AsyncClient instance

        Raises:
            RuntimeError: If manager not initialized
        """
        if not self._initialized:
            raise RuntimeError("ProviderClientManager not initialized. Call initialize() first.")

        # Map provider types to client pools
        if provider_type in self._clients:
            return self._clients[provider_type]

        # Default fallback
        return self._clients['default']

    async def cleanup(self):
        """Close all HTTP clients and cleanup resources."""
        if not self._initialized:
            return

        logger.info("Cleaning up ProviderClientManager")

        for client_type, client in self._clients.items():
            try:
                await client.aclose()
                logger.debug(f"Closed {client_type} client")
            except Exception as e:
                logger.error(f"Error closing {client_type} client: {e}")

        self._clients.clear()
        self._initialized = False

        # Reset singleton instance
        async with self._lock:
            ProviderClientManager._instance = None

        logger.info("ProviderClientManager cleanup complete")

    @classmethod
    async def reset(cls):
        """Reset the singleton instance (primarily for testing)."""
        if cls._instance:
            await cls._instance.cleanup()
