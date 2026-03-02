"""Main routing engine for LLM Gateway.

This module provides the main public API for routing requests through the gateway.
The actual routing logic is decomposed into separate modules:
- modes.py: Routing mode determination (passthrough/failover/smart)
- passthrough.py: Pass-through routing logic
- failover.py: Failover/priority-based routing
- smart_routing.py: Smart routing with classification
- executor.py: Execution engine with retry and attempt tracking
- classifier.py: Request complexity classification
- scoring.py: Candidate scoring algorithms
"""

import asyncio
import logging
import time
from collections.abc import AsyncGenerator
from typing import Any

from app.db import get_latest_states, get_request_log_queue
from app.models.canonical import CanonicalRequest, CanonicalResponse, CanonicalStreamChunk
from app.providers.base import ProviderAdapter
from app.providers.factory import create_adapter as factory_create_adapter

logger = logging.getLogger(__name__)


def _build_routing_metadata(
    request_id: str,
    routing_mode: str,
    execution_result=None,
    started_at: int = 0,
) -> dict:
    """Build routing metadata dict for response headers."""
    ended_at = int(time.time() * 1000)
    meta = {
        "request_id": request_id,
        "routing_mode": str(routing_mode),
        "provider_id": execution_result.final_provider_id if execution_result else "unknown",
        "model_id": execution_result.final_model_id if execution_result else "unknown",
        "attempt_count": execution_result.attempt_count if execution_result else 0,
        "latency_ms": ended_at - started_at if started_at else 0,
    }
    if execution_result and execution_result.logical_model:
        meta["logical_model"] = execution_result.logical_model
    return meta


# Model registry is now loaded entirely from database configuration
# No hardcoded fallbacks to prevent "magic strings" in the code


async def create_adapter(
    provider_id: str,
    model_id: str,
    provider_config: dict[str, Any] | None = None,
    config_manager=None,
) -> ProviderAdapter:
    """
    Create a provider adapter instance.

    Now delegates to factory which uses the provider registry.
    Maintains exact same signature for backward compatibility.

    Args:
        provider_id: Provider identifier
        model_id: Model identifier
        provider_config: Optional provider configuration from database
        config_manager: Optional ConfigManager instance (for DI)

    Returns:
        ProviderAdapter instance
    """
    # Get provider config from config manager if not provided
    if provider_config is None and config_manager is not None:
        try:
            config = config_manager.get_snapshot()
            provider_obj = config.get_provider(provider_id)
            if provider_obj:
                provider_config = provider_obj.model_dump()
        except (RuntimeError, AttributeError):
            logger.warning(f"Could not load config for provider {provider_id}, using defaults")
            provider_config = {}

    # Delegate to factory
    return await factory_create_adapter(provider_id, model_id, provider_config)


async def execute_with_v02_routing(
    request: CanonicalRequest, config_manager=None
) -> CanonicalResponse:
    """
    Execute request using v0.2 routing modes (passthrough/failover/smart).

    This is the main entry point for non-streaming requests. It:
    1. Determines the routing mode based on configuration
    2. Routes the request using the appropriate strategy
    3. Executes the request with retry/fallback logic
    4. Logs the request and result

    Args:
        request: Canonical request
        config_manager: Optional ConfigManager instance (for DI)

    Returns:
        CanonicalResponse
    """
    import json

    from app.routing.executor import execute_failover, execute_passthrough, execute_smart
    from app.routing.failover import route_failover
    from app.routing.modes import RoutingMode, determine_routing_mode
    from app.routing.passthrough import route_passthrough
    from app.routing.smart_routing import route_smart
    from app.telemetry import (
        finish_routing_span,
        record_error,
        record_request,
        start_routing_span,
    )

    started_at = int(time.time() * 1000)

    # config_manager is now required (no fallback)
    if config_manager is None:
        raise RuntimeError("config_manager is required but was not provided")

    span, token = start_routing_span(
        request.request_id, "pending", request.model, request.ingress_protocol
    )

    try:
        # Get config and settings
        config = config_manager.get_snapshot()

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
            logical_model, _first_provider, chain = await route_failover(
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
                scored_candidates,
                logical_model,
                tier,
                request,
                config,
                settings_snapshot,
                health_states,
                classification,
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
                error=error_msg,
            )

        # Set metadata on response
        if execution_result:
            response.provider_id = execution_result.final_provider_id or "unknown"
            if hasattr(response, "tier") and execution_result.logical_model:
                response.tier = execution_result.logical_model

        response.routing_metadata = _build_routing_metadata(
            request.request_id, routing_mode, execution_result, started_at
        )

        # Telemetry: close span + record Prometheus metrics
        ended_at_ms = int(time.time() * 1000)
        duration_s = (ended_at_ms - started_at) / 1000.0
        status_str = "error" if response.error else "success"
        finish_routing_span(
            span,
            token,
            provider_id=execution_result.final_provider_id if execution_result else "",
            model_id=execution_result.final_model_id if execution_result else "",
            attempt_count=execution_result.attempt_count if execution_result else 0,
            latency_ms=ended_at_ms - started_at,
            status=status_str,
            error=response.error,
        )
        record_request(
            ingress=request.ingress_protocol,
            routing_mode=str(routing_mode),
            provider=execution_result.final_provider_id if execution_result else "unknown",
            model=execution_result.final_model_id if execution_result else "unknown",
            status=status_str,
            duration_s=duration_s,
        )
        if response.error:
            record_error(
                ingress=request.ingress_protocol,
                provider=execution_result.final_provider_id if execution_result else "unknown",
                error_type="provider_error",
            )

        # Log request with v0.2 fields
        ended_at = int(time.time() * 1000)
        get_request_log_queue().enqueue(
            {
                "request_id": request.request_id,
                "started_at": started_at,
                "ended_at": ended_at,
                "ingress_protocol": request.ingress_protocol,
                "requested_model": request.model,
                "routed_provider_id": execution_result.final_provider_id
                if execution_result
                else None,
                "routed_model_id": execution_result.final_model_id if execution_result else None,
                "tier": execution_result.logical_model if execution_result else None,
                "stream": request.stream,
                "prompt_tokens_est": sum(len(msg.content) // 4 for msg in request.messages),
                "completion_tokens_est": len(response.content) // 4 if response.content else 0,
                "provider_prompt_tokens": response.usage.prompt_tokens if response.usage else None,
                "provider_completion_tokens": response.usage.completion_tokens
                if response.usage
                else None,
                "status": "error" if response.error else "success",
                "error_type": "provider_error" if response.error else None,
                "error_message": response.error,
                # v0.2 fields
                "routing_mode": routing_mode,
                "logical_model": execution_result.logical_model if execution_result else None,
                "final_provider_id": execution_result.final_provider_id
                if execution_result
                else None,
                "final_provider_model_id": execution_result.final_model_id
                if execution_result
                else None,
                "attempt_count": execution_result.attempt_count if execution_result else 0,
                "attempts_json": execution_result.attempts_json if execution_result else None,
                "classification_json": classification_json,
                "api_key_id": request.api_key_id,
            }
        )

        # Shadow mode: check for active experiments and fire background task
        if not response.error:
            try:
                from app.shadow import get_active_experiments, match_experiment, run_shadow

                experiments = await get_active_experiments()
                if experiments:
                    matched = match_experiment(experiments, request)
                    if matched:
                        primary_latency = ended_at_ms - started_at
                        asyncio.create_task(
                            run_shadow(
                                matched,
                                request,
                                response,
                                primary_latency,
                                config,
                                settings_snapshot,
                            )
                        )
            except Exception as e:
                logger.debug(f"Shadow mode check failed (non-fatal): {e}")

        return response

    except Exception as e:
        logger.error(f"v0.2 routing failed: {e}", exc_info=True)

        # Telemetry: error span
        ended_at = int(time.time() * 1000)
        finish_routing_span(
            span, token, status="error", error=str(e), latency_ms=ended_at - started_at
        )
        record_error(
            ingress=request.ingress_protocol, provider="unknown", error_type="routing_error"
        )

        # Log failure
        get_request_log_queue().enqueue(
            {
                "request_id": request.request_id,
                "started_at": started_at,
                "ended_at": ended_at,
                "ingress_protocol": request.ingress_protocol,
                "requested_model": request.model,
                "status": "error",
                "error_type": "routing_error",
                "error_message": str(e),
                "routing_mode": "unknown",
                "attempt_count": 0,
            }
        )

        # Return error response
        return CanonicalResponse(
            request_id=request.request_id,
            content="",
            model="unknown",
            provider_id="unknown",
            tier="unknown",
            error=f"Routing failed: {e!s}",
        )


async def execute_stream_with_v02_routing(
    request: CanonicalRequest, config_manager=None
) -> tuple[dict, AsyncGenerator[CanonicalStreamChunk, None]]:
    """
    Execute streaming request using v0.2 routing modes.

    Returns routing metadata and a stream generator as a tuple so that
    callers can set response headers before iteration begins.

    Args:
        request: Canonical request
        config_manager: Optional ConfigManager instance (for DI)

    Returns:
        Tuple of (routing_metadata dict, async generator of CanonicalStreamChunk)
    """
    import json

    from app.routing.executor import (
        execute_failover_stream,
        execute_passthrough_stream,
        execute_smart_stream,
    )
    from app.routing.failover import route_failover
    from app.routing.modes import RoutingMode, determine_routing_mode
    from app.routing.passthrough import route_passthrough
    from app.routing.smart_routing import route_smart

    started_at = int(time.time() * 1000)

    if config_manager is None:
        raise RuntimeError("config_manager is required but was not provided")

    # Get config and settings
    config = config_manager.get_snapshot()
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
        logical_model, _first_provider, chain = await route_failover(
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
            scored_candidates,
            logical_model,
            tier,
            request,
            config,
            settings_snapshot,
            health_states,
            classification,
        )

    if not stream:
        raise Exception("Failed to establish stream connection")

    metadata = _build_routing_metadata(
        request.request_id, routing_mode, execution_result, started_at
    )

    async def _logged_stream():
        """Wrap the stream to log after completion."""
        total_completion_tokens = 0
        try:
            async for chunk in stream:
                if chunk.usage:
                    total_completion_tokens = chunk.usage.completion_tokens
                yield chunk
        finally:
            ended_at = int(time.time() * 1000)
            get_request_log_queue().enqueue(
                {
                    "request_id": request.request_id,
                    "started_at": started_at,
                    "ended_at": ended_at,
                    "ingress_protocol": request.ingress_protocol,
                    "requested_model": request.model,
                    "routed_provider_id": execution_result.final_provider_id
                    if execution_result
                    else None,
                    "routed_model_id": execution_result.final_model_id
                    if execution_result
                    else None,
                    "tier": execution_result.logical_model if execution_result else None,
                    "stream": True,
                    "prompt_tokens_est": sum(len(msg.content) // 4 for msg in request.messages),
                    "completion_tokens_est": total_completion_tokens,
                    "status": "success",
                    "routing_mode": routing_mode,
                    "logical_model": execution_result.logical_model if execution_result else None,
                    "final_provider_id": execution_result.final_provider_id
                    if execution_result
                    else None,
                    "final_provider_model_id": execution_result.final_model_id
                    if execution_result
                    else None,
                    "attempt_count": execution_result.attempt_count if execution_result else 0,
                    "attempts_json": execution_result.attempts_json if execution_result else None,
                    "classification_json": classification_json,
                    "api_key_id": request.api_key_id,
                }
            )

    return metadata, _logged_stream()
