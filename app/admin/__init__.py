"""Admin module for dashboard and management."""

from app.admin.auth import (
    verify_admin_token,
    create_session_cookie,
    verify_session_cookie,
    check_auth_configured,
    generate_secure_token,
    get_cookie_settings,
    AuthenticationError,
    InvalidTokenError,
    InvalidSessionError,
    MissingConfigError,
    SESSION_COOKIE_NAME,
    SESSION_DURATION_HOURS,
)

__all__ = [
    "verify_admin_token",
    "create_session_cookie",
    "verify_session_cookie",
    "check_auth_configured",
    "generate_secure_token",
    "get_cookie_settings",
    "AuthenticationError",
    "InvalidTokenError",
    "InvalidSessionError",
    "MissingConfigError",
    "SESSION_COOKIE_NAME",
    "SESSION_DURATION_HOURS",
]
