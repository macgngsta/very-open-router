"""Admin API routes for Very Open Router.

This module provides JSON API endpoints for the admin dashboard, including:
- Authentication (login/logout)
- Metrics and analytics
- Provider management
- Model configuration
- Settings management
- Health monitoring and request logs

All endpoints require authentication via session cookie (except login).
"""

import contextlib
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app import db
from app.admin import queries
from app.admin.auth import (
    SESSION_COOKIE_NAME,
    MissingConfigError,
    create_session_cookie,
    get_cookie_settings,
    verify_admin_token,
    verify_session_cookie,
)
from app.services import AppServices, get_services

logger = logging.getLogger(__name__)

# Create API router (prefix added in main.py when including)
api_router = APIRouter(tags=["admin-api"])


# ============================================================================
# Request/Response Models
# ============================================================================


class LoginRequest(BaseModel):
    """Request body for login endpoint."""

    token: str = Field(..., description="Admin authentication token")


class LoginResponse(BaseModel):
    """Response for successful login."""

    status: str = Field(default="logged_in")
    message: str = Field(default="Successfully authenticated")


class LogoutResponse(BaseModel):
    """Response for logout."""

    status: str = Field(default="logged_out")
    message: str = Field(default="Successfully logged out")


class ErrorResponse(BaseModel):
    """Standard error response."""

    error: str
    detail: str | None = None


class ProviderCreate(BaseModel):
    """Request body for creating a provider."""

    model_config = ConfigDict(extra="allow")

    provider_id: str
    provider_type: str
    display_name: str
    base_url: str | None = None
    api_key: str | None = None
    api_key_env: str | None = None
    region: str | None = None
    enabled: bool = True
    priority: int = 100
    max_retries: int = 3
    timeout_seconds: int = 30
    rate_limit_rpm: int | None = None
    rate_limit_tpm: int | None = None
    metadata: dict | None = None


class ProviderUpdate(BaseModel):
    """Request body for updating a provider."""

    model_config = ConfigDict(extra="allow")

    provider_type: str | None = None
    display_name: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    api_key_env: str | None = None
    region: str | None = None
    enabled: bool | None = None
    priority: int | None = None
    max_retries: int | None = None
    timeout_seconds: int | None = None
    rate_limit_rpm: int | None = None
    rate_limit_tpm: int | None = None
    metadata: dict | None = None


class ProviderToggleResponse(BaseModel):
    """Response for provider toggle."""

    provider_id: str
    enabled: bool
    message: str


# DB columns that accept provider config directly
_PROVIDER_DB_COLUMNS = {
    "provider_type",
    "display_name",
    "base_url",
    "api_key",
    "api_key_env",
    "region",
    "enabled",
    "priority",
    "max_retries",
    "timeout_seconds",
    "rate_limit_rpm",
    "rate_limit_tpm",
}


def _route_provider_config_fields(
    provider_data: dict,
    provider_type: str | None = None,
) -> dict:
    """Route provider config fields to DB columns or metadata.

    Handles:
    1. Schema field names that map to different DB columns (e.g., aws_region -> region)
    2. Provider-specific fields that don't have DB columns -> stored in metadata["config"]

    Args:
        provider_data: Raw dict from Pydantic model (including extras)
        provider_type: Provider type for schema lookup

    Returns:
        Dict ready for DB operations with config fields properly routed
    """
    from app.providers.registry import get_provider_schema

    result = {}
    config_overflow = {}

    # Build alias map from schema (db_column -> schema field name)
    schema_alias_map: dict[str, str] = {}  # schema_name -> db_column
    if provider_type:
        schema = get_provider_schema(provider_type)
        if schema:
            for field in schema.config_fields:
                if field.db_column:
                    schema_alias_map[field.name] = field.db_column

    for key, value in provider_data.items():
        if value is None:
            continue
        # Check if this schema field name maps to a DB column alias
        if key in schema_alias_map:
            result[schema_alias_map[key]] = value
        elif key in _PROVIDER_DB_COLUMNS or key in ("provider_id", "metadata"):
            result[key] = value
        else:
            # Provider-specific field -> store in metadata["config"]
            config_overflow[key] = value

    # Merge config overflow into metadata["config"]
    if config_overflow:
        existing_metadata = result.get("metadata") or {}
        if isinstance(existing_metadata, str):
            existing_metadata = json.loads(existing_metadata)
        existing_config = existing_metadata.get("config", {})
        existing_config.update(config_overflow)
        existing_metadata["config"] = existing_config
        result["metadata"] = existing_metadata

    return result


class CandidateCreate(BaseModel):
    """Request body for creating a model candidate."""

    logical_model: str
    provider_id: str
    provider_model_id: str
    tier: str
    priority: int = 100
    enabled: bool = True
    cost_per_1k_prompt_tokens: float | None = None
    cost_per_1k_completion_tokens: float | None = None
    max_tokens: int | None = None
    supports_streaming: bool = True
    supports_tools: bool = False
    supports_vision: bool = False
    metadata: dict | None = None


class CandidateUpdate(BaseModel):
    """Request body for updating a model candidate."""

    logical_model: str | None = None
    provider_id: str | None = None
    provider_model_id: str | None = None
    tier: str | None = None
    priority: int | None = None
    enabled: bool | None = None
    cost_per_1k_prompt_tokens: float | None = None
    cost_per_1k_completion_tokens: float | None = None
    max_tokens: int | None = None
    supports_streaming: bool | None = None
    supports_tools: bool | None = None
    supports_vision: bool | None = None
    metadata: dict | None = None


class SettingUpdate(BaseModel):
    """Request body for updating a setting."""

    value: str | int | float | bool | dict | list
    description: str | None = None


# ============================================================================
# Authentication Dependency
# ============================================================================


async def require_auth(request: Request) -> None:
    """Dependency to require authentication for protected routes.

    Raises:
        HTTPException: 401 if not authenticated
    """
    cookie = request.cookies.get(SESSION_COOKIE_NAME)

    try:
        is_valid = await verify_session_cookie(cookie)
        if not is_valid:
            raise HTTPException(status_code=401, detail="Not authenticated or session expired")
    except MissingConfigError as e:
        logger.error(f"Auth configuration error: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


# ============================================================================
# Authentication Endpoints
# ============================================================================


@api_router.post("/auth/login", response_model=LoginResponse)
async def login(login_data: LoginRequest, response: Response):
    """Authenticate with admin token and receive session cookie.

    Args:
        login_data: Login request containing admin token
        response: FastAPI response object

    Returns:
        LoginResponse with status

    Raises:
        HTTPException: 401 if token is invalid, 500 if misconfigured
    """
    try:
        # Verify admin token
        is_valid = await verify_admin_token(login_data.token)
        if not is_valid:
            logger.warning("Failed login attempt with invalid token")
            raise HTTPException(status_code=401, detail="Invalid admin token")

        # Create session cookie
        cookie_value = await create_session_cookie()
        cookie_settings = get_cookie_settings()

        # Set cookie in response
        response.set_cookie(value=cookie_value, **cookie_settings)

        logger.info("Admin login successful")
        return LoginResponse()

    except MissingConfigError as e:
        logger.error(f"Auth configuration error: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@api_router.post("/auth/logout", response_model=LogoutResponse)
async def logout(response: Response):
    """Clear session cookie and logout.

    Args:
        response: FastAPI response object

    Returns:
        LogoutResponse with status
    """
    # Delete session cookie
    response.delete_cookie(key=SESSION_COOKIE_NAME)

    logger.info("Admin logout")
    return LogoutResponse()


# ============================================================================
# Metrics Endpoints
# ============================================================================


def parse_time_window(window: str) -> int:
    """Convert time window string to milliseconds.

    Args:
        window: Time window string (e.g., "1h", "24h", "7d")

    Returns:
        Time window in milliseconds

    Raises:
        HTTPException: 400 if window format is invalid
    """
    try:
        if window.endswith("h"):
            hours = int(window[:-1])
            return hours * 60 * 60 * 1000
        elif window.endswith("d"):
            days = int(window[:-1])
            return days * 24 * 60 * 60 * 1000
        elif window.endswith("m"):
            minutes = int(window[:-1])
            return minutes * 60 * 1000
        else:
            raise ValueError("Invalid time window format")
    except (ValueError, IndexError) as e:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid time window format. Use format like '1h', '24h', '7d'. Error: {e}",
        ) from e


@api_router.get("/metrics/summary", dependencies=[Depends(require_auth)])
async def get_metrics_summary(window: str = "1h"):
    """Get summary metrics for the dashboard.

    Args:
        window: Time window for metrics (e.g., "1h", "24h", "7d")

    Returns:
        Summary metrics including total calls, success rate, latency percentiles
    """
    window_ms = parse_time_window(window)
    metrics = await queries.get_summary_metrics(window_ms)
    return metrics


@api_router.get("/metrics/providers", dependencies=[Depends(require_auth)])
async def get_metrics_providers(window: str = "1h"):
    """Get per-provider metrics with health status.

    Args:
        window: Time window for metrics (e.g., "1h", "24h", "7d")

    Returns:
        List of provider metrics with current health status
    """
    window_ms = parse_time_window(window)
    metrics = await queries.get_provider_metrics(window_ms)
    return {"providers": metrics}


@api_router.get("/metrics/models", dependencies=[Depends(require_auth)])
async def get_metrics_models(window: str = "1h"):
    """Get per-model metrics (top 20 by usage).

    Args:
        window: Time window for metrics (e.g., "1h", "24h", "7d")

    Returns:
        List of model metrics including token usage
    """
    window_ms = parse_time_window(window)
    metrics = await queries.get_model_metrics(window_ms)
    return {"models": metrics}


@api_router.get("/metrics/errors", dependencies=[Depends(require_auth)])
async def get_metrics_errors(window: str = "1h", limit: int = 50):
    """Get recent error logs.

    Args:
        window: Time window for errors (e.g., "1h", "24h", "7d")
        limit: Maximum number of errors to return (default: 50)

    Returns:
        List of recent errors with details
    """
    window_ms = parse_time_window(window)
    errors = await queries.get_recent_errors(window_ms, limit)
    return {"errors": errors}


# ============================================================================
# Settings Endpoints
# ============================================================================


@api_router.get("/settings", dependencies=[Depends(require_auth)])
async def get_settings():
    """Get all application settings.

    Returns:
        Dictionary of all settings with metadata
    """
    settings = await db.get_all_settings()
    return {"settings": settings}


@api_router.put("/settings/{key}", dependencies=[Depends(require_auth)])
async def update_setting(key: str, update: SettingUpdate):
    """Update a specific setting.

    Args:
        key: Setting key to update
        update: New setting value and optional description

    Returns:
        Updated setting information
    """
    try:
        await db.set_setting(
            key=key, value=update.value, description=update.description, updated_by="admin"
        )

        # Log audit entry
        await db.write_audit_log(
            action="update",
            entity_type="setting",
            entity_id=key,
            changes={"value": update.value},
            changed_by="admin",
        )

        logger.info(f"Setting updated: {key}")
        return {"key": key, "value": update.value, "message": "Setting updated successfully"}

    except Exception as e:
        logger.error(f"Error updating setting {key}: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@api_router.post("/settings", dependencies=[Depends(require_auth)])
async def update_settings_bulk(updates: dict):
    """Update multiple settings at once from form submission.

    Args:
        updates: Dictionary of key-value pairs to update

    Returns:
        List of updated settings
    """
    try:
        results = []

        # Group nested keys like "routing.weights.cost" back into JSON structure
        nested_updates = {}
        simple_updates = {}

        for key, value in updates.items():
            # Handle nested keys (e.g., "routing.weights.cost")
            parts = key.split(".")
            if len(parts) == 3:  # e.g., "routing.weights.cost"
                parent_key = f"{parts[0]}.{parts[1]}"  # "routing.weights"
                child_key = parts[2]  # "cost"

                if parent_key not in nested_updates:
                    # Get existing value from database
                    existing = await db.get_setting(parent_key)
                    nested_updates[parent_key] = existing if existing else {}

                # Convert string values to appropriate types
                if isinstance(value, str):
                    try:
                        nested_updates[parent_key][child_key] = float(value)
                    except ValueError:
                        nested_updates[parent_key][child_key] = value
                else:
                    nested_updates[parent_key][child_key] = value
            else:
                # Simple key or 2-part nested key
                simple_updates[key] = value

        # Update simple settings
        for key, value in simple_updates.items():
            # Convert string values to appropriate types
            if isinstance(value, str):
                if value.lower() == "true":
                    value = True
                elif value.lower() == "false":
                    value = False
                elif value.lower() == "on":
                    value = True
                else:
                    with contextlib.suppress(ValueError):
                        value = float(value)

            await db.set_setting(key=key, value=value, updated_by="admin")

            # Log audit entry
            await db.write_audit_log(
                action="update",
                entity_type="setting",
                entity_id=key,
                changes={"value": value},
                changed_by="admin",
            )

            results.append({"key": key, "updated": True})

        # Update nested settings
        for key, value in nested_updates.items():
            await db.set_setting(key=key, value=value, updated_by="admin")

            # Log audit entry
            await db.write_audit_log(
                action="update",
                entity_type="setting",
                entity_id=key,
                changes={"value": value},
                changed_by="admin",
            )

            results.append({"key": key, "updated": True})

        logger.info(f"Bulk settings updated: {len(results)} settings")
        return {"updated": results, "message": "Settings updated successfully"}

    except Exception as e:
        logger.error(f"Error updating settings: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e)) from e


# ============================================================================
# Provider Management Endpoints
# ============================================================================


@api_router.get("/providers", dependencies=[Depends(require_auth)])
async def get_providers(enabled_only: bool = False):
    """Get all providers.

    Args:
        enabled_only: If True, only return enabled providers

    Returns:
        List of all providers
    """
    providers = await db.get_providers(enabled_only=enabled_only)
    return {"providers": providers}


@api_router.post("/providers", dependencies=[Depends(require_auth)])
async def create_provider(provider: ProviderCreate):
    """Create a new provider.

    Args:
        provider: Provider configuration

    Returns:
        Created provider information
    """
    try:
        # Route extra config fields to DB columns or metadata
        raw_data = provider.model_dump()
        if provider.model_extra:
            raw_data.update(provider.model_extra)
        routed_data = _route_provider_config_fields(raw_data, provider.provider_type)
        provider_id = await db.create_provider(routed_data)

        # Log audit entry
        await db.write_audit_log(
            action="create",
            entity_type="provider",
            entity_id=provider_id,
            changes=routed_data,
            changed_by="admin",
        )

        logger.info(f"Provider created: {provider_id}")
        return {"provider_id": provider_id, "message": "Provider created successfully"}

    except Exception as e:
        logger.error(f"Error creating provider: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@api_router.get("/providers/{provider_id}", dependencies=[Depends(require_auth)])
async def get_provider(provider_id: str):
    """Get a specific provider by ID.

    Args:
        provider_id: Provider identifier

    Returns:
        Provider details

    Raises:
        HTTPException: 404 if provider not found
    """
    provider = await db.get_provider(provider_id)
    if not provider:
        raise HTTPException(status_code=404, detail=f"Provider not found: {provider_id}")

    return provider


@api_router.put("/providers/{provider_id}", dependencies=[Depends(require_auth)])
async def update_provider(provider_id: str, updates: ProviderUpdate):
    """Update a provider.

    Args:
        provider_id: Provider identifier
        updates: Fields to update

    Returns:
        Update confirmation

    Raises:
        HTTPException: 404 if provider not found
    """
    # Filter out None values, include extras from Pydantic
    raw_dict = {k: v for k, v in updates.model_dump().items() if v is not None}
    if updates.model_extra:
        raw_dict.update({k: v for k, v in updates.model_extra.items() if v is not None})

    if not raw_dict:
        raise HTTPException(status_code=400, detail="No fields to update")

    # Look up provider type for schema-aware field routing
    provider = await db.get_provider(provider_id)
    if not provider:
        raise HTTPException(status_code=404, detail=f"Provider not found: {provider_id}")

    provider_type = raw_dict.get("provider_type") or provider.get("provider_type")
    update_dict = _route_provider_config_fields(raw_dict, provider_type)

    success = await db.update_provider(provider_id, update_dict)

    if not success:
        raise HTTPException(status_code=404, detail=f"Provider not found: {provider_id}")

    # Log audit entry
    await db.write_audit_log(
        action="update",
        entity_type="provider",
        entity_id=provider_id,
        changes=update_dict,
        changed_by="admin",
    )

    logger.info(f"Provider updated: {provider_id}")
    return {"provider_id": provider_id, "message": "Provider updated successfully"}


@api_router.delete("/providers/{provider_id}", dependencies=[Depends(require_auth)])
async def delete_provider(provider_id: str):
    """Delete a provider.

    Args:
        provider_id: Provider identifier

    Returns:
        Delete confirmation

    Raises:
        HTTPException: 404 if provider not found
    """
    success = await db.delete_provider(provider_id)

    if not success:
        raise HTTPException(status_code=404, detail=f"Provider not found: {provider_id}")

    # Log audit entry
    await db.write_audit_log(
        action="delete", entity_type="provider", entity_id=provider_id, changed_by="admin"
    )

    logger.info(f"Provider deleted: {provider_id}")
    return Response(status_code=204)


@api_router.post("/providers/{provider_id}/toggle", dependencies=[Depends(require_auth)])
async def toggle_provider(provider_id: str):
    """Toggle provider enabled/disabled status.

    Args:
        provider_id: Provider identifier

    Returns:
        New status

    Raises:
        HTTPException: 404 if provider not found
    """
    provider = await db.get_provider(provider_id)

    if not provider:
        raise HTTPException(status_code=404, detail=f"Provider not found: {provider_id}")

    new_enabled = not provider["enabled"]
    success = await db.update_provider(provider_id, {"enabled": new_enabled})

    if not success:
        raise HTTPException(status_code=500, detail="Failed to toggle provider")

    # Log audit entry
    await db.write_audit_log(
        action="toggle",
        entity_type="provider",
        entity_id=provider_id,
        changes={"enabled": new_enabled},
        changed_by="admin",
    )

    status = "enabled" if new_enabled else "disabled"
    logger.info(f"Provider {status}: {provider_id}")

    return ProviderToggleResponse(
        provider_id=provider_id, enabled=new_enabled, message=f"Provider {status}"
    )


@api_router.post("/providers/{provider_id}/test", dependencies=[Depends(require_auth)])
async def test_provider_connection(provider_id: str):
    """Test provider connectivity and credentials.

    Args:
        provider_id: Provider identifier

    Returns:
        Test results including success status, latency, and any errors

    Raises:
        HTTPException: 404 if provider not found, 500 if test fails to run
    """
    # Get provider config from database
    provider = await db.get_provider(provider_id)

    if not provider:
        raise HTTPException(status_code=404, detail=f"Provider not found: {provider_id}")

    # Create adapter
    from app.routing.router import create_adapter

    try:
        test_model = (provider.get("metadata") or {}).get("default_model") or "test-model"
        # For providers that don't need a real model for connectivity checks,
        # use a placeholder. The adapter's test_connection() handles this.
        adapter = await create_adapter(provider_id, test_model, provider)

        # Run connection test
        result = await adapter.test_connection()

        # Log test result
        await db.write_audit_log(
            action="test_connection",
            entity_type="provider",
            entity_id=provider_id,
            changes={"success": result["success"], "latency_ms": result["latency_ms"]},
            changed_by="admin",
        )

        return {
            "success": result["success"],
            "latency_ms": result["latency_ms"],
            "error": result["error"],
            "details": result["details"],
        }

    except Exception as e:
        logger.error(f"Test connection failed for {provider_id}: {e}", exc_info=True)
        return {
            "success": False,
            "latency_ms": 0,
            "error": str(e),
            "details": {"exception_type": type(e).__name__},
        }


# ============================================================================
# Model Configuration Endpoints
# ============================================================================


@api_router.get("/logical-models", dependencies=[Depends(require_auth)])
async def get_logical_models(enabled_only: bool = False):
    """Get all logical models.

    Args:
        enabled_only: If True, only return enabled models

    Returns:
        List of logical models
    """
    models = await db.get_logical_models(enabled_only=enabled_only)
    return {"models": models}


@api_router.post("/logical-models", dependencies=[Depends(require_auth)])
async def create_logical_model():
    """Create a new logical model.

    Note: This endpoint is a placeholder. Logical model creation
    should typically be done through database initialization or migrations.

    Raises:
        HTTPException: 501 Not Implemented
    """
    raise HTTPException(
        status_code=501, detail="Logical model creation not implemented. Use database migrations."
    )


@api_router.get("/candidates", dependencies=[Depends(require_auth)])
async def get_candidates(
    logical_model: str | None = None,
    provider_id: str | None = None,
    tier: str | None = None,
    enabled_only: bool = False,
):
    """Get model candidates with optional filters.

    Args:
        logical_model: Filter by logical model name
        provider_id: Filter by provider
        tier: Filter by tier
        enabled_only: If True, only return enabled candidates

    Returns:
        List of model candidates
    """
    candidates = await db.get_candidates(
        logical_model=logical_model, provider_id=provider_id, tier=tier, enabled_only=enabled_only
    )
    return {"candidates": candidates}


@api_router.get("/models/candidates", dependencies=[Depends(require_auth)])
async def get_model_candidates_alias(
    logical_model: str | None = None,
    provider_id: str | None = None,
    tier: str | None = None,
    enabled_only: bool = False,
):
    """Alias for /candidates endpoint (for template compatibility).

    Args:
        logical_model: Filter by logical model name
        provider_id: Filter by provider
        tier: Filter by tier
        enabled_only: If True, only return enabled candidates

    Returns:
        List of model candidates
    """
    return await get_candidates(logical_model, provider_id, tier, enabled_only)


@api_router.get("/candidates/table-rows", dependencies=[Depends(require_auth)])
async def get_candidates_table_rows(
    request: Request,
    logical_model: str | None = None,
    provider_id: str | None = None,
    tier: str | None = None,
    enabled_only: bool = False,
):
    """Get model candidates as HTML table rows for HTMX.

    Args:
        request: FastAPI request object
        logical_model: Filter by logical model name
        provider_id: Filter by provider
        tier: Filter by tier
        enabled_only: If True, only return enabled candidates

    Returns:
        HTML table rows
    """
    from app.admin.web_routes import _resolve_provider_health, templates

    candidates = await db.get_candidates(
        logical_model=logical_model, provider_id=provider_id, tier=tier, enabled_only=enabled_only
    )

    providers = await db.get_providers()

    provider_health = {p["provider_id"]: _resolve_provider_health(p) for p in providers}
    for c in candidates:
        c["provider_enabled"] = provider_health.get(c["provider_id"]) == "available"

    active = []
    inactive = []
    for c in candidates:
        if c.get("enabled", True) and c.get("provider_enabled", True):
            active.append(c)
        else:
            inactive.append(c)

    active.sort(key=lambda c: c.get("logical_model", ""))
    inactive.sort(key=lambda c: c.get("logical_model", ""))

    return templates.TemplateResponse(
        "candidates_table_rows.html",
        {"request": request, "active_candidates": active, "inactive_candidates": inactive},
    )


@api_router.post("/candidates", dependencies=[Depends(require_auth)])
async def create_candidate(candidate: CandidateCreate):
    """Create a new model candidate.

    Args:
        candidate: Candidate configuration

    Returns:
        Created candidate information
    """
    try:
        candidate_id = await db.create_candidate(candidate.model_dump())

        # Log audit entry
        await db.write_audit_log(
            action="create",
            entity_type="candidate",
            entity_id=str(candidate_id),
            changes=candidate.model_dump(),
            changed_by="admin",
        )

        logger.info(f"Candidate created: {candidate_id}")
        return {"candidate_id": candidate_id, "message": "Candidate created successfully"}

    except Exception as e:
        logger.error(f"Error creating candidate: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@api_router.put("/candidates/{candidate_id}", dependencies=[Depends(require_auth)])
async def update_candidate(candidate_id: int, updates: CandidateUpdate):
    """Update a model candidate.

    Args:
        candidate_id: Candidate ID
        updates: Fields to update

    Returns:
        Update confirmation

    Raises:
        HTTPException: 404 if candidate not found
    """
    # Filter out None values
    update_dict = {k: v for k, v in updates.model_dump().items() if v is not None}

    if not update_dict:
        raise HTTPException(status_code=400, detail="No fields to update")

    success = await db.update_candidate(candidate_id, update_dict)

    if not success:
        raise HTTPException(status_code=404, detail=f"Candidate not found: {candidate_id}")

    # Log audit entry
    await db.write_audit_log(
        action="update",
        entity_type="candidate",
        entity_id=str(candidate_id),
        changes=update_dict,
        changed_by="admin",
    )

    logger.info(f"Candidate updated: {candidate_id}")
    return {"candidate_id": candidate_id, "message": "Candidate updated successfully"}


@api_router.get("/discover-models", dependencies=[Depends(require_auth)])
async def discover_models(provider_id: str, request: Request):
    """Discover available models from a provider.

    Args:
        provider_id: Provider ID to query
        request: FastAPI request object

    Returns:
        HTML template with discovered models
    """
    from pathlib import Path

    from fastapi.templating import Jinja2Templates

    from app.admin.discovery import discover_provider_models
    from app.db import get_provider

    templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

    try:
        provider = await get_provider(provider_id)
        if not provider:
            return templates.TemplateResponse(
                "discovery_results.html",
                {"request": request, "error": "Provider not found", "models": [], "provider": {}},
            )

        models = await discover_provider_models(provider)

        return templates.TemplateResponse(
            "discovery_results.html",
            {"request": request, "models": models, "provider": provider, "error": None},
        )
    except ValueError as e:
        logger.error(f"Discovery error for {provider_id}: {e}")
        return templates.TemplateResponse(
            "discovery_results.html",
            {
                "request": request,
                "error": str(e),
                "models": [],
                "provider": {"display_name": provider_id},
            },
        )
    except Exception as e:
        logger.error(f"Unexpected error discovering models: {e}")
        return templates.TemplateResponse(
            "discovery_results.html",
            {
                "request": request,
                "error": f"Failed to query provider: {e!s}",
                "models": [],
                "provider": {"display_name": provider_id},
            },
        )


@api_router.post("/candidates/{candidate_id}/test", dependencies=[Depends(require_auth)])
async def test_candidate(candidate_id: int, request: Request):
    """Test if a candidate model exists on its provider.

    Args:
        candidate_id: Candidate ID
        request: FastAPI request object

    Returns:
        HTML template with test result
    """
    from pathlib import Path

    from fastapi.templating import Jinja2Templates

    from app.admin.model_validator import validate_model

    templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

    try:
        result = await validate_model(candidate_id)

        return templates.TemplateResponse(
            "test_result_inline.html",
            {"request": request, "result": result, "candidate_id": candidate_id},
        )
    except Exception as e:
        logger.error(f"Error testing candidate {candidate_id}: {e}")
        return templates.TemplateResponse(
            "test_result_inline.html",
            {
                "request": request,
                "result": {"ok": False, "message": str(e), "latency_ms": 0},
                "candidate_id": candidate_id,
            },
        )


@api_router.delete("/candidates/{candidate_id}", dependencies=[Depends(require_auth)])
async def delete_candidate(candidate_id: int):
    """Delete a model candidate.

    Args:
        candidate_id: Candidate ID

    Returns:
        Delete confirmation

    Raises:
        HTTPException: 404 if candidate not found
    """
    success = await db.delete_candidate(candidate_id)

    if not success:
        raise HTTPException(status_code=404, detail=f"Candidate not found: {candidate_id}")

    # Log audit entry
    await db.write_audit_log(
        action="delete", entity_type="candidate", entity_id=str(candidate_id), changed_by="admin"
    )

    logger.info(f"Candidate deleted: {candidate_id}")
    return {"message": "Candidate deleted", "candidate_id": candidate_id}


# ============================================================================
# Health & Request Log Endpoints
# ============================================================================


@api_router.get("/health/latest", dependencies=[Depends(require_auth)])
async def get_latest_health():
    """Get latest health status for all providers.

    Returns:
        Dictionary mapping provider_id to health status
    """
    health_states = await db.get_latest_states()
    return {"health": health_states}


@api_router.get("/attention-status", dependencies=[Depends(require_auth)])
async def get_attention_status(request: Request):
    """Return HTML fragment for the navbar attention dot.

    Shows a green dot when all providers are healthy,
    amber dot when any need attention, or nothing when no providers exist.
    """
    from fastapi.responses import HTMLResponse

    try:
        providers = await db.get_providers()
        if not providers:
            return HTMLResponse("")

        # Check health of enabled providers
        from app.admin.web_routes import _resolve_provider_health

        unhealthy_count = 0
        for p in providers:
            if not p.get("enabled", True):
                continue
            health = _resolve_provider_health(p)
            if health not in ("available", "ok"):
                unhealthy_count += 1

        if unhealthy_count > 0:
            dot_html = (
                f'<span class="vor-dot vor-dot-warning" '
                f'aria-label="{unhealthy_count} provider{"s" if unhealthy_count != 1 else ""} '
                f'need{"s" if unhealthy_count == 1 else ""} attention"></span>'
            )
        else:
            dot_html = (
                '<span class="vor-dot vor-dot-success" aria-label="All providers healthy"></span>'
            )

        return HTMLResponse(dot_html)
    except Exception as e:
        logger.error(f"Failed to get attention status: {e}")
        return HTMLResponse("")


@api_router.post("/onboarding/dismiss", dependencies=[Depends(require_auth)])
async def dismiss_onboarding():
    """Dismiss the onboarding checklist permanently."""
    await db.set_setting(
        "onboarding.dismissed",
        True,
        description="Onboarding checklist dismissed by user",
        updated_by="admin",
    )
    return {"status": "success", "message": "Onboarding dismissed"}


@api_router.post("/onboarding/recommended-setup", dependencies=[Depends(require_auth)])
async def recommended_setup():
    """Auto-configure passthrough routing with the first healthy, enabled provider."""
    providers = await db.get_providers()
    enabled_providers = [p for p in providers if p.get("enabled", True)]

    if not enabled_providers:
        raise HTTPException(
            status_code=400, detail="No enabled providers found. Add a provider first."
        )

    # Pick the first healthy+enabled provider, fall back to first enabled
    from app.admin.web_routes import _resolve_provider_health

    chosen = None
    for p in enabled_providers:
        health = _resolve_provider_health(p)
        if health in ("available", "ok"):
            chosen = p
            break
    if not chosen:
        chosen = enabled_providers[0]

    provider_id = chosen["provider_id"]

    # Set routing mode to passthrough
    await db.set_setting(
        "routing.mode.global",
        "passthrough",
        description="Global routing mode",
        updated_by="admin",
    )

    # Set the chosen provider for both ingresses
    await db.set_setting(
        "routing.passthrough.provider_by_ingress",
        {"openai_chat": provider_id, "anthropic_messages": provider_id},
        description="Pass-through provider per ingress",
        updated_by="admin",
    )

    # Mark routing step as done (the setting existence is enough)
    return {
        "status": "success",
        "message": f"Configured passthrough routing to {provider_id}",
        "provider_id": provider_id,
    }


@api_router.get("/requests", dependencies=[Depends(require_auth)])
async def get_requests(limit: int = 100, status: str | None = None, provider_id: str | None = None):
    """Get recent request logs with optional filters.

    Args:
        limit: Maximum number of requests to return (default: 100)
        status: Filter by status (success/error)
        provider_id: Filter by provider

    Returns:
        List of request logs

    Note:
        The status and provider_id filters are applied in-memory after
        fetching from the database. For production use, these should be
        implemented as SQL WHERE clauses for better performance.
    """
    requests = await db.get_recent_requests(limit=limit)

    # Apply filters (in-memory for now, should be SQL for production)
    if status:
        requests = [r for r in requests if r.get("status") == status]

    if provider_id:
        requests = [r for r in requests if r.get("routed_provider_id") == provider_id]

    return {"requests": requests}


@api_router.get("/requests/{request_id}", dependencies=[Depends(require_auth)])
async def get_request_detail(request_id: str):
    """Get detailed information for a specific request.

    Args:
        request_id: Request identifier

    Returns:
        Request details

    Raises:
        HTTPException: 404 if request not found
    """
    request = await db.get_request_by_id(request_id)
    if not request:
        raise HTTPException(status_code=404, detail=f"Request not found: {request_id}")

    return request


# ============================================================================
# Routing Configuration (v0.2)
# ============================================================================


@api_router.get("/routing/current-mode", dependencies=[Depends(require_auth)])
async def get_current_routing_mode(
    request: Request,
    services: AppServices = Depends(get_services),
):
    """Get current routing mode as HTML badge for navigation display."""
    try:
        snapshot = services.config.get_snapshot()

        if not snapshot:
            html = """<div class="hidden sm:flex items-center gap-2 ml-1">
                <a href="/admin/routing" class="badge badge-error badge-sm" title="Config unavailable">Error</a>
            </div>"""
            return Response(content=html, media_type="text/html")

        # Get global mode
        global_mode = snapshot.get_setting("routing.mode.global", "smart")

        # Get per-ingress modes
        by_ingress = snapshot.get_setting("routing.mode.by_ingress", {})

        # Determine display (show global unless all ingress override)
        if by_ingress:
            modes_set = set(by_ingress.values())
            if len(modes_set) == 1 and next(iter(modes_set)) != global_mode:
                display_mode = next(iter(modes_set))
                mode_label = f"{display_mode} (all)"
            else:
                display_mode = global_mode
                mode_label = f"{display_mode} (global)"
        else:
            display_mode = global_mode
            mode_label = global_mode

        mode_badge_class = {
            "passthrough": "badge-info",
            "failover": "badge-warning",
            "smart": "badge-success",
        }.get(display_mode, "badge-ghost")

        html = f"""<div class="hidden sm:flex items-center gap-2 ml-1">
        <a href="/admin/routing" class="badge {mode_badge_class} badge-sm hover:opacity-80" title="Routing: {mode_label}">{mode_label}</a>
    </div>"""

        return Response(content=html, media_type="text/html")

    except Exception as e:
        html = f"""<div class="hidden sm:flex items-center gap-2 ml-1">
            <a href="/admin/routing" class="badge badge-error badge-sm" title="Error: {e!s}">Error</a>
        </div>"""
        return Response(content=html, media_type="text/html")


@api_router.post("/routing/modes", dependencies=[Depends(require_auth)])
async def update_routing_modes(request: Request):
    """Update routing mode configuration."""
    try:
        form_data = await request.form()

        # Update global mode
        global_mode = form_data.get("routing.mode.global")
        if global_mode:
            await db.set_setting(
                "routing.mode.global",
                global_mode,
                description="Global routing mode",
                updated_by="admin",
            )

        # Update per-ingress modes
        by_ingress = {}
        openai_mode = form_data.get("routing.mode.openai_chat")
        anthropic_mode = form_data.get("routing.mode.anthropic_messages")

        if openai_mode:
            by_ingress["openai_chat"] = openai_mode
        if anthropic_mode:
            by_ingress["anthropic_messages"] = anthropic_mode

        await db.set_setting(
            "routing.mode.by_ingress",
            by_ingress,
            description="Routing mode per ingress protocol",
            updated_by="admin",
        )

        return {"status": "success", "message": "✓ Routing modes saved"}
    except Exception as e:
        logger.error(f"Failed to update routing modes: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@api_router.post("/routing/logical-models", dependencies=[Depends(require_auth)])
async def update_default_logical_models(request: Request):
    """Update default logical models per ingress."""
    try:
        form_data = await request.form()

        by_ingress = {}
        openai_model = form_data.get("routing.default_logical_model.openai_chat")
        anthropic_model = form_data.get("routing.default_logical_model.anthropic_messages")

        if openai_model:
            by_ingress["openai_chat"] = openai_model
        if anthropic_model:
            by_ingress["anthropic_messages"] = anthropic_model

        await db.set_setting(
            "routing.default_logical_model.by_ingress",
            by_ingress,
            description="Default logical model per ingress protocol",
            updated_by="admin",
        )

        return {"status": "success", "message": "✓ Default logical models saved"}
    except Exception as e:
        logger.error(f"Failed to update logical models: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@api_router.post("/routing/passthrough", dependencies=[Depends(require_auth)])
async def update_passthrough_config(request: Request):
    """Update pass-through provider configuration."""
    try:
        form_data = await request.form()

        by_ingress = {}
        openai_provider = form_data.get("routing.passthrough.openai_chat")
        anthropic_provider = form_data.get("routing.passthrough.anthropic_messages")

        if openai_provider:
            by_ingress["openai_chat"] = openai_provider
        if anthropic_provider:
            by_ingress["anthropic_messages"] = anthropic_provider

        await db.set_setting(
            "routing.passthrough.provider_by_ingress",
            by_ingress,
            description="Pass-through provider per ingress protocol",
            updated_by="admin",
        )

        # Save model override per ingress
        model_override = {
            "openai_chat": str(
                form_data.get("routing.passthrough.model_override.openai_chat", "")
            ).strip(),
            "anthropic_messages": str(
                form_data.get("routing.passthrough.model_override.anthropic_messages", "")
            ).strip(),
        }
        await db.set_setting(
            "routing.passthrough.model_override.by_ingress",
            model_override,
            description="Force ALL requests for an ingress to a single model",
            updated_by="admin",
        )

        # Save model mapping per ingress
        model_map = {"openai_chat": {}, "anthropic_messages": {}}
        for ingress in ("openai_chat", "anthropic_messages"):
            raw = str(form_data.get(f"routing.passthrough.model_map.{ingress}", ""))
            if raw:
                with contextlib.suppress(Exception):
                    parsed = json.loads(raw)
                    if isinstance(parsed, dict):
                        model_map[ingress] = parsed
        await db.set_setting(
            "routing.passthrough.model_map.by_ingress",
            model_map,
            description="Optional model name mapping for pass-through mode",
            updated_by="admin",
        )

        return {"status": "success", "message": "✓ Pass-through configuration saved"}
    except Exception as e:
        logger.error(f"Failed to update passthrough config: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@api_router.post("/routing/smart", dependencies=[Depends(require_auth)])
async def update_smart_routing_config(request: Request):
    """Update smart routing configuration."""
    try:
        form_data = await request.form()

        # Classifier settings
        classifier_enabled = "routing.smart.classifier_enabled" in form_data
        await db.set_setting(
            "routing.smart.classifier_enabled",
            classifier_enabled,
            description="Enable classifier for smart routing",
            updated_by="admin",
        )

        classifier_timeout = form_data.get("routing.smart.classifier_timeout_ms")
        if classifier_timeout:
            await db.set_setting(
                "routing.smart.classifier_timeout_ms",
                int(classifier_timeout),
                description="Classifier timeout (milliseconds)",
                updated_by="admin",
            )

        fallback_tier = form_data.get("routing.smart.fallback_tier_when_classifier_down")
        if fallback_tier:
            await db.set_setting(
                "routing.smart.fallback_tier_when_classifier_down",
                fallback_tier,
                description="Fallback tier when classifier unavailable",
                updated_by="admin",
            )

        # Weights
        weights = {}
        cost_weight = form_data.get("routing.smart.weights.cost")
        latency_weight = form_data.get("routing.smart.weights.latency")
        error_weight = form_data.get("routing.smart.weights.error")

        if cost_weight:
            weights["cost"] = float(cost_weight)
        if latency_weight:
            weights["latency"] = float(latency_weight)
        if error_weight:
            weights["error"] = float(error_weight)

        if weights:
            await db.set_setting(
                "routing.smart.weights",
                weights,
                description="Smart routing scoring weights",
                updated_by="admin",
            )

        return {"status": "success", "message": "✓ Smart routing configuration saved"}
    except Exception as e:
        logger.error(f"Failed to update smart routing config: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@api_router.post("/routing/failover", dependencies=[Depends(require_auth)])
async def update_failover_config(request: Request):
    """Update failover configuration."""
    try:
        form_data = await request.form()

        # Timeout
        timeout = form_data.get("routing.failover.per_attempt_timeout_ms")
        if timeout:
            await db.set_setting(
                "routing.failover.per_attempt_timeout_ms",
                int(timeout),
                description="Per-attempt timeout (milliseconds)",
                updated_by="admin",
            )

        # Max attempts
        max_attempts = form_data.get("routing.failover.max_attempts")
        if max_attempts is not None:
            await db.set_setting(
                "routing.failover.max_attempts",
                int(max_attempts),
                description="Maximum failover attempts (0 = unlimited)",
                updated_by="admin",
            )

        # Retryable codes
        retryable = form_data.get("routing.failover.retryable_status_codes")
        if retryable:
            codes = [int(c.strip()) for c in retryable.split(",") if c.strip()]
            await db.set_setting(
                "routing.failover.retryable_status_codes",
                codes,
                description="Retryable HTTP status codes",
                updated_by="admin",
            )

        # Non-retryable codes
        non_retryable = form_data.get("routing.failover.non_retryable_status_codes")
        if non_retryable:
            codes = [int(c.strip()) for c in non_retryable.split(",") if c.strip()]
            await db.set_setting(
                "routing.failover.non_retryable_status_codes",
                codes,
                description="Non-retryable HTTP status codes",
                updated_by="admin",
            )

        return {"status": "success", "message": "✓ Failover configuration saved"}
    except Exception as e:
        logger.error(f"Failed to update failover config: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


# ============================================================================
# Log Retention and Cleanup
# ============================================================================


class LogStatsResponse(BaseModel):
    """Response for log statistics."""

    request_logs: dict
    health_checks: dict
    database: dict


class LogRetentionSettings(BaseModel):
    """Log retention configuration."""

    retention_days: int = Field(..., ge=0, description="Days to keep logs (0 = forever)")


class CleanupResponse(BaseModel):
    """Response for cleanup operation."""

    skipped: bool
    reason: str | None = None
    retention_days: int | None = None
    request_logs_deleted: int | None = None
    health_checks_deleted: int | None = None
    completed_at: int | None = None


class ApiKeyCreate(BaseModel):
    """Request body for creating an API key."""

    name: str = Field(..., min_length=1, max_length=100)
    quota_usd: float | None = Field(None, ge=0)


class ApiKeyUpdate(BaseModel):
    """Request body for updating an API key."""

    name: str | None = None
    enabled: bool | None = None
    quota_usd: float | None = None


@api_router.get("/api-keys", dependencies=[Depends(require_auth)])
async def get_api_keys():
    """Get all API keys."""
    keys = await db.get_api_keys()
    return {"api_keys": keys}


@api_router.post("/api-keys", dependencies=[Depends(require_auth)])
async def create_api_key(key_data: ApiKeyCreate):
    """Create a new API key."""
    from app.api.auth import generate_api_key as gen_key

    raw_key, hashed_key = gen_key(key_data.name)
    # Extract prefix from raw key (vor_PREFIX_...)
    prefix = raw_key.split("_")[1]

    try:
        key_id = await db.create_api_key(
            name=key_data.name,
            hashed_key=hashed_key,
            key_prefix=prefix,
            quota_usd=key_data.quota_usd,
        )

        await db.write_audit_log(
            action="create",
            entity_type="api_key",
            entity_id=str(key_id),
            changes={"name": key_data.name, "quota": key_data.quota_usd},
            changed_by="admin",
        )

        return {
            "id": key_id,
            "key": raw_key,  # Only returned once!
            "message": "API Key created successfully",
        }
    except Exception as e:
        logger.error(f"Error creating API key: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@api_router.delete("/api-keys/{key_id}", dependencies=[Depends(require_auth)])
async def delete_api_key(key_id: int):
    """Delete an API key."""
    success = await db.delete_api_key(key_id)
    if not success:
        raise HTTPException(status_code=404, detail="API Key not found")

    await db.write_audit_log(
        action="delete", entity_type="api_key", entity_id=str(key_id), changed_by="admin"
    )
    return Response(status_code=204)


@api_router.put("/api-keys/{key_id}", dependencies=[Depends(require_auth)])
async def update_api_key(key_id: int, update: ApiKeyUpdate):
    """Update an API key."""
    updates = {k: v for k, v in update.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update")

    success = await db.update_api_key(key_id, updates)
    if not success:
        raise HTTPException(status_code=404, detail="API Key not found")

    await db.write_audit_log(
        action="update",
        entity_type="api_key",
        entity_id=str(key_id),
        changes=updates,
        changed_by="admin",
    )
    return {"message": "API Key updated successfully"}


@api_router.get(
    "/maintenance/log-stats", response_model=LogStatsResponse, dependencies=[Depends(require_auth)]
)
async def get_log_statistics(request: Request):
    """Get statistics about log storage."""
    from app.cleanup import get_log_stats

    stats = await get_log_stats()
    return stats


@api_router.get("/maintenance/retention-settings", dependencies=[Depends(require_auth)])
async def get_retention_settings(request: Request):
    """Get current log retention settings."""
    retention_days = await db.get_setting("log_retention_days")
    last_cleanup = await db.get_setting("last_log_cleanup_at")

    return {"retention_days": retention_days or 90, "last_cleanup_at": last_cleanup or 0}


@api_router.post("/maintenance/retention-settings", dependencies=[Depends(require_auth)])
async def update_retention_settings(settings: LogRetentionSettings, request: Request):
    """Update log retention settings."""
    await db.set_setting(
        "log_retention_days",
        settings.retention_days,
        description="Number of days to keep request logs (0 = keep forever)",
        updated_by="admin_api",
    )

    return {"status": "success", "retention_days": settings.retention_days}


@api_router.post(
    "/maintenance/cleanup", response_model=CleanupResponse, dependencies=[Depends(require_auth)]
)
async def trigger_cleanup(request: Request, force: bool = False):
    """Manually trigger log cleanup."""
    from app.cleanup import cleanup_old_logs

    result = await cleanup_old_logs(force=force)
    return result


# ============================================================================
# Cache management
# ============================================================================


@api_router.get("/cache/stats", dependencies=[Depends(require_auth)])
async def cache_stats():
    """Return response cache hit/miss statistics."""
    from app.cache import response_cache

    return response_cache.get_stats()


@api_router.post("/cache/clear", dependencies=[Depends(require_auth)])
async def cache_clear():
    """Flush all cached responses."""
    from app.cache import response_cache

    count = response_cache.clear()
    return {"status": "ok", "entries_cleared": count}


@api_router.get("/cache/ttl-overrides", dependencies=[Depends(require_auth)])
async def cache_ttl_get():
    """Return current per-model/provider TTL overrides."""
    from app.cache import _ttl_overrides_cache

    return _ttl_overrides_cache.get("overrides", {})


@api_router.put("/cache/ttl-overrides", dependencies=[Depends(require_auth)])
async def cache_ttl_put(request: Request):
    """Save per-model/provider TTL overrides."""
    from app.cache import save_ttl_overrides

    data = await request.json()
    if not isinstance(data, dict):
        return JSONResponse(status_code=400, content={"error": "Expected a JSON object"})
    await save_ttl_overrides(data)
    return {"status": "ok", "overrides": data}


# ============================================================================
# Latency stats
# ============================================================================


@api_router.get("/latency/stats", dependencies=[Depends(require_auth)])
async def latency_stats():
    """Rolling p50/p95/avg latency per provider (5-minute window)."""
    from app.latency_tracker import latency_tracker

    return latency_tracker.get_all_stats()


# ============================================================================
# Rate limiter stats
# ============================================================================


@api_router.get("/ratelimit/stats", dependencies=[Depends(require_auth)])
async def ratelimit_stats():
    """Current rate-limit usage per provider."""
    from app.rate_limiter import rate_limiter

    return rate_limiter.get_all_stats()


# ============================================================================
# Internal metrics (portable telemetry)
# ============================================================================


@api_router.get("/metrics", dependencies=[Depends(require_auth)])
async def internal_metrics():
    """Return internal metrics counters (same shape as Prometheus, stored in SQLite).

    Always available regardless of PROMETHEUS_ENABLED. When migrating to an
    external observability stack, the metric names and label keys are already
    Prometheus-compatible.
    """
    from app.telemetry import get_internal_metrics

    return await get_internal_metrics()


# ============================================================================
# API key pool management
# ============================================================================


@api_router.get("/keypool", dependencies=[Depends(require_auth)])
async def keypool_list(provider_id: str | None = None):
    """List API keys in the pool (keys are not returned, only metadata)."""
    from app.key_pool import list_keys

    return await list_keys(provider_id)


@api_router.post("/keypool", dependencies=[Depends(require_auth)])
async def keypool_add(request: Request):
    """Add an API key to a provider's pool."""
    from app.key_pool import add_key

    data = await request.json()
    if "provider_id" not in data or "api_key" not in data:
        return JSONResponse(status_code=400, content={"error": "provider_id and api_key required"})
    return await add_key(
        data["provider_id"], data["api_key"], data.get("label"), data.get("weight", 1)
    )


@api_router.put("/keypool/{key_id}", dependencies=[Depends(require_auth)])
async def keypool_update(key_id: int, request: Request):
    """Update a key's label, weight, or enabled status."""
    from app.key_pool import update_key

    data = await request.json()
    result = await update_key(key_id, data)
    if not result:
        return JSONResponse(status_code=404, content={"error": "Key not found or no changes"})
    return result


@api_router.delete("/keypool/{key_id}", dependencies=[Depends(require_auth)])
async def keypool_remove(key_id: int):
    """Remove an API key from the pool."""
    from app.key_pool import remove_key

    deleted = await remove_key(key_id)
    if not deleted:
        return JSONResponse(status_code=404, content={"error": "Key not found"})
    return {"status": "ok"}


@api_router.get("/keypool/stats", dependencies=[Depends(require_auth)])
async def keypool_stats():
    """Pool sizes per provider."""
    from app.key_pool import key_pool

    return key_pool.get_all_stats()


# ============================================================================
# Shadow mode / A/B testing
# ============================================================================


@api_router.get("/shadow/experiments", dependencies=[Depends(require_auth)])
async def shadow_list_experiments():
    """List all shadow experiments."""
    from app.shadow import list_experiments

    return await list_experiments()


@api_router.get("/shadow/experiments/{experiment_id}", dependencies=[Depends(require_auth)])
async def shadow_get_experiment(experiment_id: int):
    """Get a single shadow experiment."""
    from app.shadow import get_experiment

    exp = await get_experiment(experiment_id)
    if not exp:
        return JSONResponse(status_code=404, content={"error": "Experiment not found"})
    return exp


@api_router.post("/shadow/experiments", dependencies=[Depends(require_auth)])
async def shadow_create_experiment(request: Request):
    """Create a new shadow experiment."""
    from app.shadow import create_experiment

    data = await request.json()
    required = [
        "name",
        "primary_provider_id",
        "primary_model_id",
        "shadow_provider_id",
        "shadow_model_id",
    ]
    missing = [f for f in required if f not in data]
    if missing:
        return JSONResponse(status_code=400, content={"error": f"Missing fields: {missing}"})
    return await create_experiment(data)


@api_router.put("/shadow/experiments/{experiment_id}", dependencies=[Depends(require_auth)])
async def shadow_update_experiment(experiment_id: int, request: Request):
    """Update a shadow experiment."""
    from app.shadow import update_experiment

    data = await request.json()
    result = await update_experiment(experiment_id, data)
    if not result:
        return JSONResponse(status_code=404, content={"error": "Experiment not found"})
    return result


@api_router.delete("/shadow/experiments/{experiment_id}", dependencies=[Depends(require_auth)])
async def shadow_delete_experiment(experiment_id: int):
    """Delete a shadow experiment."""
    from app.shadow import delete_experiment

    deleted = await delete_experiment(experiment_id)
    if not deleted:
        return JSONResponse(status_code=404, content={"error": "Experiment not found"})
    return {"status": "ok"}


@api_router.get("/shadow/results", dependencies=[Depends(require_auth)])
async def shadow_list_results(experiment_id: int | None = None, limit: int = 50, offset: int = 0):
    """List shadow comparison results."""
    from app.shadow import get_results

    return await get_results(experiment_id=experiment_id, limit=limit, offset=offset)


@api_router.get("/shadow/results/{result_id}", dependencies=[Depends(require_auth)])
async def shadow_get_result(result_id: int):
    """Get a single shadow result with full side-by-side data."""
    from app.shadow import get_result

    result = await get_result(result_id)
    if not result:
        return JSONResponse(status_code=404, content={"error": "Result not found"})
    return result


@api_router.get("/shadow/experiments/{experiment_id}/stats", dependencies=[Depends(require_auth)])
async def shadow_experiment_stats(experiment_id: int):
    """Aggregate stats for an experiment (latency, tokens, error rates)."""
    from app.shadow import get_experiment_stats

    return await get_experiment_stats(experiment_id)


@api_router.get("/shadow/export", dependencies=[Depends(require_auth)])
async def shadow_export(
    experiment_id: int | None = None,
    format: str = "json",
    limit: int = 1000,
):
    """Export shadow results as JSON or CSV for offline evaluation."""
    import csv
    import io

    from app.shadow import get_results

    results = await get_results(experiment_id=experiment_id, limit=limit)

    if format == "csv":
        if not results:
            return Response(content="", media_type="text/csv")
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=results[0].keys())
        writer.writeheader()
        writer.writerows(results)
        return Response(
            content=output.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=shadow_results.csv"},
        )

    return results


# Export router for compatibility with main.py imports
router = api_router
