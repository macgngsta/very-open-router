"""Health check probes for LLM providers.

This module provides config-driven health checks that automatically discover
and test all enabled providers via the plugin registry system.
"""
import time
import logging
from typing import Dict, Any, Optional

from app.config_manager import ConfigManager
from app.providers.factory import create_adapter

logger = logging.getLogger(__name__)


async def check_provider(
    provider_id: str,
    provider_config: Dict[str, Any]
) -> tuple[bool, Optional[float], Optional[str]]:
    """Check health of a specific provider using its test_connection method.

    Args:
        provider_id: Provider identifier (e.g., "openai-1")
        provider_config: Provider configuration dictionary

    Returns:
        Tuple of (ok, latency_ms, error_message)
    """
    start = time.time()

    try:
        # Check if provider is enabled
        if not provider_config.get("enabled", False):
            return False, None, "Provider disabled in configuration"

        # Get provider type
        provider_type = provider_config.get("provider_type")
        if not provider_type:
            return False, None, "Provider type not specified"

        # Create adapter with a test model (actual model doesn't matter for health check)
        # We'll use the provider_type as a placeholder model_id
        adapter = await create_adapter(
            provider_id=provider_id,
            model_id=f"test-{provider_type}",
            provider_config=provider_config
        )

        # Run the provider's test_connection method
        result = await adapter.test_connection()

        latency_ms = result.get("latency_ms", (time.time() - start) * 1000)

        if result.get("success"):
            return True, latency_ms, None
        else:
            error = result.get("error", "Unknown error")
            return False, latency_ms, error

    except Exception as e:
        latency_ms = (time.time() - start) * 1000
        error_msg = f"{type(e).__name__}: {str(e)}"
        logger.error(f"Health check failed for {provider_id}: {error_msg}")
        return False, latency_ms, error_msg


async def check_all(config_manager: ConfigManager) -> Dict[str, Dict[str, Any]]:
    """Check health of all configured providers.

    This function dynamically discovers all providers from the configuration
    and tests each one using its provider-specific test_connection method.

    Args:
        config_manager: Configuration manager instance

    Returns:
        Dictionary mapping provider_id to health check results:
        {
            "provider_id": {
                "ok": bool,
                "latency_ms": float or None,
                "error_message": str or None,
                "checked_at": int (unix timestamp ms)
            }
        }
    """
    # Get current configuration snapshot
    config = config_manager.get_snapshot()

    # Get all providers from config
    providers = config.providers

    logger.debug(f"Running health checks for {len(providers)} providers")

    results = {}
    for provider_id, provider_config in providers.items():
        ok, latency_ms, error_message = await check_provider(
            provider_id=provider_id,
            provider_config=provider_config.model_dump()
        )

        results[provider_id] = {
            "ok": ok,
            "latency_ms": latency_ms,
            "error_message": error_message,
            "checked_at": int(time.time() * 1000)
        }

    healthy_count = sum(1 for r in results.values() if r["ok"])
    logger.debug(f"Health check completed: {healthy_count}/{len(results)} providers healthy")

    return results
