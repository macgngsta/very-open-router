"""Database seeding and migration functions for LLM Gateway."""

import json
import logging
import time

from app.config import settings
from app.db import get_db_connection

logger = logging.getLogger(__name__)


async def seed_default_settings():
    """
    Create default app_settings entries.

    Seeds the following default settings:
    - routing.weights: Weights for routing score calculation
    - health.interval_seconds: Health check interval
    - health.timeout_ms: Health check timeout
    - classifier.enabled: Enable/disable request classifier
    - classifier.ollama_model: Model to use for classification
    - classifier.timeout_ms: Classifier request timeout
    - classifier.fallback_tier: Fallback tier when classification fails
    """
    logger.info("Seeding default settings...")

    default_settings = {
        "routing.weights": {
            "value": {"cost": 0.4, "latency": 0.3, "error_rate": 0.2, "health": 0.1},
            "description": "Weights for routing score calculation (cost, latency, error_rate, health)",
        },
        "health.interval_seconds": {
            "value": 1.0,
            "description": "Interval in seconds between health checks",
        },
        "health.timeout_ms": {
            "value": 600,
            "description": "Timeout in milliseconds for health check requests",
        },
        "classifier.enabled": {
            "value": True,
            "description": "Enable/disable request classification for tier selection",
        },
        "classifier.ollama_model": {
            "value": "llama3.2:latest",
            "description": "Ollama model to use for request classification",
        },
        "classifier.timeout_ms": {
            "value": 5000,
            "description": "Timeout in milliseconds for classifier requests",
        },
        "classifier.fallback_tier": {
            "value": "mid",
            "description": "Fallback tier when classification fails or is disabled",
        },
        # v0.2: Routing mode settings
        "routing.mode.global": {
            "value": "smart",
            "description": "Global routing mode: passthrough, failover, or smart",
        },
        "routing.mode.by_ingress": {
            "value": {"openai_chat": "smart", "anthropic_messages": "smart"},
            "description": "Routing mode per ingress protocol",
        },
        "routing.default_logical_model.by_ingress": {
            "value": {"openai_chat": "auto", "anthropic_messages": "auto"},
            "description": "Default logical model per ingress protocol",
        },
        "routing.passthrough.provider_by_ingress": {
            "value": {"openai_chat": "openai", "anthropic_messages": "anthropic"},
            "description": "Pass-through provider per ingress protocol",
        },
        "routing.passthrough.model_map.by_ingress": {
            "value": {"anthropic_messages": {}, "openai_chat": {}},
            "description": "Optional model name mapping for pass-through mode",
        },
        "routing.failover.retryable_status_codes": {
            "value": [429, 500, 502, 503, 504],
            "description": "HTTP status codes that trigger failover retry",
        },
        "routing.failover.non_retryable_status_codes": {
            "value": [400, 401, 403, 404, 422],
            "description": "HTTP status codes that stop failover immediately",
        },
        "routing.failover.per_attempt_timeout_ms": {
            "value": 120000,
            "description": "Timeout per attempt in failover mode (milliseconds)",
        },
        "routing.failover.max_attempts": {
            "value": 0,
            "description": "Maximum failover attempts (0 = no limit, use chain length)",
        },
        "routing.smart.weights": {
            "value": {"cost": 0.5, "latency": 0.3, "error": 0.2},
            "description": "Weights for smart routing score calculation",
        },
        "routing.smart.tier_fallback_order": {
            "value": ["local", "mid", "premium"],
            "description": "Tier fallback order for smart routing",
        },
        "routing.smart.classifier_enabled": {
            "value": True,
            "description": "Enable classifier for smart routing tier selection",
        },
        "routing.smart.classifier_timeout_ms": {
            "value": 400,
            "description": "Classifier timeout for smart routing (milliseconds)",
        },
        "routing.smart.fallback_tier_when_classifier_down": {
            "value": "mid",
            "description": "Fallback tier when classifier is unavailable",
        },
    }

    async with get_db_connection(settings.database_path) as db:
        for key, config in default_settings.items():
            # Check if setting already exists
            async with db.execute("SELECT key FROM app_settings WHERE key = ?", (key,)) as cursor:
                existing = await cursor.fetchone()

            if existing:
                logger.debug(f"Setting {key} already exists, skipping")
                continue

            value = config["value"]
            description = config["description"]

            # Determine value type and convert to string
            if isinstance(value, bool):
                value_type = "bool"
                value_str = "true" if value else "false"
            elif isinstance(value, int):
                value_type = "int"
                value_str = str(value)
            elif isinstance(value, float):
                value_type = "float"
                value_str = str(value)
            elif isinstance(value, (dict, list)):
                value_type = "json"
                value_str = json.dumps(value)
            else:
                value_type = "string"
                value_str = str(value)

            updated_at = int(time.time() * 1000)

            await db.execute(
                """
                INSERT INTO app_settings
                (key, value, value_type, description, updated_at, updated_by)
                VALUES (?, ?, ?, ?, ?, ?)
            """,
                (key, value_str, value_type, description, updated_at, "system"),
            )

            logger.info(f"Created default setting: {key}")

        await db.commit()

    logger.info("Default settings seeding complete")


async def migrate_model_registry():
    """
    One-time migration of hardcoded MODEL_REGISTRY from app/routing/router.py to database.

    This function:
    1. Creates providers from environment variables (openai, anthropic, ollama, bedrock, internal)
    2. Creates logical models for each tier (low, mid, high, auto)
    3. Creates candidates from MODEL_REGISTRY entries

    The hardcoded MODEL_REGISTRY will eventually be removed once the database
    becomes the source of truth.
    """
    logger.info("Migrating MODEL_REGISTRY to database...")

    # Hardcoded MODEL_REGISTRY from router.py
    MODEL_REGISTRY = {
        "openai": {
            "gpt-4o": {"tier": "high", "cost_per_1k_tokens": 0.005},
            "gpt-4o-mini": {"tier": "mid", "cost_per_1k_tokens": 0.00015},
            "gpt-3.5-turbo": {"tier": "low", "cost_per_1k_tokens": 0.0005},
        },
        "anthropic": {
            "claude-3-opus-20240229": {"tier": "high", "cost_per_1k_tokens": 0.015},
            "claude-3-5-sonnet-20241022": {"tier": "mid", "cost_per_1k_tokens": 0.003},
            "claude-3-haiku-20240307": {"tier": "low", "cost_per_1k_tokens": 0.00025},
        },
        "ollama": {
            "gemma3:270m": {"tier": "low", "cost_per_1k_tokens": 0.0},
            "qwen3:0.6b": {"tier": "mid", "cost_per_1k_tokens": 0.0},
            "gemma3:1b": {"tier": "mid", "cost_per_1k_tokens": 0.0},
            "llama3.2:latest": {"tier": "high", "cost_per_1k_tokens": 0.0},
        },
    }

    now = int(time.time() * 1000)

    async with get_db_connection(settings.database_path) as db:
        # Step 1: Create providers from environment variables
        providers_config = [
            {
                "provider_id": "openai",
                "provider_type": "openai",
                "display_name": "OpenAI",
                "base_url": settings.openai_base_url,
                "api_key_env": "OPENAI_API_KEY",
                "enabled": settings.openai_api_key is not None,
            },
            {
                "provider_id": "anthropic",
                "provider_type": "anthropic",
                "display_name": "Anthropic",
                "base_url": settings.anthropic_base_url,
                "api_key_env": "ANTHROPIC_API_KEY",
                "enabled": settings.anthropic_api_key is not None,
            },
            {
                "provider_id": "ollama",
                "provider_type": "ollama",
                "display_name": "Ollama",
                "base_url": settings.ollama_base_url,
                "api_key_env": None,
                "enabled": True,  # Ollama doesn't require API key
            },
            {
                "provider_id": "bedrock",
                "provider_type": "bedrock",
                "display_name": "AWS Bedrock",
                "base_url": None,
                "api_key_env": None,
                "region": settings.aws_region,
                "enabled": (
                    settings.aws_access_key_id is not None
                    and settings.aws_secret_access_key is not None
                ),
            },
            {
                "provider_id": "internal",
                "provider_type": "internal",
                "display_name": "Internal",
                "base_url": settings.internal_base_url,
                "api_key_env": "INTERNAL_API_KEY",
                "enabled": settings.internal_base_url is not None,
            },
        ]

        for provider_config in providers_config:
            # Check if provider already exists
            async with db.execute(
                "SELECT provider_id FROM providers WHERE provider_id = ?",
                (provider_config["provider_id"],),
            ) as cursor:
                existing = await cursor.fetchone()

            if existing:
                logger.debug(f"Provider {provider_config['provider_id']} already exists, skipping")
                continue

            await db.execute(
                """
                INSERT INTO providers (
                    provider_id, provider_type, display_name, base_url, api_key_env,
                    region, enabled, priority, max_retries, timeout_seconds,
                    rate_limit_rpm, rate_limit_tpm, metadata, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
                (
                    provider_config["provider_id"],
                    provider_config["provider_type"],
                    provider_config["display_name"],
                    provider_config.get("base_url"),
                    provider_config.get("api_key_env"),
                    provider_config.get("region"),
                    int(provider_config["enabled"]),
                    100,  # default priority
                    3,  # max_retries
                    30,  # timeout_seconds
                    None,  # rate_limit_rpm
                    None,  # rate_limit_tpm
                    None,  # metadata
                    now,
                    now,
                ),
            )

            logger.info(f"Created provider: {provider_config['provider_id']}")

        # Step 2: Create default logical models (will be handled by create_default_logical_models)
        # We'll call that function separately to avoid duplication

        # Step 3: Create candidates from MODEL_REGISTRY entries
        for provider_id, models in MODEL_REGISTRY.items():
            for model_id, model_config in models.items():
                tier = model_config["tier"]
                cost_per_1k = model_config.get("cost_per_1k_tokens", 0.0)

                # Map to logical model based on tier
                logical_model_mappings = {
                    "low": "low",
                    "mid": "mid",
                    "high": "high",
                }

                logical_model = logical_model_mappings.get(tier, "mid")

                # Check if candidate already exists
                async with db.execute(
                    """
                    SELECT id FROM model_candidates
                    WHERE logical_model = ? AND provider_id = ? AND provider_model_id = ?
                """,
                    (logical_model, provider_id, model_id),
                ) as cursor:
                    existing = await cursor.fetchone()

                if existing:
                    logger.debug(
                        f"Candidate {logical_model}/{provider_id}/{model_id} already exists, skipping"
                    )
                    continue

                # Note: Using same cost for both prompt and completion tokens
                # This is a simplification; real-world pricing often differs
                await db.execute(
                    """
                    INSERT INTO model_candidates (
                        logical_model, provider_id, provider_model_id, tier, priority,
                        enabled, cost_per_1k_prompt_tokens, cost_per_1k_completion_tokens,
                        max_tokens, supports_streaming, supports_tools, supports_vision,
                        metadata, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                    (
                        logical_model,
                        provider_id,
                        model_id,
                        tier,
                        100,  # priority
                        1,  # enabled
                        cost_per_1k,  # cost_per_1k_prompt_tokens
                        cost_per_1k,  # cost_per_1k_completion_tokens
                        None,  # max_tokens (provider-specific)
                        1,  # supports_streaming
                        0,  # supports_tools
                        0,  # supports_vision
                        None,  # metadata
                        now,
                        now,
                    ),
                )

                logger.info(f"Created candidate: {logical_model}/{provider_id}/{model_id}")

        await db.commit()

    logger.info("MODEL_REGISTRY migration complete")


async def create_default_logical_models():
    """
    Create default logical models.

    Creates the following logical models:
    - "auto": Automatically select best model based on request
    - "low": Low-cost models
    - "mid": Mid-tier models
    - "high": High-performance models
    """
    logger.info("Creating default logical models...")

    logical_models = [
        {
            "model_name": "auto",
            "display_name": "Auto",
            "description": "Automatically select best model based on request complexity",
            "tier": "mid",  # Default tier for auto; actual tier determined by classification
            "enabled": True,
        },
        {
            "model_name": "low",
            "display_name": "Low Cost",
            "description": "Low-cost models for simple tasks",
            "tier": "low",
            "enabled": True,
        },
        {
            "model_name": "mid",
            "display_name": "Mid-Tier",
            "description": "Mid-tier models balancing cost and performance",
            "tier": "mid",
            "enabled": True,
        },
        {
            "model_name": "high",
            "display_name": "High Performance",
            "description": "High-performance models for complex tasks",
            "tier": "high",
            "enabled": True,
        },
    ]

    now = int(time.time() * 1000)

    async with get_db_connection(settings.database_path) as db:
        for model in logical_models:
            # Check if logical model already exists
            async with db.execute(
                "SELECT model_name FROM logical_models WHERE model_name = ?", (model["model_name"],)
            ) as cursor:
                existing = await cursor.fetchone()

            if existing:
                logger.debug(f"Logical model {model['model_name']} already exists, skipping")
                continue

            await db.execute(
                """
                INSERT INTO logical_models (
                    model_name, display_name, description, tier, enabled,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
                (
                    model["model_name"],
                    model["display_name"],
                    model["description"],
                    model["tier"],
                    int(model["enabled"]),
                    now,
                    now,
                ),
            )

            logger.info(f"Created logical model: {model['model_name']}")

        await db.commit()

    logger.info("Default logical models creation complete")


async def init_seed_data():
    """
    Initialize database with default seed data.

    This function should be called during database initialization (from app/db.py's init_db()).
    It will:
    1. Seed default settings
    2. Create default logical models
    3. Migrate hardcoded MODEL_REGISTRY to database

    All functions are idempotent and safe to run multiple times.
    """
    logger.info("Initializing seed data...")

    try:
        # Order matters: settings first, then logical models, then registry migration
        await seed_default_settings()
        await create_default_logical_models()
        await migrate_model_registry()

        logger.info("Seed data initialization complete")
    except Exception as e:
        logger.error(f"Error initializing seed data: {e}", exc_info=True)
        raise
