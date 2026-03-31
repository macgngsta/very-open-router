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

import contextlib
import json
import logging
from pathlib import Path

from fastapi import APIRouter, Cookie, Depends, Form, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.admin.auth import (
    SESSION_COOKIE_NAME,
    MissingConfigError,
    create_session_cookie,
    generate_csrf_token,
    get_cookie_settings,
    verify_admin_token,
    verify_session_cookie,
)
from app.admin.queries import (
    get_failover_stats,
    get_model_metrics,
    get_provider_metrics,
    get_recent_errors,
    get_routing_mode_stats,
    get_smart_routing_stats,
    get_summary_metrics,
)
from app.db import (
    get_all_settings,
    get_candidates,
    get_health_history,
    get_logical_models,
    get_provider,
    get_providers,
    get_recent_requests,
)
from app.services import AppServices, get_services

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


def tier_badge(tier, size="sm"):
    """Return HTML badge markup for a tier or capability name."""
    from markupsafe import Markup

    if not tier:
        return Markup(f'<span class="badge badge-ghost badge-{size}">—</span>')

    badge_map = {
        # Cost tiers
        "low": "badge-info",
        "mid": "badge-warning",
        "high": "badge-error",
        "ultra": "badge-accent",
        # Capability logical models
        "fast": "badge-info",
        "balanced": "badge-warning",
        "powerful": "badge-error",
        "frontier": "badge-accent",
        "tools": "badge-secondary",
        "vision": "badge-primary",
        "thinking": "badge-success",
        "embedding": "badge-neutral",
        "auto": "badge-ghost",
    }
    cls = badge_map.get(tier, "badge-ghost")
    return Markup(f'<span class="badge {cls} badge-{size}">{tier}</span>')


# Register custom filters
templates.env.filters["format_timestamp"] = format_timestamp
templates.env.filters["format_number"] = format_number
templates.env.filters["tier_badge"] = tier_badge


# ============================================================================
# Authentication Helper
# ============================================================================


async def check_auth(request: Request, admin_session: str | None = None) -> bool:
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
async def login_page(request: Request, error: str | None = None):
    """Display the login page.

    Query parameters:
        error: Optional error message to display
    """
    return templates.TemplateResponse(
        "login.html",
        {
            "request": request,
            "error": error,
        },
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
            return RedirectResponse(url="/admin/login?error=Invalid+token", status_code=303)

        # Create session cookie
        session_cookie = await create_session_cookie()

        # Create redirect response to dashboard
        redirect = RedirectResponse(url="/admin", status_code=303)

        # Set session cookie
        cookie_settings = get_cookie_settings()
        redirect.set_cookie(value=session_cookie, **cookie_settings)

        logger.info("Admin user logged in successfully")
        return redirect

    except MissingConfigError as e:
        logger.error(f"Configuration error during login: {e}")
        return RedirectResponse(
            url="/admin/login?error=Authentication+not+configured", status_code=303
        )
    except Exception as e:
        logger.error(f"Error during login: {e}")
        return RedirectResponse(url="/admin/login?error=Login+failed", status_code=303)


@router.post("/admin/logout")
async def logout(response: Response):
    """Log out the user by clearing the session cookie."""
    redirect = RedirectResponse(url="/admin/login", status_code=303)
    redirect.delete_cookie(SESSION_COOKIE_NAME)
    return redirect


# ============================================================================
# First-run setup wizard
# ============================================================================


async def _needs_setup() -> bool:
    """Check if any provider is configured (with or without API key)."""
    from app.config import settings
    from app.db import get_db_connection

    async with get_db_connection(settings.database_path) as db:
        # Check for any enabled provider (some like Ollama/Bedrock don't need keys)
        cursor = await db.execute("SELECT COUNT(*) FROM providers WHERE enabled = 1")
        row = await cursor.fetchone()
        if (row[0] or 0) > 0:
            return False

        # Check if setup was explicitly skipped
        cursor = await db.execute("SELECT value FROM app_settings WHERE key = 'setup.skipped'")
        row = await cursor.fetchone()
        if row:
            return False

    # Check if any env-based keys are set
    env_keys = [
        settings.openai_api_key,
        settings.anthropic_api_key,
        settings.gemini_api_key,
        settings.azure_openai_api_key,
        settings.groq_api_key,
        settings.together_api_key,
        settings.fireworks_api_key,
        settings.mistral_api_key,
        settings.deepseek_api_key,
        settings.xai_api_key,
        settings.openrouter_api_key,
    ]
    return not any(k for k in env_keys if k)


@router.get("/admin/setup", response_class=HTMLResponse)
async def setup_wizard(
    request: Request,
    admin_session: str | None = Cookie(None),
    success: bool = False,
):
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    csrf_token = None
    with contextlib.suppress(Exception):
        csrf_token = generate_csrf_token(admin_session)
    return templates.TemplateResponse(
        "setup.html",
        {"request": request, "csrf_token": csrf_token, "success": success},
    )


@router.post("/admin/setup", response_class=HTMLResponse)
async def setup_wizard_submit(
    request: Request,
    admin_session: str | None = Cookie(None),
    provider_type: str = Form(...),
    api_key: str = Form(""),
    set_default: str = Form("0"),
):
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    import json
    import time

    from app.config import settings
    from app.db import get_db_connection

    provider_id = provider_type
    display_names = {
        "openai": "OpenAI",
        "anthropic": "Anthropic",
        "gemini": "Google Gemini",
        "groq": "Groq",
        "together": "Together AI",
        "fireworks": "Fireworks AI",
        "mistral": "Mistral AI",
        "deepseek": "DeepSeek",
        "xai": "xAI (Grok)",
        "openrouter": "OpenRouter",
        "ollama": "Ollama",
        "bedrock": "AWS Bedrock",
    }
    display_name = display_names.get(provider_type, provider_type)
    now = int(time.time() * 1000)

    async with get_db_connection(settings.database_path) as db:
        await db.execute(
            """
            INSERT OR REPLACE INTO providers
                (provider_id, provider_type, display_name, api_key, enabled,
                 priority, max_retries, timeout_seconds, created_at, updated_at)
            VALUES (?, ?, ?, ?, 1, 100, 3, 30, ?, ?)
            """,
            (provider_id, provider_type, display_name, api_key or None, now, now),
        )

        if set_default == "1":
            for ingress in ["openai_chat", "anthropic_messages"]:
                provider_map = json.dumps({ingress: provider_id})
                await db.execute(
                    """
                    INSERT OR REPLACE INTO app_settings
                        (key, value, value_type, description, updated_at, updated_by)
                    VALUES (?, ?, 'json', 'Setup wizard default', ?, 'setup')
                    """,
                    ("routing.passthrough.provider_by_ingress", provider_map, now),
                )
        await db.commit()

    # Reload config
    import app.main

    if app.main.config_manager:
        await app.main.config_manager.load_config()

    return RedirectResponse(url="/admin/setup?success=true", status_code=303)


@router.post("/admin/setup/skip", response_class=HTMLResponse)
async def setup_wizard_skip(
    request: Request,
    admin_session: str | None = Cookie(None),
):
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    import time

    from app.config import settings
    from app.db import get_db_connection

    now = int(time.time() * 1000)
    async with get_db_connection(settings.database_path) as db:
        await db.execute(
            """
            INSERT OR REPLACE INTO app_settings
                (key, value, value_type, description, updated_at, updated_by)
            VALUES (?, '1', 'string', 'Setup wizard skipped', ?, 'setup')
            """,
            ("setup.skipped", now),
        )
        await db.commit()

    return RedirectResponse(url="/admin", status_code=303)


# ============================================================================
# Dashboard
# ============================================================================


def _resolve_provider_health(provider: dict) -> str:
    """Determine health status label for a provider based on its config."""
    import os

    if not provider.get("enabled", True):
        return "inactive"
    provider_type = provider.get("provider_type", "")

    if provider_type == "bedrock":
        return _check_bedrock_credentials()

    needs_key = provider_type not in ("ollama",)
    api_key_env = provider.get("api_key_env")
    if needs_key and api_key_env and not os.getenv(api_key_env):
        return "missing_key"
    return "available"


def _check_bedrock_credentials() -> str:
    """Check if AWS credentials are present and not expired via STS."""
    try:
        import boto3
        from botocore.exceptions import (
            ClientError,
            NoCredentialsError,
            TokenRetrievalError,
        )
    except ImportError:
        return "missing_key"

    try:
        import os

        profile = os.environ.get("AWS_PROFILE")
        session = boto3.Session(profile_name=profile) if profile else boto3.Session()
        sts = session.client("sts")
        sts.get_caller_identity()
        return "available"
    except NoCredentialsError:
        return "missing_key"
    except (ClientError, TokenRetrievalError):
        return "expired_creds"
    except Exception:
        return "expired_creds"


@router.get("/admin", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    admin_session: str | None = Cookie(None),
    window: int = 3600000,  # 1 hour in milliseconds
):
    """Display the admin dashboard with system metrics.

    Query parameters:
        window: Time window in milliseconds (default: 3600000 = 1 hour)
    """
    # Check authentication
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    # First-run: redirect to setup if no providers configured
    if await _needs_setup():
        return RedirectResponse(url="/admin/setup", status_code=303)

    try:
        # Fetch dashboard data
        summary = await get_summary_metrics(window)
        provider_metrics = await get_provider_metrics(window)
        model_metrics = await get_model_metrics(window)
        recent_errors = await get_recent_errors(window, limit=10)

        # v0.2 routing metrics
        routing_stats = await get_routing_mode_stats(window)
        smart_stats = await get_smart_routing_stats(window)
        failover_stats = await get_failover_stats(window)

        # Cache + latency + rate-limit stats for dashboard
        from app.cache import response_cache
        from app.latency_tracker import latency_tracker
        from app.rate_limiter import rate_limiter

        cache_stats = response_cache.get_stats()
        # Convert hit_rate 0..1 → 0..100 for display
        cache_stats["hit_rate"] = round(cache_stats.get("hit_rate", 0) * 100, 2)
        latency_all = latency_tracker.get_all_stats()
        ratelimit_all = rate_limiter.get_all_stats()

        # Merge configured providers with metrics so the dashboard
        # shows ALL providers even when they have no request traffic yet.
        all_providers = await get_providers()
        metrics_by_id = {p["provider_id"]: p for p in provider_metrics}
        merged_providers = []
        for p in all_providers:
            pid = p["provider_id"]
            enabled = p.get("enabled", True)
            health = _resolve_provider_health(p)

            if pid in metrics_by_id:
                entry = metrics_by_id[pid]
                entry["enabled"] = enabled
                if not enabled:
                    entry["current_health"] = "inactive"
                elif health != "available":
                    entry["current_health"] = health
            else:
                entry = {
                    "provider_id": pid,
                    "total_calls": 0,
                    "success_count": 0,
                    "error_count": 0,
                    "success_rate": 0.0,
                    "avg_latency_ms": 0,
                    "current_health": health,
                    "last_checked_at": None,
                    "last_error_message": None,
                    "enabled": enabled,
                }
            merged_providers.append(entry)
        provider_metrics = merged_providers

        # Compute system status counts for the status line
        healthy_count = sum(
            1
            for p in merged_providers
            if p.get("enabled", True) and p.get("current_health") in ("available", "ok")
        )
        needs_attention_count = sum(
            1
            for p in merged_providers
            if p.get("enabled", True)
            and p.get("current_health") not in ("available", "ok", "inactive")
        )

        # Compute onboarding checklist state
        from app.db import get_setting

        onboarding_dismissed = await get_setting("onboarding.dismissed")
        onboarding = None
        if not onboarding_dismissed:
            all_candidates = await get_candidates()
            from app.config import settings as app_settings
            from app.db import get_db_connection

            async with get_db_connection(app_settings.database_path) as conn:
                cursor = await conn.execute("SELECT COUNT(*) FROM api_keys")
                api_key_count = (await cursor.fetchone())[0] or 0

            routing_mode_set = await get_setting("routing.mode.global")

            onboarding = {
                "has_provider": len(all_providers) > 0,
                "has_models": len(all_candidates) > 0,
                "has_routing": routing_mode_set is not None,
                "has_api_key": api_key_count > 0,
                "has_traffic": summary.get("total_calls", 0) > 0,
            }
            onboarding["completed_count"] = sum(1 for v in onboarding.values() if v is True)
            onboarding["all_complete"] = onboarding["completed_count"] == 5

        # Check if this is an HTMX request (returns partial, not full page)
        is_htmx = request.headers.get("HX-Request") == "true"
        template_name = "dashboard_content.html" if is_htmx else "dashboard.html"

        csrf_token = None
        with contextlib.suppress(Exception):
            csrf_token = generate_csrf_token(admin_session)

        return templates.TemplateResponse(
            template_name,
            {
                "request": request,
                "summary": summary,
                "providers": provider_metrics,
                "models": model_metrics,
                "recent_errors": recent_errors,
                "window_ms": window,
                "routing_stats": routing_stats,
                "smart_stats": smart_stats,
                "failover_stats": failover_stats,
                "cache_stats": cache_stats,
                "latency_stats": latency_all,
                "ratelimit_stats": ratelimit_all,
                "csrf_token": csrf_token,
                "healthy_count": healthy_count,
                "needs_attention_count": needs_attention_count,
                "onboarding": onboarding,
            },
        )
    except Exception as e:
        logger.error(f"Error loading dashboard: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {
                "request": request,
                "error_message": f"Failed to load dashboard: {e!s}",
            },
            status_code=500,
        )


# ============================================================================
# Settings
# ============================================================================


@router.get("/admin/settings", response_class=HTMLResponse)
async def settings_page(
    request: Request,
    admin_session: str | None = Cookie(None),
):
    """Display the settings editor page."""
    # Check authentication
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    try:
        # Fetch all settings
        settings_raw = await get_all_settings()

        # Transform settings to match template expectations
        # Template expects: config.key or config.nested.key
        # Database returns: {"key": {"value": ..., "type": ..., ...}}
        config = {}
        for key, setting_data in settings_raw.items():
            # Extract just the value for simpler template access
            value = setting_data["value"]

            # Handle nested keys (e.g., "scoring_weights.cost" -> config.scoring_weights.cost)
            if "." in key:
                parts = key.split(".")
                current = config
                for part in parts[:-1]:
                    if part not in current:
                        current[part] = {}
                    current = current[part]
                current[parts[-1]] = value
            else:
                config[key] = value

        # Convert dict to object for dot notation access in templates
        class ConfigObject:
            def __init__(self, d):
                for key, value in d.items():
                    if isinstance(value, dict):
                        setattr(self, key, ConfigObject(value))
                    else:
                        setattr(self, key, value)

            def __getattr__(self, name):
                """Return empty ConfigObject for missing nested attributes."""
                # This allows safe access to config.logging.something
                # even if logging doesn't exist in the settings
                return ConfigObject({})

            def __bool__(self):
                """Empty ConfigObject is falsy."""
                return bool(self.__dict__)

        config_obj = ConfigObject(config)

        return templates.TemplateResponse(
            "settings.html",
            {
                "request": request,
                "config": config_obj,
            },
        )
    except Exception as e:
        logger.error(f"Error loading settings: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {
                "request": request,
                "error_message": f"Failed to load settings: {e!s}",
            },
            status_code=500,
        )


# ============================================================================
# Providers
# ============================================================================


@router.get("/admin/routing", response_class=HTMLResponse)
async def routing_config(
    request: Request,
    admin_session: str | None = Cookie(None),
    services: AppServices = Depends(get_services),
):
    """Display the routing configuration page (v0.2)."""
    # Check authentication
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    # Build config object for template (defined outside try block)
    class ConfigObject:
        def __init__(self, data_dict):
            self._data = data_dict or {}

        def __getattr__(self, name):
            # If name starts with _, it's likely a private attribute or Jinja2 check
            if name.startswith("_"):
                raise AttributeError(name)
            value = self._data.get(name, {})
            if isinstance(value, dict):
                return ConfigObject(value)
            return value

        def __getitem__(self, name):
            if name not in self._data:
                raise KeyError(name)
            value = self._data[name]
            if isinstance(value, dict):
                return ConfigObject(value)
            return value

        def __iter__(self):
            return iter(self._data)

        def __len__(self):
            return len(self._data)

        def get(self, name, default=None):
            value = self._data.get(name, default)
            if isinstance(value, dict):
                return ConfigObject(value)
            return value

        def __str__(self):
            # If the object itself is stringified (e.g. {{ config.missing }}),
            # return empty string if it's an empty container
            return "" if not self._data else str(self._data)

        def __bool__(self):
            return bool(self._data)

        def __call__(self, *args, **kwargs):
            # Prevent 'ConfigObject' object is not callable error
            return ""

    try:
        # Get config snapshot from injected services
        config = services.config.get_snapshot()

        # Check if config is None
        if not config:
            logger.warning("Config snapshot is None, using defaults")
            return templates.TemplateResponse(
                "routing.html",
                {
                    "request": request,
                    "error": "Configuration is not available. The database may need initialization.",
                    "config": ConfigObject({}),
                    "providers": [],
                    "logical_models": ["fast", "balanced", "powerful", "frontier"],
                    "chain_preview": {},
                    "csrf_token": None,
                },
            )

        # Convert flat settings dict to nested structure for template
        settings_nested = {}
        for key, value in config.settings.items():
            parts = key.split(".")
            current = settings_nested
            for part in parts[:-1]:
                if part not in current:
                    current[part] = {}
                current = current[part]
            current[parts[-1]] = value

        config_obj = ConfigObject(settings_nested)

        # Get providers for pass-through selection
        providers = list(config.providers.values())

        # Get logical models for default selection
        logical_models = (
            list(config.logical_models.keys())
            if config.logical_models
            else ["fast", "balanced", "powerful", "frontier"]
        )

        # Build chain preview
        chain_preview = {}
        for logical_model, model_configs in config.model_registry.items():
            candidates = [m for m in model_configs if m.enabled]
            candidates.sort(key=lambda c: c.priority)
            chain_preview[logical_model] = candidates

        # Generate CSRF token for forms
        csrf_token = None
        try:
            csrf_token = generate_csrf_token(admin_session)
        except Exception as e:
            logger.warning(f"Could not generate CSRF token: {e}")

        # Serialize model map JSON for JavaScript initialization
        model_map_by_ingress = config.settings.get("routing.passthrough.model_map.by_ingress", {})
        model_map_openai = (
            model_map_by_ingress.get("openai_chat", {})
            if isinstance(model_map_by_ingress, dict)
            else {}
        )
        model_map_anthropic = (
            model_map_by_ingress.get("anthropic_messages", {})
            if isinstance(model_map_by_ingress, dict)
            else {}
        )

        return templates.TemplateResponse(
            "routing.html",
            {
                "request": request,
                "config": config_obj,
                "providers": providers,
                "logical_models": logical_models,
                "chain_preview": chain_preview,
                "csrf_token": csrf_token,
                "model_map_openai_json": json.dumps(
                    model_map_openai if isinstance(model_map_openai, dict) else {}
                ),
                "model_map_anthropic_json": json.dumps(
                    model_map_anthropic if isinstance(model_map_anthropic, dict) else {}
                ),
            },
        )
    except Exception as e:
        logger.error(f"Error loading routing config page: {e}", exc_info=True)
        return templates.TemplateResponse(
            "routing.html",
            {
                "request": request,
                "error": f"Failed to load configuration: {e!s}",
                "config": ConfigObject({}),
                "providers": [],
                "logical_models": ["fast", "balanced", "powerful", "frontier"],
                "chain_preview": {},
                "csrf_token": None,
            },
        )


@router.get("/admin/providers", response_class=HTMLResponse)
async def providers_list(
    request: Request,
    admin_session: str | None = Cookie(None),
):
    """Display the provider list page."""
    # Check authentication
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    try:
        # Fetch all providers and resolve health status
        providers = await get_providers()
        from app.db import get_latest_states

        latest_states = await get_latest_states()
        for p in providers:
            p["health_status"] = _resolve_provider_health(p)
            state = latest_states.get(p["provider_id"], {})
            p["last_error"] = state.get("error_message")
            p["last_checked_at"] = state.get("checked_at")

        return templates.TemplateResponse(
            "providers.html",
            {
                "request": request,
                "providers": providers,
            },
        )
    except Exception as e:
        logger.error(f"Error loading providers: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {
                "request": request,
                "error_message": f"Failed to load providers: {e!s}",
            },
            status_code=500,
        )


@router.get("/admin/providers/new", response_class=HTMLResponse)
async def provider_new(
    request: Request,
    admin_session: str | None = Cookie(None),
):
    """Display the add provider form."""
    # Check authentication
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    # Get all provider schemas for the dropdown
    from app.providers.registry import get_all_provider_schemas

    provider_schemas = get_all_provider_schemas()
    logical_models = await get_logical_models()

    return templates.TemplateResponse(
        "provider_form.html",
        {
            "request": request,
            "provider": None,  # No existing provider data
            "mode": "create",
            "provider_schemas": provider_schemas,
            "logical_models": logical_models,
        },
    )


@router.get("/admin/providers/form-fields", response_class=HTMLResponse)
async def get_provider_form_fields(
    request: Request,
    provider_type: str,
    admin_session: str | None = Cookie(None),
):
    """Get dynamic form fields for a provider type via HTMX.

    Args:
        request: FastAPI request
        provider_type: Provider type identifier
        admin_session: Admin session cookie

    Returns:
        HTML form fields
    """
    # Check authentication
    if not await check_auth(request, admin_session):
        return HTMLResponse("<p>Unauthorized</p>", status_code=401)

    from app.admin.form_generator import generate_provider_form_html

    html = generate_provider_form_html(provider_type)
    return HTMLResponse(html)


@router.get("/admin/providers/{provider_id}/edit", response_class=HTMLResponse)
async def provider_edit(
    request: Request,
    provider_id: str,
    admin_session: str | None = Cookie(None),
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
                status_code=404,
            )

        # Get all provider schemas for the dropdown
        from app.admin.form_generator import generate_provider_form_html
        from app.providers.registry import get_all_provider_schemas

        provider_schemas = get_all_provider_schemas()
        logical_models = await get_logical_models()

        # Flatten metadata["config"] into provider dict for form population
        form_values = dict(provider)
        metadata = provider.get("metadata")
        if isinstance(metadata, str):
            import json

            metadata = json.loads(metadata)
        if isinstance(metadata, dict) and "config" in metadata:
            for k, v in metadata["config"].items():
                if k not in form_values:
                    form_values[k] = v

        generated_fields_html = generate_provider_form_html(
            provider.get("provider_type", ""), current_values=form_values
        )

        # Fetch candidates for this provider
        from app.db import get_candidates

        candidates = await get_candidates(provider_id=provider_id)

        return templates.TemplateResponse(
            "provider_form.html",
            {
                "request": request,
                "provider": provider,
                "mode": "edit",
                "provider_schemas": provider_schemas,
                "logical_models": logical_models,
                "generated_fields_html": generated_fields_html,
                "candidates": candidates,
            },
        )
    except Exception as e:
        logger.error(f"Error loading provider: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {
                "request": request,
                "error_message": f"Failed to load provider: {e!s}",
            },
            status_code=500,
        )


# ============================================================================
# Models and Candidates
# ============================================================================


@router.get("/admin/models", response_class=HTMLResponse)
async def models_list(
    request: Request,
    admin_session: str | None = Cookie(None),
):
    """Display the models and candidates page."""
    # Check authentication
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    try:
        # Fetch logical models
        logical_models = await get_logical_models()

        # Fetch providers for discovery section
        providers = await get_providers()

        # Fetch ALL candidates for initial display
        candidates = await get_candidates()

        # Build provider health lookup (only "available" is truly active)
        provider_health = {p["provider_id"]: _resolve_provider_health(p) for p in providers}
        for c in candidates:
            c["provider_enabled"] = provider_health.get(c["provider_id"]) == "available"

        active_candidates = [
            c for c in candidates if c.get("enabled", True) and c.get("provider_enabled", True)
        ]
        inactive_candidates = [
            c
            for c in candidates
            if not (c.get("enabled", True) and c.get("provider_enabled", True))
        ]
        active_candidates.sort(key=lambda c: c.get("logical_model", ""))
        inactive_candidates.sort(key=lambda c: c.get("logical_model", ""))

        # Calculate counts for logical models
        models_with_counts = []
        for model in logical_models:
            model_candidates = await get_candidates(logical_model=model["model_name"])
            active_count = sum(
                1
                for c in model_candidates
                if c.get("enabled", True) and provider_health.get(c["provider_id"]) == "available"
            )
            models_with_counts.append(
                {
                    "name": model["model_name"],
                    "display_name": model.get("display_name", model["model_name"]),
                    "tier": model["tier"],
                    "candidate_count": len(model_candidates),
                    "active_candidates": active_count,
                }
            )

        return templates.TemplateResponse(
            "models.html",
            {
                "request": request,
                "logical_models": models_with_counts,
                "active_candidates": active_candidates,
                "inactive_candidates": inactive_candidates,
                "providers": providers,
            },
        )
    except Exception as e:
        logger.error(f"Error loading models: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {
                "request": request,
                "error_message": f"Failed to load models: {e!s}",
            },
            status_code=500,
        )


@router.get("/admin/models/{model}/candidates", response_class=HTMLResponse)
async def model_candidates(
    request: Request,
    model: str,
    admin_session: str | None = Cookie(None),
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
            },
        )
    except Exception as e:
        logger.error(f"Error loading candidates for model {model}: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {
                "request": request,
                "error_message": f"Failed to load candidates: {e!s}",
            },
            status_code=500,
        )


@router.get("/admin/models/candidates/new", response_class=HTMLResponse)
async def new_candidate_form(
    request: Request,
    admin_session: str | None = Cookie(None),
    provider_id: str | None = None,
    model_id: str | None = None,
):
    """Render form for adding a new model candidate (optionally pre-filled).

    Returns the dialog fragment for HTMX requests or a full page for direct navigation.
    """
    # Check authentication
    if not await check_auth(request, admin_session):
        if request.headers.get("HX-Request") == "true":
            return HTMLResponse("<p>Unauthorized</p>", status_code=401)
        return RedirectResponse(url="/admin/login", status_code=303)

    try:
        # Fetch logical models and providers for dropdown options
        logical_models = await get_logical_models()
        providers = await get_providers()

        is_htmx = request.headers.get("HX-Request") == "true"
        template_name = "candidate_form.html" if is_htmx else "candidate_form_page.html"

        return templates.TemplateResponse(
            template_name,
            {
                "request": request,
                "logical_models": logical_models,
                "providers": providers,
                "prefill_provider_id": provider_id,
                "prefill_model_id": model_id,
            },
        )
    except Exception as e:
        logger.error(f"Error loading candidate form: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {
                "request": request,
                "error_message": f"Failed to load form: {e!s}",
            },
            status_code=500,
        )


# ============================================================================
# Request Log
# ============================================================================


@router.get("/admin/requests", response_class=HTMLResponse)
async def requests_log(
    request: Request,
    admin_session: str | None = Cookie(None),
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

        # Get available providers and models for filters
        providers = await get_providers(enabled_only=False)
        logical_models = await get_logical_models(enabled_only=False)

        # Extract query parameters for filter state
        status = request.query_params.get("status")
        provider_filter = request.query_params.get("provider")
        model_filter = request.query_params.get("model")
        tier_filter = request.query_params.get("tier")
        window_ms = request.query_params.get("window_ms", "3600000")

        # Check if this is an HTMX request (returns just table, not full page)
        is_htmx = request.headers.get("HX-Request") == "true"
        template_name = "requests_table.html" if is_htmx else "requests.html"

        return templates.TemplateResponse(
            template_name,
            {
                "request": request,
                "requests": requests,
                "limit": limit,
                "filters": {
                    "status": status,
                    "provider": provider_filter,
                    "model": model_filter,
                    "tier": tier_filter,
                    "window_ms": int(window_ms) if window_ms else 3600000,
                    "limit": limit,
                },
                "available_providers": [p["provider_id"] for p in providers],
                "available_models": [m["model_name"] for m in logical_models],
                "total_count": len(requests),
                "page": 1,
                "total_pages": 1,
            },
        )
    except Exception as e:
        logger.error(f"Error loading request log: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {
                "request": request,
                "error_message": f"Failed to load request log: {e!s}",
            },
            status_code=500,
        )


# ============================================================================
# Health History
# ============================================================================


@router.get("/admin/health", response_class=HTMLResponse)
async def health_history(
    request: Request,
    admin_session: str | None = Cookie(None),
    provider_id: str | None = None,
    window_ms: int = 3600000,
    limit: int = 100,
    page: int = 1,
    page_size: int = 50,
):
    """Display provider health history.

    Query parameters:
        provider_id: Filter to specific provider (optional)
        window_ms: Time window in milliseconds (default: 3600000 = 1 hour)
        limit: Maximum number of health checks to display (default: 100, for backward compat)
        page: Page number (default: 1)
        page_size: Records per page (default: 50)
    """
    # Check authentication
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    try:
        # Fetch providers for dropdown
        providers = await get_providers()

        # Fetch health history if provider selected
        health_checks = None
        total_count = 0
        total_pages = 0
        if provider_id:
            health_checks, total_count = await get_health_history(
                provider_id, limit=limit, page=page, page_size=page_size
            )
            total_pages = (total_count + page_size - 1) // page_size  # Ceiling division

        # Check if this is an HTMX request (returns just content, not full page)
        is_htmx = request.headers.get("HX-Request") == "true"

        template_name = "health_content.html" if is_htmx else "health.html"

        # Compute window label for display
        window_labels = {
            3600000: "Last Hour",
            21600000: "Last 6 Hours",
            86400000: "Last 24 Hours",
            604800000: "Last 7 Days",
        }
        window_label = window_labels.get(window_ms, f"Last {window_ms // 3600000}h")

        # Get current health for selected provider
        from app.db import get_latest_states

        latest_states = await get_latest_states()
        current_health = None
        stats = {
            "total_checks": 0,
            "successful_checks": 0,
            "failed_checks": 0,
            "uptime_percentage": 0,
            "avg_latency_ms": 0,
            "p95_latency_ms": 0,
        }
        health_timeline = ""

        if provider_id and latest_states and provider_id in latest_states:
            state = latest_states[provider_id]

            # Calculate stats from health_checks
            uptime_pct = 0
            avg_latency = 0
            if health_checks:
                success_count = sum(1 for check in health_checks if check["ok"])
                fail_count = len(health_checks) - success_count
                uptime_pct = round((success_count / len(health_checks)) * 100, 1)
                latencies = [c["latency_ms"] for c in health_checks if c["latency_ms"] is not None]
                avg_latency = round(sum(latencies) / len(latencies), 1) if latencies else 0
                # P95 latency
                p95_latency = 0
                if latencies:
                    sorted_lat = sorted(latencies)
                    p95_idx = int(len(sorted_lat) * 0.95)
                    p95_latency = round(sorted_lat[min(p95_idx, len(sorted_lat) - 1)], 1)

                stats = {
                    "total_checks": total_count,
                    "successful_checks": success_count,
                    "failed_checks": fail_count,
                    "uptime_percentage": uptime_pct,
                    "avg_latency_ms": avg_latency,
                    "p95_latency_ms": p95_latency,
                }

                # Generate simple ASCII timeline (last N checks)
                timeline_checks = health_checks[:60]  # Last 60 checks
                health_timeline = "".join(
                    "\u2713" if c["ok"] else "\u2717" for c in reversed(timeline_checks)
                )

            current_health = {
                "status": "ok" if state["ok"] else "error",
                "label": "Healthy" if state["ok"] else "Unhealthy",
                "latency_ms": state["latency_ms"],
                "last_check": state["checked_at"],
                "last_error": state["error_message"],
                "uptime_percentage": uptime_pct,
                "avg_response_ms": avg_latency,
            }

        return templates.TemplateResponse(
            template_name,
            {
                "request": request,
                "providers": providers,
                "selected_provider": provider_id,
                "health_checks": health_checks,
                "current_health": current_health,
                "stats": stats,
                "window_ms": window_ms,
                "window_label": window_label,
                "health_timeline": health_timeline,
                "limit": limit,
                "page": page,
                "page_size": page_size,
                "total_count": total_count,
                "total_pages": total_pages,
            },
        )
    except Exception as e:
        logger.error(f"Error loading health history: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {
                "request": request,
                "error_message": f"Failed to load health history: {e!s}",
            },
            status_code=500,
        )


@router.get("/admin/maintenance", response_class=HTMLResponse)
async def maintenance_page(request: Request, admin_session: str | None = Cookie(None)):
    """Render database maintenance page."""
    # Check authentication
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    try:
        return templates.TemplateResponse(
            "maintenance.html",
            {
                "request": request,
            },
        )
    except Exception as e:
        logger.error(f"Error loading maintenance page: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {
                "request": request,
                "error_message": f"Failed to load maintenance page: {e!s}",
            },
            status_code=500,
        )


# ============================================================================
# Audit Log
# ============================================================================


@router.get("/admin/audit", response_class=HTMLResponse)
async def audit_log_page(
    request: Request,
    admin_session: str | None = Cookie(None),
    entity_type: str | None = None,
    entity_id: str | None = None,
    limit: int = 100,
):
    """Display audit log with optional filters."""
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    try:
        from app.db import get_audit_log

        entries = await get_audit_log(
            entity_type=entity_type or None,
            entity_id=entity_id or None,
            limit=limit,
        )

        is_htmx = request.headers.get("HX-Request") == "true"

        ctx = {
            "request": request,
            "entries": entries,
            "filters": {
                "entity_type": entity_type,
                "entity_id": entity_id,
                "limit": limit,
            },
        }

        if is_htmx:
            # Return just the content portion
            return templates.TemplateResponse("audit.html", ctx)

        return templates.TemplateResponse("audit.html", ctx)

    except Exception as e:
        logger.error(f"Error loading audit log: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {"request": request, "error_message": f"Failed to load audit log: {e!s}"},
            status_code=500,
        )


# ============================================================================
# API Key Management
# ============================================================================


@router.get("/admin/api-keys", response_class=HTMLResponse)
async def api_keys_page(
    request: Request,
    admin_session: str | None = Cookie(None),
):
    """Display API key management page."""
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    try:
        from app.db import get_api_keys

        api_keys = await get_api_keys()

        return templates.TemplateResponse(
            "api_keys.html",
            {"request": request, "api_keys": api_keys},
        )
    except Exception as e:
        logger.error(f"Error loading API keys: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {"request": request, "error_message": f"Failed to load API keys: {e!s}"},
            status_code=500,
        )


# ============================================================================
# Key Pool Management
# ============================================================================


@router.get("/admin/key-pool", response_class=HTMLResponse)
async def key_pool_page(
    request: Request,
    admin_session: str | None = Cookie(None),
    provider_id: str | None = None,
):
    """Display provider key pool management page."""
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    try:
        from app.key_pool import key_pool, list_keys

        keys = await list_keys(provider_id=provider_id or None)
        providers = await get_providers()
        pool_stats = key_pool.get_all_stats()

        is_htmx = request.headers.get("HX-Request") == "true"
        ctx = {
            "request": request,
            "keys": keys,
            "providers": providers,
            "pool_stats": pool_stats,
            "selected_provider": provider_id,
        }

        if is_htmx:
            return templates.TemplateResponse("key_pool.html", ctx)
        return templates.TemplateResponse("key_pool.html", ctx)

    except Exception as e:
        logger.error(f"Error loading key pool: {e}", exc_info=True)
        return templates.TemplateResponse(
            "error.html",
            {"request": request, "error_message": f"Failed to load key pool: {e!s}"},
            status_code=500,
        )


# ============================================================================
# Shadow Mode / A/B Testing UI
# ============================================================================


@router.get("/admin/shadow", response_class=HTMLResponse)
async def shadow_page(
    request: Request,
    admin_session: str | None = Cookie(None),
):
    """Shadow mode experiments and recent results."""
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    from app.shadow import get_experiment_stats, get_results, list_experiments

    experiments = await list_experiments()
    stats = {}
    for exp in experiments:
        stats[exp["id"]] = await get_experiment_stats(exp["id"])

    recent_results = await get_results(limit=20)
    csrf_token = None
    with contextlib.suppress(Exception):
        csrf_token = generate_csrf_token(admin_session)

    return templates.TemplateResponse(
        "shadow.html",
        {
            "request": request,
            "experiments": experiments,
            "stats": stats,
            "recent_results": recent_results,
            "csrf_token": csrf_token,
        },
    )


@router.post("/admin/shadow/create", response_class=HTMLResponse)
async def shadow_create(
    request: Request,
    admin_session: str | None = Cookie(None),
    name: str = Form(...),
    mode: str = Form("shadow"),
    primary_provider_id: str = Form(...),
    primary_model_id: str = Form(...),
    shadow_provider_id: str = Form(...),
    shadow_model_id: str = Form(...),
    sample_rate_pct: int = Form(10),
    model_filter: str = Form(""),
):
    """Create a shadow experiment from the form."""
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    from app.shadow import create_experiment

    await create_experiment(
        {
            "name": name,
            "mode": mode,
            "primary_provider_id": primary_provider_id,
            "primary_model_id": primary_model_id,
            "shadow_provider_id": shadow_provider_id,
            "shadow_model_id": shadow_model_id,
            "sample_rate": sample_rate_pct / 100.0,
            "model_filter": model_filter or None,
        }
    )
    return RedirectResponse(url="/admin/shadow", status_code=303)


@router.get("/admin/shadow/{experiment_id}", response_class=HTMLResponse)
async def shadow_experiment_results(
    request: Request,
    experiment_id: int,
    admin_session: str | None = Cookie(None),
    limit: int = 50,
    offset: int = 0,
):
    """View results for a specific experiment."""
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    from app.shadow import get_experiment, get_experiment_stats, get_results

    experiment = await get_experiment(experiment_id)
    if not experiment:
        return RedirectResponse(url="/admin/shadow", status_code=303)

    results = await get_results(experiment_id=experiment_id, limit=limit, offset=offset)
    stats = await get_experiment_stats(experiment_id)
    csrf_token = None
    with contextlib.suppress(Exception):
        csrf_token = generate_csrf_token(admin_session)

    return templates.TemplateResponse(
        "shadow.html",
        {
            "request": request,
            "experiments": [experiment],
            "stats": {experiment_id: stats},
            "recent_results": results,
            "csrf_token": csrf_token,
        },
    )


@router.get("/admin/shadow/result/{result_id}", response_class=HTMLResponse)
async def shadow_result_detail(
    request: Request,
    result_id: int,
    admin_session: str | None = Cookie(None),
):
    """Side-by-side comparison view of a single shadow result."""
    if not await check_auth(request, admin_session):
        return RedirectResponse(url="/admin/login", status_code=303)

    from app.shadow import get_result

    result = await get_result(result_id)
    if not result:
        return RedirectResponse(url="/admin/shadow", status_code=303)

    return templates.TemplateResponse(
        "shadow_result.html",
        {
            "request": request,
            "result": result,
        },
    )
