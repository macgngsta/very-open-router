"""Candidate scoring logic for provider selection."""

import logging
from typing import Any, Dict

logger = logging.getLogger(__name__)


# Default scoring weights (will be overridable via config later)
DEFAULT_WEIGHTS = {
    "cost": 0.4,  # Cost per token
    "latency": 0.3,  # Average latency
    "error_rate": 0.2,  # Recent error rate
    "health": 0.1,  # Current health status
}


async def score_candidate(
    provider_id: str,
    model_id: str,
    tier: str,
    health_state: Dict[str, Any],
    provider_stats: Dict[str, Any],
    model_config: Dict[str, Any],
    weights: Dict[str, float] = None,
) -> float:
    """
    Score a provider/model candidate for selection.

    Lower score = better candidate

    Args:
        provider_id: Provider identifier
        model_id: Model identifier
        tier: Requested tier ("low", "mid", "high")
        health_state: Current health check state
        provider_stats: Recent request statistics
        model_config: Model configuration (cost, capabilities)
        weights: Scoring weights (optional, uses defaults if not provided)

    Returns:
        float: Score (lower is better)
    """
    if weights is None:
        weights = DEFAULT_WEIGHTS

    score = 0.0

    # 1. Cost component
    cost_per_1k_tokens = model_config.get("cost_per_1k_tokens", 0.01)
    cost_score = cost_per_1k_tokens * 100  # Normalize to 0-10 range
    score += cost_score * weights["cost"]

    # 2. Latency component — prefer rolling tracker data over point-in-time health check
    from app.latency_tracker import latency_tracker

    tracker_stats = latency_tracker.get_stats(provider_id)

    if tracker_stats.get("p50") is not None:
        latency_score = min(tracker_stats["p50"] / 100, 10)
    elif health_state and health_state.get("latency_ms"):
        latency_ms = health_state["latency_ms"]
        latency_score = min(latency_ms / 100, 10)
    else:
        latency_score = 5

    if tracker_stats.get("avg") is not None:
        latency_score = (latency_score + min(tracker_stats["avg"] / 100, 10)) / 2
    elif provider_stats and provider_stats.get("avg_latency_ms"):
        avg_latency = provider_stats["avg_latency_ms"]
        latency_score = (latency_score + min(avg_latency / 100, 10)) / 2

    score += latency_score * weights["latency"]

    # 3. Error rate component
    error_rate = 0.0
    if provider_stats and provider_stats.get("error_rate") is not None:
        error_rate = provider_stats["error_rate"]

    error_score = error_rate * 10  # 0-1 -> 0-10
    score += error_score * weights["error_rate"]

    # 4. Health component
    health_score = 0.0
    if health_state:
        if not health_state.get("ok"):
            health_score = 10  # Maximum penalty for unhealthy
        else:
            health_score = 0  # Healthy
    else:
        health_score = 5  # Unknown health

    score += health_score * weights["health"]

    logger.debug(
        f"Score for {provider_id}/{model_id}: {score:.2f} "
        f"(cost={cost_score:.2f}, latency={latency_score:.2f}, "
        f"error={error_score:.2f}, health={health_score:.2f})"
    )

    return score


def filter_candidates_by_tier(
    all_candidates: Dict[str, Dict[str, Any]], tier: str
) -> Dict[str, Dict[str, Any]]:
    """
    Filter candidates by requested tier.

    Args:
        all_candidates: Dict of {provider_id: {model_id: model_config}}
        tier: Requested tier ("low", "mid", "high")

    Returns:
        Filtered candidates matching the tier
    """
    filtered = {}

    for provider_id, models in all_candidates.items():
        filtered[provider_id] = {}
        for model_id, config in models.items():
            if config.get("tier") == tier:
                filtered[provider_id][model_id] = config

    # Remove empty providers
    filtered = {k: v for k, v in filtered.items() if v}

    logger.debug(f"Filtered {len(filtered)} providers for tier '{tier}'")
    return filtered


def filter_healthy_candidates(
    candidates: Dict[str, Dict[str, Any]], health_states: Dict[str, Dict[str, Any]]
) -> Dict[str, Dict[str, Any]]:
    """
    Filter candidates to only include healthy providers.

    Args:
        candidates: Dict of {provider_id: {model_id: model_config}}
        health_states: Current health states

    Returns:
        Filtered candidates with healthy providers only
    """
    filtered = {}

    for provider_id, models in candidates.items():
        health = health_states.get(provider_id)

        # Include provider if healthy or health unknown
        if health is None or health.get("ok"):
            filtered[provider_id] = models
        else:
            logger.debug(f"Excluding unhealthy provider: {provider_id}")

    return filtered
