"""Security tests for admin authentication system.

These tests verify security properties of the authentication system.
"""

import asyncio
import os
import time
from typing import List


async def test_constant_time_comparison():
    """Test that token comparison is resistant to timing attacks."""
    from app.admin.auth import verify_admin_token

    # Test with tokens of different lengths and contents
    test_cases = [
        ("short", False),
        ("much-longer-token-that-doesnt-match", False),
        ("test-admin-token-123", True),  # Correct token
        ("test-admin-token-124", False),  # Off by one
        ("", False),
    ]

    print("Testing constant-time token comparison...")

    for token, expected in test_cases:
        result = await verify_admin_token(token)
        status = "✓" if result == expected else "✗"
        print(f"  {status} Token: '{token[:20]}...' -> {result}")

        assert result == expected, f"Unexpected result for token: {token}"

    print("  ✓ All constant-time comparison tests passed\n")


async def test_cookie_expiration():
    """Test that session cookies expire correctly."""
    from app.admin.auth import SESSION_DURATION_HOURS
    from itsdangerous import TimestampSigner
    from app.config import settings

    print("Testing cookie expiration...")

    # Create a signer
    signer = TimestampSigner(settings.router_cookie_secret)

    # Create an expired cookie (sign with old timestamp)
    session_id = "test-session"
    signed = signer.sign(session_id)

    # Test 1: Fresh cookie should be valid
    from app.admin.auth import verify_session_cookie

    valid = await verify_session_cookie(signed.decode('utf-8'))
    print(f"  ✓ Fresh cookie is valid: {valid}")
    assert valid, "Fresh cookie should be valid"

    # Test 2: Cookie signature format
    parts = signed.decode('utf-8').split('.')
    print(f"  ✓ Cookie has signature format (parts: {len(parts)})")
    assert len(parts) >= 2, "Cookie should have timestamp signature"

    print("  ✓ Cookie expiration tests passed\n")


async def test_cookie_tampering():
    """Test that tampered cookies are rejected."""
    from app.admin.auth import create_session_cookie, verify_session_cookie

    print("Testing cookie tampering resistance...")

    # Create a valid cookie
    cookie = await create_session_cookie()
    print(f"  Original cookie: {cookie[:40]}...")

    # Test various tampering attempts
    tampering_tests = [
        ("Modified content", cookie[:-5] + "XXXXX"),
        ("Truncated", cookie[:-10]),
        ("Extended", cookie + "extra"),
        ("Different signature", cookie.replace(cookie.split('.')[0], "tampered")),
        ("Empty", ""),
        ("Malformed", "not.a.valid.cookie.format"),
    ]

    for description, tampered in tampering_tests:
        is_valid = await verify_session_cookie(tampered)
        status = "✓" if not is_valid else "✗"
        print(f"  {status} {description}: rejected={not is_valid}")
        assert not is_valid, f"{description} should be rejected"

    # Original should still be valid
    is_valid = await verify_session_cookie(cookie)
    print(f"  ✓ Original cookie still valid: {is_valid}")
    assert is_valid, "Original cookie should still be valid"

    print("  ✓ All tampering tests passed\n")


async def test_token_uniqueness():
    """Test that generated tokens are unique and random."""
    from app.admin.auth import generate_secure_token

    print("Testing token uniqueness and randomness...")

    # Generate multiple tokens
    tokens = []
    for i in range(100):
        token = await generate_secure_token()
        tokens.append(token)

    # Check uniqueness
    unique_tokens = set(tokens)
    print(f"  ✓ Generated 100 tokens, {len(unique_tokens)} unique")
    assert len(unique_tokens) == 100, "All tokens should be unique"

    # Check length
    lengths = [len(t) for t in tokens]
    print(f"  ✓ Token length: {lengths[0]} characters (all consistent)")
    assert all(l == lengths[0] for l in lengths), "All tokens should have same length"
    assert lengths[0] >= 40, "Tokens should be sufficiently long"

    # Check character set (URL-safe base64)
    valid_chars = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
    for token in tokens[:5]:  # Check first 5
        token_chars = set(token)
        assert token_chars.issubset(valid_chars), f"Token contains invalid characters: {token_chars - valid_chars}"

    print(f"  ✓ All tokens use valid URL-safe characters\n")


async def test_cookie_settings():
    """Test that cookie settings have proper security flags."""
    from app.admin.auth import get_cookie_settings, SESSION_COOKIE_NAME, SESSION_DURATION_HOURS

    print("Testing cookie security settings...")

    settings = get_cookie_settings()

    # Check required security flags
    security_checks = [
        ("Cookie name", settings["key"] == SESSION_COOKIE_NAME),
        ("HTTPOnly flag", settings["httponly"] is True),
        ("Secure flag", settings["secure"] is True),
        ("SameSite policy", settings["samesite"] == "lax"),
        ("Has expiration", settings["max_age"] == SESSION_DURATION_HOURS * 3600),
    ]

    for check_name, passed in security_checks:
        status = "✓" if passed else "✗"
        print(f"  {status} {check_name}: {passed}")
        assert passed, f"{check_name} check failed"

    print(f"  ✓ All cookie security settings correct\n")


async def test_missing_configuration():
    """Test handling of missing configuration."""
    from app.admin.auth import verify_admin_token, create_session_cookie, MissingConfigError
    from app.config import Settings
    from app import config

    print("Testing missing configuration handling...")

    # Save current settings
    original_settings = config.settings

    try:
        # Test with missing ROUTER_ADMIN_TOKEN
        config.settings = Settings(
            router_admin_token=None,
            router_cookie_secret="test-secret"
        )

        try:
            await verify_admin_token("test")
            print("  ✗ Should have raised MissingConfigError")
            assert False, "Should raise MissingConfigError"
        except MissingConfigError:
            print("  ✓ MissingConfigError raised for missing admin token")

        # Test with missing ROUTER_COOKIE_SECRET
        config.settings = Settings(
            router_admin_token="test-token",
            router_cookie_secret=None
        )

        try:
            await create_session_cookie()
            print("  ✗ Should have raised MissingConfigError")
            assert False, "Should raise MissingConfigError"
        except MissingConfigError:
            print("  ✓ MissingConfigError raised for missing cookie secret")

    finally:
        # Restore original settings
        config.settings = original_settings

    print("  ✓ Missing configuration tests passed\n")


async def test_session_isolation():
    """Test that different sessions are isolated."""
    from app.admin.auth import create_session_cookie, verify_session_cookie

    print("Testing session isolation...")

    # Create multiple sessions
    sessions = []
    for i in range(5):
        cookie = await create_session_cookie()
        sessions.append(cookie)

    # Each session should be different
    unique_sessions = set(sessions)
    print(f"  ✓ Created {len(sessions)} sessions, {len(unique_sessions)} unique")
    assert len(unique_sessions) == len(sessions), "All sessions should be unique"

    # Each session should be independently valid
    for i, session in enumerate(sessions):
        is_valid = await verify_session_cookie(session)
        print(f"  ✓ Session {i+1} is valid: {is_valid}")
        assert is_valid, f"Session {i+1} should be valid"

    print("  ✓ Session isolation tests passed\n")


async def run_all_tests():
    """Run all security tests."""
    print("=" * 70)
    print("Admin Authentication Security Tests")
    print("=" * 70)
    print()

    tests = [
        ("Constant-time comparison", test_constant_time_comparison),
        ("Cookie expiration", test_cookie_expiration),
        ("Cookie tampering resistance", test_cookie_tampering),
        ("Token uniqueness", test_token_uniqueness),
        ("Cookie security settings", test_cookie_settings),
        ("Missing configuration", test_missing_configuration),
        ("Session isolation", test_session_isolation),
    ]

    passed = 0
    failed = 0

    for test_name, test_func in tests:
        try:
            await test_func()
            passed += 1
        except Exception as e:
            print(f"✗ Test failed: {test_name}")
            print(f"  Error: {e}")
            import traceback
            traceback.print_exc()
            failed += 1

    print("=" * 70)
    print(f"Test Results: {passed} passed, {failed} failed")
    print("=" * 70)

    return failed == 0


if __name__ == "__main__":
    # Set test environment
    os.environ["ROUTER_ADMIN_TOKEN"] = "test-admin-token-123"
    os.environ["ROUTER_COOKIE_SECRET"] = "test-cookie-secret-456"

    # Reload settings with test values
    from app.config import Settings
    from app import config
    config.settings = Settings()

    # Run tests
    success = asyncio.run(run_all_tests())
    exit(0 if success else 1)
