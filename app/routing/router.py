"""Main routing engine for LLM Gateway."""
import logging
import time
from typing import Dict, Any, List, Tuple, Optional, AsyncGenerator

from app.models.canonical import CanonicalRequest, CanonicalResponse, CanonicalStreamChunk
from app.routing.classifier import classify_request
from app.routing.scoring import (
    score_candidate, filter_candidates_by_tier, filter_healthy_candidates
)
from app.db import get_latest_states, get_provider_stats, write_request_log
from app.providers.base import ProviderAdapter
from app.providers.openai import OpenAIAdapter
from app.providers.anthropic import AnthropicAdapter
from app.providers.ollama import OllamaAdapter
from app.providers.bedrock import BedrockAdapter
from app.providers.internal import InternalAdapter
from app.config import settings

logger = logging.getLogger(__name__)


def get_config_manager():
    """Get the global config manager instance.

    This function imports the config_manager from app.main to avoid
    circular import issues.
    """
    from app.main import config_manager
    return config_manager


# Model registry (will be loaded from config in Phase 7)
# For now, using hardcoded defaults
MODEL_REGISTRY = {
    "openai": {
        "gpt-4o": {"tier": "high", "cost_per_1k_tokens": 0.005},
        "gpt-4o-mini": {"tier": "mid", "cost_per_1k_tokens": 0.00015},
        "gpt-3.5-turbo": {"tier": "low", "cost_per_1k_tokens": 0.0005},
    },
    "anthropic": {
        "claude-3-opus-20240229": {"tier": "high", "cost_per_1k_tokens": 0.015},
        "claude-3-5-sonnet-20241022": {"tier": "mid", "cost_per_1k_tokens": 0.003},
        "claude-3-haiku-20240307": {"tier": "low", "cost_per_1k_tokens": 0.00025},
    },
    "ollama": {
        "llama3.2:3b": {"tier": "low", "cost_per_1k_tokens": 0.0},
        "llama3.1:8b": {"tier": "mid", "cost_per_1k_tokens": 0.0},
    },
}


def create_adapter(provider_id: str, model_id: str) -> ProviderAdapter:
    """
    Create a provider adapter instance.

    Args:
        provider_id: Provider identifier
        model_id: Model identifier

    Returns:
        ProviderAdapter instance
    """
    if provider_id == "openai":
        return OpenAIAdapter(
            provider_id=provider_id,
            model_id=model_id,
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url
        )
    elif provider_id == "anthropic":
        return AnthropicAdapter(
            provider_id=provider_id,
            model_id=model_id,
            api_key=settings.anthropic_api_key,
            base_url=settings.anthropic_base_url
        )
    elif provider_id == "ollama":
        return OllamaAdapter(
            provider_id=provider_id,
            model_id=model_id,
            base_url=settings.ollama_base_url
        )
    elif provider_id == "bedrock":
        return BedrockAdapter(
            provider_id=provider_id,
            model_id=model_id,
            aws_region=settings.aws_region,
            aws_access_key_id=settings.aws_access_key_id,
            aws_secret_access_key=settings.aws_secret_access_key
        )
    elif provider_id == "internal":
        return InternalAdapter(
            provider_id=provider_id,
            model_id=model_id,
            api_key=settings.internal_api_key,
            base_url=settings.internal_base_url
        )
    else:
        raise ValueError(f"Unknown provider: {provider_id}")


async def route_request(
    request: CanonicalRequest
) -> Tuple[ProviderAdapter, str, str]:
    """
    Route a request to the optimal provider.

    Returns:
        Tuple of (adapter, provider_id, tier)
    """
    # Get current config snapshot
    try:
        config = get_config_manager().get_snapshot()
    except RuntimeError:
        # Fallback to hardcoded MODEL_REGISTRY if config not loaded yet
        logger.warning("Config not loaded, using hardcoded MODEL_REGISTRY")
        config = None
        model_registry = MODEL_REGISTRY
    else:
        # Build model_registry from config in the old format for compatibility
        # Format: {provider_id: {model_id: {tier, cost_per_1k_tokens}}}
        model_registry = {}
        for logical_model, providers in config.model_registry.items():
            for provider_id, model_config in providers.items():
                if provider_id not in model_registry:
                    model_registry[provider_id] = {}
                model_registry[provider_id][model_config.provider_model_id] = {
                    "tier": model_config.tier,
                    "cost_per_1k_tokens": model_config.cost_per_1k_prompt_tokens or 0.0
                }

    # Check for forced provider override
    if request.forced_provider:
        logger.info(f"Using forced provider: {request.forced_provider}")
        # Pick first model from that provider (simplified for v0)
        models = model_registry.get(request.forced_provider, {})
        if not models:
            raise ValueError(f"No models configured for provider: {request.forced_provider}")
        model_id = list(models.keys())[0]
        tier = models[model_id]["tier"]
        adapter = create_adapter(request.forced_provider, model_id)
        return adapter, request.forced_provider, tier

    # Check for forced tier override
    if request.forced_tier:
        tier = request.forced_tier
        logger.info(f"Using forced tier: {tier}")
    else:
        # Classify request to determine tier
        tier, confidence = await classify_request(request)
        logger.info(f"Classified request as tier '{tier}' with confidence {confidence:.2f}")

    # Get health states
    health_states = await get_latest_states()

    # Filter candidates by tier
    tier_candidates = filter_candidates_by_tier(model_registry, tier)

    if not tier_candidates:
        logger.warning(f"No candidates for tier '{tier}', falling back to 'mid'")
        tier = "mid"
        tier_candidates = filter_candidates_by_tier(model_registry, tier)

    # Filter by health
    healthy_candidates = filter_healthy_candidates(tier_candidates, health_states)

    # If no healthy candidates, use all tier candidates (allow unhealthy as fallback)
    if not healthy_candidates:
        logger.warning("No healthy candidates, using all tier candidates")
        healthy_candidates = tier_candidates

    # Score all candidates
    scored_candidates = []

    for provider_id, models in healthy_candidates.items():
        for model_id, model_config in models.items():
            # Get provider stats
            provider_stats = await get_provider_stats(provider_id, window_minutes=60)

            # Get health state
            health_state = health_states.get(provider_id)

            # Calculate score
            score = await score_candidate(
                provider_id=provider_id,
                model_id=model_id,
                tier=tier,
                health_state=health_state,
                provider_stats=provider_stats,
                model_config=model_config
            )

            scored_candidates.append((score, provider_id, model_id))

    # Sort by score (lower is better)
    scored_candidates.sort(key=lambda x: x[0])

    if not scored_candidates:
        raise Exception("No candidates available for routing")

    # Select best candidate
    best_score, best_provider, best_model = scored_candidates[0]
    logger.info(f"Selected {best_provider}/{best_model} (score: {best_score:.2f})")

    # Create adapter
    adapter = create_adapter(best_provider, best_model)

    return adapter, best_provider, tier


async def execute_with_fallback(
    request: CanonicalRequest
) -> CanonicalResponse:
    """
    Execute request with automatic fallback on failure.

    Args:
        request: Canonical request

    Returns:
        CanonicalResponse
    """
    started_at = int(time.time() * 1000)

    try:
        # Route the request
        adapter, provider_id, tier = await route_request(request)

        # Execute
        response = await adapter.execute(request)

        # Set tier in response
        response.tier = tier
        response.provider_id = provider_id

        # Log request
        ended_at = int(time.time() * 1000)
        await write_request_log({
            "request_id": request.request_id,
            "started_at": started_at,
            "ended_at": ended_at,
            "ingress_protocol": request.ingress_protocol,
            "requested_model": request.model,
            "routed_provider_id": provider_id,
            "routed_model_id": adapter.model_id,
            "tier": tier,
            "stream": request.stream,
            "prompt_tokens_est": sum(len(msg.content) // 4 for msg in request.messages),
            "completion_tokens_est": len(response.content) // 4 if response.content else 0,
            "provider_prompt_tokens": response.usage.prompt_tokens if response.usage else None,
            "provider_completion_tokens": response.usage.completion_tokens if response.usage else None,
            "status": "error" if response.error else "success",
            "error_type": "provider_error" if response.error else None,
            "error_message": response.error
        })

        return response

    except Exception as e:
        logger.error(f"Request failed: {e}", exc_info=True)

        # Log failure
        ended_at = int(time.time() * 1000)
        await write_request_log({
            "request_id": request.request_id,
            "started_at": started_at,
            "ended_at": ended_at,
            "ingress_protocol": request.ingress_protocol,
            "requested_model": request.model,
            "routed_provider_id": None,
            "routed_model_id": None,
            "tier": None,
            "stream": request.stream,
            "status": "error",
            "error_type": "routing_error",
            "error_message": str(e)
        })

        # Return error response
        return CanonicalResponse(
            request_id=request.request_id,
            content="",
            model="unknown",
            provider_id="unknown",
            tier="unknown",
            error=f"Request failed: {str(e)}"
        )


async def execute_stream_with_fallback(
    request: CanonicalRequest
) -> AsyncGenerator[CanonicalStreamChunk, None]:
    """
    Execute streaming request with automatic fallback on failure.

    Args:
        request: Canonical request

    Yields:
        CanonicalStreamChunk
    """
    started_at = int(time.time() * 1000)

    try:
        # Route the request
        adapter, provider_id, tier = await route_request(request)

        # Execute streaming
        async for chunk in adapter.execute_stream(request):
            yield chunk

        # Log successful request
        ended_at = int(time.time() * 1000)
        await write_request_log({
            "request_id": request.request_id,
            "started_at": started_at,
            "ended_at": ended_at,
            "ingress_protocol": request.ingress_protocol,
            "requested_model": request.model,
            "routed_provider_id": provider_id,
            "routed_model_id": adapter.model_id,
            "tier": tier,
            "stream": True,
            "status": "success"
        })

    except Exception as e:
        logger.error(f"Streaming request failed: {e}", exc_info=True)

        # Log failure
        ended_at = int(time.time() * 1000)
        await write_request_log({
            "request_id": request.request_id,
            "started_at": started_at,
            "ended_at": ended_at,
            "ingress_protocol": request.ingress_protocol,
            "requested_model": request.model,
            "status": "error",
            "error_type": "streaming_error",
            "error_message": str(e),
            "stream": True
        })

        raise
