"""Anthropic provider adapter."""
import httpx
import json
from typing import AsyncGenerator

from app.providers.base import ProviderAdapter
from app.providers.registry import register_provider, ProviderConfigSchema, ConfigField
from app.models.canonical import (
    CanonicalRequest, CanonicalResponse, CanonicalStreamChunk,
    CanonicalUsage
)
from app.models.anthropic import (
    MessageRequest, Message, ContentBlock, ToolDefinition
)


@register_provider("anthropic")
class AnthropicAdapter(ProviderAdapter):
    """Adapter for Anthropic Messages API."""

    def __init__(self, provider_id: str, model_id: str, api_key: str, base_url: str):
        super().__init__(provider_id, model_id)
        self.api_key = api_key
        self.base_url = base_url.rstrip('/')

    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
        """Return configuration schema for Anthropic provider."""
        return ProviderConfigSchema(
            provider_type="anthropic",
            display_name="Anthropic",
            description="Anthropic Claude models via Messages API",
            auth_method="api_key_header",
            supports_streaming=True,
            supports_tools=True,
            supports_vision=True,
            config_fields=[
                ConfigField(
                    name="api_key",
                    type="password",
                    label="API Key",
                    description="Your Anthropic API key",
                    required=True,
                    placeholder="sk-ant-...",
                    env_var_name="ANTHROPIC_API_KEY",
                    sensitive=True
                ),
                ConfigField(
                    name="base_url",
                    type="url",
                    label="Base URL",
                    description="API base URL (leave default for standard Anthropic API)",
                    required=False,
                    default="https://api.anthropic.com",
                    env_var_name="ANTHROPIC_BASE_URL"
                )
            ]
        )

    def _canonical_to_anthropic(self, request: CanonicalRequest) -> MessageRequest:
        """Convert canonical request to Anthropic format."""
        messages = []

        for msg in request.messages:
            # Anthropic doesn't support system role in messages array
            if msg.role != "system":
                messages.append(Message(
                    role=msg.role,
                    content=msg.content
                ))

        # Convert tools if present
        tools = None
        if request.tools:
            tools = [
                ToolDefinition(
                    name=tool.name,
                    description=tool.description,
                    input_schema=tool.parameters
                )
                for tool in request.tools
            ]

        return MessageRequest(
            model=self.model_id,
            messages=messages,
            max_tokens=request.max_tokens,
            system=request.system,
            temperature=request.temperature,
            top_p=request.top_p,
            stop_sequences=request.stop_sequences,
            stream=request.stream,
            tools=tools
        )

    async def execute(self, request: CanonicalRequest) -> CanonicalResponse:
        """Execute non-streaming Anthropic request."""
        anthropic_request = self._canonical_to_anthropic(request)

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{self.base_url}/v1/messages",
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                    "Content-Type": "application/json"
                },
                json=anthropic_request.model_dump(exclude_none=True)
            )

            if response.status_code != 200:
                error_msg = f"Anthropic API error: {response.status_code} - {response.text}"
                return CanonicalResponse(
                    request_id=request.request_id,
                    content="",
                    model=self.model_id,
                    provider_id=self.provider_id,
                    tier="unknown",
                    error=error_msg
                )

            data = response.json()

            # Extract text content from content blocks
            content = ""
            if data.get("content"):
                for block in data["content"]:
                    if block.get("type") == "text" and block.get("text"):
                        content += block["text"]

            # Extract usage
            usage = None
            if data.get("usage"):
                usage = CanonicalUsage(
                    prompt_tokens=data["usage"]["input_tokens"],
                    completion_tokens=data["usage"]["output_tokens"],
                    total_tokens=data["usage"]["input_tokens"] + data["usage"]["output_tokens"]
                )

            return CanonicalResponse(
                request_id=request.request_id,
                content=content,
                model=self.model_id,
                provider_id=self.provider_id,
                tier="unknown",  # Will be set by router
                finish_reason=data.get("stop_reason"),
                usage=usage
            )

    async def execute_stream(
        self, request: CanonicalRequest
    ) -> AsyncGenerator[CanonicalStreamChunk, None]:
        """Execute streaming Anthropic request."""
        anthropic_request = self._canonical_to_anthropic(request)
        anthropic_request.stream = True

        async with httpx.AsyncClient(timeout=60.0) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/v1/messages",
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                    "Content-Type": "application/json"
                },
                json=anthropic_request.model_dump(exclude_none=True)
            ) as response:
                if response.status_code != 200:
                    error_text = await response.aread()
                    raise Exception(f"Anthropic API error: {response.status_code} - {error_text.decode()}")

                async for line in response.aiter_lines():
                    if not line.strip():
                        continue

                    # Anthropic SSE format: "event: event_type\ndata: {json}"
                    if line.startswith("event:"):
                        event_type = line.split(":", 1)[1].strip()
                        continue

                    if line.startswith("data:"):
                        data_json = line.split(":", 1)[1].strip()

                        try:
                            event_data = json.loads(data_json)

                            # Handle content_block_delta events (text content)
                            if event_data.get("type") == "content_block_delta":
                                delta = event_data.get("delta", {})
                                if delta.get("type") == "text_delta" and delta.get("text"):
                                    yield CanonicalStreamChunk(
                                        request_id=request.request_id,
                                        delta=delta["text"],
                                        finish_reason=None
                                    )

                            # Handle message_delta events (final metadata)
                            elif event_data.get("type") == "message_delta":
                                delta = event_data.get("delta", {})
                                finish_reason = delta.get("stop_reason")

                                # Extract usage if present
                                usage = None
                                if event_data.get("usage"):
                                    usage_data = event_data["usage"]
                                    usage = CanonicalUsage(
                                        prompt_tokens=usage_data.get("input_tokens", 0),
                                        completion_tokens=usage_data.get("output_tokens", 0),
                                        total_tokens=usage_data.get("input_tokens", 0) + usage_data.get("output_tokens", 0)
                                    )

                                if finish_reason or usage:
                                    yield CanonicalStreamChunk(
                                        request_id=request.request_id,
                                        delta="",
                                        finish_reason=finish_reason,
                                        usage=usage
                                    )

                        except json.JSONDecodeError:
                            continue  # Skip invalid JSON
