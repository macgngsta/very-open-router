"""Application services container for dependency injection.

This module provides a centralized container for application-wide services,
eliminating global state and circular imports.
"""

from typing import Optional
from fastapi import Request
from app.config_manager import ConfigManager


class AppServices:
    """Container for application-wide services.

    This class holds references to core services that need to be
    shared across the application (config, database, health monitoring).

    Using dependency injection via FastAPI's app.state eliminates:
    - Global singleton state
    - Circular import issues
    - Difficulty in testing

    Usage:
        # In main.py lifespan
        app.state.services = AppServices(config_manager=...)

        # In routes
        def get_services(request: Request) -> AppServices:
            return request.app.state.services

        @router.get("/endpoint")
        async def endpoint(services: AppServices = Depends(get_services)):
            config = services.config.get_snapshot()
    """

    def __init__(
        self,
        config_manager: ConfigManager,
    ):
        """Initialize services container.

        Args:
            config_manager: Configuration manager instance
        """
        self._config_manager = config_manager

    @property
    def config(self) -> ConfigManager:
        """Get configuration manager.

        Returns:
            ConfigManager instance
        """
        return self._config_manager

    def get_config_snapshot(self):
        """Convenience method to get current config snapshot.

        Returns:
            ConfigSnapshot with current configuration
        """
        return self._config_manager.get_snapshot()


def get_services_from_app(app) -> Optional[AppServices]:
    """Get services from FastAPI app state.

    Helper function to safely retrieve services from app.state.

    Args:
        app: FastAPI application instance

    Returns:
        AppServices instance or None if not initialized
    """
    return getattr(app.state, 'services', None)


def get_services(request: Request) -> AppServices:
    """FastAPI dependency to get services from request.

    Use this with FastAPI's Depends() to inject services into routes:

        @router.get("/endpoint")
        async def endpoint(services: AppServices = Depends(get_services)):
            config = services.config.get_snapshot()

    Args:
        request: FastAPI Request object

    Returns:
        AppServices instance

    Raises:
        RuntimeError: If services not initialized in app.state
    """
    services = getattr(request.app.state, 'services', None)
    if services is None:
        raise RuntimeError(
            "Services not initialized. Ensure AppServices is created in lifespan."
        )
    return services
