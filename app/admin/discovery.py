"""Provider model discovery logic."""

import logging
import os
from typing import Any

import httpx

logger = logging.getLogger(__name__)


OPENAI_COMPATIBLE_TYPES = {
    "openai",
    "internal",
    "groq",
    "together",
    "fireworks",
    "mistral",
    "deepseek",
    "xai",
    "openrouter",
    "azure_openai",
}


async def discover_provider_models(provider: dict) -> list[dict[str, Any]]:
    """
    Discover available models from a provider.
    Returns list of models with their metadata.
    """
    provider_type = provider["provider_type"]

    if provider_type in OPENAI_COMPATIBLE_TYPES:
        return await discover_openai_models(provider)
    elif provider_type == "anthropic":
        return await discover_anthropic_models(provider)
    elif provider_type == "ollama":
        return await discover_ollama_models(provider)
    elif provider_type == "bedrock":
        return await discover_bedrock_models(provider)
    else:
        raise ValueError(f"Unknown provider type: {provider_type}")


async def _resolve_api_key(provider: dict, default_env: str) -> str:
    """Resolve API key from provider config, falling back to env var."""
    api_key = provider.get("api_key")
    if api_key:
        return api_key
    api_key_env = provider.get("api_key_env", default_env)
    api_key = os.getenv(api_key_env)
    if not api_key:
        raise ValueError(f"Missing API key — set it in provider config or {api_key_env} env var")
    return api_key


async def discover_openai_models(provider: dict) -> list[dict[str, Any]]:
    """Discover models from an OpenAI-compatible provider."""
    base_url = provider.get("base_url", "https://api.openai.com/v1")
    default_env = f"{provider.get('provider_type', 'openai').upper()}_API_KEY"
    api_key = await _resolve_api_key(provider, default_env)

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.get(
            f"{base_url}/models", headers={"Authorization": f"Bearer {api_key}"}
        )
        response.raise_for_status()

        data = response.json()
        models = data.get("data", [])

        return [
            {
                "id": m["id"],
                "owned_by": m.get("owned_by", "unknown"),
                "created": m.get("created"),
            }
            for m in models
        ]


async def discover_anthropic_models(provider: dict) -> list[dict[str, Any]]:
    """Discover Anthropic models."""
    base_url = provider.get("base_url", "https://api.anthropic.com")
    api_key = await _resolve_api_key(provider, "ANTHROPIC_API_KEY")

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.get(
            f"{base_url}/v1/models",
            headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"},
        )
        response.raise_for_status()

        data = response.json()
        models = data.get("data", [])

        return [
            {
                "id": m["id"],
                "display_name": m.get("display_name", m["id"]),
                "created_at": m.get("created_at"),
            }
            for m in models
        ]


async def discover_ollama_models(provider: dict) -> list[dict[str, Any]]:
    """Discover Ollama models."""
    base_url = provider.get("base_url", "http://localhost:11434")

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(f"{base_url}/api/tags")
            response.raise_for_status()
    except (httpx.ConnectError, httpx.ConnectTimeout) as e:
        hint = ""
        if "localhost" in base_url or "127.0.0.1" in base_url:
            hint = (
                " If running in Docker, use 'http://host.docker.internal:11434' "
                "instead of 'localhost' to reach the host machine."
            )
        raise ValueError(f"Cannot connect to Ollama at {base_url}.{hint}") from e

    data = response.json()
    models = data.get("models", [])

    return [
        {
            "id": m["name"],
            "size": m.get("size"),
            "modified_at": m.get("modified_at"),
        }
        for m in models
    ]


BEDROCK_KNOWN_MODELS = [
    # Anthropic Claude
    {
        "id": "us.anthropic.claude-opus-4-20250514-v1:0",
        "name": "Claude Opus 4",
        "provider_name": "Anthropic",
    },
    {
        "id": "us.anthropic.claude-opus-4-6-v1[1m]",
        "name": "Claude Opus 4.6 (1M)",
        "provider_name": "Anthropic",
    },
    {
        "id": "us.anthropic.claude-sonnet-4-20250514-v1:0",
        "name": "Claude Sonnet 4",
        "provider_name": "Anthropic",
    },
    {
        "id": "us.anthropic.claude-sonnet-4-6-20250610-v1:0",
        "name": "Claude Sonnet 4.6",
        "provider_name": "Anthropic",
    },
    {
        "id": "us.anthropic.claude-sonnet-4-6[1m]",
        "name": "Claude Sonnet 4.6 (1M)",
        "provider_name": "Anthropic",
    },
    {
        "id": "us.anthropic.claude-3-5-haiku-20241022-v1:0",
        "name": "Claude 3.5 Haiku",
        "provider_name": "Anthropic",
    },
    # Amazon Nova
    {"id": "us.amazon.nova-pro-v1:0", "name": "Amazon Nova Pro", "provider_name": "Amazon"},
    {"id": "us.amazon.nova-lite-v1:0", "name": "Amazon Nova Lite", "provider_name": "Amazon"},
    {"id": "us.amazon.nova-micro-v1:0", "name": "Amazon Nova Micro", "provider_name": "Amazon"},
    # Meta Llama
    {
        "id": "us.meta.llama3-3-70b-instruct-v1:0",
        "name": "Llama 3.3 70B Instruct",
        "provider_name": "Meta",
    },
    {
        "id": "us.meta.llama3-2-11b-instruct-v1:0",
        "name": "Llama 3.2 11B Instruct",
        "provider_name": "Meta",
    },
    # DeepSeek
    {"id": "us.deepseek.r1-v1:0", "name": "DeepSeek R1", "provider_name": "DeepSeek"},
]


async def discover_bedrock_models(provider: dict) -> list[dict[str, Any]]:
    """Discover AWS Bedrock models.

    Tries the ListFoundationModels API first. If that fails due to missing
    permissions, falls back to a curated list of well-known models.
    """
    import asyncio

    import boto3
    from botocore.exceptions import ClientError, NoCredentialsError

    region = provider.get("region", "us-east-1")
    metadata = provider.get("metadata") or {}
    aws_profile = metadata.get("aws_profile") or os.getenv("AWS_PROFILE")

    def _list_models():
        """Synchronous boto3 call to run in thread pool."""
        session_kwargs = {"region_name": region}
        if aws_profile:
            session_kwargs["profile_name"] = aws_profile
        session = boto3.Session(**session_kwargs)
        client = session.client("bedrock")
        response = client.list_foundation_models()
        return response.get("modelSummaries", [])

    try:
        models = await asyncio.to_thread(_list_models)
        return [
            {
                "id": m["modelId"],
                "name": m.get("modelName", m["modelId"]),
                "provider_name": m.get("providerName"),
            }
            for m in models
        ]
    except (NoCredentialsError, ClientError) as e:
        is_access_denied = (
            isinstance(e, ClientError) and e.response["Error"]["Code"] == "AccessDeniedException"
        )
        if isinstance(e, NoCredentialsError) or is_access_denied:
            logger.warning(
                "Cannot list Bedrock models via API (%s), using known model list",
                type(e).__name__,
            )
            return list(BEDROCK_KNOWN_MODELS)
        raise ValueError(f"AWS error: {e}") from e
