"""Admin module for dashboard and management."""

from app.admin.auth import (
    SESSION_COOKIE_NAME,
    SESSION_DURATION_HOURS,
    AuthenticationError,
    InvalidSessionError,
    InvalidTokenError,
    MissingConfigError,
    check_auth_configured,
    create_session_cookie,
    generate_secure_token,
    get_cookie_settings,
    verify_admin_token,
    verify_session_cookie,
)

__all__ = [
    "SESSION_COOKIE_NAME",
    "SESSION_DURATION_HOURS",
    "AuthenticationError",
    "InvalidSessionError",
    "InvalidTokenError",
    "MissingConfigError",
    "check_auth_configured",
    "create_session_cookie",
    "generate_secure_token",
    "get_cookie_settings",
    "verify_admin_token",
    "verify_session_cookie",
]
