"""Google Gemini provider adapter."""

import json
from typing import AsyncGenerator

import httpx

from app.exceptions import NetworkError, classify_http_error
from app.models.canonical import (
    CanonicalRequest,
    CanonicalResponse,
    CanonicalStreamChunk,
    CanonicalUsage,
)
from app.providers.openai import OpenAIAdapter
from app.providers.registry import ConfigField, ProviderConfigSchema, register_provider


@register_provider("gemini")
class GeminiAdapter(OpenAIAdapter):
    """
    Adapter for Google Gemini API.

    Gemini uses OpenAI-compatible API format but with different authentication:
    - API key is passed as query parameter, not in Authorization header
    - Endpoint: https://generativelanguage.googleapis.com/v1beta/openai/
    """

    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
        """Return configuration schema for Gemini provider."""
        return ProviderConfigSchema(
            provider_type="gemini",
            display_name="Google Gemini",
            description="Google Gemini models via OpenAI-compatible API",
            auth_method="api_key_query",
            supports_streaming=True,
            supports_tools=True,
            supports_vision=True,
            config_fields=[
                ConfigField(
                    name="api_key",
                    type="password",
                    label="API Key",
                    description="Your Google AI Studio API key",
                    required=True,
                    placeholder="AIza...",
                    env_var_name="GEMINI_API_KEY",
                    sensitive=True,
                ),
                ConfigField(
                    name="base_url",
                    type="url",
                    label="Base URL",
                    description="API base URL (leave default for standard Gemini API)",
                    required=False,
                    default="https://generativelanguage.googleapis.com/v1beta",
                    env_var_name="GEMINI_BASE_URL",
                ),
            ],
        )

    def _build_health_probe(self, base_url: str) -> tuple:
        url = f"{base_url.rstrip('/')}/models"
        params = f"?key={self.api_key}" if self.api_key else ""
        return f"{url}{params}", {}

    async def execute(self, request: CanonicalRequest) -> CanonicalResponse:
        """Execute non-streaming Gemini request."""
        openai_request = self._canonical_to_openai(request)

        if not self._client:
            raise RuntimeError("Adapter not initialized. Call initialize() first.")

        try:
            # Gemini uses API key as query parameter
            response = await self._client.post(
                f"{self.base_url}/openai/chat/completions?key={self.api_key}",
                headers={"Content-Type": "application/json"},
                json=openai_request.model_dump(exclude_none=True),
                timeout=self.timeout,
            )
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise NetworkError(
                message=f"Failed to connect to Gemini API: {str(e)}",
                details={"exception": type(e).__name__},
                provider_id=self.provider_id,
            )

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
            usage_data = data["usage"]
            usage = CanonicalUsage(
                prompt_tokens=usage_data.get("prompt_tokens", 0),
                completion_tokens=usage_data.get("completion_tokens", 0),
                total_tokens=usage_data.get("total_tokens", 0),
            )

        return CanonicalResponse(
            request_id=request.request_id,
            content=content,
            model=data.get("model", self.model_id),
            provider_id=self.provider_id,
            tier="unknown",
            finish_reason=finish_reason,
            usage=usage,
        )

    async def execute_stream(
        self, request: CanonicalRequest
    ) -> AsyncGenerator[CanonicalStreamChunk, None]:
        """Execute streaming Gemini request via OpenAI-compatible endpoint."""
        openai_request = self._canonical_to_openai(request)
        openai_request.stream = True

        if not self._client:
            raise RuntimeError("Adapter not initialized. Call initialize() first.")

        try:
            async with self._client.stream(
                "POST",
                f"{self.base_url}/openai/chat/completions?key={self.api_key}",
                headers={"Content-Type": "application/json"},
                json=openai_request.model_dump(exclude_none=True),
                timeout=self.timeout,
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
                    if not line.startswith("data: "):
                        continue

                    data_str = line[6:]
                    if data_str.strip() == "[DONE]":
                        break

                    try:
                        chunk_data = json.loads(data_str)

                        delta_content = ""
                        finish_reason = None
                        if chunk_data.get("choices") and len(chunk_data["choices"]) > 0:
                            choice = chunk_data["choices"][0]
                            delta = choice.get("delta", {})
                            delta_content = delta.get("content", "")
                            finish_reason = choice.get("finish_reason")

                        usage = None
                        if chunk_data.get("usage"):
                            usage_data = chunk_data["usage"]
                            usage = CanonicalUsage(
                                prompt_tokens=usage_data.get("prompt_tokens", 0),
                                completion_tokens=usage_data.get("completion_tokens", 0),
                                total_tokens=usage_data.get("total_tokens", 0),
                            )

                        if delta_content or finish_reason:
                            yield CanonicalStreamChunk(
                                request_id=request.request_id,
                                delta=delta_content,
                                finish_reason=finish_reason,
                                usage=usage,
                            )
                    except json.JSONDecodeError:
                        continue
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise NetworkError(
                message=f"Failed to connect to Gemini API: {str(e)}",
                details={"exception": type(e).__name__},
                provider_id=self.provider_id,
            )
