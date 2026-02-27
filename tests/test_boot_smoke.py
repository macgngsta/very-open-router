"""Boot smoke tests to catch startup failures early.

These tests verify that the application can actually start up
without crashing due to import errors, circular dependencies, etc.
"""

import pytest


def test_app_main_imports():
    """Test that app.main can be imported without errors.

    This catches:
    - Import path errors
    - Circular import issues
    - Missing dependencies at module level
    """
    try:
        import app.main

        assert app.main is not None
    except ImportError as e:
        pytest.fail(f"Failed to import app.main: {e}")


def test_provider_registry_populated():
    """Test that provider registry is populated on import."""
    from app.providers.loader import discover_and_load_providers
    from app.providers.registry import get_all_provider_types

    # Discover providers
    discover_and_load_providers()

    # Verify at least one provider registered
    provider_types = get_all_provider_types()
    assert len(provider_types) > 0, "No providers registered"

    # Verify expected providers
    expected_providers = {"openai", "anthropic", "bedrock", "gemini", "ollama", "internal"}
    registered = set(provider_types)

    assert expected_providers.issubset(registered), (
        f"Missing providers: {expected_providers - registered}"
    )


def test_provider_factory_can_import():
    """Test that provider factory imports without errors."""
    try:
        from app.providers.factory import create_adapter

        assert create_adapter is not None
    except ImportError as e:
        pytest.fail(f"Failed to import provider factory: {e}")


def test_config_manager_can_initialize():
    """Test that ConfigManager can be instantiated."""
    from app.config_manager import ConfigManager

    # Should not raise during initialization
    config_manager = ConfigManager(db_path=":memory:")
    assert config_manager is not None


def test_all_provider_schemas_valid():
    """Test that all provider schemas are valid and complete."""
    from app.providers.loader import discover_and_load_providers
    from app.providers.registry import get_all_provider_types, get_provider_schema

    discover_and_load_providers()
    provider_types = get_all_provider_types()

    for provider_type in provider_types:
        schema = get_provider_schema(provider_type)

        # Schema should exist
        assert schema is not None, f"No schema for {provider_type}"

        # Schema should have required fields
        assert schema.provider_type == provider_type
        assert schema.display_name, f"Missing display_name for {provider_type}"
        assert schema.auth_method, f"Missing auth_method for {provider_type}"

        # Config fields should be well-formed
        for field in schema.config_fields:
            assert field.name, f"Config field missing name in {provider_type}"
            assert field.type, f"Config field {field.name} missing type in {provider_type}"
            assert field.label, f"Config field {field.name} missing label in {provider_type}"
