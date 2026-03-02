"""Per-provider API key pool with round-robin selection.

Providers can have multiple API keys configured.  The pool rotates through
them on each request so that rate limits are spread across keys.

Keys are stored in the ``provider_key_pool`` table (config DB).  On startup
and config reload the pools are synced.

Usage from adapters:

    from app.key_pool import key_pool

    api_key = key_pool.next_key("openai")
    # If pool is empty, returns None → adapter falls back to its default key
"""

import logging
import time
from itertools import cycle
from threading import Lock
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


class _ProviderPool:
    """Thread-safe round-robin key iterator for a single provider."""

    def __init__(self, keys: List[str]):
        self._keys = list(keys)
        self._cycle = cycle(self._keys) if self._keys else None
        self._lock = Lock()

    def next(self) -> Optional[str]:
        if self._cycle is None:
            return None
        with self._lock:
            return next(self._cycle)

    @property
    def size(self) -> int:
        return len(self._keys)


class KeyPool:
    """Global key pool manager across all providers."""

    def __init__(self):
        self._pools: Dict[str, _ProviderPool] = {}
        self._lock = Lock()

    def configure(self, provider_id: str, keys: List[str]):
        """Set or replace the key pool for a provider."""
        with self._lock:
            self._pools[provider_id] = _ProviderPool(keys)
        if keys:
            logger.info(f"Key pool for {provider_id}: {len(keys)} keys configured")

    def next_key(self, provider_id: str) -> Optional[str]:
        """Get the next API key for a provider via round-robin.

        Returns None if no pool is configured (adapter uses its default key).
        """
        with self._lock:
            pool = self._pools.get(provider_id)
        if pool is None:
            return None
        return pool.next()

    def get_stats(self, provider_id: str) -> dict:
        with self._lock:
            pool = self._pools.get(provider_id)
        return {"provider_id": provider_id, "pool_size": pool.size if pool else 0}

    def get_all_stats(self) -> Dict[str, dict]:
        with self._lock:
            return {pid: {"pool_size": pool.size} for pid, pool in self._pools.items()}


# Singleton
key_pool = KeyPool()


# ---------------------------------------------------------------------------
# DB helpers for the provider_key_pool table
# ---------------------------------------------------------------------------


async def init_key_pool_table():
    """Create the provider_key_pool table in the config DB."""
    from app.config import settings
    from app.db import get_db_connection

    async with get_db_connection(settings.database_path) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS provider_key_pool (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider_id TEXT NOT NULL,
                api_key TEXT NOT NULL,
                label TEXT,
                enabled INTEGER NOT NULL DEFAULT 1,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )
        """)
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_key_pool_provider "
            "ON provider_key_pool(provider_id, enabled)"
        )
        await db.commit()


async def sync_pools_from_db():
    """Load key pools from the database into the in-memory singleton."""
    from app.config import settings
    from app.db import get_db_connection

    async with get_db_connection(settings.database_path) as db:
        cursor = await db.execute(
            "SELECT provider_id, api_key FROM provider_key_pool WHERE enabled = 1 "
            "ORDER BY provider_id, id"
        )
        rows = await cursor.fetchall()

    pools: Dict[str, List[str]] = {}
    for provider_id, api_key in rows:
        pools.setdefault(provider_id, []).append(api_key)

    for provider_id, keys in pools.items():
        key_pool.configure(provider_id, keys)

    if pools:
        logger.info(f"Key pools synced: {', '.join(f'{k}({len(v)})' for k, v in pools.items())}")


async def add_key(provider_id: str, api_key: str, label: Optional[str] = None) -> dict:
    from app.config import settings
    from app.db import get_db_connection

    now = int(time.time() * 1000)
    async with get_db_connection(settings.database_path) as db:
        cursor = await db.execute(
            """
            INSERT INTO provider_key_pool (provider_id, api_key, label, enabled, created_at, updated_at)
            VALUES (?, ?, ?, 1, ?, ?)
            """,
            (provider_id, api_key, label, now, now),
        )
        await db.commit()
        key_id = cursor.lastrowid

    await sync_pools_from_db()
    return {"id": key_id, "provider_id": provider_id, "label": label}


async def remove_key(key_id: int) -> bool:
    from app.config import settings
    from app.db import get_db_connection

    async with get_db_connection(settings.database_path) as db:
        cursor = await db.execute("DELETE FROM provider_key_pool WHERE id = ?", (key_id,))
        await db.commit()
        deleted = cursor.rowcount > 0

    if deleted:
        await sync_pools_from_db()
    return deleted


async def list_keys(provider_id: Optional[str] = None) -> list:
    from app.config import settings
    from app.db import get_db_connection

    async with get_db_connection(settings.database_path) as db:
        if provider_id:
            cursor = await db.execute(
                "SELECT id, provider_id, label, enabled, created_at FROM provider_key_pool "
                "WHERE provider_id = ? ORDER BY id",
                (provider_id,),
            )
        else:
            cursor = await db.execute(
                "SELECT id, provider_id, label, enabled, created_at FROM provider_key_pool ORDER BY provider_id, id"
            )
        rows = await cursor.fetchall()
        cols = [d[0] for d in cursor.description]
        return [dict(zip(cols, r)) for r in rows]
