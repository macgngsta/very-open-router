"""Azure OpenAI provider adapter.

Azure OpenAI differs from standard OpenAI in several ways:
- Endpoint format: https://{resource}.openai.azure.com/openai/deployments/{deployment}/chat/completions
- Auth: api-key header (not Bearer token), or Azure AD
- Requires api-version query parameter
"""

from app.providers.openai import OpenAIAdapter
from app.providers.registry import ConfigField, ProviderConfigSchema, register_provider

DEFAULT_API_VERSION = "2024-10-21"


@register_provider("azure_openai")
class AzureOpenAIAdapter(OpenAIAdapter):
    """Adapter for Azure OpenAI Service.

    Uses deployment-based routing with Azure-specific auth headers.
    Inherits execute/execute_stream from OpenAIAdapter — only URL and auth differ.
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
        headers = {
            "api-key": self.api_key,
            "Content-Type": "application/json",
        }
        headers.update(self._trace_headers())
        return headers
