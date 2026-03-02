"""Internal OpenAI-compatible provider adapter."""

from app.providers.openai import OpenAIAdapter
from app.providers.registry import ConfigField, ProviderConfigSchema, register_provider


@register_provider("internal")
class InternalAdapter(OpenAIAdapter):
    """Thin wrapper over OpenAIAdapter for internal OpenAI-compatible endpoints."""

    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
        """Return configuration schema for Internal provider."""
        return ProviderConfigSchema(
            provider_type="internal",
            display_name="Internal/Custom",
            description="Internal or custom OpenAI-compatible API endpoint",
            auth_method="bearer",
            supports_streaming=True,
            supports_tools=True,
            supports_vision=False,
            config_fields=[
                ConfigField(
                    name="base_url",
                    type="url",
                    label="Base URL",
                    description="Your internal API endpoint base URL",
                    required=True,
                    placeholder="https://your-api.example.com/v1",
                    env_var_name="INTERNAL_BASE_URL",
                ),
                ConfigField(
                    name="api_key",
                    type="password",
                    label="API Key",
                    description="API key for authentication (optional)",
                    required=False,
                    env_var_name="INTERNAL_API_KEY",
                    sensitive=True,
                ),
            ],
        )
