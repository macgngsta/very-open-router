"""Model validation logic for admin UI."""
import time
import httpx
import logging
from typing import Optional, Dict, Any
import os

logger = logging.getLogger(__name__)


async def validate_model(candidate_id: int) -> Dict[str, Any]:
    """
    Validate that a model exists on its provider.
    Returns: {"ok": bool, "message": str, "latency_ms": float}
    """
    from app.db import get_provider, get_candidate

    # Get candidate
    candidate = await get_candidate(candidate_id)
    if not candidate:
        return {"ok": False, "message": "Candidate not found", "latency_ms": 0}

    # Get provider
    provider = await get_provider(candidate['provider_id'])
    if not provider:
        return {"ok": False, "message": "Provider not found", "latency_ms": 0}

    # Call provider-specific validation
    provider_type = provider['provider_type']

    if provider_type == 'openai':
        return await validate_openai_model(provider, candidate)
    elif provider_type == 'anthropic':
        return await validate_anthropic_model(provider, candidate)
    elif provider_type == 'ollama':
        return await validate_ollama_model(provider, candidate)
    elif provider_type == 'bedrock':
        return await validate_bedrock_model(provider, candidate)
    elif provider_type == 'internal':
        return await validate_openai_model(provider, candidate)  # Same as OpenAI
    else:
        return {"ok": False, "message": f"Unknown provider type: {provider_type}", "latency_ms": 0}


async def validate_openai_model(provider: dict, candidate: dict) -> Dict[str, Any]:
    """Validate OpenAI model exists."""
    start = time.time()

    try:
        base_url = provider.get('base_url', 'https://api.openai.com/v1')
        api_key_env = provider.get('api_key_env', 'OPENAI_API_KEY')
        api_key = os.getenv(api_key_env)

        if not api_key:
            return {"ok": False, "message": f"Missing API key: {api_key_env}", "latency_ms": 0}

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{base_url}/models",
                headers={"Authorization": f"Bearer {api_key}"}
            )

            if response.status_code != 200:
                return {
                    "ok": False,
                    "message": f"API error: {response.status_code}",
                    "latency_ms": (time.time() - start) * 1000
                }

            models = response.json().get("data", [])
            model_ids = [m["id"] for m in models]

            model_exists = candidate['provider_model_id'] in model_ids
            latency = (time.time() - start) * 1000

            if model_exists:
                return {"ok": True, "message": "Model found", "latency_ms": latency}
            else:
                return {
                    "ok": False,
                    "message": f"Model not found. Available: {len(model_ids)} models",
                    "latency_ms": latency
                }
    except Exception as e:
        logger.error(f"Error validating OpenAI model: {e}")
        return {"ok": False, "message": str(e), "latency_ms": 0}


async def validate_anthropic_model(provider: dict, candidate: dict) -> Dict[str, Any]:
    """Validate Anthropic model exists."""
    start = time.time()

    try:
        base_url = provider.get('base_url', 'https://api.anthropic.com')
        api_key_env = provider.get('api_key_env', 'ANTHROPIC_API_KEY')
        api_key = os.getenv(api_key_env)

        if not api_key:
            return {"ok": False, "message": f"Missing API key: {api_key_env}", "latency_ms": 0}

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{base_url}/v1/models",
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01"
                }
            )

            if response.status_code != 200:
                return {
                    "ok": False,
                    "message": f"API error: {response.status_code}",
                    "latency_ms": (time.time() - start) * 1000
                }

            models = response.json().get("data", [])
            model_ids = [m["id"] for m in models]

            model_exists = candidate['provider_model_id'] in model_ids
            latency = (time.time() - start) * 1000

            if model_exists:
                return {"ok": True, "message": "Model found", "latency_ms": latency}
            else:
                return {
                    "ok": False,
                    "message": f"Model not found. Available: {len(model_ids)} models",
                    "latency_ms": latency
                }
    except Exception as e:
        logger.error(f"Error validating Anthropic model: {e}")
        return {"ok": False, "message": str(e), "latency_ms": 0}


async def validate_ollama_model(provider: dict, candidate: dict) -> Dict[str, Any]:
    """Validate Ollama model exists."""
    start = time.time()

    try:
        base_url = provider.get('base_url', 'http://localhost:11434')

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{base_url}/api/tags")

            if response.status_code != 200:
                return {
                    "ok": False,
                    "message": f"API error: {response.status_code}",
                    "latency_ms": (time.time() - start) * 1000
                }

            models = response.json().get("models", [])
            model_names = [m["name"] for m in models]

            model_exists = candidate['provider_model_id'] in model_names
            latency = (time.time() - start) * 1000

            if model_exists:
                return {"ok": True, "message": "Model found", "latency_ms": latency}
            else:
                return {
                    "ok": False,
                    "message": f"Model not found. Available: {', '.join(model_names[:5])}...",
                    "latency_ms": latency
                }
    except Exception as e:
        logger.error(f"Error validating Ollama model: {e}")
        return {"ok": False, "message": str(e), "latency_ms": 0}


async def validate_bedrock_model(provider: dict, candidate: dict) -> Dict[str, Any]:
    """Validate Bedrock model exists."""
    import asyncio
    start = time.time()

    try:
        import boto3
        from botocore.config import Config
        from botocore.exceptions import ClientError, NoCredentialsError

        region = provider.get('region', 'us-east-1')

        config = Config(
            region_name=region,
            connect_timeout=10,
            read_timeout=10
        )

        def _list_models():
            """Synchronous boto3 call to run in thread pool."""
            client = boto3.client('bedrock', config=config)
            return client.list_foundation_models()

        # Run blocking boto3 call in thread pool
        response = await asyncio.to_thread(_list_models)

        models = response.get('modelSummaries', [])
        model_ids = [m['modelId'] for m in models]

        model_exists = candidate['provider_model_id'] in model_ids
        latency = (time.time() - start) * 1000

        if model_exists:
            return {"ok": True, "message": "Model found", "latency_ms": latency}
        else:
            return {
                "ok": False,
                "message": f"Model not found. Available: {len(model_ids)} models",
                "latency_ms": latency
            }
    except NoCredentialsError:
        return {"ok": False, "message": "AWS credentials not configured", "latency_ms": 0}
    except ClientError as e:
        error_code = e.response['Error']['Code']
        if error_code == 'AccessDeniedException':
            return {"ok": False, "message": f"Access denied. Check IAM permissions for region {provider.get('region', 'us-east-1')}", "latency_ms": 0}
        return {"ok": False, "message": f"AWS error: {e.response['Error']['Message']}", "latency_ms": 0}
    except Exception as e:
        logger.error(f"Error validating Bedrock model: {e}")
        return {"ok": False, "message": str(e), "latency_ms": 0}
