"""Google Gemini provider adapter."""

from app.providers.openai import OpenAIAdapter
from app.providers.registry import ConfigField, ProviderConfigSchema, register_provider


@register_provider("gemini")
class GeminiAdapter(OpenAIAdapter):
    """Adapter for Google Gemini API.

    Gemini uses OpenAI-compatible API format but with different authentication:
    - API key is passed as query parameter, not in Authorization header
    - Endpoint: https://generativelanguage.googleapis.com/v1beta/openai/

    Inherits execute/execute_stream from OpenAIAdapter — only URL and auth differ.
    """

    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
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

    def _build_url(self) -> str:
        return f"{self.base_url}/openai/chat/completions?key={self.api_key}"

    def _auth_headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        headers.update(self._trace_headers())
        return headers

    def _build_health_probe(self, base_url: str) -> tuple:
        url = f"{base_url.rstrip('/')}/models"
        params = f"?key={self.api_key}" if self.api_key else ""
        return f"{url}{params}", {}
