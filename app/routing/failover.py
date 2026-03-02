"""Failover routing mode implementation."""

import logging
from typing import Any, Dict, List, Optional, Tuple

from app.models.canonical import CanonicalRequest
from app.routing.modes import get_default_logical_model

logger = logging.getLogger(__name__)


async def determine_logical_model(
    request: CanonicalRequest, settings_snapshot: Dict[str, Any], config_snapshot: Any
) -> str:
    """
    Determine logical model for failover/smart routing.

    Logic:
    1. If request.model matches a known logical model, use it
    2. Otherwise, use default logical model for this ingress

    Args:
        request: Canonical request
        settings_snapshot: Current settings
        config_snapshot: Config manager snapshot

    Returns:
        Logical model name
    """
    requested_model = request.model

    # Check if requested model is a known logical model
    if config_snapshot and requested_model:
        if requested_model in config_snapshot.model_registry:
            logger.debug(f"Request model '{requested_model}' matches logical model")
            return requested_model

    # Use default logical model for this ingress
    logical_model = await get_default_logical_model(request.ingress_protocol, settings_snapshot)
    logger.debug(f"Using default logical model '{logical_model}' for {request.ingress_protocol}")

    return logical_model


async def build_failover_chain(
    logical_model: str,
    config_snapshot: Any,
    health_states: Dict[str, Any],
    settings_snapshot: Dict[str, Any],
) -> List[Tuple[str, str]]:
    """
    Build ordered failover chain for a logical model.

    Chain is ordered by priority (ASC), with unhealthy providers optionally skipped.

    Args:
        logical_model: Logical model name
        config_snapshot: Config manager snapshot
        health_states: Current provider health states
        settings_snapshot: Current settings

    Returns:
        List of (provider_id, provider_model_id) tuples in priority order
    """
    if not config_snapshot:
        logger.warning("No config snapshot available, empty failover chain")
        return []

    # Get candidates for this logical model
    candidates = config_snapshot.model_registry.get(logical_model, [])
    if isinstance(candidates, dict):
        candidates = list(candidates.values())

    if not candidates:
        logger.warning(f"No candidates found for logical model '{logical_model}'")
        return []

    from app.latency_tracker import latency_tracker

    latency_threshold_ms = settings_snapshot.get("routing.failover.latency_threshold_ms", 5000.0)

    candidate_list = []
    for model_config in candidates:
        if not model_config.enabled:
            logger.debug(
                f"Skipping disabled candidate: {model_config.provider_id}/{model_config.provider_model_id}"
            )
            continue

        provider_id = model_config.provider_id
        provider_obj = config_snapshot.get_provider(provider_id)
        if not provider_obj or not provider_obj.enabled:
            logger.debug(f"Skipping candidate with disabled provider: {provider_id}")
            continue

        # Deprioritize providers with degraded latency
        priority = model_config.priority
        if latency_tracker.is_degraded(provider_id, threshold_ms=latency_threshold_ms):
            logger.info(
                f"Deprioritizing degraded provider {provider_id} (p95 > {latency_threshold_ms}ms)"
            )
            priority += 10000

        candidate_list.append((priority, provider_id, model_config.provider_model_id))

    # Sort by priority (ascending - lower priority numbers go first)
    candidate_list.sort(key=lambda x: x[0])

    # Build chain
    chain = [(provider_id, model_id) for (_, provider_id, model_id) in candidate_list]

    logger.info(f"Failover chain for '{logical_model}': {len(chain)} candidates")
    for idx, (provider_id, model_id) in enumerate(chain):
        health = health_states.get(provider_id, {})
        health_status = "healthy" if health.get("ok") else "unhealthy"
        logger.debug(f"  {idx + 1}. {provider_id}/{model_id} ({health_status})")

    return chain


async def route_failover(
    request: CanonicalRequest,
    settings_snapshot: Dict[str, Any],
    config_snapshot: Any,
    health_states: Dict[str, Any],
) -> Tuple[str, str, List[Tuple[str, str]]]:
    """
    Route request in failover mode.

    Failover mode:
    - Determine logical model
    - Build ordered candidate chain (by priority)
    - Return chain for executor to try in order

    Args:
        request: Canonical request
        settings_snapshot: Current settings
        config_snapshot: Config manager snapshot
        health_states: Provider health states

    Returns:
        Tuple of (logical_model, first_provider_id, failover_chain)
        where failover_chain is List[(provider_id, model_id)]

    Raises:
        ValueError: If no candidates available
    """
    # Determine logical model
    logical_model = await determine_logical_model(request, settings_snapshot, config_snapshot)

    # Build failover chain
    chain = await build_failover_chain(
        logical_model, config_snapshot, health_states, settings_snapshot
    )

    if not chain:
        raise ValueError(f"No failover candidates available for logical model '{logical_model}'")

    # Return logical model and chain
    # First candidate will be tried first
    first_provider, first_model = chain[0]

    logger.info(
        f"Failover routing: logical_model={logical_model}, "
        f"first={first_provider}/{first_model}, chain_length={len(chain)}"
    )

    return logical_model, first_provider, chain


def is_retryable_error(
    status_code: Optional[int], error_type: Optional[str], settings_snapshot: Dict[str, Any]
) -> bool:
    """
    Check if an error is retryable for failover.

    Args:
        status_code: HTTP status code
        error_type: Error type string
        settings_snapshot: Current settings

    Returns:
        True if error is retryable
    """
    # Network errors and timeouts are always retryable
    if error_type in ["timeout", "network_error", "connection_error"]:
        return True

    if status_code is None:
        # Unknown error, treat as retryable
        return True

    # Check configured retryable status codes
    retryable_codes = settings_snapshot.get(
        "routing.failover.retryable_status_codes", [429, 500, 502, 503, 504]
    )
    if status_code in retryable_codes:
        return True

    # Check configured non-retryable status codes
    non_retryable_codes = settings_snapshot.get(
        "routing.failover.non_retryable_status_codes", [400, 401, 403, 404, 422]
    )
    if status_code in non_retryable_codes:
        return False

    # Default: 4xx are not retryable, 5xx are retryable
    if 400 <= status_code < 500:
        return False
    if 500 <= status_code < 600:
        return True

    # Unknown status code, treat as retryable
    return True
