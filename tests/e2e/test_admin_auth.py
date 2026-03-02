"""Test script for admin authentication system."""

import asyncio
import os
import sys

# Set test environment variables
os.environ["ROUTER_ADMIN_TOKEN"] = "test-admin-token-123"
os.environ["ROUTER_COOKIE_SECRET"] = "test-cookie-secret-456"

import app.config
from app.config import Settings

# Re-create settings so env vars are picked up even if config was already imported
app.config.settings = Settings()

from app.admin.auth import (  # noqa: E402
    MissingConfigError,
    check_auth_configured,
    create_session_cookie,
    generate_secure_token,
    get_cookie_settings,
    verify_admin_token,
    verify_session_cookie,
)


async def test_auth_system():
    """Run comprehensive tests on the authentication system."""

    # Ensure env vars are set and settings reflect them
    os.environ["ROUTER_ADMIN_TOKEN"] = "test-admin-token-123"
    os.environ["ROUTER_COOKIE_SECRET"] = "test-cookie-secret-456"
    app.config.settings = Settings()

    print("=" * 60)
    print("Testing Admin Authentication System")
    print("=" * 60)
    print()

    # Test 1: Check configuration
    print("Test 1: Checking authentication configuration...")
    is_configured, missing = await check_auth_configured()
    print(f"  ✓ Configuration status: {'OK' if is_configured else 'MISSING'}")
    if missing:
        print(f"  ! Missing variables: {', '.join(missing)}")
    else:
        print("  ✓ All required variables present")
    print()

    # Test 2: Verify admin token (valid)
    print("Test 2: Verifying valid admin token...")
    is_valid = await verify_admin_token("test-admin-token-123")
    print(f"  ✓ Valid token recognized: {is_valid}")
    assert is_valid, "Valid token should return True"
    print()

    # Test 3: Verify admin token (invalid)
    print("Test 3: Verifying invalid admin token...")
    is_valid = await verify_admin_token("wrong-token")
    print(f"  ✓ Invalid token rejected: {not is_valid}")
    assert not is_valid, "Invalid token should return False"
    print()

    # Test 4: Create session cookie
    print("Test 4: Creating session cookie...")
    cookie = await create_session_cookie()
    print(f"  ✓ Cookie created: {cookie[:50]}...")
    assert cookie and len(cookie) > 0, "Cookie should be non-empty"
    print()

    # Test 5: Verify valid session cookie
    print("Test 5: Verifying valid session cookie...")
    is_valid = await verify_session_cookie(cookie)
    print(f"  ✓ Valid cookie verified: {is_valid}")
    assert is_valid, "Valid cookie should return True"
    print()

    # Test 6: Verify invalid session cookie
    print("Test 6: Verifying invalid session cookie...")
    is_valid = await verify_session_cookie("invalid.cookie.signature")
    print(f"  ✓ Invalid cookie rejected: {not is_valid}")
    assert not is_valid, "Invalid cookie should return False"
    print()

    # Test 7: Verify empty session cookie
    print("Test 7: Verifying empty session cookie...")
    is_valid = await verify_session_cookie("")
    print(f"  ✓ Empty cookie rejected: {not is_valid}")
    assert not is_valid, "Empty cookie should return False"
    print()

    # Test 8: Get cookie settings
    print("Test 8: Getting cookie settings...")
    settings = get_cookie_settings()
    print(f"  ✓ Cookie name: {settings['key']}")
    print(f"  ✓ HTTPOnly: {settings['httponly']}")
    print(f"  ✓ Secure: {settings['secure']}")
    print(f"  ✓ SameSite: {settings['samesite']}")
    print(f"  ✓ Max age: {settings['max_age']} seconds ({settings['max_age'] / 3600} hours)")
    assert settings["httponly"] is True, "Cookies should be HTTPOnly"
    # secure=False in development/test environment, True in production
    env = os.getenv("ENVIRONMENT", "development").lower()
    if env in ("development", "dev", "local"):
        assert settings["secure"] is False, "Cookies should not be Secure in dev mode"
    else:
        assert settings["secure"] is True, "Cookies should be Secure in production"
    print()

    # Test 9: Generate secure token
    print("Test 9: Generating secure tokens...")
    token1 = await generate_secure_token()
    token2 = await generate_secure_token()
    print(f"  ✓ Token 1: {token1[:30]}...")
    print(f"  ✓ Token 2: {token2[:30]}...")
    print(f"  ✓ Tokens are unique: {token1 != token2}")
    assert token1 != token2, "Generated tokens should be unique"
    assert len(token1) >= 40, "Tokens should be sufficiently long"
    print()

    # Test 10: Test with missing configuration
    print("Test 10: Testing with missing configuration...")
    # Temporarily clear environment variables
    old_token = os.environ.pop("ROUTER_ADMIN_TOKEN", None)
    old_secret = os.environ.pop("ROUTER_COOKIE_SECRET", None)

    # Force settings to have empty tokens (ignore .env file)
    app.config.settings = Settings(
        _env_file=None,
        router_admin_token=None,
        router_cookie_secret=None,
    )

    try:
        await verify_admin_token("test")
        print("  ✗ Should have raised MissingConfigError")
        assert False, "Should raise MissingConfigError"
    except MissingConfigError:
        print("  ✓ MissingConfigError raised for missing ROUTER_ADMIN_TOKEN")

    try:
        await create_session_cookie()
        print("  ✗ Should have raised MissingConfigError")
        assert False, "Should raise MissingConfigError"
    except MissingConfigError:
        print("  ✓ MissingConfigError raised for missing ROUTER_COOKIE_SECRET")

    # Restore environment variables
    if old_token:
        os.environ["ROUTER_ADMIN_TOKEN"] = old_token
    if old_secret:
        os.environ["ROUTER_COOKIE_SECRET"] = old_secret
    app.config.settings = Settings()
    print()

    print("=" * 60)
    print("All tests passed! ✓")
    print("=" * 60)


if __name__ == "__main__":
    try:
        asyncio.run(test_auth_system())
        sys.exit(0)
    except Exception as e:
        print(f"\n✗ Test failed with error: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)
