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
from app.providers.gemini import GeminiAdapter
from app.config import settings

logger = logging.getLogger(__name__)


def get_config_manager():
    """Get the global config manager instance.

    This function imports the config_manager from app.main to avoid
    circular import issues.
    """
    from app.main import config_manager
    return config_manager


# Model registry is now loaded entirely from database configuration
# No hardcoded fallbacks to prevent "magic strings" in the code


def create_adapter(provider_id: str, model_id: str, provider_config: Optional[Dict[str, Any]] = None) -> ProviderAdapter:
    """
    Create a provider adapter instance.

    Args:
        provider_id: Provider identifier
        model_id: Model identifier
        provider_config: Optional provider configuration from database

    Returns:
        ProviderAdapter instance
    """
    import os

    # Get provider config from config manager if not provided
    if provider_config is None:
        try:
            config = get_config_manager().get_snapshot()
            provider_obj = config.get_provider(provider_id)
            if provider_obj:
                provider_config = provider_obj.model_dump()
        except (RuntimeError, AttributeError):
            logger.warning(f"Could not load config for provider {provider_id}, using defaults")
            provider_config = {}

    # Helper to get API key from environment variable
    def get_api_key(api_key_env: Optional[str], fallback_key: Optional[str] = None) -> Optional[str]:
        """Get API key from environment variable name or fallback."""
        if api_key_env:
            key = os.getenv(api_key_env)
            if key:
                return key
            logger.warning(f"Environment variable {api_key_env} not set")
        return fallback_key

    # Get provider type
    provider_type = provider_config.get('provider_type', provider_id)

    # Check environment-level enable flag
    enabled_map = {
        "openai": settings.openai_enabled,
        "anthropic": settings.anthropic_enabled,
        "bedrock": settings.bedrock_enabled,
        "ollama": settings.ollama_enabled,
        "gemini": settings.gemini_enabled,
        "internal": settings.internal_enabled,
    }

    if not enabled_map.get(provider_type, True):
        raise ValueError(
            f"Provider '{provider_id}' (type: {provider_type}) is disabled via environment variable"
        )

    if provider_type == "openai":
        # Determine fallback API key based on provider_id
        if provider_id == "gemini":
            fallback_key = settings.gemini_api_key
            fallback_base_url = settings.gemini_base_url
            adapter_class = GeminiAdapter
        else:
            fallback_key = settings.openai_api_key
            fallback_base_url = settings.openai_base_url
            adapter_class = OpenAIAdapter

        api_key = get_api_key(
            provider_config.get('api_key_env'),
            fallback_key
        )
        base_url = provider_config.get('base_url') or fallback_base_url

        return adapter_class(
            provider_id=provider_id,
            model_id=model_id,
            api_key=api_key,
            base_url=base_url
        )
    elif provider_type == "anthropic":
        api_key = get_api_key(
            provider_config.get('api_key_env'),
            settings.anthropic_api_key
        )
        base_url = provider_config.get('base_url') or settings.anthropic_base_url

        return AnthropicAdapter(
            provider_id=provider_id,
            model_id=model_id,
            api_key=api_key,
            base_url=base_url
        )
    elif provider_type == "ollama":
        base_url = provider_config.get('base_url') or settings.ollama_base_url

        return OllamaAdapter(
            provider_id=provider_id,
            model_id=model_id,
            base_url=base_url
        )
    elif provider_type == "bedrock":
        # For Bedrock, look for AWS credentials in provider config
        aws_access_key_id = get_api_key(
            provider_config.get('api_key_env', 'AWS_ACCESS_KEY_ID'),
            settings.aws_access_key_id
        )
        aws_secret_key = os.getenv(
            provider_config.get('api_key_env', 'AWS_SECRET_ACCESS_KEY').replace('_ID', '_KEY') if provider_config.get('api_key_env') else 'AWS_SECRET_ACCESS_KEY',
            settings.aws_secret_access_key
        )
        aws_session_token = os.getenv('AWS_SESSION_TOKEN', settings.aws_session_token)
        region = provider_config.get('region') or settings.aws_region

        return BedrockAdapter(
            provider_id=provider_id,
            model_id=model_id,
            aws_region=region,
            aws_access_key_id=aws_access_key_id,
            aws_secret_access_key=aws_secret_key,
            aws_session_token=aws_session_token
        )
    elif provider_type == "internal":
        api_key = get_api_key(
            provider_config.get('api_key_env'),
            settings.internal_api_key
        )
        base_url = provider_config.get('base_url') or settings.internal_base_url

        return InternalAdapter(
            provider_id=provider_id,
            model_id=model_id,
            api_key=api_key,
            base_url=base_url
        )
    else:
        raise ValueError(f"Unknown provider type: {provider_type}")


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
        # Config not loaded yet - this should not happen in normal operation
        logger.error("Config not loaded yet, cannot route request")
        raise Exception("Configuration not available. Please ensure the application has fully started.")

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

    if not model_registry:
        logger.error("No models configured in database. Please add providers and model candidates.")
        raise Exception("No models configured. Please configure providers and models in the admin console.")

    # Check for forced provider override
    if request.forced_provider:
        logger.info(f"Using forced provider: {request.forced_provider}")
        # Pick first model from that provider (simplified for v0)
        models = model_registry.get(request.forced_provider, {})
        if not models:
            raise ValueError(f"No models configured for provider: {request.forced_provider}")
        model_id = list(models.keys())[0]
        tier = models[model_id]["tier"]

        # Get provider config if available
        provider_config_obj = config.get_provider(request.forced_provider) if config else None
        provider_config_dict = provider_config_obj.model_dump() if provider_config_obj else None

        adapter = create_adapter(request.forced_provider, model_id, provider_config_dict)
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

    # Get provider config if available
    provider_config_obj = config.get_provider(best_provider) if config else None
    provider_config_dict = provider_config_obj.model_dump() if provider_config_obj else None

    # Create adapter
    adapter = create_adapter(best_provider, best_model, provider_config_dict)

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
            "error_message": response.error,
            "api_key_id": request.api_key_id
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


async def execute_with_v02_routing(
    request: CanonicalRequest
) -> CanonicalResponse:
    """
    Execute request using v0.2 routing modes (passthrough/failover/smart).

    Args:
        request: Canonical request

    Returns:
        CanonicalResponse
    """
    from app.routing.modes import determine_routing_mode, RoutingMode
    from app.routing.passthrough import route_passthrough
    from app.routing.failover import route_failover
    from app.routing.smart_routing import route_smart
    from app.routing.executor import execute_passthrough, execute_failover, execute_smart
    import json

    started_at = int(time.time() * 1000)

    try:
        # Get config and settings
        config = get_config_manager().get_snapshot()

        # Build settings snapshot from config
        # Config snapshot settings are already in native format (Dict[str, Any])
        settings_snapshot = config.settings if config else {}

        # Determine routing mode
        routing_mode = await determine_routing_mode(request, settings_snapshot)
        logger.info(f"Using routing mode: {routing_mode}")

        # Get health states
        health_states = await get_latest_states()

        # Route and execute based on mode
        execution_result = None
        classification_json = None

        if routing_mode == RoutingMode.PASSTHROUGH:
            # Pass-through mode
            provider_id, model_id, logical_model = await route_passthrough(
                request, settings_snapshot, config
            )
            execution_result = await execute_passthrough(
                provider_id, model_id, request, config, settings_snapshot
            )

        elif routing_mode == RoutingMode.FAILOVER:
            # Failover mode
            logical_model, first_provider, chain = await route_failover(
                request, settings_snapshot, config, health_states
            )
            execution_result = await execute_failover(
                chain, logical_model, request, config, settings_snapshot, health_states
            )

        elif routing_mode == RoutingMode.SMART:
            # Smart routing mode
            logical_model, scored_candidates, classification = await route_smart(
                request, settings_snapshot, config, health_states
            )
            tier = classification.get("tier") if classification else "mid"
            classification_json = json.dumps(classification) if classification else None

            execution_result = await execute_smart(
                scored_candidates, logical_model, tier, request,
                config, settings_snapshot, health_states, classification
            )

        # Get response from result
        response = execution_result.response if execution_result else None

        if not response:
            # All attempts failed
            error_msg = "All routing attempts failed"
            if execution_result and execution_result.attempts:
                last_attempt = execution_result.attempts[-1]
                error_msg = f"All attempts failed. Last error: {last_attempt.error_message}"

            response = CanonicalResponse(
                request_id=request.request_id,
                content="",
                model="unknown",
                provider_id="unknown",
                tier="unknown",
                error=error_msg
            )

        # Set metadata on response
        if execution_result:
            response.provider_id = execution_result.final_provider_id or "unknown"
            if hasattr(response, 'tier') and execution_result.logical_model:
                response.tier = execution_result.logical_model

        # Log request with v0.2 fields
        ended_at = int(time.time() * 1000)
        await write_request_log({
            "request_id": request.request_id,
            "started_at": started_at,
            "ended_at": ended_at,
            "ingress_protocol": request.ingress_protocol,
            "requested_model": request.model,
            "routed_provider_id": execution_result.final_provider_id if execution_result else None,
            "routed_model_id": execution_result.final_model_id if execution_result else None,
            "tier": execution_result.logical_model if execution_result else None,
            "stream": request.stream,
            "prompt_tokens_est": sum(len(msg.content) // 4 for msg in request.messages),
            "completion_tokens_est": len(response.content) // 4 if response.content else 0,
            "provider_prompt_tokens": response.usage.prompt_tokens if response.usage else None,
            "provider_completion_tokens": response.usage.completion_tokens if response.usage else None,
            "status": "error" if response.error else "success",
            "error_type": "provider_error" if response.error else None,
            "error_message": response.error,
            # v0.2 fields
            "routing_mode": routing_mode,
            "logical_model": execution_result.logical_model if execution_result else None,
            "final_provider_id": execution_result.final_provider_id if execution_result else None,
            "final_provider_model_id": execution_result.final_model_id if execution_result else None,
            "attempt_count": execution_result.attempt_count if execution_result else 0,
            "attempts_json": execution_result.attempts_json if execution_result else None,
            "classification_json": classification_json,
            "api_key_id": request.api_key_id
        })

        return response

    except Exception as e:
        logger.error(f"v0.2 routing failed: {e}", exc_info=True)

        # Log failure
        ended_at = int(time.time() * 1000)
        await write_request_log({
            "request_id": request.request_id,
            "started_at": started_at,
            "ended_at": ended_at,
            "ingress_protocol": request.ingress_protocol,
            "requested_model": request.model,
            "status": "error",
            "error_type": "routing_error",
            "error_message": str(e),
            "routing_mode": "unknown",
            "attempt_count": 0
        })

        # Return error response
        return CanonicalResponse(
            request_id=request.request_id,
            content="",
            model="unknown",
            provider_id="unknown",
            tier="unknown",
            error=f"Routing failed: {str(e)}"
        )


async def execute_stream_with_v02_routing(
    request: CanonicalRequest
) -> AsyncGenerator[CanonicalStreamChunk, None]:
    """
    Execute streaming request using v0.2 routing modes (passthrough/failover/smart).

    Args:
        request: Canonical request

    Yields:
        CanonicalStreamChunk
    """
    from app.routing.modes import determine_routing_mode, RoutingMode
    from app.routing.passthrough import route_passthrough
    from app.routing.failover import route_failover
    from app.routing.smart_routing import route_smart
    from app.routing.executor import (
        execute_passthrough_stream, execute_failover_stream, execute_smart_stream
    )
    import json

    started_at = int(time.time() * 1000)

    try:
        # Get config and settings
        config = get_config_manager().get_snapshot()
        settings_snapshot = config.settings if config else {}

        # Determine routing mode
        routing_mode = await determine_routing_mode(request, settings_snapshot)
        logger.info(f"Using streaming routing mode: {routing_mode}")

        # Get health states
        health_states = await get_latest_states()

        # Route based on mode
        stream = None
        execution_result = None
        classification_json = None

        if routing_mode == RoutingMode.PASSTHROUGH:
            provider_id, model_id, logical_model = await route_passthrough(
                request, settings_snapshot, config
            )
            stream, execution_result = await execute_passthrough_stream(
                provider_id, model_id, request, config, settings_snapshot
            )

        elif routing_mode == RoutingMode.FAILOVER:
            logical_model, first_provider, chain = await route_failover(
                request, settings_snapshot, config, health_states
            )
            stream, execution_result = await execute_failover_stream(
                chain, logical_model, request, config, settings_snapshot, health_states
            )

        elif routing_mode == RoutingMode.SMART:
            logical_model, scored_candidates, classification = await route_smart(
                request, settings_snapshot, config, health_states
            )
            tier = classification.get("tier") if classification else "mid"
            classification_json = json.dumps(classification) if classification else None

            stream, execution_result = await execute_smart_stream(
                scored_candidates, logical_model, tier, request,
                config, settings_snapshot, health_states, classification
            )

        if not stream:
            raise Exception("Failed to establish stream connection")

        # Track usage for logging
        total_completion_tokens = 0

        # Yield from stream
        async for chunk in stream:
            if chunk.usage:
                total_completion_tokens = chunk.usage.completion_tokens
            yield chunk

        # Log request with v0.2 fields
        ended_at = int(time.time() * 1000)
        await write_request_log({
            "request_id": request.request_id,
            "started_at": started_at,
            "ended_at": ended_at,
            "ingress_protocol": request.ingress_protocol,
            "requested_model": request.model,
            "routed_provider_id": execution_result.final_provider_id if execution_result else None,
            "routed_model_id": execution_result.final_model_id if execution_result else None,
            "tier": execution_result.logical_model if execution_result else None,
            "stream": True,
            "prompt_tokens_est": sum(len(msg.content) // 4 for msg in request.messages),
            "completion_tokens_est": total_completion_tokens,
            "status": "success",
            # v0.2 fields
            "routing_mode": routing_mode,
            "logical_model": execution_result.logical_model if execution_result else None,
            "final_provider_id": execution_result.final_provider_id if execution_result else None,
            "final_provider_model_id": execution_result.final_model_id if execution_result else None,
            "attempt_count": execution_result.attempt_count if execution_result else 0,
            "attempts_json": execution_result.attempts_json if execution_result else None,
            "classification_json": classification_json,
            "api_key_id": request.api_key_id
        })

    except Exception as e:
        logger.error(f"v0.2 streaming routing failed: {e}", exc_info=True)

        # Log failure
        ended_at = int(time.time() * 1000)
        await write_request_log({
            "request_id": request.request_id,
            "started_at": started_at,
            "ended_at": ended_at,
            "ingress_protocol": request.ingress_protocol,
            "requested_model": request.model,
            "status": "error",
            "error_type": "routing_error",
            "error_message": str(e),
            "routing_mode": "unknown",
            "stream": True,
            "attempt_count": 0
        })
        raise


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
            "status": "success",
            "api_key_id": request.api_key_id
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
