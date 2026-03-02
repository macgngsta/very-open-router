"""Health check probes for LLM providers.

This module provides config-driven health checks that automatically discover
and test all enabled providers via the plugin registry system.

Adapters are cached per (provider_id, config_version) to avoid recreating
HTTP clients on every health-check cycle.
"""

import logging
import time
from typing import Any

from app.config_manager import ConfigManager
from app.providers.factory import create_adapter

logger = logging.getLogger(__name__)

# Cached adapters: key = provider_id, value = (config_version, adapter)
_adapter_cache: dict[str, tuple[int, Any]] = {}


async def _get_or_create_adapter(
    provider_id: str,
    provider_config: dict[str, Any],
    config_version: int,
):
    """Return a cached adapter or create a new one if config changed."""
    cached = _adapter_cache.get(provider_id)
    if cached and cached[0] == config_version:
        return cached[1]

    adapter = await create_adapter(
        provider_id=provider_id,
        model_id=f"health-{provider_id}",
        provider_config=provider_config,
    )
    _adapter_cache[provider_id] = (config_version, adapter)
    return adapter


async def check_provider(
    provider_id: str,
    provider_config: dict[str, Any],
    config_version: int = 0,
) -> tuple[bool, float | None, str | None]:
    """Check health of a specific provider using a lightweight connectivity probe."""
    start = time.time()

    try:
        if not provider_config.get("enabled", False):
            return False, None, "Provider disabled"

        provider_type = provider_config.get("provider_type")
        if not provider_type:
            return False, None, "Provider type not specified"

        if provider_type == "bedrock":
            try:
                import boto3
                from botocore.exceptions import (
                    ClientError,
                    NoCredentialsError,
                    TokenRetrievalError,
                )

                sts = boto3.client("sts")
                sts.get_caller_identity()
            except NoCredentialsError:
                return False, None, "Missing AWS credentials"
            except (ClientError, TokenRetrievalError) as cred_err:
                return False, None, f"AWS credentials expired: {cred_err}"
            except Exception as cred_err:
                return False, None, f"AWS credentials invalid: {cred_err}"
        else:
            needs_key = provider_type not in ("ollama",)
            api_key = provider_config.get("api_key")
            api_key_env = provider_config.get("api_key_env")
            if needs_key and not api_key and api_key_env:
                import os

                if not os.getenv(api_key_env):
                    return False, None, f"Missing API key: {api_key_env}"

        adapter = await _get_or_create_adapter(provider_id, provider_config, config_version)

        result = await adapter.test_connection()

        latency_ms = result.get("latency_ms", (time.time() - start) * 1000)

        if result.get("success"):
            return True, latency_ms, None
        else:
            error = result.get("error", "Unknown error")
            return False, latency_ms, error

    except Exception as e:
        latency_ms = (time.time() - start) * 1000
        error_msg = f"{type(e).__name__}: {e!s}"
        logger.error(f"Health check failed for {provider_id}: {error_msg}")
        # Evict bad cache entry so next cycle retries from scratch
        _adapter_cache.pop(provider_id, None)
        return False, latency_ms, error_msg


async def check_all(config_manager: ConfigManager) -> dict[str, dict[str, Any]]:
    """Check health of all configured providers."""
    config = config_manager.get_snapshot()
    providers = config.providers
    version = config.version

    # Evict adapters for providers that were removed
    stale = set(_adapter_cache.keys()) - set(providers.keys())
    for key in stale:
        _adapter_cache.pop(key, None)

    results = {}
    for provider_id, provider_config in providers.items():
        if not provider_config.enabled:
            _adapter_cache.pop(provider_id, None)
            continue

        ok, latency_ms, error_message = await check_provider(
            provider_id=provider_id,
            provider_config=provider_config.model_dump(),
            config_version=version,
        )

        results[provider_id] = {
            "ok": ok,
            "latency_ms": latency_ms,
            "error_message": error_message,
            "checked_at": int(time.time() * 1000),
        }

    healthy_count = sum(1 for r in results.values() if r["ok"])
    logger.debug(f"Health: {healthy_count}/{len(results)} providers healthy")

    return results
