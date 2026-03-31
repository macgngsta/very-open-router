"""Provider adapter factory using the registry.

This module replaces the hardcoded if/elif chain in router.py with
dynamic adapter creation based on the provider registry.
"""

import logging
import os
from typing import Any

from app.config import settings
from app.providers.registry import get_provider_class, get_provider_schema

logger = logging.getLogger(__name__)


async def create_adapter(
    provider_id: str, model_id: str, provider_config: dict[str, Any] | None = None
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
        raise ValueError("provider_config must include 'provider_type' field")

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

    # Check key pool for a round-robin key before building kwargs
    from app.key_pool import key_pool

    pooled_key = key_pool.next_key(provider_id)
    if pooled_key:
        # Mark the caller's dict so the executor can report errors for this key
        if provider_config is not None:
            provider_config["_pooled_key"] = pooled_key
        provider_config = dict(provider_config or {})
        provider_config["api_key"] = pooled_key
        # Clear env references so _build_adapter_kwargs doesn't override the pool key
        provider_config.pop("api_key_env", None)

    # Build adapter kwargs
    try:
        kwargs = _build_adapter_kwargs(provider_type, provider_config)
    except Exception as e:
        logger.error(f"Failed to build kwargs for {provider_type}: {e}", exc_info=True)
        raise RuntimeError(f"Configuration error for provider '{provider_type}': {e}") from e

    # Instantiate adapter
    try:
        adapter = provider_class(provider_id=provider_id, model_id=model_id, **kwargs)
        logger.debug(f"Created {provider_type} adapter: {provider_id} / {model_id}")

        # Initialize adapter with pooled HTTP client
        # Determine client type based on provider
        client_type = "ollama" if provider_type == "ollama" else "default"

        await adapter.initialize(client_type=client_type)

        logger.info(f"Initialized {provider_type} adapter with {client_type} client pool")
        return adapter
    except Exception as e:
        logger.error(f"Failed to instantiate {provider_type} adapter: {e}", exc_info=True)
        raise RuntimeError(f"Failed to create adapter for '{provider_type}': {e}") from e


def _build_adapter_kwargs(provider_type: str, provider_config: dict[str, Any]) -> dict[str, Any]:
    """Build adapter constructor kwargs from config schema.

    Resolution order for each field (first non-None wins):
    1. Env var reference in provider_config (e.g., config["api_key_env"] = "GEMINI_API_KEY")
    2. Schema-defined env var (e.g., field.env_var_name = "OPENAI_API_KEY")
    3. Direct value in provider_config / DB (e.g., config["api_key"])
    4. Settings attribute matching field name
    5. Schema default value
    6. Raise error if required and still missing

    Environment variables take priority over DB-stored values so that
    Docker/deployment overrides (e.g., OLLAMA_BASE_URL) work correctly
    even when seed data has stored a default in the database.
    """
    schema = get_provider_schema(provider_type)
    if schema is None:
        kwargs = provider_config.copy()
        kwargs.pop("provider_type", None)
        return kwargs

    kwargs = {}

    # If a pooled key was injected, it must take priority over env vars
    _pooled_key_active = "_pooled_key" in provider_config

    for field in schema.config_fields:
        value = None

        # 0. If key pool injected an api_key, use it directly (skip env resolution)
        if _pooled_key_active and field.name == "api_key" and "api_key" in provider_config:
            value = provider_config["api_key"]
            if value is not None:
                kwargs[field.name] = value
                continue

        # 1. Check env var reference stored in provider config (e.g., api_key_env)
        env_ref_key = f"{field.name}_env"
        env_var_from_config = provider_config.get(env_ref_key)
        if env_var_from_config:
            value = _resolve_env_value(env_var_from_config, field.type)

        # 2. Check schema's default env var name
        if value is None and field.env_var_name:
            value = _resolve_env_value(field.env_var_name, field.type)

        # 3. Check provider_config directly (DB values)
        if value is None and field.name in provider_config:
            config_value = provider_config[field.name]
            if config_value is not None:
                value = config_value

        # 3a. Check DB column alias (e.g., "region" for schema field "aws_region")
        if value is None and field.db_column and field.db_column in provider_config:
            config_value = provider_config[field.db_column]
            if config_value is not None:
                value = config_value

        # 3b. Check metadata["config"] for provider-specific fields
        if value is None:
            metadata = provider_config.get("metadata")
            if isinstance(metadata, str):
                import json

                metadata = json.loads(metadata)
            if isinstance(metadata, dict):
                config_section = metadata.get("config", {})
                if field.name in config_section:
                    config_value = config_section[field.name]
                    if config_value is not None:
                        value = config_value

        # 4. Check settings attribute
        if value is None and hasattr(settings, field.name):
            settings_value = getattr(settings, field.name)
            if settings_value is not None:
                value = settings_value

        # 5. Use schema default
        if value is None and field.default is not None:
            value = field.default

        # 6. Check if required
        if value is None and field.required:
            raise ValueError(
                f"Required field '{field.name}' is missing for provider '{provider_type}'. "
                f"Provide it in config or set {field.env_var_name or field.name.upper()} environment variable."
            )

        if value is not None:
            kwargs[field.name] = value

    return kwargs


def _resolve_env_value(env_var_name: str, field_type: str) -> Any:
    """Resolve a value from an environment variable name.

    Checks os.environ first, then falls back to the pydantic Settings object
    (which loads from .env files that os.getenv cannot see).
    """
    # Try os.environ
    env_value = os.getenv(env_var_name)
    if env_value is not None:
        return _convert_env_value(env_value, field_type)

    # Fall back to Settings (pydantic-settings loads .env files)
    settings_attr = env_var_name.lower()
    if hasattr(settings, settings_attr):
        settings_value = getattr(settings, settings_attr)
        if settings_value is not None:
            return settings_value

    return None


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
