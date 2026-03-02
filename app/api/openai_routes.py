"""OpenAI API ingress routes."""

import json
import logging
import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api import routing_headers
from app.api.auth import get_tenant as _get_tenant
from app.cache import get_ttl_for_request, response_cache
from app.models.canonical import (
    CanonicalMessage,
    CanonicalRequest,
    CanonicalResponse,
    CanonicalToolDefinition,
)
from app.models.openai import (
    ChatCompletionChoice,
    ChatCompletionChunk,
    ChatCompletionChunkChoice,
    ChatCompletionChunkDelta,
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatCompletionUsage,
    ChatMessage,
    Model,
    ModelListResponse,
)
from app.routing.router import execute_stream_with_v02_routing, execute_with_v02_routing
from app.services import AppServices, get_services
from app.telemetry import record_cache_op

logger = logging.getLogger(__name__)

router = APIRouter()
security = HTTPBearer()


async def get_tenant(credentials: HTTPAuthorizationCredentials = Depends(security)):
    return await _get_tenant(credentials)


def openai_to_canonical(openai_req: ChatCompletionRequest) -> CanonicalRequest:
    """Convert OpenAI request to canonical format."""
    messages = []
    system_msg = None

    for msg in openai_req.messages:
        if msg.role == "system":
            system_msg = msg.content
        else:
            messages.append(
                CanonicalMessage(role=msg.role, content=msg.content or "", name=msg.name)
            )

    # Convert tools
    tools = None
    if openai_req.tools:
        tools = [
            CanonicalToolDefinition(
                name=tool.function.name,
                description=tool.function.description or "",
                parameters=tool.function.parameters,
            )
            for tool in openai_req.tools
        ]

    # Parse stop sequences
    stop_sequences = None
    if openai_req.stop:
        stop_sequences = [openai_req.stop] if isinstance(openai_req.stop, str) else openai_req.stop

    return CanonicalRequest(
        messages=messages,
        model=openai_req.model,
        max_tokens=openai_req.max_tokens or 4096,
        temperature=openai_req.temperature or 1.0,
        top_p=openai_req.top_p or 1.0,
        stream=openai_req.stream or False,
        tools=tools,
        system=system_msg,
        stop_sequences=stop_sequences,
        ingress_protocol="openai_chat",  # v0.2: Use consistent ingress protocol naming
    )


@router.post("/v1/chat/completions")
async def chat_completions(
    request: Request,
    tenant: dict = Depends(get_tenant),
    services: AppServices = Depends(get_services),
):
    """OpenAI Chat Completions endpoint."""
    try:
        # Parse request body
        body = await request.json()
        openai_req = ChatCompletionRequest(**body)

        # Convert to canonical format
        canonical_req = openai_to_canonical(openai_req)
        canonical_req.api_key_id = tenant["id"]

        no_cache = request.headers.get("x-router-no-cache", "").lower() == "true"

        # Handle streaming
        if canonical_req.stream:
            # Check streaming cache first
            if not no_cache:
                entry = response_cache.get_entry(canonical_req)
                if entry is not None:
                    record_cache_op("hit")
                    cached = entry.response

                    async def replay_generator():
                        """Replay a cached response as an SSE stream."""
                        content = cached.content or ""
                        chunk_size = 20
                        for i in range(0, max(len(content), 1), chunk_size):
                            piece = content[i : i + chunk_size]
                            openai_chunk = ChatCompletionChunk(
                                id=canonical_req.request_id,
                                created=int(time.time()),
                                model=openai_req.model,
                                choices=[
                                    ChatCompletionChunkChoice(
                                        index=0,
                                        delta=ChatCompletionChunkDelta(content=piece),
                                        finish_reason=None,
                                    )
                                ],
                            )
                            yield f"data: {openai_chunk.model_dump_json(exclude_none=True)}\n\n"
                        final_chunk = ChatCompletionChunk(
                            id=canonical_req.request_id,
                            created=int(time.time()),
                            model=openai_req.model,
                            choices=[
                                ChatCompletionChunkChoice(
                                    index=0,
                                    delta=ChatCompletionChunkDelta(content=None),
                                    finish_reason=cached.finish_reason or "stop",
                                )
                            ],
                        )
                        yield f"data: {final_chunk.model_dump_json(exclude_none=True)}\n\n"
                        yield "data: [DONE]\n\n"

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
                """Generate SSE stream in OpenAI format and assemble for cache."""
                assembled_parts: list[str] = []
                final_finish_reason = None
                final_usage = None
                try:
                    async for chunk in chunk_stream:
                        if chunk.delta:
                            assembled_parts.append(chunk.delta)
                        if chunk.finish_reason:
                            final_finish_reason = chunk.finish_reason
                        if chunk.usage:
                            final_usage = chunk.usage
                        openai_chunk = ChatCompletionChunk(
                            id=canonical_req.request_id,
                            created=int(time.time()),
                            model=openai_req.model,
                            choices=[
                                ChatCompletionChunkChoice(
                                    index=0,
                                    delta=ChatCompletionChunkDelta(
                                        content=chunk.delta if chunk.delta else None
                                    ),
                                    finish_reason=chunk.finish_reason,
                                )
                            ],
                        )
                        yield f"data: {openai_chunk.model_dump_json(exclude_none=True)}\n\n"

                    yield "data: [DONE]\n\n"

                    # Cache the assembled response
                    if not no_cache and assembled_parts:
                        assembled = CanonicalResponse(
                            request_id=canonical_req.request_id,
                            content="".join(assembled_parts),
                            model=openai_req.model,
                            provider_id=metadata.get("provider_id", "unknown"),
                            tier="",
                            finish_reason=final_finish_reason or "stop",
                            usage=final_usage,
                            routing_metadata=metadata,
                        )
                        ttl = get_ttl_for_request(
                            canonical_req.model, metadata.get("provider_id", "")
                        )
                        response_cache.put(canonical_req, assembled, ttl=ttl)

                except Exception as e:
                    logger.error(f"Streaming error: {e}", exc_info=True)
                    error_data = {"error": {"message": str(e), "type": "stream_error"}}
                    yield f"data: {json.dumps(error_data)}\n\n"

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
                    openai_response = ChatCompletionResponse(
                        id=cached.request_id,
                        created=int(time.time()),
                        model=openai_req.model,
                        choices=[
                            ChatCompletionChoice(
                                index=0,
                                message=ChatMessage(role="assistant", content=cached.content),
                                finish_reason=cached.finish_reason,
                            )
                        ],
                        usage=ChatCompletionUsage(
                            prompt_tokens=cached.usage.prompt_tokens if cached.usage else 0,
                            completion_tokens=cached.usage.completion_tokens if cached.usage else 0,
                            total_tokens=cached.usage.total_tokens if cached.usage else 0,
                        )
                        if cached.usage
                        else None,
                    )
                    return JSONResponse(
                        content=openai_response.model_dump(exclude_none=True),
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
                    content={"error": {"message": response.error, "type": "provider_error"}},
                    headers=headers,
                )

            openai_response = ChatCompletionResponse(
                id=response.request_id,
                created=int(time.time()),
                model=openai_req.model,
                choices=[
                    ChatCompletionChoice(
                        index=0,
                        message=ChatMessage(role="assistant", content=response.content),
                        finish_reason=response.finish_reason,
                    )
                ],
                usage=ChatCompletionUsage(
                    prompt_tokens=response.usage.prompt_tokens if response.usage else 0,
                    completion_tokens=response.usage.completion_tokens if response.usage else 0,
                    total_tokens=response.usage.total_tokens if response.usage else 0,
                )
                if response.usage
                else None,
            )

            # Store in cache for future hits
            if not response.error:
                ttl = get_ttl_for_request(canonical_req.model, response.provider_id)
                response_cache.put(canonical_req, response, ttl=ttl)

            return JSONResponse(
                content=openai_response.model_dump(exclude_none=True),
                headers=headers,
            )

    except Exception as e:
        logger.error(f"Chat completion error: {e}", exc_info=True)
        return JSONResponse(
            status_code=500, content={"error": {"message": str(e), "type": "internal_error"}}
        )


@router.get("/v1/models")
async def list_models():
    """List available models."""
    # Return a simplified list of available models
    models = [
        Model(id="auto", created=int(time.time()), owned_by="llm-gateway"),
        Model(id="gpt-4o", created=int(time.time()), owned_by="openai"),
        Model(id="gpt-4o-mini", created=int(time.time()), owned_by="openai"),
        Model(id="gpt-3.5-turbo", created=int(time.time()), owned_by="openai"),
        Model(id="claude-3-opus-20240229", created=int(time.time()), owned_by="anthropic"),
        Model(id="claude-3-5-sonnet-20241022", created=int(time.time()), owned_by="anthropic"),
        Model(id="claude-3-haiku-20240307", created=int(time.time()), owned_by="anthropic"),
    ]

    return ModelListResponse(data=models)
