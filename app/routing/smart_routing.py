"""Smart routing mode implementation (extracted from v0.1 router)."""

import logging
from typing import Any

from app.models.canonical import CanonicalRequest
from app.routing.classifier import classify_request
from app.routing.failover import determine_logical_model

logger = logging.getLogger(__name__)


async def route_smart(
    request: CanonicalRequest,
    settings_snapshot: dict[str, Any],
    config_snapshot: Any,
    health_states: dict[str, Any],
) -> tuple[str, list[tuple[str, str, float]], dict[str, Any] | None]:
    """
    Route request using smart routing mode.

    Smart routing:
    1. Determine logical model
    2. Run classifier (if enabled) to get tier
    3. Score candidates by tier + metrics
    4. Return ordered list for executor

    Args:
        request: Canonical request
        settings_snapshot: Current settings
        config_snapshot: Config manager snapshot
        health_states: Provider health states

    Returns:
        Tuple of (logical_model, scored_candidates, classification)
        where scored_candidates is List[(provider_id, model_id, score)]
        and classification is optional dict with tier/confidence info

    Raises:
        ValueError: If no candidates available
    """
    # Determine logical model
    logical_model = await determine_logical_model(request, settings_snapshot, config_snapshot)

    # Run classifier if enabled and logical model is "auto"
    # If user explicitly requests a tier (low/mid/high), skip classifier
    classifier_enabled = settings_snapshot.get("routing.smart.classifier_enabled", True)
    classification = None
    tier = None
    use_tier_filter = True

    # Map logical model directly to tier if it's an explicit tier request
    tier_logical_models = {
        "fast": "low",
        "balanced": "mid",
        "powerful": "high",
        "frontier": "ultra",
        "low": "low",
        "mid": "mid",
        "high": "high",
        "ultra": "ultra",
    }
    if logical_model in tier_logical_models:
        tier = tier_logical_models[logical_model]
        use_tier_filter = False  # Don't filter by tier when user explicitly requests a tier
        classification = {
            "tier": tier,
            "confidence": 1.0,
            "used_classifier": False,
            "explicit_tier": True,
        }
        logger.info(f"Explicit tier request: {tier}")
    elif classifier_enabled:
        try:
            tier, confidence = await classify_request(request)
            classification = {"tier": tier, "confidence": confidence, "used_classifier": True}
            logger.info(f"Classifier result: tier={tier}, confidence={confidence:.2f}")
        except Exception as e:
            logger.warning(f"Classifier failed: {e}")
            tier = settings_snapshot.get("routing.smart.fallback_tier_when_classifier_down", "mid")
            classification = {
                "tier": tier,
                "confidence": 0.0,
                "used_classifier": False,
                "fallback_reason": str(e),
            }
            logger.info(f"Using fallback tier: {tier}")
    else:
        tier = settings_snapshot.get("routing.smart.fallback_tier_when_classifier_down", "mid")
        classification = {
            "tier": tier,
            "confidence": 0.0,
            "used_classifier": False,
            "fallback_reason": "classifier_disabled",
        }
        logger.info(f"Classifier disabled, using tier: {tier}")

    # Get candidates for this logical model
    if not config_snapshot:
        raise ValueError("No config snapshot available")

    candidates_list = config_snapshot.model_registry.get(logical_model, [])
    # Normalise: registry may be a list (real ConfigManager) or dict (test mock)
    if isinstance(candidates_list, dict):
        candidates_list = list(candidates_list.values())
    if not candidates_list:
        raise ValueError(f"No candidates for logical model '{logical_model}'")

    # Filter and score candidates
    scored_candidates = []
    weights = settings_snapshot.get(
        "routing.smart.weights", {"cost": 0.5, "latency": 0.3, "error": 0.2}
    )

    for model_config in candidates_list:
        if not model_config.enabled:
            continue

        provider_id = model_config.provider_id
        provider_obj = config_snapshot.get_provider(provider_id)
        if not provider_obj or not provider_obj.enabled:
            continue

        if use_tier_filter and model_config.tier != tier:
            continue

        cost = model_config.cost_per_1k_prompt_tokens or 0.0
        score = weights.get("cost", 0.5) * cost

        health = health_states.get(provider_id, {})
        if not health.get("ok"):
            score += 10

        scored_candidates.append((provider_id, model_config.provider_model_id, score))

    # Try tier fallback if no candidates (only when using tier filter)
    if not scored_candidates and use_tier_filter:
        tier_fallback_order = settings_snapshot.get(
            "routing.smart.tier_fallback_order", ["local", "mid", "premium"]
        )
        current_tier_idx = tier_fallback_order.index(tier) if tier in tier_fallback_order else -1

        for fallback_tier in tier_fallback_order[current_tier_idx + 1 :]:
            logger.info(f"No candidates in tier '{tier}', trying '{fallback_tier}'")
            for model_config in candidates_list:
                if not model_config.enabled:
                    continue
                provider_id = model_config.provider_id
                provider_obj = config_snapshot.get_provider(provider_id)
                if not provider_obj or not provider_obj.enabled:
                    continue
                if model_config.tier != fallback_tier:
                    continue

                cost = model_config.cost_per_1k_prompt_tokens or 0.0
                score = weights.get("cost", 0.5) * cost

                health = health_states.get(provider_id, {})
                if not health.get("ok"):
                    score += 10

                scored_candidates.append((provider_id, model_config.provider_model_id, score))

            if scored_candidates:
                tier = fallback_tier
                if classification:
                    classification["actual_tier_used"] = tier
                break

    if not scored_candidates:
        raise ValueError(
            f"No candidates available for logical model '{logical_model}' (tier: {tier})"
        )

    # Sort by score (lower is better)
    scored_candidates.sort(key=lambda x: x[2])

    logger.info(
        f"Smart routing: logical_model={logical_model}, tier={tier}, candidates={len(scored_candidates)}"
    )

    return logical_model, scored_candidates, classification
