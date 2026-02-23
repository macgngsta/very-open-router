"""
Example: Admin Authentication Flow

This example demonstrates how to use the admin authentication system
in a FastAPI application.
"""

from fastapi import FastAPI, Response, HTTPException, Header, Cookie, Depends
from typing import Optional

from app.admin import (
    verify_admin_token,
    create_session_cookie,
    verify_session_cookie,
    get_cookie_settings,
    check_auth_configured,
    MissingConfigError,
    SESSION_COOKIE_NAME,
)

app = FastAPI(title="Admin Auth Example")


# Startup event to check configuration
@app.on_event("startup")
async def startup_event():
    """Check if admin authentication is configured on startup."""
    is_configured, missing = await check_auth_configured()
    if not is_configured:
        print(f"⚠️  Warning: Admin authentication not configured!")
        print(f"   Missing: {', '.join(missing)}")
    else:
        print("✓ Admin authentication is configured")


# Dependency for protected routes
async def require_auth(
    admin_session: Optional[str] = Cookie(None, alias=SESSION_COOKIE_NAME)
):
    """Dependency that requires valid admin authentication."""
    if not admin_session:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    is_valid = await verify_session_cookie(admin_session)
    if not is_valid:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired session",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return True  # Authentication successful


# Login endpoint
@app.post("/admin/login")
async def login(authorization: Optional[str] = Header(None)):
    """
    Login to admin interface with bearer token.

    Example:
        curl -X POST http://localhost:8080/admin/login \
             -H "Authorization: Bearer your-admin-token"
    """
    if not authorization:
        raise HTTPException(
            status_code=401,
            detail="Missing Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Invalid Authorization header format. Use: Bearer <token>",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = authorization.replace("Bearer ", "")

    try:
        # Verify admin token
        is_valid = await verify_admin_token(token)
        if not is_valid:
            raise HTTPException(
                status_code=401,
                detail="Invalid admin token",
                headers={"WWW-Authenticate": "Bearer"},
            )

        # Create session cookie
        cookie_value = await create_session_cookie()
        cookie_settings = get_cookie_settings()

        # Return success response with cookie
        response = Response(
            content='{"status": "authenticated", "message": "Login successful"}',
            media_type="application/json",
        )
        response.set_cookie(value=cookie_value, **cookie_settings)

        return response

    except MissingConfigError as e:
        raise HTTPException(status_code=500, detail=f"Configuration error: {str(e)}")


# Logout endpoint
@app.post("/admin/logout")
async def logout():
    """
    Logout from admin interface (clears session cookie).

    Example:
        curl -X POST http://localhost:8080/admin/logout \
             -b "admin_session=<cookie-value>"
    """
    cookie_settings = get_cookie_settings()

    response = Response(
        content='{"status": "logged_out", "message": "Logout successful"}',
        media_type="application/json",
    )

    # Clear the session cookie
    response.delete_cookie(
        key=cookie_settings["key"],
        httponly=cookie_settings["httponly"],
        secure=cookie_settings["secure"],
        samesite=cookie_settings["samesite"],
    )

    return response


# Check authentication status
@app.get("/admin/status")
async def status(authenticated: bool = Depends(require_auth)):
    """
    Check current authentication status.
    Requires valid session cookie.

    Example:
        curl http://localhost:8080/admin/status \
             -b "admin_session=<cookie-value>"
    """
    return {
        "authenticated": authenticated,
        "message": "You are authenticated",
    }


# Protected route example
@app.get("/admin/dashboard")
async def dashboard(authenticated: bool = Depends(require_auth)):
    """
    Example protected route that requires authentication.

    Example:
        curl http://localhost:8080/admin/dashboard \
             -b "admin_session=<cookie-value>"
    """
    return {
        "dashboard": "Welcome to the admin dashboard!",
        "features": [
            "View system statistics",
            "Monitor provider health",
            "Manage routing rules",
            "View request logs",
        ],
    }


# Public route (no authentication required)
@app.get("/")
async def root():
    """Public endpoint - no authentication required."""
    return {
        "app": "LLM Gateway Admin Auth Example",
        "endpoints": {
            "login": "POST /admin/login (Authorization: Bearer <token>)",
            "logout": "POST /admin/logout",
            "status": "GET /admin/status (requires auth)",
            "dashboard": "GET /admin/dashboard (requires auth)",
        },
    }


if __name__ == "__main__":
    import uvicorn

    # Run the example server
    # Note: In production, use proper HTTPS
    uvicorn.run(app, host="0.0.0.0", port=8080)
