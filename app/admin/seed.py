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
            "value": "passthrough",
            "description": "Global routing mode: passthrough, failover, or smart",
        },
        "routing.mode.by_ingress": {
            "value": {"openai_chat": "passthrough", "anthropic_messages": "passthrough"},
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
        "routing.passthrough.model_override.by_ingress": {
            "value": {"openai_chat": "", "anthropic_messages": ""},
            "description": "Force ALL requests for an ingress to a single model (overrides per-model mapping)",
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

    MODEL_REGISTRY = {
        "openai": {
            "gpt-4o": {
                "tier": "high",
                "cost_per_1k_tokens": 0.0025,
                "streaming": True,
                "tools": True,
                "vision": True,
            },
            "gpt-4o-mini": {
                "tier": "mid",
                "cost_per_1k_tokens": 0.00015,
                "streaming": True,
                "tools": True,
                "vision": True,
            },
            "o3-mini": {
                "tier": "high",
                "cost_per_1k_tokens": 0.0011,
                "streaming": True,
                "tools": True,
                "vision": False,
            },
        },
        "anthropic": {
            "claude-sonnet-4-20250514": {
                "tier": "high",
                "cost_per_1k_tokens": 0.003,
                "streaming": True,
                "tools": True,
                "vision": True,
            },
            "claude-3-5-haiku-20241022": {
                "tier": "mid",
                "cost_per_1k_tokens": 0.0008,
                "streaming": True,
                "tools": True,
                "vision": True,
            },
        },
        "gemini": {
            "gemini-2.0-flash": {
                "tier": "mid",
                "cost_per_1k_tokens": 0.0001,
                "streaming": True,
                "tools": True,
                "vision": True,
            },
            "gemini-1.5-pro": {
                "tier": "high",
                "cost_per_1k_tokens": 0.00125,
                "streaming": True,
                "tools": True,
                "vision": True,
            },
            "gemini-1.5-flash": {
                "tier": "low",
                "cost_per_1k_tokens": 0.000075,
                "streaming": True,
                "tools": True,
                "vision": True,
            },
        },
        "bedrock": {
            "us.anthropic.claude-sonnet-4-20250514-v1:0": {
                "tier": "high",
                "cost_per_1k_tokens": 0.003,
                "streaming": True,
                "tools": True,
                "vision": True,
            },
            "us.anthropic.claude-3-5-haiku-20241022-v1:0": {
                "tier": "mid",
                "cost_per_1k_tokens": 0.0008,
                "streaming": True,
                "tools": True,
                "vision": True,
            },
        },
        "ollama": {
            "llama3.2:latest": {
                "tier": "mid",
                "cost_per_1k_tokens": 0.0,
                "streaming": True,
                "tools": False,
                "vision": False,
            },
        },
        "groq": {
            "llama-3.3-70b-versatile": {
                "tier": "mid",
                "cost_per_1k_tokens": 0.00059,
                "streaming": True,
                "tools": True,
                "vision": False,
            },
            "llama-3.1-8b-instant": {
                "tier": "low",
                "cost_per_1k_tokens": 0.00005,
                "streaming": True,
                "tools": True,
                "vision": False,
            },
        },
        "together": {
            "meta-llama/Llama-3.3-70B-Instruct-Turbo": {
                "tier": "mid",
                "cost_per_1k_tokens": 0.00088,
                "streaming": True,
                "tools": True,
                "vision": False,
            },
            "deepseek-ai/DeepSeek-R1": {
                "tier": "high",
                "cost_per_1k_tokens": 0.003,
                "streaming": True,
                "tools": False,
                "vision": False,
            },
        },
        "mistral": {
            "mistral-large-latest": {
                "tier": "high",
                "cost_per_1k_tokens": 0.002,
                "streaming": True,
                "tools": True,
                "vision": False,
            },
            "mistral-small-latest": {
                "tier": "mid",
                "cost_per_1k_tokens": 0.0002,
                "streaming": True,
                "tools": True,
                "vision": False,
            },
        },
        "deepseek": {
            "deepseek-chat": {
                "tier": "mid",
                "cost_per_1k_tokens": 0.00014,
                "streaming": True,
                "tools": True,
                "vision": False,
            },
            "deepseek-reasoner": {
                "tier": "high",
                "cost_per_1k_tokens": 0.00055,
                "streaming": True,
                "tools": False,
                "vision": False,
            },
        },
    }

    now = int(time.time() * 1000)

    async with get_db_connection(settings.database_path) as db:

        def _compat_provider(pid, name, key_attr, env_name, url=None, url_env=None):
            """Helper for OpenAI-compatible providers."""
            api_key = getattr(settings, key_attr, None)
            return {
                "provider_id": pid,
                "provider_type": pid,
                "display_name": name,
                "base_url": url,
                "api_key": api_key,
                "api_key_env": env_name,
                "enabled": api_key is not None,
            }

        bedrock_has_creds = (
            settings.aws_profile is not None or settings.aws_access_key_id is not None
        )
        if not bedrock_has_creds:
            try:
                import os

                import boto3

                profile = os.environ.get("AWS_PROFILE")
                session = boto3.Session(profile_name=profile) if profile else boto3.Session()
                session.client("sts").get_caller_identity()
                bedrock_has_creds = True
            except Exception:
                pass

        providers_config = [
            {
                "provider_id": "openai",
                "provider_type": "openai",
                "display_name": "OpenAI",
                "base_url": settings.openai_base_url,
                "api_key": settings.openai_api_key,
                "api_key_env": "OPENAI_API_KEY",
                "enabled": settings.openai_api_key is not None,
            },
            {
                "provider_id": "anthropic",
                "provider_type": "anthropic",
                "display_name": "Anthropic",
                "base_url": settings.anthropic_base_url,
                "api_key": settings.anthropic_api_key,
                "api_key_env": "ANTHROPIC_API_KEY",
                "enabled": settings.anthropic_api_key is not None,
            },
            {
                "provider_id": "gemini",
                "provider_type": "gemini",
                "display_name": "Google Gemini",
                "base_url": settings.gemini_base_url,
                "api_key": settings.gemini_api_key,
                "api_key_env": "GEMINI_API_KEY",
                "enabled": settings.gemini_api_key is not None,
            },
            {
                "provider_id": "ollama",
                "provider_type": "ollama",
                "display_name": "Ollama",
                "base_url": settings.ollama_base_url,
                "api_key": None,
                "api_key_env": None,
                "enabled": True,
            },
            {
                "provider_id": "bedrock",
                "provider_type": "bedrock",
                "display_name": "AWS Bedrock",
                "base_url": None,
                "api_key": None,
                "api_key_env": None,
                "region": settings.aws_region,
                "enabled": bedrock_has_creds,
            },
            {
                "provider_id": "azure_openai",
                "provider_type": "azure_openai",
                "display_name": "Azure OpenAI",
                "base_url": settings.azure_openai_endpoint,
                "api_key": settings.azure_openai_api_key,
                "api_key_env": "AZURE_OPENAI_API_KEY",
                "enabled": settings.azure_openai_api_key is not None,
            },
            _compat_provider("groq", "Groq", "groq_api_key", "GROQ_API_KEY"),
            _compat_provider("together", "Together AI", "together_api_key", "TOGETHER_API_KEY"),
            _compat_provider("fireworks", "Fireworks AI", "fireworks_api_key", "FIREWORKS_API_KEY"),
            _compat_provider("mistral", "Mistral AI", "mistral_api_key", "MISTRAL_API_KEY"),
            _compat_provider("deepseek", "DeepSeek", "deepseek_api_key", "DEEPSEEK_API_KEY"),
            _compat_provider("xai", "xAI (Grok)", "xai_api_key", "XAI_API_KEY"),
            _compat_provider(
                "openrouter", "OpenRouter", "openrouter_api_key", "OPENROUTER_API_KEY"
            ),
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
                    provider_id, provider_type, display_name, base_url,
                    api_key, api_key_env,
                    region, enabled, priority, max_retries, timeout_seconds,
                    rate_limit_rpm, rate_limit_tpm, metadata, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
                (
                    provider_config["provider_id"],
                    provider_config["provider_type"],
                    provider_config["display_name"],
                    provider_config.get("base_url"),
                    provider_config.get("api_key"),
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
                    "low": "fast",
                    "mid": "balanced",
                    "high": "powerful",
                    "ultra": "frontier",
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
                        cost_per_1k,
                        cost_per_1k,
                        None,  # max_tokens
                        int(model_config.get("streaming", True)),
                        int(model_config.get("tools", False)),
                        int(model_config.get("vision", False)),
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
    - "fast": Quick, cheap models
    - "balanced": General-purpose models
    - "powerful": High-performance models
    - "frontier": Most capable models
    - "tools": Function calling models
    - "vision": Image understanding models
    - "thinking": Reasoning models
    - "embedding": Text embedding models
    """
    logger.info("Creating default logical models...")

    logical_models = [
        {
            "model_name": "auto",
            "display_name": "Auto",
            "description": "Automatically select best model based on request complexity",
            "tier": "mid",
            "enabled": True,
        },
        {
            "model_name": "fast",
            "display_name": "Fast",
            "description": "Quick, cheap models for simple tasks",
            "tier": "low",
            "enabled": True,
        },
        {
            "model_name": "balanced",
            "display_name": "Balanced",
            "description": "General-purpose models balancing cost and performance",
            "tier": "mid",
            "enabled": True,
        },
        {
            "model_name": "powerful",
            "display_name": "Powerful",
            "description": "High-performance models for complex tasks",
            "tier": "high",
            "enabled": True,
        },
        {
            "model_name": "frontier",
            "display_name": "Frontier",
            "description": "Most capable cutting-edge models",
            "tier": "ultra",
            "enabled": True,
        },
        {
            "model_name": "tools",
            "display_name": "Tools",
            "description": "Models optimized for function calling",
            "tier": "mid",
            "enabled": True,
        },
        {
            "model_name": "vision",
            "display_name": "Vision",
            "description": "Models with image understanding",
            "tier": "mid",
            "enabled": True,
        },
        {
            "model_name": "thinking",
            "display_name": "Thinking",
            "description": "Models with reasoning and chain-of-thought",
            "tier": "high",
            "enabled": True,
        },
        {
            "model_name": "embedding",
            "display_name": "Embedding",
            "description": "Text embedding models",
            "tier": "low",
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
        logger.error(
            "Startup cannot continue. If your database is corrupt or has schema "
            "issues, try deleting the database file and restarting. "
            "The database will be recreated with fresh tables and seed data."
        )
        raise SystemExit(1) from e
