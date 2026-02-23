"""Admin web UI routes with server-rendered HTML pages.

This module provides the web interface for the admin dashboard, including:
- Login page and authentication
- Dashboard with system metrics
- Provider management
- Model and candidate configuration
- Request log viewer
- Health history viewer

All routes use Jinja2 templates for server-side rendering and require
authentication via session cookies (except /admin/login).
"""

import logging
from typing import Optional
from fastapi import APIRouter, Request, Response, Cookie, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pathlib import Path

from app.admin.auth import (
    verify_admin_token,
    create_session_cookie,
    verify_session_cookie,
    get_cookie_settings,
    SESSION_COOKIE_NAME,
    InvalidTokenError,
    MissingConfigError,
)
from app.admin.queries import (
    get_summary_metrics,
    get_provider_metrics,
    get_model_metrics,
    get_recent_errors,
)
from app.db import (
    get_all_settings,
    get_providers,
    get_provider,
    get_logical_models,
    get_candidates,
    get_recent_requests,
    get_health_history,
)

logger = logging.getLogger(__name__)

# Create router
router = APIRouter()

# Configure Jinja2 templates
templates_dir = Path(__file__).parent / "templates"
templates = Jinja2Templates(directory=str(templates_dir))


# ============================================================================
# Custom Jinja2 Filters
# ============================================================================

def format_timestamp(timestamp_ms):
    """Format Unix timestamp (milliseconds) to human-readable date/time."""
    if not timestamp_ms:
        return "N/A"
    from datetime import datetime
    try:
        dt = datetime.fromtimestamp(timestamp_ms / 1000)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, OSError):
        return "Invalid"


def format_number(num):
    """Format large numbers with thousands separators."""
    if num is None:
        return "0"
    try:
        return f"{int(num):,}"
    except (ValueError, TypeError):
        return str(num)


# Register custom filters
templates.env.filters["format_timestamp"] = format_timestamp
templates.env.filters["format_number"] = format_number


# ============================================================================
# Authentication Helper
# ============================================================================

async def check_auth(request: Request, admin_session: Optional[str] = None) -> bool:
    """Check if the user is authenticated via session cookie.

    Args:
        request: FastAPI request object
        admin_session: Session cookie value from Cookie parameter

    Returns:
        bool: True if authenticated, False otherwise
    """
    if not admin_session:
        return False

    try:
        is_valid = await verify_session_cookie(admin_session)
        return is_valid
    except MissingConfigError:
        logger.error("Authentication not configured properly")
        return False
    except Exception as e:
        logger.error(f"Error checking authentication: {e}")
        return False


# ============================================================================
# Login
# ============================================================================

@router.get("/admin/login", response_class=HTMLResponse)
async def login_page(request: Request, error: Optional[str] = None):
    """Display the login page.

    Query parameters:
        error: Optional error message to display
    """
    return templates.TemplateResponse(
        "login.html",
        {
            "request": request,
            "error": error,
        }
    )


@router.post("/admin/login")
async def login_submit(
    response: Response,
    token: str = Form(...),
):
    """Process login form submission.

    Validates the admin token and creates a session cookie on success.
    Redirects to dashboard on success, back to login with error on failure.
    """
    try:
        # Verify the admin token
        is_valid = await verify_admin_token(token)

        if not is_valid:
            # Invalid token - redirect back to login with error
            return RedirectResponse(
                url="/admin/login?error=Invalid+token",
                status_code=303
            )

        # Create session cookie
        session_cookie = await create_session_cookie()

        # Create redirect response to dashboard
        redirect = RedirectResponse(url="/admin", status_code=303)

        # Set session cookie
        cookie_settings = get_cookie_settings()
        redirect.set_cookie(
            value=session_cookie,
            **cookie_settings
        )

        logger.info("Admin user logged in successfully")
        return redirect

    except MissingConfigError as e:
        logger.error(f"Configuration error during login: {e}")
        return RedirectResponse(
            url="/admin/login?error=Authentication+not+configured",
            status_code=303
        )
    except Exception as e:
        logger.error(f"Error during login: {e}")
        return RedirectResponse(
            url="/admin/login?error=Login+failed",
            status_code=303
        )


@router.post("/admin/logout")
async def logout(response: Response):
    """Log out the user by clearing the session cookie."""
    redirect = RedirectResponse(url="/admin/login", status_code=303)
    redirect.delete_cookie(SESSION_COOKIE_NAME)
    return redirect


# ============================================================================
# Dashboard
# ============================================================================

@router.get("/admin", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    admin_session: Optional[str] = Cookie(None),
    window: int = 3600000,  # 1 hour in milliseconds
):
    """Display the admin dashboard with system metrics.

    Query parameters:
        window: Time window in milliseconds (default: 3600000 = 1 hour)
    """
    # Check authentication
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    try:
        # Fetch dashboard data
        summary = await get_summary_metrics(window)
        provider_metrics = await get_provider_metrics(window)
        model_metrics = await get_model_metrics(window)
        recent_errors = await get_recent_errors(window, limit=10)

        return templates.TemplateResponse(
            "dashboard.html",
            {
                "request": request,
                "summary": summary,
                "provider_metrics": provider_metrics,
                "model_metrics": model_metrics,
                "recent_errors": recent_errors,
                "window": window,
            }
        )
    except Exception as e:
        logger.error(f"Error loading dashboard: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {
                "request": request,
                "error_message": f"Failed to load dashboard: {str(e)}",
            },
            status_code=500
        )


# ============================================================================
# Settings
# ============================================================================

@router.get("/admin/settings", response_class=HTMLResponse)
async def settings_page(
    request: Request,
    admin_session: Optional[str] = Cookie(None),
):
    """Display the settings editor page."""
    # Check authentication
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    try:
        # Fetch all settings
        settings = await get_all_settings()

        return templates.TemplateResponse(
            "settings.html",
            {
                "request": request,
                "settings": settings,
            }
        )
    except Exception as e:
        logger.error(f"Error loading settings: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {
                "request": request,
                "error_message": f"Failed to load settings: {str(e)}",
            },
            status_code=500
        )


# ============================================================================
# Providers
# ============================================================================

@router.get("/admin/providers", response_class=HTMLResponse)
async def providers_list(
    request: Request,
    admin_session: Optional[str] = Cookie(None),
):
    """Display the provider list page."""
    # Check authentication
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    try:
        # Fetch all providers
        providers = await get_providers()

        return templates.TemplateResponse(
            "providers.html",
            {
                "request": request,
                "providers": providers,
            }
        )
    except Exception as e:
        logger.error(f"Error loading providers: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {
                "request": request,
                "error_message": f"Failed to load providers: {str(e)}",
            },
            status_code=500
        )


@router.get("/admin/providers/new", response_class=HTMLResponse)
async def provider_new(
    request: Request,
    admin_session: Optional[str] = Cookie(None),
):
    """Display the add provider form."""
    # Check authentication
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    return templates.TemplateResponse(
        "provider_form.html",
        {
            "request": request,
            "provider": None,  # No existing provider data
            "mode": "create",
        }
    )


@router.get("/admin/providers/{provider_id}/edit", response_class=HTMLResponse)
async def provider_edit(
    request: Request,
    provider_id: str,
    admin_session: Optional[str] = Cookie(None),
):
    """Display the edit provider form."""
    # Check authentication
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    try:
        # Fetch provider data
        provider = await get_provider(provider_id)

        if not provider:
            return templates.TemplateResponse(
                "error.html",
                {
                    "request": request,
                    "error_message": f"Provider '{provider_id}' not found",
                },
                status_code=404
            )

        return templates.TemplateResponse(
            "provider_form.html",
            {
                "request": request,
                "provider": provider,
                "mode": "edit",
            }
        )
    except Exception as e:
        logger.error(f"Error loading provider: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {
                "request": request,
                "error_message": f"Failed to load provider: {str(e)}",
            },
            status_code=500
        )


# ============================================================================
# Models and Candidates
# ============================================================================

@router.get("/admin/models", response_class=HTMLResponse)
async def models_list(
    request: Request,
    admin_session: Optional[str] = Cookie(None),
):
    """Display the models and candidates page."""
    # Check authentication
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    try:
        # Fetch logical models
        logical_models = await get_logical_models()

        # For each logical model, fetch its candidates
        models_with_candidates = []
        for model in logical_models:
            candidates = await get_candidates(logical_model=model['model_name'])
            models_with_candidates.append({
                'model': model,
                'candidates': candidates,
            })

        return templates.TemplateResponse(
            "models.html",
            {
                "request": request,
                "models_with_candidates": models_with_candidates,
            }
        )
    except Exception as e:
        logger.error(f"Error loading models: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {
                "request": request,
                "error_message": f"Failed to load models: {str(e)}",
            },
            status_code=500
        )


@router.get("/admin/models/{model}/candidates", response_class=HTMLResponse)
async def model_candidates(
    request: Request,
    model: str,
    admin_session: Optional[str] = Cookie(None),
):
    """Display candidates for a specific model."""
    # Check authentication
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    try:
        # Fetch candidates for this model
        candidates = await get_candidates(logical_model=model)

        return templates.TemplateResponse(
            "model_candidates.html",
            {
                "request": request,
                "model": model,
                "candidates": candidates,
            }
        )
    except Exception as e:
        logger.error(f"Error loading candidates for model {model}: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {
                "request": request,
                "error_message": f"Failed to load candidates: {str(e)}",
            },
            status_code=500
        )


# ============================================================================
# Request Log
# ============================================================================

@router.get("/admin/requests", response_class=HTMLResponse)
async def requests_log(
    request: Request,
    admin_session: Optional[str] = Cookie(None),
    limit: int = 100,
):
    """Display the request log viewer.

    Query parameters:
        limit: Maximum number of requests to display (default: 100)
    """
    # Check authentication
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    try:
        # Fetch recent requests
        requests = await get_recent_requests(limit=limit)

        return templates.TemplateResponse(
            "requests.html",
            {
                "request": request,
                "requests": requests,
                "limit": limit,
            }
        )
    except Exception as e:
        logger.error(f"Error loading request log: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {
                "request": request,
                "error_message": f"Failed to load request log: {str(e)}",
            },
            status_code=500
        )


# ============================================================================
# Health History
# ============================================================================

@router.get("/admin/health", response_class=HTMLResponse)
async def health_history(
    request: Request,
    admin_session: Optional[str] = Cookie(None),
    provider_id: Optional[str] = None,
    limit: int = 100,
):
    """Display provider health history.

    Query parameters:
        provider_id: Filter to specific provider (optional)
        limit: Maximum number of health checks to display (default: 100)
    """
    # Check authentication
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    try:
        # Fetch providers for dropdown
        providers = await get_providers()

        # Fetch health history if provider selected
        health_data = None
        if provider_id:
            health_data = await get_health_history(provider_id, limit=limit)

        return templates.TemplateResponse(
            "health.html",
            {
                "request": request,
                "providers": providers,
                "selected_provider": provider_id,
                "health_data": health_data,
                "limit": limit,
            }
        )
    except Exception as e:
        logger.error(f"Error loading health history: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {
                "request": request,
                "error_message": f"Failed to load health history: {str(e)}",
            },
            status_code=500
        )
