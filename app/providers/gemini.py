"""Google Gemini provider adapter."""
import httpx
import json
from typing import AsyncGenerator

from app.providers.openai import OpenAIAdapter
from app.models.canonical import CanonicalRequest, CanonicalResponse, CanonicalStreamChunk


class GeminiAdapter(OpenAIAdapter):
    """
    Adapter for Google Gemini API.

    Gemini uses OpenAI-compatible API format but with different authentication:
    - API key is passed as query parameter, not in Authorization header
    - Endpoint: https://generativelanguage.googleapis.com/v1beta/openai/
    """

    async def execute(self, request: CanonicalRequest) -> CanonicalResponse:
        """Execute non-streaming Gemini request."""
        openai_request = self._canonical_to_openai(request)

        async with httpx.AsyncClient(timeout=60.0) as client:
            # Gemini uses API key as query parameter
            response = await client.post(
                f"{self.base_url}/openai/chat/completions?key={self.api_key}",
                headers={"Content-Type": "application/json"},
                json=openai_request.model_dump(exclude_none=True)
            )

            if response.status_code != 200:
                error_msg = f"Gemini API error: {response.status_code} - {response.text}"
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
                usage_data = data["usage"]
                from app.models.canonical import CanonicalUsage
                usage = CanonicalUsage(
                    prompt_tokens=usage_data.get("prompt_tokens", 0),
                    completion_tokens=usage_data.get("completion_tokens", 0),
                    total_tokens=usage_data.get("total_tokens", 0)
                )

            return CanonicalResponse(
                request_id=request.request_id,
                content=content,
                model=data.get("model", self.model_id),
                provider_id=self.provider_id,
                tier="unknown",
                finish_reason=finish_reason,
                usage=usage
            )

    async def execute_stream(self, request: CanonicalRequest) -> AsyncGenerator[CanonicalStreamChunk, None]:
        """Execute streaming Gemini request."""
        openai_request = self._canonical_to_openai(request)
        openai_request.stream = True

        async with httpx.AsyncClient(timeout=60.0) as client:
            # Gemini uses API key as query parameter
            async with client.stream(
                "POST",
                f"{self.base_url}/openai/chat/completions?key={self.api_key}",
                headers={"Content-Type": "application/json"},
                json=openai_request.model_dump(exclude_none=True)
            ) as response:
                if response.status_code != 200:
                    error_text = await response.aread()
                    raise Exception(f"Gemini streaming error: {response.status_code} - {error_text.decode()}")

                # Process SSE stream
                async for line in response.aiter_lines():
                    if line.startswith("data: "):
                        data_str = line[6:]
                        if data_str.strip() == "[DONE]":
                            break

                        try:
                            chunk_data = json.loads(data_str)

                            # Extract delta content
                            delta_content = ""
                            finish_reason = None
                            if chunk_data.get("choices") and len(chunk_data["choices"]) > 0:
                                choice = chunk_data["choices"][0]
                                delta = choice.get("delta", {})
                                delta_content = delta.get("content", "")
                                finish_reason = choice.get("finish_reason")

                            # Extract usage (if present in final chunk)
                            usage = None
                            if chunk_data.get("usage"):
                                usage_data = chunk_data["usage"]
                                from app.models.canonical import CanonicalUsage
                                usage = CanonicalUsage(
                                    prompt_tokens=usage_data.get("prompt_tokens", 0),
                                    completion_tokens=usage_data.get("completion_tokens", 0),
                                    total_tokens=usage_data.get("total_tokens", 0)
                                )

                            yield CanonicalStreamChunk(
                                request_id=request.request_id,
                                delta=delta_content,
                                finish_reason=finish_reason,
                                usage=usage
                            )
                        except json.JSONDecodeError:
                            # Skip malformed chunks
                            continue
