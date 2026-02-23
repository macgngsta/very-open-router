"""Admin API routes for LLM Gateway.

This module provides JSON API endpoints for the admin dashboard, including:
- Authentication (login/logout)
- Metrics and analytics
- Provider management
- Model configuration
- Settings management
- Health monitoring and request logs

All endpoints require authentication via session cookie (except login).
"""

import logging
from typing import Optional
from fastapi import APIRouter, Request, Response, HTTPException, Header, Depends
from pydantic import BaseModel, Field

from app.admin.auth import (
    verify_admin_token,
    verify_session_cookie,
    create_session_cookie,
    get_cookie_settings,
    SESSION_COOKIE_NAME,
    MissingConfigError,
)
from app.admin import queries
from app import db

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
    detail: Optional[str] = None


class ProviderCreate(BaseModel):
    """Request body for creating a provider."""
    provider_id: str
    provider_type: str
    display_name: str
    base_url: Optional[str] = None
    api_key_env: Optional[str] = None
    region: Optional[str] = None
    enabled: bool = True
    priority: int = 100
    max_retries: int = 3
    timeout_seconds: int = 30
    rate_limit_rpm: Optional[int] = None
    rate_limit_tpm: Optional[int] = None
    metadata: Optional[dict] = None


class ProviderUpdate(BaseModel):
    """Request body for updating a provider."""
    provider_type: Optional[str] = None
    display_name: Optional[str] = None
    base_url: Optional[str] = None
    api_key_env: Optional[str] = None
    region: Optional[str] = None
    enabled: Optional[bool] = None
    priority: Optional[int] = None
    max_retries: Optional[int] = None
    timeout_seconds: Optional[int] = None
    rate_limit_rpm: Optional[int] = None
    rate_limit_tpm: Optional[int] = None
    metadata: Optional[dict] = None


class ProviderToggleResponse(BaseModel):
    """Response for provider toggle."""
    provider_id: str
    enabled: bool
    message: str


class CandidateCreate(BaseModel):
    """Request body for creating a model candidate."""
    logical_model: str
    provider_id: str
    provider_model_id: str
    tier: str
    priority: int = 100
    enabled: bool = True
    cost_per_1k_prompt_tokens: Optional[float] = None
    cost_per_1k_completion_tokens: Optional[float] = None
    max_tokens: Optional[int] = None
    supports_streaming: bool = True
    supports_tools: bool = False
    supports_vision: bool = False
    metadata: Optional[dict] = None


class CandidateUpdate(BaseModel):
    """Request body for updating a model candidate."""
    logical_model: Optional[str] = None
    provider_id: Optional[str] = None
    provider_model_id: Optional[str] = None
    tier: Optional[str] = None
    priority: Optional[int] = None
    enabled: Optional[bool] = None
    cost_per_1k_prompt_tokens: Optional[float] = None
    cost_per_1k_completion_tokens: Optional[float] = None
    max_tokens: Optional[int] = None
    supports_streaming: Optional[bool] = None
    supports_tools: Optional[bool] = None
    supports_vision: Optional[bool] = None
    metadata: Optional[dict] = None


class SettingUpdate(BaseModel):
    """Request body for updating a setting."""
    value: str | int | float | bool | dict | list
    description: Optional[str] = None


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
            raise HTTPException(
                status_code=401,
                detail="Not authenticated or session expired"
            )
    except MissingConfigError as e:
        logger.error(f"Auth configuration error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# Authentication Endpoints
# ============================================================================

@api_router.post("/auth/login", response_model=LoginResponse)
async def login(
    login_data: LoginRequest,
    response: Response
):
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
            raise HTTPException(
                status_code=401,
                detail="Invalid admin token"
            )

        # Create session cookie
        cookie_value = await create_session_cookie()
        cookie_settings = get_cookie_settings()

        # Set cookie in response
        response.set_cookie(value=cookie_value, **cookie_settings)

        logger.info("Admin login successful")
        return LoginResponse()

    except MissingConfigError as e:
        logger.error(f"Auth configuration error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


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
        if window.endswith('h'):
            hours = int(window[:-1])
            return hours * 60 * 60 * 1000
        elif window.endswith('d'):
            days = int(window[:-1])
            return days * 24 * 60 * 60 * 1000
        elif window.endswith('m'):
            minutes = int(window[:-1])
            return minutes * 60 * 1000
        else:
            raise ValueError("Invalid time window format")
    except (ValueError, IndexError) as e:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid time window format. Use format like '1h', '24h', '7d'. Error: {e}"
        )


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
            key=key,
            value=update.value,
            description=update.description,
            updated_by="admin"
        )

        # Log audit entry
        await db.write_audit_log(
            action="update",
            entity_type="setting",
            entity_id=key,
            changes={"value": update.value},
            changed_by="admin"
        )

        logger.info(f"Setting updated: {key}")
        return {
            "key": key,
            "value": update.value,
            "message": "Setting updated successfully"
        }

    except Exception as e:
        logger.error(f"Error updating setting {key}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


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
        provider_id = await db.create_provider(provider.model_dump())

        # Log audit entry
        await db.write_audit_log(
            action="create",
            entity_type="provider",
            entity_id=provider_id,
            changes=provider.model_dump(),
            changed_by="admin"
        )

        logger.info(f"Provider created: {provider_id}")
        return {
            "provider_id": provider_id,
            "message": "Provider created successfully"
        }

    except Exception as e:
        logger.error(f"Error creating provider: {e}")
        raise HTTPException(status_code=500, detail=str(e))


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
    # Filter out None values
    update_dict = {k: v for k, v in updates.model_dump().items() if v is not None}

    if not update_dict:
        raise HTTPException(status_code=400, detail="No fields to update")

    success = await db.update_provider(provider_id, update_dict)

    if not success:
        raise HTTPException(status_code=404, detail=f"Provider not found: {provider_id}")

    # Log audit entry
    await db.write_audit_log(
        action="update",
        entity_type="provider",
        entity_id=provider_id,
        changes=update_dict,
        changed_by="admin"
    )

    logger.info(f"Provider updated: {provider_id}")
    return {
        "provider_id": provider_id,
        "message": "Provider updated successfully"
    }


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
        action="delete",
        entity_type="provider",
        entity_id=provider_id,
        changed_by="admin"
    )

    logger.info(f"Provider deleted: {provider_id}")
    return {
        "provider_id": provider_id,
        "message": "Provider deleted successfully"
    }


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

    new_enabled = not provider['enabled']
    success = await db.update_provider(provider_id, {'enabled': new_enabled})

    if not success:
        raise HTTPException(status_code=500, detail="Failed to toggle provider")

    # Log audit entry
    await db.write_audit_log(
        action="toggle",
        entity_type="provider",
        entity_id=provider_id,
        changes={'enabled': new_enabled},
        changed_by="admin"
    )

    status = "enabled" if new_enabled else "disabled"
    logger.info(f"Provider {status}: {provider_id}")

    return ProviderToggleResponse(
        provider_id=provider_id,
        enabled=new_enabled,
        message=f"Provider {status}"
    )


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
        status_code=501,
        detail="Logical model creation not implemented. Use database migrations."
    )


@api_router.get("/candidates", dependencies=[Depends(require_auth)])
async def get_candidates(
    logical_model: Optional[str] = None,
    provider_id: Optional[str] = None,
    tier: Optional[str] = None,
    enabled_only: bool = False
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
        logical_model=logical_model,
        provider_id=provider_id,
        tier=tier,
        enabled_only=enabled_only
    )
    return {"candidates": candidates}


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
            changed_by="admin"
        )

        logger.info(f"Candidate created: {candidate_id}")
        return {
            "candidate_id": candidate_id,
            "message": "Candidate created successfully"
        }

    except Exception as e:
        logger.error(f"Error creating candidate: {e}")
        raise HTTPException(status_code=500, detail=str(e))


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
        changed_by="admin"
    )

    logger.info(f"Candidate updated: {candidate_id}")
    return {
        "candidate_id": candidate_id,
        "message": "Candidate updated successfully"
    }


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
        action="delete",
        entity_type="candidate",
        entity_id=str(candidate_id),
        changed_by="admin"
    )

    logger.info(f"Candidate deleted: {candidate_id}")
    return {
        "candidate_id": candidate_id,
        "message": "Candidate deleted successfully"
    }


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


@api_router.get("/requests", dependencies=[Depends(require_auth)])
async def get_requests(
    limit: int = 100,
    status: Optional[str] = None,
    provider_id: Optional[str] = None
):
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
        requests = [r for r in requests if r.get('status') == status]

    if provider_id:
        requests = [r for r in requests if r.get('routed_provider_id') == provider_id]

    return {"requests": requests}


# Export router for compatibility with main.py imports
router = api_router
