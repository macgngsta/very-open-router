"""Anthropic API ingress routes."""
import time
import json
import logging
from typing import List

from fastapi import APIRouter, Request, Header, Depends, HTTPException
from fastapi.responses import StreamingResponse, JSONResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from app.models.anthropic import (
    MessageRequest, MessageResponse, Message as AnthropicMessage,
    ContentBlock, Usage, CountTokensRequest, CountTokensResponse,
    ModelInfo, ModelListResponse
)
from app.models.canonical import CanonicalRequest, CanonicalMessage, CanonicalToolDefinition
from app.routing.router import (
    execute_with_fallback, execute_stream_with_fallback,
    execute_with_v02_routing, execute_stream_with_v02_routing
)
from app.routing.classifier import estimate_tokens
from app.api.auth import verify_api_key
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
                if hasattr(block, 'text') and block.text:
                    content += block.text

        messages.append(CanonicalMessage(
            role=msg.role,
            content=content
        ))

    # Convert tools
    tools = None
    if anthropic_req.tools:
        tools = [
            CanonicalToolDefinition(
                name=tool.name,
                description=tool.description,
                parameters=tool.input_schema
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
                block.get("text", "") for block in anthropic_req.system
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
        ingress_protocol="anthropic_messages"  # v0.2: Use consistent ingress protocol naming
    )


@router.post("/v1/messages")
async def create_message(
    request: Request,
    tenant: dict = Depends(get_tenant),
    services: AppServices = Depends(get_services),
    anthropic_version: str = Header(None, alias="anthropic-version"),
    anthropic_beta: str = Header(None, alias="anthropic-beta")
):
    """Anthropic Messages endpoint."""
    try:
        # Parse request body
        body = await request.json()
        anthropic_req = MessageRequest(**body)

        # Convert to canonical format
        canonical_req = anthropic_to_canonical(anthropic_req)
        canonical_req.api_key_id = tenant["id"]

        # Handle streaming
        if canonical_req.stream:
            async def stream_generator():
                """Generate SSE stream in Anthropic format."""
                try:
                    # Send message_start event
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
                            "usage": {"input_tokens": 0, "output_tokens": 0}
                        }
                    }
                    yield f"event: message_start\ndata: {json.dumps(message_start)}\n\n"

                    # Send content_block_start
                    content_start = {
                        "type": "content_block_start",
                        "index": 0,
                        "content_block": {"type": "text", "text": ""}
                    }
                    yield f"event: content_block_start\ndata: {json.dumps(content_start)}\n\n"

                    # Stream content deltas
                    total_output_tokens = 0
                    async for chunk in execute_stream_with_v02_routing(canonical_req, config_manager=services.config):
                        if chunk.delta:
                            delta_event = {
                                "type": "content_block_delta",
                                "index": 0,
                                "delta": {"type": "text_delta", "text": chunk.delta}
                            }
                            yield f"event: content_block_delta\ndata: {json.dumps(delta_event)}\n\n"

                        if chunk.finish_reason or chunk.usage:
                            # Send content_block_stop
                            block_stop = {"type": "content_block_stop", "index": 0}
                            yield f"event: content_block_stop\ndata: {json.dumps(block_stop)}\n\n"

                            # Send message_delta
                            message_delta = {
                                "type": "message_delta",
                                "delta": {"stop_reason": chunk.finish_reason or "end_turn"},
                                "usage": {
                                    "output_tokens": chunk.usage.completion_tokens if chunk.usage else 0
                                }
                            }
                            yield f"event: message_delta\ndata: {json.dumps(message_delta)}\n\n"

                    # Send message_stop
                    message_stop = {"type": "message_stop"}
                    yield f"event: message_stop\ndata: {json.dumps(message_stop)}\n\n"

                except Exception as e:
                    logger.error(f"Streaming error: {e}", exc_info=True)
                    error_event = {
                        "type": "error",
                        "error": {
                            "type": "api_error",
                            "message": str(e)
                        }
                    }
                    yield f"event: error\ndata: {json.dumps(error_event)}\n\n"

            return StreamingResponse(
                stream_generator(),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive"
                }
            )

        # Non-streaming request
        else:
            # v0.2: Use new routing modes (passthrough/failover/smart)
            response = await execute_with_v02_routing(canonical_req, config_manager=services.config)

            # Check for errors
            if response.error:
                return JSONResponse(
                    status_code=500,
                    content={
                        "type": "error",
                        "error": {
                            "type": "api_error",
                            "message": response.error
                        }
                    }
                )

            # Convert to Anthropic format
            anthropic_response = MessageResponse(
                id=response.request_id,
                role="assistant",
                content=[ContentBlock(type="text", text=response.content)],
                model=anthropic_req.model,
                stop_reason=response.finish_reason or "end_turn",
                usage=Usage(
                    input_tokens=response.usage.prompt_tokens if response.usage else 0,
                    output_tokens=response.usage.completion_tokens if response.usage else 0
                )
            )

            return anthropic_response

    except Exception as e:
        logger.error(f"Message creation error: {e}", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={
                "type": "error",
                "error": {
                    "type": "api_error",
                    "message": str(e)
                }
            }
        )


@router.post("/v1/messages/count_tokens")
async def count_tokens(
    request: Request,
    tenant: dict = Depends(get_tenant),
    anthropic_version: str = Header(None, alias="anthropic-version")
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
                    if hasattr(block, 'text') and block.text:
                        total_chars += len(block.text)

        # Tools (add rough estimate for tool definitions)
        if count_req.tools:
            total_chars += sum(
                len(tool.name) + len(tool.description) + 100
                for tool in count_req.tools
            )

        estimated = estimate_tokens(str(total_chars))

        return CountTokensResponse(input_tokens=estimated)

    except Exception as e:
        logger.error(f"Token counting error: {e}", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={
                "type": "error",
                "error": {
                    "type": "api_error",
                    "message": str(e)
                }
            }
        )


@router.get("/v1/models")
async def list_models():
    """List available models."""
    models = [
        ModelInfo(
            id="auto",
            display_name="Auto-select (Gateway Routing)",
            created_at="2024-01-01T00:00:00Z"
        ),
        ModelInfo(
            id="claude-3-opus-20240229",
            display_name="Claude 3 Opus",
            created_at="2024-02-29T00:00:00Z"
        ),
        ModelInfo(
            id="claude-3-5-sonnet-20241022",
            display_name="Claude 3.5 Sonnet",
            created_at="2024-10-22T00:00:00Z"
        ),
        ModelInfo(
            id="claude-3-haiku-20240307",
            display_name="Claude 3 Haiku",
            created_at="2024-03-07T00:00:00Z"
        )
    ]

    return ModelListResponse(
        data=models,
        has_more=False
    )
