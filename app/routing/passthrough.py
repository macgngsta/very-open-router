"""Pass-through routing mode implementation."""
import logging
from typing import Dict, Any, Tuple
from app.models.canonical import CanonicalRequest
from app.routing.modes import get_passthrough_provider, map_passthrough_model

logger = logging.getLogger(__name__)


async def route_passthrough(
    request: CanonicalRequest,
    settings_snapshot: Dict[str, Any],
    config_snapshot: Any
) -> Tuple[str, str, str]:
    """
    Route request in pass-through mode.

    Pass-through mode:
    - No classifier
    - No logical model resolution
    - Forward to configured pass-through provider
    - Use request's model field (with optional mapping)

    Args:
        request: Canonical request
        settings_snapshot: Current settings
        config_snapshot: Config manager snapshot

    Returns:
        Tuple of (provider_id, model_id, logical_model)
        logical_model is None for pass-through

    Raises:
        ValueError: If no pass-through provider configured
    """
    # Get configured pass-through provider for this ingress
    provider_id = await get_passthrough_provider(request.ingress_protocol, settings_snapshot)

    if not provider_id:
        raise ValueError(
            f"No pass-through provider configured for ingress '{request.ingress_protocol}'. "
            f"Configure 'routing.passthrough.provider_by_ingress' in admin settings."
        )

    # Check if provider exists and is enabled
    if config_snapshot:
        provider_obj = config_snapshot.get_provider(provider_id)
        if not provider_obj:
            raise ValueError(f"Pass-through provider '{provider_id}' not found in configuration")
        if not provider_obj.enabled:
            raise ValueError(f"Pass-through provider '{provider_id}' is disabled")

    # Map model name if configured (e.g., "sonnet" → "claude-3-7-sonnet-latest")
    requested_model = request.model or "default"
    upstream_model = await map_passthrough_model(
        request.ingress_protocol,
        requested_model,
        settings_snapshot
    )

    logger.info(
        f"Pass-through routing: {request.ingress_protocol} → "
        f"{provider_id}/{upstream_model} (requested: {requested_model})"
    )

    return provider_id, upstream_model, None  # No logical model in pass-through
