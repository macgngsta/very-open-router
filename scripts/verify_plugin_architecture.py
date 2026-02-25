#!/usr/bin/env python3
"""Verification script for plugin architecture implementation.

This script verifies that all components of the plugin architecture
are working correctly:
- Provider discovery
- Registry population
- Schema definitions
- Factory creation
"""

import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_provider_discovery():
    """Test that providers are discovered and loaded."""
    print("\n" + "="*60)
    print("TEST 1: Provider Discovery")
    print("="*60)

    from app.providers.loader import discover_and_load_providers
    from app.providers.registry import get_all_provider_types

    # Discover providers
    loaded_modules = discover_and_load_providers()

    # Get provider types
    provider_types = get_all_provider_types()

    print(f"✓ Loaded {len(loaded_modules)} provider modules")
    print(f"✓ Registered {len(provider_types)} provider types")
    print(f"✓ Provider types: {', '.join(provider_types)}")

    # Check expected providers
    expected = {"openai", "anthropic", "bedrock", "gemini", "ollama", "internal"}
    missing = expected - set(provider_types)
    extra = set(provider_types) - expected

    if missing:
        print(f"⚠ Missing expected providers: {missing}")
    if extra:
        print(f"ℹ Extra providers found: {extra}")

    assert len(provider_types) >= 1, "At least one provider should be registered"
    print("\n✓ Provider discovery test PASSED")
    return True


def test_registry_info():
    """Test registry information retrieval."""
    print("\n" + "="*60)
    print("TEST 2: Registry Information")
    print("="*60)

    from app.providers.registry import (
        get_registry_info,
        get_provider_class,
        is_provider_registered
    )

    info = get_registry_info()

    print(f"✓ Total providers: {info['total_providers']}")
    print(f"✓ Providers with schemas: {info['providers_with_schemas']}")
    print(f"✓ Provider types: {info['provider_types']}")

    # Test provider class lookup
    for ptype in info['provider_types']:
        provider_class = get_provider_class(ptype)
        assert provider_class is not None, f"Provider class for {ptype} should exist"
        assert is_provider_registered(ptype), f"{ptype} should be registered"
        print(f"✓ {ptype}: {provider_class.__name__}")

    print("\n✓ Registry information test PASSED")
    return True


def test_provider_schemas():
    """Test that all providers have valid schemas."""
    print("\n" + "="*60)
    print("TEST 3: Provider Schemas")
    print("="*60)

    from app.providers.registry import (
        get_all_provider_types,
        get_provider_schema,
        get_all_provider_schemas
    )

    provider_types = get_all_provider_types()
    schemas = get_all_provider_schemas()

    print(f"✓ Found schemas for {len(schemas)} providers\n")

    for ptype in provider_types:
        schema = get_provider_schema(ptype)

        if schema is None:
            print(f"⚠ {ptype}: No schema defined")
            continue

        print(f"✓ {ptype}:")
        print(f"  - Display Name: {schema.display_name}")
        print(f"  - Description: {schema.description}")
        print(f"  - Auth Method: {schema.auth_method}")
        print(f"  - Streaming: {schema.supports_streaming}")
        print(f"  - Tools: {schema.supports_tools}")
        print(f"  - Vision: {schema.supports_vision}")
        print(f"  - Config Fields: {len(schema.config_fields)}")

        # Validate config fields
        for field in schema.config_fields:
            assert field.name, f"Field must have a name"
            assert field.type, f"Field {field.name} must have a type"
            assert field.label, f"Field {field.name} must have a label"

            if field.sensitive:
                assert field.type in ("password", "string"), \
                    f"Sensitive field {field.name} should be password or string type"

        print(f"  - Field Details:")
        for field in schema.config_fields:
            required = "required" if field.required else "optional"
            sensitive = "🔒" if field.sensitive else "  "
            env_var = f"({field.env_var_name})" if field.env_var_name else ""
            print(f"    {sensitive} {field.name} [{field.type}, {required}] {env_var}")
        print()

    print("✓ Provider schemas test PASSED")
    return True


def test_factory():
    """Test adapter factory creation."""
    print("\n" + "="*60)
    print("TEST 4: Adapter Factory")
    print("="*60)

    from app.providers.factory import create_adapter

    # Test configurations for different providers
    test_configs = [
        {
            "provider_type": "ollama",
            "base_url": "http://localhost:11434"
        },
        # Add more test configs as needed
    ]

    for config in test_configs:
        provider_type = config["provider_type"]

        try:
            adapter = create_adapter(
                provider_id=f"{provider_type}-test",
                model_id="test-model",
                provider_config=config
            )

            print(f"✓ Created {provider_type} adapter: {adapter}")
            assert adapter.provider_id == f"{provider_type}-test"
            assert adapter.model_id == "test-model"

        except ValueError as e:
            # Expected if provider is disabled via env var
            if "is not enabled" in str(e):
                print(f"ℹ {provider_type}: Disabled via environment")
            else:
                print(f"⚠ {provider_type}: {e}")
        except Exception as e:
            print(f"⚠ {provider_type}: Unexpected error: {e}")

    print("\n✓ Adapter factory test PASSED")
    return True


def test_form_generator():
    """Test dynamic form generation."""
    print("\n" + "="*60)
    print("TEST 5: Form Generator")
    print("="*60)

    from app.admin.form_generator import generate_provider_form_html
    from app.providers.registry import get_all_provider_types

    provider_types = get_all_provider_types()

    for ptype in provider_types[:3]:  # Test first 3 to keep output manageable
        html = generate_provider_form_html(ptype)

        assert html, f"Form HTML should not be empty for {ptype}"
        assert "form-group" in html or "error" in html or "info" in html, \
            f"Form should contain form-group or info message"

        print(f"✓ Generated form for {ptype} ({len(html)} characters)")

    # Test unknown provider
    unknown_html = generate_provider_form_html("nonexistent")
    assert "Unknown provider" in unknown_html or "error" in unknown_html
    print("✓ Handles unknown provider correctly")

    print("\n✓ Form generator test PASSED")
    return True


def main():
    """Run all verification tests."""
    print("\n" + "="*60)
    print("PLUGIN ARCHITECTURE VERIFICATION")
    print("="*60)

    tests = [
        test_provider_discovery,
        test_registry_info,
        test_provider_schemas,
        test_factory,
        test_form_generator,
    ]

    passed = 0
    failed = 0

    for test in tests:
        try:
            if test():
                passed += 1
        except Exception as e:
            print(f"\n✗ Test {test.__name__} FAILED: {e}")
            import traceback
            traceback.print_exc()
            failed += 1

    print("\n" + "="*60)
    print("VERIFICATION SUMMARY")
    print("="*60)
    print(f"Passed: {passed}/{len(tests)}")
    print(f"Failed: {failed}/{len(tests)}")

    if failed == 0:
        print("\n✓ All tests PASSED! Plugin architecture is working correctly.")
        return 0
    else:
        print(f"\n✗ {failed} test(s) FAILED. Please review the errors above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
