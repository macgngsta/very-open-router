# Admin Authentication Module

This module provides secure token-based authentication and session management for the LLM Gateway admin interface.

## Overview

The authentication system consists of two layers:

1. **Token Authentication**: Initial authentication using a static admin token
2. **Session Management**: Cookie-based sessions with signed tokens for subsequent requests

## Configuration

### Environment Variables

Two environment variables must be set:

```bash
# Required: Admin token for initial authentication
ROUTER_ADMIN_TOKEN=your-secure-admin-token-here

# Required: Secret key for signing session cookies
ROUTER_COOKIE_SECRET=your-secure-cookie-secret-here
```

### Generating Secure Values

You can generate secure random values using the provided function:

```python
from app.admin.auth import generate_secure_token

# Generate a secure admin token
admin_token = await generate_secure_token()

# Generate a secure cookie secret
cookie_secret = await generate_secure_token()
```

Or using Python directly:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

## Usage

### 1. Token Authentication

Use `verify_admin_token()` to verify the admin token provided by the user:

```python
from app.admin.auth import verify_admin_token, InvalidTokenError, MissingConfigError

try:
    is_valid = await verify_admin_token(user_provided_token)
    if is_valid:
        # Create session cookie
        cookie = await create_session_cookie()
        # Set cookie in response
    else:
        # Return 401 Unauthorized
        pass
except MissingConfigError:
    # Configuration error - return 500
    pass
```

### 2. Session Cookie Management

#### Creating a Session Cookie

```python
from app.admin.auth import create_session_cookie, get_cookie_settings

# Create signed session cookie
cookie_value = await create_session_cookie()

# Get recommended cookie settings
settings = get_cookie_settings()

# Set cookie in FastAPI response
response.set_cookie(
    value=cookie_value,
    **settings
)
```

#### Verifying a Session Cookie

```python
from app.admin.auth import verify_session_cookie

# Get cookie from request
cookie = request.cookies.get("admin_session")

# Verify the cookie
is_valid = await verify_session_cookie(cookie)
if is_valid:
    # User is authenticated
    pass
else:
    # User is not authenticated or session expired
    pass
```

### 3. Configuration Check

Check if authentication is properly configured:

```python
from app.admin.auth import check_auth_configured

is_configured, missing_vars = await check_auth_configured()
if not is_configured:
    print(f"Missing configuration: {', '.join(missing_vars)}")
```

## Security Features

### Token Verification

- Uses `secrets.compare_digest()` for constant-time comparison
- Prevents timing attacks

### Session Cookies

- **Signed with HMAC**: Uses `itsdangerous.TimestampSigner`
- **Timestamped**: Automatic expiration checking
- **HTTPOnly**: Cannot be accessed by JavaScript
- **Secure**: Only transmitted over HTTPS
- **SameSite=Lax**: CSRF protection
- **24-hour expiration**: Configurable via `SESSION_DURATION_HOURS`

### Error Handling

The module provides specific exceptions:

- `MissingConfigError`: Required environment variables not set
- `InvalidTokenError`: Invalid admin token
- `InvalidSessionError`: Invalid or expired session cookie

## API Reference

### Functions

#### `verify_admin_token(token: str) -> bool`

Verify that the provided token matches the configured admin token.

**Parameters:**
- `token` (str): The admin token to verify

**Returns:**
- `bool`: True if the token is valid, False otherwise

**Raises:**
- `MissingConfigError`: If ROUTER_ADMIN_TOKEN is not configured

---

#### `create_session_cookie() -> str`

Create a signed session cookie with timestamp.

**Returns:**
- `str`: A signed session cookie value

**Raises:**
- `MissingConfigError`: If ROUTER_COOKIE_SECRET is not configured

---

#### `verify_session_cookie(cookie: str) -> bool`

Verify that a session cookie is valid and not expired.

**Parameters:**
- `cookie` (str): The signed session cookie value

**Returns:**
- `bool`: True if the cookie is valid and not expired, False otherwise

**Raises:**
- `MissingConfigError`: If ROUTER_COOKIE_SECRET is not configured

---

#### `get_cookie_settings() -> dict`

Get the recommended cookie settings for session cookies.

**Returns:**
- `dict`: Cookie settings suitable for `Response.set_cookie()`

Keys include:
- `key`: Cookie name ("admin_session")
- `httponly`: True
- `secure`: True
- `samesite`: "lax"
- `max_age`: 86400 (24 hours in seconds)

---

#### `generate_secure_token() -> str`

Generate a cryptographically secure random token.

**Returns:**
- `str`: A secure random token (URL-safe, 32 bytes = 43 characters)

---

#### `check_auth_configured() -> tuple[bool, list[str]]`

Check if authentication is properly configured.

**Returns:**
- `tuple`: (is_configured, list_of_missing_vars)

## Example: FastAPI Login Route

```python
from fastapi import APIRouter, Response, HTTPException, Header
from app.admin.auth import (
    verify_admin_token,
    create_session_cookie,
    get_cookie_settings,
    MissingConfigError,
)

router = APIRouter()

@router.post("/admin/login")
async def login(authorization: str = Header(None)):
    """Login to admin interface with token."""

    # Extract token from Authorization header
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid authorization header")

    token = authorization.replace("Bearer ", "")

    try:
        # Verify admin token
        is_valid = await verify_admin_token(token)
        if not is_valid:
            raise HTTPException(status_code=401, detail="Invalid admin token")

        # Create session cookie
        cookie_value = await create_session_cookie()
        cookie_settings = get_cookie_settings()

        # Return success with cookie
        response = Response(content='{"status": "logged_in"}', media_type="application/json")
        response.set_cookie(value=cookie_value, **cookie_settings)

        return response

    except MissingConfigError as e:
        raise HTTPException(status_code=500, detail=str(e))
```

## Example: Protected Route Middleware

```python
from fastapi import Request, HTTPException
from app.admin.auth import verify_session_cookie

async def require_admin_auth(request: Request):
    """Middleware to require admin authentication."""

    cookie = request.cookies.get("admin_session")
    is_valid = await verify_session_cookie(cookie)

    if not is_valid:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated or session expired"
        )
```

## Testing

The authentication system includes comprehensive tests. Run them with:

```bash
# Set test environment variables
export ROUTER_ADMIN_TOKEN="test-token"
export ROUTER_COOKIE_SECRET="test-secret"

# Run tests (if test framework is set up)
pytest tests/test_admin_auth.py
```

## Security Considerations

1. **Never log or expose the admin token or cookie secret**
2. **Always use HTTPS in production** (secure cookies)
3. **Rotate the admin token regularly**
4. **Rotate the cookie secret if compromised** (invalidates all sessions)
5. **Use strong, randomly generated values** (at least 32 bytes)
6. **Monitor failed authentication attempts**
7. **Consider adding rate limiting** to prevent brute force attacks

## Integration Checklist

- [ ] Set `ROUTER_ADMIN_TOKEN` in production environment
- [ ] Set `ROUTER_COOKIE_SECRET` in production environment
- [ ] Verify both values are at least 32 bytes of random data
- [ ] Enable HTTPS/TLS on the server
- [ ] Implement login route using `verify_admin_token()`
- [ ] Implement session verification on protected routes
- [ ] Add logout route that clears the session cookie
- [ ] Set up monitoring for authentication failures
- [ ] Document admin token rotation procedure
- [ ] Test authentication flow end-to-end

## Future Enhancements

Potential improvements for future versions:

- [ ] Multi-user support with database-backed user accounts
- [ ] Role-based access control (RBAC)
- [ ] OAuth2/OIDC integration
- [ ] Two-factor authentication (2FA)
- [ ] Session management dashboard
- [ ] Automatic session cleanup
- [ ] Audit logging for authentication events
- [ ] Rate limiting on login attempts
- [ ] Password reset functionality (if moving to user accounts)
