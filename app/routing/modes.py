"""Routing mode detection and selection for v0.2."""

import logging
from typing import Any

from app.models.canonical import CanonicalRequest

logger = logging.getLogger(__name__)


class RoutingMode:
    """Routing mode enumeration."""

    PASSTHROUGH = "passthrough"
    FAILOVER = "failover"
    SMART = "smart"

    @classmethod
    def is_valid(cls, mode: str) -> bool:
        """Check if mode string is valid."""
        return mode in [cls.PASSTHROUGH, cls.FAILOVER, cls.SMART]


async def determine_routing_mode(
    request: CanonicalRequest, settings_snapshot: dict[str, Any]
) -> str:
    """
    Determine which routing mode to use for this request.

    Precedence:
    1. Per-request override (X-Router-Mode header) - admin only
    2. Per-ingress mode configuration
    3. Global default mode

    Args:
        request: Canonical request
        settings_snapshot: Current settings from config manager

    Returns:
        Routing mode string: "passthrough", "failover", or "smart"
    """
    # 1. Check for per-request override (admin-only, for debugging)
    if hasattr(request, "forced_mode") and request.forced_mode:
        mode = request.forced_mode.lower()
        if RoutingMode.is_valid(mode):
            logger.info(f"Using forced routing mode from request: {mode}")
            return mode
        else:
            logger.warning(f"Invalid forced mode '{request.forced_mode}', ignoring")

    # 2. Check per-ingress configuration
    mode_by_ingress = settings_snapshot.get("routing.mode.by_ingress", {})
    if isinstance(mode_by_ingress, dict):
        ingress_mode = mode_by_ingress.get(request.ingress_protocol)
        if ingress_mode and RoutingMode.is_valid(ingress_mode):
            logger.debug(f"Using per-ingress mode for {request.ingress_protocol}: {ingress_mode}")
            return ingress_mode

    # 3. Fall back to global default
    global_mode = settings_snapshot.get("routing.mode.global", RoutingMode.SMART)
    if not RoutingMode.is_valid(global_mode):
        logger.warning(f"Invalid global mode '{global_mode}', defaulting to smart")
        global_mode = RoutingMode.SMART

    logger.debug(f"Using global default mode: {global_mode}")
    return global_mode


async def get_default_logical_model(
    ingress_protocol: str, settings_snapshot: dict[str, Any]
) -> str:
    """
    Get the default logical model for an ingress protocol.

    Used when request.model doesn't match any known logical model.

    Args:
        ingress_protocol: Ingress protocol (e.g., "openai_chat")
        settings_snapshot: Current settings

    Returns:
        Logical model name (e.g., "auto", "claude_code_default")
    """
    default_by_ingress = settings_snapshot.get("routing.default_logical_model.by_ingress", {})

    if isinstance(default_by_ingress, dict):
        default_model = default_by_ingress.get(ingress_protocol, "auto")
        logger.debug(f"Default logical model for {ingress_protocol}: {default_model}")
        return default_model

    logger.debug("No per-ingress default model configured, using 'auto'")
    return "auto"


async def get_passthrough_provider(
    ingress_protocol: str, settings_snapshot: dict[str, Any]
) -> str | None:
    """
    Get the pass-through provider for an ingress protocol.

    Args:
        ingress_protocol: Ingress protocol
        settings_snapshot: Current settings

    Returns:
        Provider ID or None if not configured
    """
    provider_by_ingress = settings_snapshot.get("routing.passthrough.provider_by_ingress", {})

    if isinstance(provider_by_ingress, dict):
        provider_id = provider_by_ingress.get(ingress_protocol)
        if provider_id:
            logger.debug(f"Pass-through provider for {ingress_protocol}: {provider_id}")
            return provider_id

    logger.warning(f"No pass-through provider configured for {ingress_protocol}")
    return None


async def map_passthrough_model(
    ingress_protocol: str, requested_model: str, settings_snapshot: dict[str, Any]
) -> str:
    """
    Map a requested model name to upstream model name (pass-through mode).

    Allows translating model names, e.g., "sonnet" → "claude-3-7-sonnet-latest"

    Args:
        ingress_protocol: Ingress protocol
        requested_model: Model name from request
        settings_snapshot: Current settings

    Returns:
        Mapped model name (or original if no mapping exists)
    """
    # 1. Check model override for this ingress
    override_by_ingress = settings_snapshot.get("routing.passthrough.model_override.by_ingress", {})
    if isinstance(override_by_ingress, dict):
        override_model = override_by_ingress.get(ingress_protocol, "")
        if override_model:
            logger.debug(
                f"Model override for {ingress_protocol}: '{requested_model}' → '{override_model}'"
            )
            return override_model

    # 2. Check per-model mapping for this ingress
    model_map_by_ingress = settings_snapshot.get("routing.passthrough.model_map.by_ingress", {})
    if isinstance(model_map_by_ingress, dict):
        ingress_map = model_map_by_ingress.get(ingress_protocol, {})
        if isinstance(ingress_map, dict):
            mapped_model = ingress_map.get(requested_model)
            if mapped_model:
                logger.debug(f"Mapped model '{requested_model}' → '{mapped_model}'")
                return mapped_model

    # 3. No mapping, return original
    return requested_model
