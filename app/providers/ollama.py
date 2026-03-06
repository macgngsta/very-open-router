"""Ollama provider adapter."""

import json
from collections.abc import AsyncGenerator
from typing import Any

import httpx

from app.exceptions import NetworkError, classify_http_error
from app.models.canonical import (
    CanonicalRequest,
    CanonicalResponse,
    CanonicalStreamChunk,
    CanonicalUsage,
)
from app.providers.base import ProviderAdapter
from app.providers.registry import ConfigField, ProviderConfigSchema, register_provider


@register_provider("ollama")
class OllamaAdapter(ProviderAdapter):
    """Adapter for Ollama API."""

    def __init__(self, provider_id: str, model_id: str, base_url: str):
        super().__init__(provider_id, model_id)
        self.base_url = base_url.rstrip("/")
        self.timeout = 120.0  # Ollama needs longer timeout for local inference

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
                    description="Ollama server URL (use host.docker.internal instead of localhost when running in Docker)",
                    required=True,
                    default="http://host.docker.internal:11434",
                    placeholder="http://host.docker.internal:11434",
                    env_var_name="OLLAMA_BASE_URL",
                )
            ],
        )

    def _build_health_probe(self, base_url: str) -> tuple:
        return f"{base_url.rstrip('/')}/api/tags", {}

    async def test_connection(self) -> dict[str, Any]:
        """Test Ollama connectivity by hitting the /api/tags endpoint directly."""
        import time

        start_time = time.time()
        probe_url = f"{self.base_url}/api/tags"
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(probe_url, timeout=10.0)
            latency_ms = (time.time() - start_time) * 1000
            reachable = response.status_code < 500
            return {
                "success": reachable,
                "latency_ms": round(latency_ms, 2),
                "error": None if reachable else f"HTTP {response.status_code}",
                "details": {"status_code": response.status_code, "base_url": self.base_url},
            }
        except Exception as e:
            latency_ms = (time.time() - start_time) * 1000
            return {
                "success": False,
                "latency_ms": round(latency_ms, 2),
                "error": str(e),
                "details": {"base_url": self.base_url, "exception_type": type(e).__name__},
            }

    def _canonical_to_ollama(self, request: CanonicalRequest) -> dict[str, Any]:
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
                "num_predict": request.max_tokens,
            },
        }

    async def execute(self, request: CanonicalRequest) -> CanonicalResponse:
        """Execute non-streaming Ollama request."""
        ollama_request = self._canonical_to_ollama(request)
        ollama_request["stream"] = False

        if not self._client:
            raise RuntimeError("Adapter not initialized. Call initialize() first.")

        try:
            response = await self._client.post(
                f"{self.base_url}/api/chat", json=ollama_request, timeout=self.timeout
            )
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise NetworkError(
                message=f"Failed to connect to Ollama: {e!s}",
                details={"exception": type(e).__name__},
                provider_id=self.provider_id,
            ) from None

        if response.status_code != 200:
            # Parse error response
            try:
                error_body = response.json()
            except Exception:
                error_body = {"message": response.text}

            # Use typed exception
            raise classify_http_error(
                status_code=response.status_code,
                response_body=error_body,
                provider_id=self.provider_id,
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
                total_tokens=prompt_tokens + completion_tokens,
            )

        return CanonicalResponse(
            request_id=request.request_id,
            content=content,
            model=self.model_id,
            provider_id=self.provider_id,
            tier="unknown",  # Will be set by router
            finish_reason=data.get("done_reason"),
            usage=usage,
        )

    async def execute_stream(
        self, request: CanonicalRequest
    ) -> AsyncGenerator[CanonicalStreamChunk, None]:
        """Execute streaming Ollama request."""
        ollama_request = self._canonical_to_ollama(request)
        ollama_request["stream"] = True

        if not self._client:
            raise RuntimeError("Adapter not initialized. Call initialize() first.")

        try:
            async with self._client.stream(
                "POST", f"{self.base_url}/api/chat", json=ollama_request, timeout=self.timeout
            ) as response:
                if response.status_code != 200:
                    error_text = await response.aread()
                    try:
                        error_body = json.loads(error_text.decode())
                    except Exception:
                        error_body = {"message": error_text.decode()}

                    raise classify_http_error(
                        status_code=response.status_code,
                        response_body=error_body,
                        provider_id=self.provider_id,
                    )

                async for line in response.aiter_lines():
                    if not line.strip():
                        continue

                    try:
                        chunk_data = json.loads(line)

                        delta = ""
                        if chunk_data.get("message") and chunk_data["message"].get("content"):
                            delta = chunk_data["message"]["content"]

                        finish_reason = None
                        usage = None
                        if chunk_data.get("done"):
                            finish_reason = chunk_data.get("done_reason", "stop")

                            if chunk_data.get("prompt_eval_count") or chunk_data.get("eval_count"):
                                prompt_tokens = chunk_data.get("prompt_eval_count", 0)
                                completion_tokens = chunk_data.get("eval_count", 0)
                                usage = CanonicalUsage(
                                    prompt_tokens=prompt_tokens,
                                    completion_tokens=completion_tokens,
                                    total_tokens=prompt_tokens + completion_tokens,
                                )

                        if delta or finish_reason:
                            yield CanonicalStreamChunk(
                                request_id=request.request_id,
                                delta=delta,
                                finish_reason=finish_reason,
                                usage=usage,
                            )

                    except json.JSONDecodeError:
                        continue
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise NetworkError(
                message=f"Failed to connect to Ollama: {e!s}",
                details={"exception": type(e).__name__},
                provider_id=self.provider_id,
            ) from None
