"""Provider registry for automatic provider discovery and registration.

This module provides the decorator-based registration system that allows
providers to self-register and declare their configuration schemas.
"""

from typing import Any, Literal

from pydantic import BaseModel, Field


class ConfigField(BaseModel):
    """Configuration field schema for a provider."""

    name: str = Field(..., description="Field name (must match constructor parameter)")
    type: Literal["string", "password", "url", "integer", "boolean", "select"] = Field(
        ..., description="Field type for UI rendering"
    )
    label: str = Field(..., description="Human-readable label")
    description: str = Field(default="", description="Help text for the field")
    required: bool = Field(default=True, description="Whether field is required")
    sensitive: bool = Field(default=False, description="Whether to mask value (passwords, keys)")
    default: Any | None = Field(default=None, description="Default value if not provided")
    placeholder: str | None = Field(default=None, description="Placeholder text for input")
    env_var_name: str | None = Field(default=None, description="Environment variable name")
    options: list[str] | None = Field(default=None, description="Options for select fields")
    min_value: int | None = Field(default=None, description="Minimum value for integer fields")
    max_value: int | None = Field(default=None, description="Maximum value for integer fields")
    db_column: str | None = Field(
        default=None,
        description="DB column name if different from field name (e.g., 'region' for 'aws_region')",
    )


class ProviderConfigSchema(BaseModel):
    """Complete configuration schema for a provider type."""

    provider_type: str = Field(..., description="Unique provider type identifier")
    display_name: str = Field(..., description="Human-readable name")
    description: str = Field(default="", description="Provider description")
    auth_method: Literal["api_key_header", "api_key_query", "aws_sigv4", "bearer", "none"] = Field(
        default="api_key_header", description="Authentication method"
    )
    supports_streaming: bool = Field(default=False, description="Supports streaming responses")
    supports_tools: bool = Field(default=False, description="Supports function calling")
    supports_vision: bool = Field(default=False, description="Supports image inputs")
    config_fields: list[ConfigField] = Field(
        default_factory=list, description="Configuration fields"
    )


# Global registry mapping provider_type -> adapter class
_PROVIDER_REGISTRY: dict[str, type] = {}


def register_provider(provider_type: str):
    """Decorator to register a provider adapter class.

    Usage:
        @register_provider("openai")
        class OpenAIAdapter(ProviderAdapter):
            ...

    Args:
        provider_type: Unique identifier for the provider type
    """

    def decorator(cls):
        if provider_type in _PROVIDER_REGISTRY:
            raise ValueError(f"Provider type '{provider_type}' is already registered")

        _PROVIDER_REGISTRY[provider_type] = cls
        return cls

    return decorator


def get_provider_class(provider_type: str) -> type | None:
    """Get the adapter class for a provider type.

    Args:
        provider_type: The provider type identifier

    Returns:
        The adapter class, or None if not found
    """
    return _PROVIDER_REGISTRY.get(provider_type)


def get_provider_schema(provider_type: str) -> ProviderConfigSchema | None:
    """Get the configuration schema for a provider type.

    Args:
        provider_type: The provider type identifier

    Returns:
        The provider schema, or None if provider not found
    """
    provider_class = get_provider_class(provider_type)
    if provider_class is None:
        return None

    # Call get_config_schema() method if it exists
    if hasattr(provider_class, "get_config_schema"):
        return provider_class.get_config_schema()

    return None


def get_all_provider_types() -> list[str]:
    """Get all registered provider types.

    Returns:
        List of provider type identifiers
    """
    return sorted(_PROVIDER_REGISTRY.keys())


def get_all_provider_schemas() -> dict[str, ProviderConfigSchema]:
    """Get all provider schemas.

    Returns:
        Dictionary mapping provider_type -> schema
    """
    schemas = {}
    for provider_type in get_all_provider_types():
        schema = get_provider_schema(provider_type)
        if schema:
            schemas[provider_type] = schema
    return schemas


def is_provider_registered(provider_type: str) -> bool:
    """Check if a provider type is registered.

    Args:
        provider_type: The provider type identifier

    Returns:
        True if registered, False otherwise
    """
    return provider_type in _PROVIDER_REGISTRY


def get_registry_info() -> dict[str, Any]:
    """Get information about the current registry state.

    Returns:
        Dictionary with registry statistics and provider list
    """
    return {
        "total_providers": len(_PROVIDER_REGISTRY),
        "provider_types": get_all_provider_types(),
        "providers_with_schemas": len(
            [p for p in get_all_provider_types() if get_provider_schema(p) is not None]
        ),
    }
