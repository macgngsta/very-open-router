"""OpenAI provider adapter."""
import httpx
import json
import time
from typing import AsyncGenerator

from app.providers.base import ProviderAdapter
from app.providers.registry import register_provider, ProviderConfigSchema, ConfigField
from app.models.canonical import (
    CanonicalRequest, CanonicalResponse, CanonicalStreamChunk,
    CanonicalMessage, CanonicalUsage
)
from app.models.openai import (
    ChatCompletionRequest, ChatMessage, ToolDefinition, FunctionDefinition
)


@register_provider("openai")
class OpenAIAdapter(ProviderAdapter):
    """Adapter for OpenAI Chat Completions API."""

    def __init__(self, provider_id: str, model_id: str, api_key: str, base_url: str):
        super().__init__(provider_id, model_id)
        self.api_key = api_key
        self.base_url = base_url.rstrip('/')

    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
        """Return configuration schema for OpenAI provider."""
        return ProviderConfigSchema(
            provider_type="openai",
            display_name="OpenAI",
            description="OpenAI GPT models via official API",
            auth_method="bearer",
            supports_streaming=True,
            supports_tools=True,
            supports_vision=True,
            config_fields=[
                ConfigField(
                    name="api_key",
                    type="password",
                    label="API Key",
                    description="Your OpenAI API key",
                    required=True,
                    placeholder="sk-...",
                    env_var_name="OPENAI_API_KEY",
                    sensitive=True
                ),
                ConfigField(
                    name="base_url",
                    type="url",
                    label="Base URL",
                    description="API base URL (leave default for standard OpenAI API)",
                    required=False,
                    default="https://api.openai.com/v1",
                    env_var_name="OPENAI_BASE_URL"
                )
            ]
        )

    def _canonical_to_openai(self, request: CanonicalRequest) -> ChatCompletionRequest:
        """Convert canonical request to OpenAI format."""
        messages = []

        # Add system message if present
        if request.system:
            messages.append(ChatMessage(role="system", content=request.system))

        # Add conversation messages
        for msg in request.messages:
            messages.append(ChatMessage(role=msg.role, content=msg.content, name=msg.name))

        # Convert tools if present
        tools = None
        if request.tools:
            tools = [
                ToolDefinition(
                    type="function",
                    function=FunctionDefinition(
                        name=tool.name,
                        description=tool.description,
                        parameters=tool.parameters
                    )
                )
                for tool in request.tools
            ]

        return ChatCompletionRequest(
            model=self.model_id,
            messages=messages,
            temperature=request.temperature,
            top_p=request.top_p,
            stream=request.stream,
            stop=request.stop_sequences,
            max_tokens=request.max_tokens,
            tools=tools
        )

    async def execute(self, request: CanonicalRequest) -> CanonicalResponse:
        """Execute non-streaming OpenAI request."""
        openai_request = self._canonical_to_openai(request)

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                },
                json=openai_request.model_dump(exclude_none=True)
            )

            if response.status_code != 200:
                error_msg = f"OpenAI API error: {response.status_code} - {response.text}"
                return CanonicalResponse(
                    request_id=request.request_id,
                    content="",
                    model=self.model_id,
                    provider_id=self.provider_id,
                    tier="unknown",
                    error=error_msg
                )

            data = response.json()

            # Extract content from first choice
            content = ""
            finish_reason = None
            if data.get("choices") and len(data["choices"]) > 0:
                choice = data["choices"][0]
                if choice.get("message") and choice["message"].get("content"):
                    content = choice["message"]["content"]
                finish_reason = choice.get("finish_reason")

            # Extract usage
            usage = None
            if data.get("usage"):
                usage = CanonicalUsage(
                    prompt_tokens=data["usage"]["prompt_tokens"],
                    completion_tokens=data["usage"]["completion_tokens"],
                    total_tokens=data["usage"]["total_tokens"]
                )

            return CanonicalResponse(
                request_id=request.request_id,
                content=content,
                model=self.model_id,
                provider_id=self.provider_id,
                tier="unknown",  # Will be set by router
                finish_reason=finish_reason,
                usage=usage
            )

    async def execute_stream(
        self, request: CanonicalRequest
    ) -> AsyncGenerator[CanonicalStreamChunk, None]:
        """Execute streaming OpenAI request."""
        openai_request = self._canonical_to_openai(request)
        openai_request.stream = True

        async with httpx.AsyncClient(timeout=60.0) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                },
                json=openai_request.model_dump(exclude_none=True)
            ) as response:
                if response.status_code != 200:
                    error_text = await response.aread()
                    raise Exception(f"OpenAI API error: {response.status_code} - {error_text.decode()}")

                async for line in response.aiter_lines():
                    if not line.strip():
                        continue

                    if line.startswith("data: "):
                        line = line[6:]  # Remove "data: " prefix

                    if line == "[DONE]":
                        break

                    try:
                        chunk_data = json.loads(line)

                        # Extract delta from first choice
                        delta = ""
                        finish_reason = None
                        if chunk_data.get("choices") and len(chunk_data["choices"]) > 0:
                            choice = chunk_data["choices"][0]
                            if choice.get("delta") and choice["delta"].get("content"):
                                delta = choice["delta"]["content"]
                            finish_reason = choice.get("finish_reason")

                        if delta or finish_reason:
                            yield CanonicalStreamChunk(
                                request_id=request.request_id,
                                delta=delta,
                                finish_reason=finish_reason
                            )
                    except json.JSONDecodeError:
                        continue  # Skip invalid JSON
