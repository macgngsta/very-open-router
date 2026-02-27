"""Database auto-initialization for providers.

This module automatically creates provider records in the database for
all registered providers that don't have records yet.
"""

import logging
import aiosqlite
from typing import Set
from pathlib import Path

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
                            f"Failed to create record for {provider_type}: {e}",
                            exc_info=True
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
    """Get set of provider_types that already exist in database.

    Args:
        db: Database connection

    Returns:
        Set of existing provider type strings
    """
    async with db.execute("SELECT provider_type FROM providers") as cursor:
        rows = await cursor.fetchall()
        return {row["provider_type"] for row in rows if row["provider_type"]}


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

    # Detect if secrets are present in environment
    env_vars = {
        "openai": "OPENAI_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
        "gemini": "GEMINI_API_KEY",
        "bedrock": "AWS_ACCESS_KEY_ID",
        "internal": "INTERNAL_API_KEY",
    }
    
    api_key_env = env_vars.get(provider_type)
    has_secrets = False
    if api_key_env and os.environ.get(api_key_env):
        has_secrets = True
    elif provider_type == "ollama":
        # Ollama doesn't usually need a secret, assume it's available if master switch is on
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

    # Insert record (enabled=1 if secrets found)
    await db.execute(
        """
        INSERT INTO providers (
            provider_id,
            provider_type,
            display_name,
            api_key_env,
            enabled,
            metadata
        ) VALUES (?, ?, ?, ?, ?, json(?))
        """,
        (
            provider_id,
            provider_type,
            display_name,
            api_key_env,
            1 if has_secrets else 0,
            _json_dumps(metadata),
        )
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
