"""OpenAI-compatible provider adapters.

Many inference providers expose an OpenAI-compatible chat completions API.
Each class here is a thin preset over OpenAIAdapter with the correct
default base_url and display metadata.  No new protocol logic needed.
"""

from app.providers.openai import OpenAIAdapter
from app.providers.registry import ConfigField, ProviderConfigSchema, register_provider


def _make_schema(
    provider_type: str,
    display_name: str,
    description: str,
    default_base_url: str,
    api_key_placeholder: str = "sk-...",
    api_key_env: str | None = None,
    base_url_env: str | None = None,
    supports_tools: bool = True,
    supports_vision: bool = False,
) -> ProviderConfigSchema:
    env_key = api_key_env or f"{provider_type.upper()}_API_KEY"
    env_url = base_url_env or f"{provider_type.upper()}_BASE_URL"
    return ProviderConfigSchema(
        provider_type=provider_type,
        display_name=display_name,
        description=description,
        auth_method="bearer",
        supports_streaming=True,
        supports_tools=supports_tools,
        supports_vision=supports_vision,
        config_fields=[
            ConfigField(
                name="api_key",
                type="password",
                label="API Key",
                description=f"Your {display_name} API key",
                required=True,
                placeholder=api_key_placeholder,
                env_var_name=env_key,
                sensitive=True,
            ),
            ConfigField(
                name="base_url",
                type="url",
                label="Base URL",
                description="API base URL (usually leave as default)",
                required=False,
                default=default_base_url,
                env_var_name=env_url,
            ),
        ],
    )


# ── Groq ─────────────────────────────────────────────────────────────────────


@register_provider("groq")
class GroqAdapter(OpenAIAdapter):
    """Groq — ultra-fast inference on LPUs."""

    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
        return _make_schema(
            provider_type="groq",
            display_name="Groq",
            description="Ultra-fast inference via Groq LPUs (Llama, Mixtral, Gemma)",
            default_base_url="https://api.groq.com/openai/v1",
            api_key_placeholder="gsk_...",
            supports_tools=True,
        )


# ── Together AI ──────────────────────────────────────────────────────────────


@register_provider("together")
class TogetherAdapter(OpenAIAdapter):
    """Together AI — open-source model hosting."""

    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
        return _make_schema(
            provider_type="together",
            display_name="Together AI",
            description="Open-source models hosted by Together AI",
            default_base_url="https://api.together.xyz/v1",
            supports_tools=True,
        )


# ── Fireworks AI ─────────────────────────────────────────────────────────────


@register_provider("fireworks")
class FireworksAdapter(OpenAIAdapter):
    """Fireworks AI — fast, cost-efficient inference."""

    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
        return _make_schema(
            provider_type="fireworks",
            display_name="Fireworks AI",
            description="Fast serverless inference for open and fine-tuned models",
            default_base_url="https://api.fireworks.ai/inference/v1",
            api_key_placeholder="fw_...",
            supports_tools=True,
        )


# ── Mistral AI ───────────────────────────────────────────────────────────────


@register_provider("mistral")
class MistralAdapter(OpenAIAdapter):
    """Mistral AI — Mistral and Mixtral models."""

    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
        return _make_schema(
            provider_type="mistral",
            display_name="Mistral AI",
            description="Mistral, Mixtral, and Codestral models",
            default_base_url="https://api.mistral.ai/v1",
            supports_tools=True,
        )


# ── DeepSeek ─────────────────────────────────────────────────────────────────


@register_provider("deepseek")
class DeepSeekAdapter(OpenAIAdapter):
    """DeepSeek — DeepSeek-V3 and DeepSeek-R1 models."""

    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
        return _make_schema(
            provider_type="deepseek",
            display_name="DeepSeek",
            description="DeepSeek-V3 and DeepSeek-R1 reasoning models",
            default_base_url="https://api.deepseek.com",
            api_key_placeholder="sk-...",
            supports_tools=True,
        )


# ── xAI (Grok) ──────────────────────────────────────────────────────────────


@register_provider("xai")
class XAIAdapter(OpenAIAdapter):
    """xAI — Grok models."""

    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
        return _make_schema(
            provider_type="xai",
            display_name="xAI (Grok)",
            description="Grok models from xAI",
            default_base_url="https://api.x.ai/v1",
            api_key_placeholder="xai-...",
            api_key_env="XAI_API_KEY",
            supports_tools=True,
        )


# ── OpenRouter ───────────────────────────────────────────────────────────────


@register_provider("openrouter")
class OpenRouterAdapter(OpenAIAdapter):
    """OpenRouter — unified API for 200+ models."""

    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
        return _make_schema(
            provider_type="openrouter",
            display_name="OpenRouter",
            description="Unified API gateway for 200+ models from multiple providers",
            default_base_url="https://openrouter.ai/api/v1",
            api_key_placeholder="sk-or-...",
            api_key_env="OPENROUTER_API_KEY",
            supports_tools=True,
            supports_vision=True,
        )
