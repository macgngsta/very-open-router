"""Health check probes for LLM providers."""
import httpx
import time
from typing import Dict, Any, Optional
import logging

from app.config import settings

logger = logging.getLogger(__name__)


async def check_openai() -> tuple[bool, Optional[float], Optional[str]]:
    """Check OpenAI API health."""
    if not settings.openai_api_key:
        return False, None, "API key not configured"

    start = time.time()
    try:
        async with httpx.AsyncClient(timeout=settings.health_check_timeout) as client:
            response = await client.get(
                f"{settings.openai_base_url}/models",
                headers={"Authorization": f"Bearer {settings.openai_api_key}"}
            )
            latency_ms = (time.time() - start) * 1000

            if response.status_code == 200:
                return True, latency_ms, None
            else:
                return False, latency_ms, f"HTTP {response.status_code}"
    except Exception as e:
        latency_ms = (time.time() - start) * 1000
        return False, latency_ms, str(e)


async def check_anthropic() -> tuple[bool, Optional[float], Optional[str]]:
    """Check Anthropic API health."""
    if not settings.anthropic_api_key:
        return False, None, "API key not configured"

    start = time.time()
    try:
        async with httpx.AsyncClient(timeout=settings.health_check_timeout) as client:
            response = await client.get(
                f"{settings.anthropic_base_url}/v1/models",
                headers={
                    "x-api-key": settings.anthropic_api_key,
                    "anthropic-version": "2023-06-01"
                }
            )
            latency_ms = (time.time() - start) * 1000

            if response.status_code == 200:
                return True, latency_ms, None
            else:
                return False, latency_ms, f"HTTP {response.status_code}"
    except Exception as e:
        latency_ms = (time.time() - start) * 1000
        return False, latency_ms, str(e)


async def check_bedrock() -> tuple[bool, Optional[float], Optional[str]]:
    """Check AWS Bedrock health."""
    if not settings.aws_access_key_id or not settings.aws_secret_access_key:
        return False, None, "AWS credentials not configured"

    start = time.time()
    try:
        import boto3
        from botocore.config import Config

        config = Config(
            region_name=settings.aws_region,
            connect_timeout=settings.health_check_timeout,
            read_timeout=settings.health_check_timeout
        )

        client = boto3.client(
            'bedrock',
            aws_access_key_id=settings.aws_access_key_id,
            aws_secret_access_key=settings.aws_secret_access_key,
            config=config
        )

        # List foundation models (control plane call)
        response = client.list_foundation_models()
        latency_ms = (time.time() - start) * 1000

        return True, latency_ms, None
    except Exception as e:
        latency_ms = (time.time() - start) * 1000
        return False, latency_ms, str(e)


async def check_ollama() -> tuple[bool, Optional[float], Optional[str]]:
    """Check Ollama health."""
    if not settings.ollama_base_url:
        return False, None, "Base URL not configured"

    start = time.time()
    try:
        async with httpx.AsyncClient(timeout=settings.health_check_timeout) as client:
            response = await client.get(f"{settings.ollama_base_url}/api/tags")
            latency_ms = (time.time() - start) * 1000

            if response.status_code == 200:
                return True, latency_ms, None
            else:
                return False, latency_ms, f"HTTP {response.status_code}"
    except Exception as e:
        latency_ms = (time.time() - start) * 1000
        return False, latency_ms, str(e)


async def check_gemini() -> tuple[bool, Optional[float], Optional[str]]:
    """Check Google Gemini API health."""
    if not settings.gemini_api_key:
        return False, None, "API key not configured"

    start = time.time()
    try:
        async with httpx.AsyncClient(timeout=settings.health_check_timeout) as client:
            # Gemini uses API key as query parameter, not header
            response = await client.get(
                f"{settings.gemini_base_url}/models?key={settings.gemini_api_key}"
            )
            latency_ms = (time.time() - start) * 1000

            if response.status_code == 200:
                return True, latency_ms, None
            else:
                return False, latency_ms, f"HTTP {response.status_code}"
    except Exception as e:
        latency_ms = (time.time() - start) * 1000
        return False, latency_ms, str(e)


async def check_internal() -> tuple[bool, Optional[float], Optional[str]]:
    """Check internal endpoint health."""
    if not settings.internal_base_url:
        return False, None, "Base URL not configured"

    start = time.time()
    try:
        headers = {}
        if settings.internal_api_key:
            headers["Authorization"] = f"Bearer {settings.internal_api_key}"

        async with httpx.AsyncClient(timeout=settings.health_check_timeout) as client:
            response = await client.get(
                f"{settings.internal_base_url}/health",
                headers=headers
            )
            latency_ms = (time.time() - start) * 1000

            if response.status_code == 200:
                return True, latency_ms, None
            else:
                return False, latency_ms, f"HTTP {response.status_code}"
    except Exception as e:
        latency_ms = (time.time() - start) * 1000
        return False, latency_ms, str(e)


async def check_all() -> Dict[str, Dict[str, Any]]:
    """Check health of all providers."""
    checks = {
        "openai": check_openai,
        "anthropic": check_anthropic,
        "bedrock": check_bedrock,
        "gemini": check_gemini,
        "ollama": check_ollama,
        "internal": check_internal,
    }

    results = {}
    for provider_id, check_func in checks.items():
        ok, latency_ms, error_message = await check_func()
        results[provider_id] = {
            "ok": ok,
            "latency_ms": latency_ms,
            "error_message": error_message,
            "checked_at": int(time.time() * 1000)
        }

    return results
