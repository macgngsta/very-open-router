"""Ollama provider adapter."""
import httpx
import json
from typing import AsyncGenerator, Dict, Any

from app.providers.base import ProviderAdapter
from app.providers.registry import register_provider, ProviderConfigSchema, ConfigField
from app.models.canonical import (
    CanonicalRequest, CanonicalResponse, CanonicalStreamChunk,
    CanonicalUsage
)


@register_provider("ollama")
class OllamaAdapter(ProviderAdapter):
    """Adapter for Ollama API."""

    def __init__(self, provider_id: str, model_id: str, base_url: str):
        super().__init__(provider_id, model_id)
        self.base_url = base_url.rstrip('/')

    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
        """Return configuration schema for Ollama provider."""
        return ProviderConfigSchema(
            provider_type="ollama",
            display_name="Ollama",
            description="Ollama local LLM runtime",
            auth_method="none",
            supports_streaming=True,
            supports_tools=False,
            supports_vision=False,
            config_fields=[
                ConfigField(
                    name="base_url",
                    type="url",
                    label="Base URL",
                    description="Ollama server URL",
                    required=True,
                    default="http://localhost:11434",
                    placeholder="http://localhost:11434",
                    env_var_name="OLLAMA_BASE_URL"
                )
            ]
        )

    def _canonical_to_ollama(self, request: CanonicalRequest) -> Dict[str, Any]:
        """Convert canonical request to Ollama format."""
        messages = []

        # Add system message if present
        if request.system:
            messages.append({"role": "system", "content": request.system})

        # Add conversation messages
        for msg in request.messages:
            messages.append({"role": msg.role, "content": msg.content})

        return {
            "model": self.model_id,
            "messages": messages,
            "stream": request.stream,
            "options": {
                "temperature": request.temperature,
                "top_p": request.top_p,
                "num_predict": request.max_tokens
            }
        }

    async def execute(self, request: CanonicalRequest) -> CanonicalResponse:
        """Execute non-streaming Ollama request."""
        ollama_request = self._canonical_to_ollama(request)
        ollama_request["stream"] = False

        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                f"{self.base_url}/api/chat",
                json=ollama_request
            )

            if response.status_code != 200:
                error_msg = f"Ollama API error: {response.status_code} - {response.text}"
                return CanonicalResponse(
                    request_id=request.request_id,
                    content="",
                    model=self.model_id,
                    provider_id=self.provider_id,
                    tier="unknown",
                    error=error_msg
                )

            data = response.json()

            # Extract content
            content = ""
            if data.get("message") and data["message"].get("content"):
                content = data["message"]["content"]

            # Ollama doesn't provide token counts, estimate them
            usage = None
            if data.get("prompt_eval_count") or data.get("eval_count"):
                prompt_tokens = data.get("prompt_eval_count", 0)
                completion_tokens = data.get("eval_count", 0)
                usage = CanonicalUsage(
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=prompt_tokens + completion_tokens
                )

            return CanonicalResponse(
                request_id=request.request_id,
                content=content,
                model=self.model_id,
                provider_id=self.provider_id,
                tier="unknown",  # Will be set by router
                finish_reason=data.get("done_reason"),
                usage=usage
            )

    async def execute_stream(
        self, request: CanonicalRequest
    ) -> AsyncGenerator[CanonicalStreamChunk, None]:
        """Execute streaming Ollama request."""
        ollama_request = self._canonical_to_ollama(request)
        ollama_request["stream"] = True

        async with httpx.AsyncClient(timeout=120.0) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/api/chat",
                json=ollama_request
            ) as response:
                if response.status_code != 200:
                    error_text = await response.aread()
                    raise Exception(f"Ollama API error: {response.status_code} - {error_text.decode()}")

                async for line in response.aiter_lines():
                    if not line.strip():
                        continue

                    try:
                        chunk_data = json.loads(line)

                        # Extract content delta
                        delta = ""
                        if chunk_data.get("message") and chunk_data["message"].get("content"):
                            delta = chunk_data["message"]["content"]

                        # Check if done
                        finish_reason = None
                        usage = None
                        if chunk_data.get("done"):
                            finish_reason = chunk_data.get("done_reason", "stop")

                            # Extract token counts if available
                            if chunk_data.get("prompt_eval_count") or chunk_data.get("eval_count"):
                                prompt_tokens = chunk_data.get("prompt_eval_count", 0)
                                completion_tokens = chunk_data.get("eval_count", 0)
                                usage = CanonicalUsage(
                                    prompt_tokens=prompt_tokens,
                                    completion_tokens=completion_tokens,
                                    total_tokens=prompt_tokens + completion_tokens
                                )

                        if delta or finish_reason:
                            yield CanonicalStreamChunk(
                                request_id=request.request_id,
                                delta=delta,
                                finish_reason=finish_reason,
                                usage=usage
                            )

                    except json.JSONDecodeError:
                        continue  # Skip invalid JSON
