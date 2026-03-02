"""Anthropic API ingress routes."""

import json
import logging

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api import routing_headers
from app.api.auth import get_tenant as _get_tenant
from app.cache import get_ttl_for_request, response_cache
from app.models.anthropic import (
    ContentBlock,
    CountTokensRequest,
    CountTokensResponse,
    MessageRequest,
    MessageResponse,
    ModelInfo,
    ModelListResponse,
    Usage,
)
from app.models.canonical import (
    CanonicalMessage,
    CanonicalRequest,
    CanonicalResponse,
    CanonicalToolDefinition,
)
from app.routing.classifier import estimate_tokens
from app.routing.router import execute_stream_with_v02_routing, execute_with_v02_routing
from app.services import AppServices, get_services
from app.telemetry import record_cache_op

logger = logging.getLogger(__name__)

router = APIRouter()
security = HTTPBearer()


async def get_tenant(credentials: HTTPAuthorizationCredentials = Depends(security)):
    return await _get_tenant(credentials)


def anthropic_to_canonical(anthropic_req: MessageRequest) -> CanonicalRequest:
    """Convert Anthropic request to canonical format."""
    messages = []

    for msg in anthropic_req.messages:
        # Extract text content
        content = ""
        if isinstance(msg.content, str):
            content = msg.content
        elif isinstance(msg.content, list):
            # Combine text blocks
            for block in msg.content:
                if hasattr(block, "text") and block.text:
                    content += block.text

        messages.append(CanonicalMessage(role=msg.role, content=content))

    # Convert tools
    tools = None
    if anthropic_req.tools:
        tools = [
            CanonicalToolDefinition(
                name=tool.name, description=tool.description, parameters=tool.input_schema
            )
            for tool in anthropic_req.tools
        ]

    # Extract system message
    system_msg = None
    if anthropic_req.system:
        if isinstance(anthropic_req.system, str):
            system_msg = anthropic_req.system
        elif isinstance(anthropic_req.system, list):
            system_msg = " ".join(
                block.get("text", "")
                for block in anthropic_req.system
                if isinstance(block, dict) and "text" in block
            )

    return CanonicalRequest(
        messages=messages,
        model=anthropic_req.model,
        max_tokens=anthropic_req.max_tokens,
        temperature=anthropic_req.temperature or 1.0,
        top_p=anthropic_req.top_p or 1.0,
        stream=anthropic_req.stream or False,
        tools=tools,
        system=system_msg,
        stop_sequences=anthropic_req.stop_sequences,
        ingress_protocol="anthropic_messages",  # v0.2: Use consistent ingress protocol naming
    )


@router.post("/v1/messages")
async def create_message(
    request: Request,
    tenant: dict = Depends(get_tenant),
    services: AppServices = Depends(get_services),
    anthropic_version: str = Header(None, alias="anthropic-version"),
    anthropic_beta: str = Header(None, alias="anthropic-beta"),
):
    """Anthropic Messages endpoint."""
    try:
        # Parse request body
        body = await request.json()
        anthropic_req = MessageRequest(**body)

        # Convert to canonical format
        canonical_req = anthropic_to_canonical(anthropic_req)
        canonical_req.api_key_id = tenant["id"]

        no_cache = request.headers.get("x-router-no-cache", "").lower() == "true"

        # Handle streaming
        if canonical_req.stream:
            # Check streaming cache
            if not no_cache:
                entry = response_cache.get_entry(canonical_req)
                if entry is not None:
                    record_cache_op("hit")
                    cached = entry.response

                    async def replay_generator():
                        """Replay cached response as Anthropic SSE stream."""
                        message_start = {
                            "type": "message_start",
                            "message": {
                                "id": canonical_req.request_id,
                                "type": "message",
                                "role": "assistant",
                                "content": [],
                                "model": anthropic_req.model,
                                "stop_reason": None,
                                "stop_sequence": None,
                                "usage": {"input_tokens": 0, "output_tokens": 0},
                            },
                        }
                        yield f"event: message_start\ndata: {json.dumps(message_start)}\n\n"
                        content_start = {
                            "type": "content_block_start",
                            "index": 0,
                            "content_block": {"type": "text", "text": ""},
                        }
                        yield f"event: content_block_start\ndata: {json.dumps(content_start)}\n\n"

                        content = cached.content or ""
                        chunk_size = 20
                        for i in range(0, max(len(content), 1), chunk_size):
                            piece = content[i : i + chunk_size]
                            delta_event = {
                                "type": "content_block_delta",
                                "index": 0,
                                "delta": {"type": "text_delta", "text": piece},
                            }
                            yield f"event: content_block_delta\ndata: {json.dumps(delta_event)}\n\n"

                        yield f"event: content_block_stop\ndata: {json.dumps({'type': 'content_block_stop', 'index': 0})}\n\n"
                        message_delta = {
                            "type": "message_delta",
                            "delta": {"stop_reason": cached.finish_reason or "end_turn"},
                            "usage": {
                                "output_tokens": cached.usage.completion_tokens
                                if cached.usage
                                else 0
                            },
                        }
                        yield f"event: message_delta\ndata: {json.dumps(message_delta)}\n\n"
                        yield f"event: message_stop\ndata: {json.dumps({'type': 'message_stop'})}\n\n"

                    replay_headers = {
                        "Cache-Control": "no-cache",
                        "Connection": "keep-alive",
                        "X-Router-Cache": "hit",
                        **routing_headers(cached.routing_metadata),
                    }
                    return StreamingResponse(
                        replay_generator(),
                        media_type="text/event-stream",
                        headers=replay_headers,
                    )

            metadata, chunk_stream = await execute_stream_with_v02_routing(
                canonical_req, config_manager=services.config
            )

            if not no_cache:
                record_cache_op("miss")

            async def stream_generator():
                """Generate SSE stream in Anthropic format and assemble for cache."""
                assembled_parts: list[str] = []
                final_finish_reason = None
                final_usage = None
                try:
                    message_start = {
                        "type": "message_start",
                        "message": {
                            "id": canonical_req.request_id,
                            "type": "message",
                            "role": "assistant",
                            "content": [],
                            "model": anthropic_req.model,
                            "stop_reason": None,
                            "stop_sequence": None,
                            "usage": {"input_tokens": 0, "output_tokens": 0},
                        },
                    }
                    yield f"event: message_start\ndata: {json.dumps(message_start)}\n\n"

                    content_start = {
                        "type": "content_block_start",
                        "index": 0,
                        "content_block": {"type": "text", "text": ""},
                    }
                    yield f"event: content_block_start\ndata: {json.dumps(content_start)}\n\n"

                    async for chunk in chunk_stream:
                        if chunk.delta:
                            assembled_parts.append(chunk.delta)
                            delta_event = {
                                "type": "content_block_delta",
                                "index": 0,
                                "delta": {"type": "text_delta", "text": chunk.delta},
                            }
                            yield f"event: content_block_delta\ndata: {json.dumps(delta_event)}\n\n"

                        if chunk.finish_reason:
                            final_finish_reason = chunk.finish_reason
                        if chunk.usage:
                            final_usage = chunk.usage

                        if chunk.finish_reason or chunk.usage:
                            block_stop = {"type": "content_block_stop", "index": 0}
                            yield f"event: content_block_stop\ndata: {json.dumps(block_stop)}\n\n"

                            message_delta = {
                                "type": "message_delta",
                                "delta": {"stop_reason": chunk.finish_reason or "end_turn"},
                                "usage": {
                                    "output_tokens": chunk.usage.completion_tokens
                                    if chunk.usage
                                    else 0
                                },
                            }
                            yield f"event: message_delta\ndata: {json.dumps(message_delta)}\n\n"

                    message_stop = {"type": "message_stop"}
                    yield f"event: message_stop\ndata: {json.dumps(message_stop)}\n\n"

                    # Cache assembled response
                    if not no_cache and assembled_parts:
                        assembled = CanonicalResponse(
                            request_id=canonical_req.request_id,
                            content="".join(assembled_parts),
                            model=anthropic_req.model,
                            provider_id=metadata.get("provider_id", "unknown"),
                            tier="",
                            finish_reason=final_finish_reason or "end_turn",
                            usage=final_usage,
                            routing_metadata=metadata,
                        )
                        ttl = get_ttl_for_request(
                            canonical_req.model, metadata.get("provider_id", "")
                        )
                        response_cache.put(canonical_req, assembled, ttl=ttl)

                except Exception as e:
                    logger.error(f"Streaming error: {e}", exc_info=True)
                    error_event = {
                        "type": "error",
                        "error": {"type": "api_error", "message": str(e)},
                    }
                    yield f"event: error\ndata: {json.dumps(error_event)}\n\n"

            stream_headers = {
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Router-Cache": "miss",
                **routing_headers(metadata),
            }
            return StreamingResponse(
                stream_generator(),
                media_type="text/event-stream",
                headers=stream_headers,
            )

        # Non-streaming request
        else:
            # Check cache (unless bypass requested)
            if not no_cache:
                cached = response_cache.get(canonical_req)
                if cached:
                    record_cache_op("hit")
                    headers = routing_headers(cached.routing_metadata)
                    headers["X-Router-Cache"] = "hit"
                    anthropic_response = MessageResponse(
                        id=cached.request_id,
                        role="assistant",
                        content=[ContentBlock(type="text", text=cached.content)],
                        model=anthropic_req.model,
                        stop_reason=cached.finish_reason or "end_turn",
                        usage=Usage(
                            input_tokens=cached.usage.prompt_tokens if cached.usage else 0,
                            output_tokens=cached.usage.completion_tokens if cached.usage else 0,
                        ),
                    )
                    return JSONResponse(
                        content=anthropic_response.model_dump(exclude_none=True),
                        headers=headers,
                    )
            else:
                response_cache.record_bypass()
                record_cache_op("bypass")

            response = await execute_with_v02_routing(canonical_req, config_manager=services.config)
            record_cache_op("miss")
            headers = routing_headers(response.routing_metadata)
            headers["X-Router-Cache"] = "miss"

            if response.error:
                return JSONResponse(
                    status_code=500,
                    content={
                        "type": "error",
                        "error": {"type": "api_error", "message": response.error},
                    },
                    headers=headers,
                )

            anthropic_response = MessageResponse(
                id=response.request_id,
                role="assistant",
                content=[ContentBlock(type="text", text=response.content)],
                model=anthropic_req.model,
                stop_reason=response.finish_reason or "end_turn",
                usage=Usage(
                    input_tokens=response.usage.prompt_tokens if response.usage else 0,
                    output_tokens=response.usage.completion_tokens if response.usage else 0,
                ),
            )

            # Store in cache for future hits
            if not response.error:
                ttl = get_ttl_for_request(canonical_req.model, response.provider_id)
                response_cache.put(canonical_req, response, ttl=ttl)

            return JSONResponse(
                content=anthropic_response.model_dump(exclude_none=True),
                headers=headers,
            )

    except Exception as e:
        logger.error(f"Message creation error: {e}", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={"type": "error", "error": {"type": "api_error", "message": str(e)}},
        )


@router.post("/v1/messages/count_tokens")
async def count_tokens(
    request: Request,
    tenant: dict = Depends(get_tenant),
    anthropic_version: str = Header(None, alias="anthropic-version"),
):
    """Count tokens for a message."""
    try:
        # Parse request
        body = await request.json()
        count_req = CountTokensRequest(**body)

        # Estimate tokens (simplified for v0)
        total_chars = 0

        # System message
        if count_req.system:
            if isinstance(count_req.system, str):
                total_chars += len(count_req.system)
            elif isinstance(count_req.system, list):
                total_chars += sum(
                    len(block.get("text", ""))
                    for block in count_req.system
                    if isinstance(block, dict)
                )

        # Messages
        for msg in count_req.messages:
            if isinstance(msg.content, str):
                total_chars += len(msg.content)
            elif isinstance(msg.content, list):
                for block in msg.content:
                    if hasattr(block, "text") and block.text:
                        total_chars += len(block.text)

        # Tools (add rough estimate for tool definitions)
        if count_req.tools:
            total_chars += sum(
                len(tool.name) + len(tool.description) + 100 for tool in count_req.tools
            )

        estimated = estimate_tokens(str(total_chars))

        return CountTokensResponse(input_tokens=estimated)

    except Exception as e:
        logger.error(f"Token counting error: {e}", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={"type": "error", "error": {"type": "api_error", "message": str(e)}},
        )


@router.get("/v1/models")
async def list_models():
    """List available models."""
    models = [
        ModelInfo(
            id="auto",
            display_name="Auto-select (Gateway Routing)",
            created_at="2024-01-01T00:00:00Z",
        ),
        ModelInfo(
            id="claude-3-opus-20240229",
            display_name="Claude 3 Opus",
            created_at="2024-02-29T00:00:00Z",
        ),
        ModelInfo(
            id="claude-3-5-sonnet-20241022",
            display_name="Claude 3.5 Sonnet",
            created_at="2024-10-22T00:00:00Z",
        ),
        ModelInfo(
            id="claude-3-haiku-20240307",
            display_name="Claude 3 Haiku",
            created_at="2024-03-07T00:00:00Z",
        ),
    ]

    return ModelListResponse(data=models, has_more=False)
