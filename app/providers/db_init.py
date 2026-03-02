"""Database auto-initialization for providers.

This module automatically creates provider records in the database for
all registered providers that don't have records yet.
"""

import logging
from typing import Set

import aiosqlite

from app.providers.registry import get_all_provider_types, get_provider_schema

logger = logging.getLogger(__name__)


async def auto_initialize_providers(db_path: str) -> None:
    """Create database records for all registered providers.

    For each provider type in the registry:
    - If no record exists in database, create one
    - Set enabled=0 (disabled by default, requires manual configuration)
    - Generate unique provider_id from provider_type
    - Populate metadata with schema information

    Args:
        db_path: Path to SQLite database file
    """
    # Get all registered provider types
    provider_types = get_all_provider_types()
    if not provider_types:
        logger.warning("No provider types registered")
        return

    logger.info(f"Auto-initializing {len(provider_types)} provider types")

    from app.db import get_db_connection

    async with get_db_connection(db_path) as db:
        db.row_factory = aiosqlite.Row

        try:
            # Get existing provider types from database
            existing_types = await _get_existing_provider_types(db)
            logger.debug(f"Existing provider types in DB: {existing_types}")

            # Create records for new providers
            created_count = 0
            for provider_type in provider_types:
                if provider_type not in existing_types:
                    try:
                        await _create_provider_record(db, provider_type)
                        created_count += 1
                        logger.info(f"Created database record for provider: {provider_type}")
                    except Exception as e:
                        logger.error(
                            f"Failed to create record for {provider_type}: {e}", exc_info=True
                        )

            # Commit all changes
            await db.commit()

            if created_count > 0:
                logger.info(f"Auto-initialized {created_count} new provider(s)")
            else:
                logger.info("All providers already have database records")

        except Exception as e:
            logger.error(f"Error during provider auto-initialization: {e}", exc_info=True)
            raise


async def _get_existing_provider_types(db: aiosqlite.Connection) -> Set[str]:
    """Get set of provider types/IDs that already exist in database.

    Checks both provider_type and provider_id columns so that providers
    whose provider_id matches a registered type are not re-created
    (e.g., a "gemini" provider_id with provider_type="openai").
    """
    result = set()
    async with db.execute("SELECT provider_id, provider_type FROM providers") as cursor:
        rows = await cursor.fetchall()
        for row in rows:
            if row["provider_type"]:
                result.add(row["provider_type"])
            if row["provider_id"]:
                result.add(row["provider_id"])
    return result


async def _create_provider_record(db: aiosqlite.Connection, provider_type: str) -> None:
    """Create a new provider record in the database.

    Args:
        db: Database connection
        provider_type: Provider type identifier
    """
    import os

    schema = get_provider_schema(provider_type)

    # Generate provider_id (use provider_type as base)
    provider_id = provider_type

    # Get display name from schema if available
    display_name = schema.display_name if schema else provider_type.title()

    # Derive the API key env var name from the provider schema instead of a hardcoded map
    api_key_env = None
    if schema:
        for f in schema.config_fields:
            if f.name == "api_key" and f.env_var_name:
                api_key_env = f.env_var_name
                break

    has_secrets = False
    if api_key_env and os.environ.get(api_key_env):
        has_secrets = True
    elif provider_type == "ollama":
        has_secrets = True
    elif provider_type == "bedrock" and (
        os.environ.get("AWS_PROFILE") or os.environ.get("AWS_ACCESS_KEY_ID")
    ):
        has_secrets = True

    # Build metadata JSON
    metadata = {
        "provider_type": provider_type,
        "description": schema.description if schema else "",
        "supports_streaming": schema.supports_streaming if schema else False,
        "supports_tools": schema.supports_tools if schema else False,
        "supports_vision": schema.supports_vision if schema else False,
        "auth_method": schema.auth_method if schema else "api_key_header",
        "auto_initialized": True,
    }

    import time

    from app.config import settings as app_settings

    now = int(time.time())

    # Resolve base_url from schema defaults
    base_url = None
    if schema:
        for f in schema.config_fields:
            if f.name == "base_url" and f.default:
                base_url = f.default
                break

    # Resolve actual API key from env/settings
    api_key_value = None
    if api_key_env:
        api_key_value = os.environ.get(api_key_env)
        if api_key_value is None:
            settings_attr = api_key_env.lower()
            if hasattr(app_settings, settings_attr):
                api_key_value = getattr(app_settings, settings_attr)

    await db.execute(
        """
        INSERT OR IGNORE INTO providers (
            provider_id,
            provider_type,
            display_name,
            base_url,
            api_key,
            api_key_env,
            enabled,
            metadata,
            created_at,
            updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, json(?), ?, ?)
        """,
        (
            provider_id,
            provider_type,
            display_name,
            base_url,
            api_key_value,
            api_key_env,
            1 if has_secrets else 0,
            _json_dumps(metadata),
            now,
            now,
        ),
    )


def _json_dumps(obj: dict) -> str:
    """Serialize dict to JSON string.

    Args:
        obj: Dictionary to serialize

    Returns:
        JSON string
    """
    import json

    return json.dumps(obj)
