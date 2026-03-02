"""Migration: Add api_key column to providers table.

Consolidates API key storage so keys can be stored directly in the DB
instead of requiring users to set environment variables. On upgrade,
backfills keys from environment variables / .env for existing providers.
"""

import os

from app.migrations.migration_manager import Migration


class ProviderApiKeyMigration(Migration):
    """Add api_key column to providers for direct key storage."""

    def __init__(self):
        super().__init__(version=2, name="provider_api_key")

    async def up(self, db):
        # Check if column already exists (CREATE TABLE may include it on fresh installs)
        cursor = await db.execute("PRAGMA table_info(providers)")
        columns = {row[1] for row in await cursor.fetchall()}
        if "api_key" not in columns:
            await db.execute("ALTER TABLE providers ADD COLUMN api_key TEXT")

        # Backfill: copy keys from env vars into db for existing providers
        from app.config import settings

        backfill = {
            "OPENAI_API_KEY": settings.openai_api_key,
            "ANTHROPIC_API_KEY": settings.anthropic_api_key,
            "GEMINI_API_KEY": settings.gemini_api_key,
            "INTERNAL_API_KEY": settings.internal_api_key,
        }

        for env_name, value in backfill.items():
            resolved = os.getenv(env_name) or value
            if resolved:
                await db.execute(
                    "UPDATE providers SET api_key = ? WHERE api_key_env = ? AND api_key IS NULL",
                    (resolved, env_name),
                )

        await db.commit()

    async def down(self, db):
        pass


migration = ProviderApiKeyMigration()
