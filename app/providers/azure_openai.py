"""Azure OpenAI provider adapter.

Azure OpenAI differs from standard OpenAI in several ways:
- Endpoint format: https://{resource}.openai.azure.com/openai/deployments/{deployment}/chat/completions
- Auth: api-key header (not Bearer token), or Azure AD
- Requires api-version query parameter
"""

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

DEFAULT_API_VERSION = "2024-10-21"


@register_provider("azure_openai")
class AzureOpenAIAdapter(OpenAIAdapter):
    """Adapter for Azure OpenAI Service.

    Uses deployment-based routing with Azure-specific auth headers.
    """

    def __init__(
        self,
        provider_id: str,
        model_id: str,
        api_key: str,
        base_url: str,
        api_version: str = DEFAULT_API_VERSION,
        deployment_name: str = "",
    ):
        super().__init__(provider_id, model_id, api_key, base_url)
        self.api_version = api_version
        self.deployment_name = deployment_name or model_id

    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
        return ProviderConfigSchema(
            provider_type="azure_openai",
            display_name="Azure OpenAI",
            description="OpenAI models hosted on Microsoft Azure",
            auth_method="api_key_header",
            supports_streaming=True,
            supports_tools=True,
            supports_vision=True,
            config_fields=[
                ConfigField(
                    name="api_key",
                    type="password",
                    label="API Key",
                    description="Azure OpenAI API key (from Azure portal → Keys and Endpoint)",
                    required=True,
                    env_var_name="AZURE_OPENAI_API_KEY",
                    sensitive=True,
                ),
                ConfigField(
                    name="base_url",
                    type="url",
                    label="Endpoint",
                    description="Azure OpenAI resource endpoint (e.g. https://my-resource.openai.azure.com)",
                    required=True,
                    placeholder="https://my-resource.openai.azure.com",
                    env_var_name="AZURE_OPENAI_ENDPOINT",
                ),
                ConfigField(
                    name="deployment_name",
                    type="string",
                    label="Deployment Name",
                    description="Deployment name in Azure (defaults to the model name if blank)",
                    required=False,
                    placeholder="gpt-4o",
                    env_var_name="AZURE_OPENAI_DEPLOYMENT",
                ),
                ConfigField(
                    name="api_version",
                    type="string",
                    label="API Version",
                    description="Azure OpenAI API version",
                    required=False,
                    default=DEFAULT_API_VERSION,
                    placeholder=DEFAULT_API_VERSION,
                    env_var_name="AZURE_OPENAI_API_VERSION",
                ),
            ],
        )

    def _build_url(self) -> str:
        base = self.base_url.rstrip("/")
        return (
            f"{base}/openai/deployments/{self.deployment_name}"
            f"/chat/completions?api-version={self.api_version}"
        )

    def _auth_headers(self) -> dict:
        return {
            "api-key": self.api_key,
            "Content-Type": "application/json",
        }

    async def execute(self, request: CanonicalRequest) -> CanonicalResponse:
        openai_request = self._canonical_to_openai(request)

        if not self._client:
            raise RuntimeError("Adapter not initialized. Call initialize() first.")

        try:
            response = await self._client.post(
                self._build_url(),
                headers=self._auth_headers(),
                json=openai_request.model_dump(exclude_none=True),
                timeout=self.timeout,
            )
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise NetworkError(
                message=f"Failed to connect to Azure OpenAI: {e}",
                details={"exception": type(e).__name__},
                provider_id=self.provider_id,
            )

        if response.status_code != 200:
            try:
                error_body = response.json()
            except Exception:
                error_body = {"message": response.text}
            raise classify_http_error(
                status_code=response.status_code,
                response_body=error_body,
                provider_id=self.provider_id,
            )

        data = response.json()

        content = ""
        finish_reason = None
        if data.get("choices") and len(data["choices"]) > 0:
            choice = data["choices"][0]
            if choice.get("message") and choice["message"].get("content"):
                content = choice["message"]["content"]
            finish_reason = choice.get("finish_reason")

        usage = None
        if data.get("usage"):
            usage = CanonicalUsage(
                prompt_tokens=data["usage"]["prompt_tokens"],
                completion_tokens=data["usage"]["completion_tokens"],
                total_tokens=data["usage"]["total_tokens"],
            )

        return CanonicalResponse(
            request_id=request.request_id,
            content=content,
            model=self.model_id,
            provider_id=self.provider_id,
            tier="unknown",
            finish_reason=finish_reason,
            usage=usage,
        )

    async def execute_stream(
        self, request: CanonicalRequest
    ) -> AsyncGenerator[CanonicalStreamChunk, None]:
        openai_request = self._canonical_to_openai(request)
        openai_request.stream = True

        if not self._client:
            raise RuntimeError("Adapter not initialized. Call initialize() first.")

        try:
            async with self._client.stream(
                "POST",
                self._build_url(),
                headers=self._auth_headers(),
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
                    if not line.strip():
                        continue
                    if line.startswith("data: "):
                        line = line[6:]
                    if line == "[DONE]":
                        break

                    try:
                        chunk_data = json.loads(line)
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
                                finish_reason=finish_reason,
                            )
                    except json.JSONDecodeError:
                        continue
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise NetworkError(
                message=f"Failed to connect to Azure OpenAI: {e}",
                details={"exception": type(e).__name__},
                provider_id=self.provider_id,
            )
