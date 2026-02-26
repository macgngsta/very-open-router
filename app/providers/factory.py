"""Provider adapter factory using the registry.

This module replaces the hardcoded if/elif chain in router.py with
dynamic adapter creation based on the provider registry.
"""

import os
import logging
import asyncio
from typing import Dict, Any, Optional

from app.providers.registry import get_provider_class, get_provider_schema
from app.config import settings

logger = logging.getLogger(__name__)


def create_adapter(
    provider_id: str,
    model_id: str,
    provider_config: Optional[Dict[str, Any]] = None
):
    """Create a provider adapter instance using the registry.

    This function:
    1. Extracts provider_type from provider_config
    2. Checks if provider is enabled via environment variable
    3. Looks up the provider class in the registry
    4. Builds constructor kwargs from schema, config, and environment
    5. Instantiates and returns the adapter

    Args:
        provider_id: Unique identifier for the provider instance
        model_id: Model identifier to use
        provider_config: Provider configuration dictionary

    Returns:
        Instantiated provider adapter

    Raises:
        ValueError: If provider_type not found or not enabled
        RuntimeError: If adapter instantiation fails
    """
    if provider_config is None:
        provider_config = {}

    # Extract provider type
    provider_type = provider_config.get("provider_type")
    if not provider_type:
        raise ValueError(f"provider_config must include 'provider_type' field")

    # Check if provider is enabled via environment variable
    env_enable_var = f"{provider_type.upper()}_ENABLED"
    if not _is_provider_enabled(env_enable_var):
        raise ValueError(
            f"Provider '{provider_type}' is not enabled. "
            f"Set {env_enable_var}=true in environment to enable."
        )

    # Get provider class from registry
    provider_class = get_provider_class(provider_type)
    if provider_class is None:
        raise ValueError(
            f"Unknown provider type: '{provider_type}'. "
            f"Available types: {', '.join(_get_available_types())}"
        )

    # Build adapter kwargs
    try:
        kwargs = _build_adapter_kwargs(provider_type, provider_config)
    except Exception as e:
        logger.error(f"Failed to build kwargs for {provider_type}: {e}", exc_info=True)
        raise RuntimeError(f"Configuration error for provider '{provider_type}': {e}")

    # Instantiate adapter
    try:
        adapter = provider_class(
            provider_id=provider_id,
            model_id=model_id,
            **kwargs
        )
        logger.debug(f"Created {provider_type} adapter: {provider_id} / {model_id}")

        # Initialize adapter with pooled HTTP client
        # Determine client type based on provider
        client_type = 'ollama' if provider_type == 'ollama' else 'default'

        # Get or create event loop for async initialization
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            # No event loop running, create temporary one
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            loop.run_until_complete(adapter.initialize(client_type=client_type))
            loop.close()
        else:
            # Event loop is running, schedule initialization
            asyncio.create_task(adapter.initialize(client_type=client_type))

        logger.info(f"Initialized {provider_type} adapter with {client_type} client pool")
        return adapter
    except Exception as e:
        logger.error(
            f"Failed to instantiate {provider_type} adapter: {e}",
            exc_info=True
        )
        raise RuntimeError(f"Failed to create adapter for '{provider_type}': {e}")


def _build_adapter_kwargs(
    provider_type: str,
    provider_config: Dict[str, Any]
) -> Dict[str, Any]:
    """Build adapter constructor kwargs from config schema.

    For each field in the provider's config schema:
    1. Look for value in provider_config
    2. Fall back to environment variable if specified
    3. Fall back to settings attribute if it exists
    4. Fall back to schema default
    5. Raise error if required field is missing

    Args:
        provider_type: The provider type identifier
        provider_config: Provider configuration dictionary

    Returns:
        Dictionary of constructor kwargs

    Raises:
        ValueError: If required field is missing
    """
    schema = get_provider_schema(provider_type)
    if schema is None:
        # Provider doesn't have a schema - pass through config as-is
        # This maintains backward compatibility with providers that haven't
        # been migrated to the schema system yet
        kwargs = provider_config.copy()
        kwargs.pop("provider_type", None)  # Remove provider_type from kwargs
        return kwargs

    kwargs = {}

    for field in schema.config_fields:
        value = None

        # 1. Check provider_config
        if field.name in provider_config:
            value = provider_config[field.name]

        # 2. Check environment variable
        elif field.env_var_name:
            env_value = os.getenv(field.env_var_name)
            if env_value is not None:
                # Convert type based on field.type
                value = _convert_env_value(env_value, field.type)

        # 3. Check settings attribute
        elif hasattr(settings, field.name):
            value = getattr(settings, field.name)

        # 4. Use schema default
        elif field.default is not None:
            value = field.default

        # 5. Check if required
        elif field.required:
            raise ValueError(
                f"Required field '{field.name}' is missing for provider '{provider_type}'. "
                f"Provide it in config or set {field.env_var_name or field.name.upper()} environment variable."
            )

        if value is not None:
            kwargs[field.name] = value

    return kwargs


def _convert_env_value(value: str, field_type: str) -> Any:
    """Convert environment variable string to appropriate type.

    Args:
        value: String value from environment
        field_type: Target field type

    Returns:
        Converted value
    """
    if field_type == "integer":
        return int(value)
    elif field_type == "boolean":
        return value.lower() in ("true", "1", "yes", "on")
    else:
        # string, password, url, select - return as-is
        return value


def _is_provider_enabled(env_var: str) -> bool:
    """Check if provider is enabled via environment variable.

    Args:
        env_var: Environment variable name (e.g., "OPENAI_ENABLED")

    Returns:
        True if enabled, False otherwise
    """
    value = os.getenv(env_var, "true")  # Default to enabled
    return value.lower() in ("true", "1", "yes", "on")


def _get_available_types() -> list:
    """Get list of available provider types for error messages."""
    from app.providers.registry import get_all_provider_types
    return get_all_provider_types()
