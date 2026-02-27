"""Admin authentication system for Very Open Router.

This module provides token-based authentication and session management for the admin interface.
It uses environment variables for configuration and itsdangerous for secure cookie signing.

Security features:
- Token-based authentication via ROUTER_ADMIN_TOKEN
- Signed session cookies with ROUTER_COOKIE_SECRET
- 24-hour session expiration
- httponly and secure cookie flags
"""

import logging
import secrets
from datetime import datetime, timedelta
from typing import Optional

from itsdangerous import BadSignature, SignatureExpired, TimestampSigner, URLSafeTimedSerializer
from fastapi import Request, Cookie, HTTPException

import app.config

logger = logging.getLogger(__name__)

# Session configuration
SESSION_DURATION_HOURS = 24
SESSION_COOKIE_NAME = "admin_session"


class AuthenticationError(Exception):
    """Base exception for authentication errors."""
    pass


class InvalidTokenError(AuthenticationError):
    """Raised when an invalid admin token is provided."""
    pass


class InvalidSessionError(AuthenticationError):
    """Raised when a session cookie is invalid or expired."""
    pass


class MissingConfigError(AuthenticationError):
    """Raised when required configuration is missing."""
    pass


async def verify_admin_token(token: str) -> bool:
    """Verify that the provided token matches the configured admin token.

    Args:
        token: The admin token to verify

    Returns:
        bool: True if the token is valid, False otherwise

    Raises:
        MissingConfigError: If ROUTER_ADMIN_TOKEN is not configured
    """
    if not app.config.settings.router_admin_token:
        logger.error("ROUTER_ADMIN_TOKEN environment variable is not set")
        raise MissingConfigError("Admin authentication is not configured")

    # Use constant-time comparison to prevent timing attacks
    try:
        return secrets.compare_digest(token, app.config.settings.router_admin_token)
    except Exception as e:
        logger.warning(f"Error comparing tokens: {e}")
        return False


async def create_session_cookie() -> str:
    """Create a signed session cookie with timestamp.

    The cookie contains a random session ID signed with the configured secret.
    The signature includes a timestamp for expiration checking.

    Returns:
        str: A signed session cookie value

    Raises:
        MissingConfigError: If ROUTER_COOKIE_SECRET is not configured
    """
    if not app.config.settings.router_cookie_secret:
        logger.error("ROUTER_COOKIE_SECRET environment variable is not set")
        raise MissingConfigError("Cookie signing is not configured")

    # Create a signer with the configured secret
    signer = TimestampSigner(app.config.settings.router_cookie_secret)

    # Generate a random session ID
    session_id = secrets.token_urlsafe(32)

    # Sign the session ID with timestamp
    signed_cookie = signer.sign(session_id).decode('utf-8')

    logger.info(f"Created new admin session (ID: {session_id[:8]}...)")

    return signed_cookie


async def verify_session_cookie(cookie: str) -> bool:
    """Verify that a session cookie is valid and not expired.

    Args:
        cookie: The signed session cookie value

    Returns:
        bool: True if the cookie is valid and not expired, False otherwise

    Raises:
        MissingConfigError: If ROUTER_COOKIE_SECRET is not configured
    """
    if not app.config.settings.router_cookie_secret:
        logger.error("ROUTER_COOKIE_SECRET environment variable is not set")
        raise MissingConfigError("Cookie signing is not configured")

    if not cookie:
        logger.debug("No session cookie provided")
        return False

    # Create a signer with the configured secret
    signer = TimestampSigner(app.config.settings.router_cookie_secret)

    try:
        # Verify signature and check expiration
        max_age_seconds = SESSION_DURATION_HOURS * 3600
        session_id = signer.unsign(cookie.encode('utf-8'), max_age=max_age_seconds)

        logger.debug(f"Valid admin session (ID: {session_id.decode('utf-8')[:8]}...)")
        return True

    except SignatureExpired:
        logger.info("Admin session cookie has expired")
        return False

    except BadSignature:
        logger.warning("Invalid admin session cookie signature")
        return False

    except Exception as e:
        logger.error(f"Error verifying session cookie: {e}")
        return False


def get_cookie_settings() -> dict:
    """Get the recommended cookie settings for session cookies.

    Returns:
        dict: Cookie settings suitable for FastAPI Response.set_cookie()
    """
    return {
        "key": SESSION_COOKIE_NAME,
        "httponly": True,
        "secure": True,  # Only send over HTTPS
        "samesite": "lax",  # CSRF protection
        "max_age": SESSION_DURATION_HOURS * 3600,  # 24 hours in seconds
    }


async def generate_secure_token() -> str:
    """Generate a cryptographically secure random token.

    This can be used to generate initial admin tokens or cookie secrets.

    Returns:
        str: A secure random token (URL-safe, 32 bytes = 43 characters)
    """
    return secrets.token_urlsafe(32)


async def check_auth_configured() -> tuple[bool, list[str]]:
    """Check if authentication is properly configured.

    Returns:
        tuple: (is_configured, list_of_missing_vars)
    """
    missing = []

    if not app.config.settings.router_admin_token:
        missing.append("ROUTER_ADMIN_TOKEN")

    if not app.config.settings.router_cookie_secret:
        missing.append("ROUTER_COOKIE_SECRET")

    is_configured = len(missing) == 0

    return is_configured, missing


# ============================================================================
# FastAPI Dependencies
# ============================================================================

async def require_admin_auth(
    request: Request,
    admin_session: Optional[str] = Cookie(None)
) -> bool:
    """FastAPI dependency that requires admin authentication.

    This dependency automatically checks authentication and redirects to login
    if the user is not authenticated. Use this as a dependency in routes that
    require authentication.

    Args:
        request: FastAPI request object
        admin_session: Session cookie value from Cookie parameter

    Returns:
        bool: True if authenticated

    Raises:
        HTTPException: 303 redirect to login if not authenticated
    """
    if not admin_session:
        raise HTTPException(
            status_code=303,
            headers={"Location": "/admin/login"}
        )

    try:
        is_valid = await verify_session_cookie(admin_session)
        if not is_valid:
            raise HTTPException(
                status_code=303,
                headers={"Location": "/admin/login"}
            )
        return True
    except MissingConfigError:
        logger.error("Authentication not configured properly")
        raise HTTPException(
            status_code=303,
            headers={"Location": "/admin/login?error=config"}
        )
    except Exception as e:
        logger.error(f"Error checking authentication: {e}")
        raise HTTPException(
            status_code=303,
            headers={"Location": "/admin/login?error=server_error"}
        )


# ============================================================================
# CSRF Protection
# ============================================================================

CSRF_TOKEN_MAX_AGE = 3600  # 1 hour in seconds


def generate_csrf_token(session_cookie: str) -> str:
    """Generate CSRF token from session cookie.

    The token is a signed version of the session cookie with a timestamp,
    ensuring it can only be used within the max_age window.

    Args:
        session_cookie: The user's session cookie value

    Returns:
        str: A signed CSRF token

    Raises:
        MissingConfigError: If ROUTER_COOKIE_SECRET is not configured
    """
    if not app.config.settings.router_cookie_secret:
        logger.error("ROUTER_COOKIE_SECRET environment variable is not set")
        raise MissingConfigError("Cookie signing is not configured")

    serializer = URLSafeTimedSerializer(app.config.settings.router_cookie_secret)
    return serializer.dumps(session_cookie, salt="csrf")


def verify_csrf_token(csrf_token: str, session_cookie: str, max_age: int = CSRF_TOKEN_MAX_AGE) -> bool:
    """Verify CSRF token matches session.

    Args:
        csrf_token: The CSRF token to verify
        session_cookie: The user's session cookie value
        max_age: Maximum age of token in seconds (default: 3600 = 1 hour)

    Returns:
        bool: True if the token is valid and matches the session, False otherwise
    """
    if not app.config.settings.router_cookie_secret:
        logger.error("ROUTER_COOKIE_SECRET environment variable is not set")
        return False

    if not csrf_token or not session_cookie:
        logger.debug("Missing CSRF token or session cookie")
        return False

    serializer = URLSafeTimedSerializer(app.config.settings.router_cookie_secret)
    try:
        data = serializer.loads(csrf_token, salt="csrf", max_age=max_age)
        return secrets.compare_digest(data, session_cookie)
    except SignatureExpired:
        logger.info("CSRF token has expired")
        return False
    except BadSignature:
        logger.warning("Invalid CSRF token signature")
        return False
    except Exception as e:
        logger.error(f"Error verifying CSRF token: {e}")
        return False
