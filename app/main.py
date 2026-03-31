"""Main FastAPI application for Very Open Router."""

import asyncio
import logging
import random
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api.anthropic_routes import router as anthropic_router
from app.api.openai_routes import router as openai_router
from app.config import settings
from app.config_manager import ConfigManager
from app.db import (
    batch_write_health,
    get_latest_states,
    get_request_log_queue,
    init_db,
)
from app.health import check_all
from app.logging_config import setup_logging
from app.providers.client_manager import ProviderClientManager
from app.services import AppServices

setup_logging(level=settings.log_level)
logger = logging.getLogger(__name__)

# Background task handles
health_task = None
config_watch_task = None
cleanup_task = None
config_manager = None  # Global reference for backward compatibility


async def health_loop(config_manager: ConfigManager):
    """Background task that continuously checks provider health.

    Args:
        config_manager: Configuration manager instance
    """
    logger.info("Starting health check loop")

    from app.latency_tracker import latency_tracker
    from app.telemetry import record_provider_health_latency, set_healthy_providers

    while True:
        try:
            # Check all providers (config-driven)
            results = await check_all(config_manager)

            # Feed latency samples into the rolling tracker + Prometheus
            for pid, info in results.items():
                if info.get("ok") and info.get("latency_ms") is not None:
                    latency_tracker.record(pid, info["latency_ms"])
                    record_provider_health_latency(pid, info["latency_ms"] / 1000.0)

            # Batch write all results to database (single transaction)
            await batch_write_health(results)

            # Log summary + update Prometheus gauge
            healthy = sum(1 for r in results.values() if r["ok"])
            set_healthy_providers(healthy)
            logger.debug(f"Health check completed: {healthy}/{len(results)} providers healthy")

        except Exception as e:
            logger.error(f"Error in health check loop: {e}", exc_info=True)

        # Wait for next interval with jitter to prevent thundering herd
        jitter = random.uniform(0, settings.health_check_jitter)
        sleep_time = settings.health_check_interval + jitter
        await asyncio.sleep(sleep_time)


async def cleanup_loop():
    """Background task that periodically cleans up old logs."""
    from app.cleanup import cleanup_old_logs

    logger.info("Starting cleanup loop")

    # Wait 1 minute after startup before first cleanup
    await asyncio.sleep(60)

    while True:
        try:
            # Run cleanup (will only execute once per day)
            result = await cleanup_old_logs(force=False)

            if not result.get("skipped"):
                logger.info(
                    f"Log cleanup completed: deleted {result.get('request_logs_deleted', 0)} "
                    f"request logs, {result.get('health_checks_deleted', 0)} health checks"
                )

        except Exception as e:
            logger.error(f"Error in cleanup loop: {e}", exc_info=True)

        # Check again in 1 hour
        await asyncio.sleep(3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifespan (startup and shutdown)."""
    # Startup
    logger.info("Starting Very Open Router")

    # Discover and load all provider plugins
    from app.providers.loader import discover_and_load_providers

    discover_and_load_providers()
    logger.info("Provider plugins loaded")

    # Initialize HTTP client manager with connection pooling
    client_manager = await ProviderClientManager.get_instance()
    logger.info("HTTP client manager initialized with connection pooling")

    # Initialize database
    await init_db()
    logger.info("Database initialized")

    # Auto-initialize provider records
    from app.providers.db_init import auto_initialize_providers

    await auto_initialize_providers(settings.database_path)
    logger.info("Provider records initialized")

    # Create configuration manager
    global config_manager
    config_manager = ConfigManager(db_path=settings.database_path)
    await config_manager.load_config()
    logger.info("Configuration loaded")

    # Sync rate limiter with provider-configured RPM/TPM limits
    from app.rate_limiter import rate_limiter

    snapshot = config_manager.get_snapshot()
    for pid, pcfg in snapshot.providers.items():
        if pcfg.rate_limit_rpm or pcfg.rate_limit_tpm:
            rate_limiter.configure(pid, pcfg.rate_limit_rpm or 0, pcfg.rate_limit_tpm or 0)
            logger.info(
                f"Rate limits for {pid}: {pcfg.rate_limit_rpm or '∞'} RPM, "
                f"{pcfg.rate_limit_tpm or '∞'} TPM"
            )

    # Initialize and sync API key pools
    from app.key_pool import init_key_pool_table, sync_pools_from_db

    await init_key_pool_table()
    await sync_pools_from_db()
    logger.info("API key pools initialized")

    # Load cache TTL overrides
    from app.cache import load_ttl_overrides

    await load_ttl_overrides()
    logger.info("Cache TTL overrides loaded")

    # Create services container and attach to app state
    app.state.services = AppServices(config_manager=config_manager)
    logger.info("Services container initialized")

    # Start request log batch writer
    request_log_queue = get_request_log_queue()
    await request_log_queue.start_writer()
    logger.info("Request log batch writer started")

    # Start background tasks
    global health_task, config_watch_task, cleanup_task
    health_task = asyncio.create_task(health_loop(config_manager))
    logger.info("Health check loop started")

    config_watch_task = asyncio.create_task(config_manager.start_watch_loop())
    logger.info("Configuration watch loop started")

    cleanup_task = asyncio.create_task(cleanup_loop())
    logger.info("Cleanup loop started")

    # Initialize telemetry (OTel tracing + Prometheus /metrics)
    from app.telemetry import init_telemetry

    init_telemetry(app)
    logger.info("Telemetry initialized")

    yield

    # Shutdown
    logger.info("Shutting down Very Open Router")

    # Stop request log batch writer and flush remaining entries
    request_log_queue = get_request_log_queue()
    await request_log_queue.stop_writer()
    logger.info("Request log batch writer stopped and flushed")

    # Cleanup HTTP client manager
    client_manager = await ProviderClientManager.get_instance()
    await client_manager.cleanup()
    logger.info("HTTP client manager cleaned up")

    # Cancel background tasks
    if health_task:
        health_task.cancel()
        with suppress(asyncio.CancelledError):
            await health_task

    if config_watch_task:
        config_manager.stop_watch()
        config_watch_task.cancel()
        with suppress(asyncio.CancelledError):
            await config_watch_task

    if cleanup_task:
        cleanup_task.cancel()
        with suppress(asyncio.CancelledError):
            await cleanup_task

    logger.info("Shutdown complete")


# Create FastAPI app
app = FastAPI(
    title="Very Open Router",
    description="Intelligent routing for multiple LLM providers",
    version=__version__,
    lifespan=lifespan,
)

# Register API routes
app.include_router(openai_router, tags=["OpenAI"])
app.include_router(anthropic_router, tags=["Anthropic"])

# Register admin routes if token is configured
if settings.router_admin_token:
    # R5: Refuse to start with placeholder admin token
    _PLACEHOLDER_TOKENS = {
        "change-me-to-a-secure-token",
        "change-me",
        "your-token-here",
    }
    _token = settings.router_admin_token.strip()
    if _token.lower() in _PLACEHOLDER_TOKENS or len(_token) < 16:
        raise RuntimeError(
            "ROUTER_ADMIN_TOKEN is set to a placeholder or is too short (min 16 chars). "
            "Generate a secure token: python3 -c \"import secrets; print(secrets.token_urlsafe(32))\""
        )

    # R5: Ephemeral cookie secret if not set
    if not settings.router_cookie_secret:
        import secrets as _secrets

        _ephemeral = _secrets.token_urlsafe(32)
        settings.router_cookie_secret = _ephemeral
        logger.warning(
            "ROUTER_COOKIE_SECRET not set; generated ephemeral secret. "
            "Sessions will not persist across container restarts."
        )

    from app.admin.api_routes import router as admin_api_router
    from app.admin.web_routes import router as admin_web_router

    app.include_router(admin_api_router, prefix="/admin/api", tags=["Admin API"])
    app.include_router(admin_web_router, tags=["Admin Web"])  # Routes already include /admin prefix
    logger.info("Admin console enabled at /admin")

    # Mount static files for admin console
    import os

    static_dir = os.path.join(os.path.dirname(__file__), "admin", "static")
    if os.path.exists(static_dir):
        app.mount("/admin/static", StaticFiles(directory=static_dir), name="admin_static")
else:
    logger.warning("Admin console disabled: ROUTER_ADMIN_TOKEN not set")


@app.get("/healthz")
async def healthz():
    """Health check endpoint for the gateway itself."""
    return {"status": "ok"}


@app.get("/health/strategies")
async def health_strategies():
    """Get latest health status for all providers."""
    states = await get_latest_states()
    return states


@app.get("/")
async def root():
    """Root endpoint with API info."""
    return {
        "name": "Very Open Router",
        "version": __version__,
        "endpoints": {
            "health": "/healthz",
            "provider_health": "/health/strategies",
            "openai_chat": "/v1/chat/completions",
            "openai_models": "/v1/models",
            "anthropic_messages": "/v1/messages",
            "anthropic_count_tokens": "/v1/messages/count_tokens",
            "anthropic_models": "/v1/models",
        },
    }
