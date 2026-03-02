"""OpenAI API ingress routes."""

import json
import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api import routing_headers
from app.api.auth import verify_api_key
from app.models.canonical import CanonicalMessage, CanonicalRequest, CanonicalToolDefinition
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

logger = logging.getLogger(__name__)

router = APIRouter()
security = HTTPBearer()


async def get_tenant(credentials: HTTPAuthorizationCredentials = Depends(security)):
    """Validate API key and return tenant info."""
    tenant = await verify_api_key(credentials.credentials)
    if not tenant:
        raise HTTPException(status_code=401, detail="Invalid API key")
    if "error" in tenant:
        raise HTTPException(status_code=403, detail=tenant["error"])
    return tenant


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
        if isinstance(openai_req.stop, str):
            stop_sequences = [openai_req.stop]
        else:
            stop_sequences = openai_req.stop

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

        # Handle streaming
        if canonical_req.stream:
            metadata, chunk_stream = await execute_stream_with_v02_routing(
                canonical_req, config_manager=services.config
            )

            async def stream_generator():
                """Generate SSE stream in OpenAI format."""
                try:
                    async for chunk in chunk_stream:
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

                except Exception as e:
                    logger.error(f"Streaming error: {e}", exc_info=True)
                    error_data = {"error": {"message": str(e), "type": "stream_error"}}
                    yield f"data: {json.dumps(error_data)}\n\n"

            stream_headers = {
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                **routing_headers(metadata),
            }
            return StreamingResponse(
                stream_generator(),
                media_type="text/event-stream",
                headers=stream_headers,
            )

        # Non-streaming request
        else:
            response = await execute_with_v02_routing(canonical_req, config_manager=services.config)
            headers = routing_headers(response.routing_metadata)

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
