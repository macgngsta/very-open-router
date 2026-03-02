"""Per-provider API key pool with weighted round-robin, 429 cooldowns, and
auto-disable on auth failure.

Providers can have multiple API keys configured.  The pool rotates through
them proportionally to their weight, skipping keys that are in 429 cooldown
or disabled due to auth errors.

Keys are stored in the ``provider_key_pool`` table (config DB).  On startup
and config reload the pools are synced.

Usage from adapters:

    from app.key_pool import key_pool

    api_key = key_pool.next_key("openai")
    # If pool is empty, returns None → adapter falls back to its default key

Error feedback:

    key_pool.report_key_error("openai", api_key, status_code=429, retry_after=30)
    key_pool.report_key_error("openai", api_key, status_code=401)
"""

import logging
import time
from dataclasses import dataclass
from threading import Lock
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

DEFAULT_429_COOLDOWN = 60  # seconds, used when no Retry-After header


@dataclass
class _KeyEntry:
    key: str
    weight: int = 1
    label: Optional[str] = None
    db_id: Optional[int] = None
    disabled: bool = False
    disabled_reason: Optional[str] = None
    cooldown_until: float = 0.0  # epoch timestamp

    @property
    def available(self) -> bool:
        if self.disabled:
            return False
        if self.cooldown_until > time.time():
            return False
        return True


class _ProviderPool:
    """Thread-safe weighted round-robin key iterator for a single provider.

    Weights are implemented by expanding the rotation list: a key with
    weight 3 appears 3 times for every 1 appearance of a weight-1 key.
    """

    def __init__(self, entries: List[_KeyEntry]):
        self._entries: List[_KeyEntry] = list(entries)
        self._key_map: Dict[str, _KeyEntry] = {e.key: e for e in self._entries}
        self._idx = 0
        self._lock = Lock()

        # Build weighted rotation order
        self._rotation: List[_KeyEntry] = []
        for entry in self._entries:
            self._rotation.extend([entry] * max(1, entry.weight))

    def next(self) -> Optional[str]:
        """Return the next available key, skipping disabled/cooled-down keys.

        Returns None if no key is available right now.
        """
        if not self._rotation:
            return None

        with self._lock:
            n = len(self._rotation)
            for _ in range(n):
                entry = self._rotation[self._idx % n]
                self._idx = (self._idx + 1) % n
                if entry.available:
                    return entry.key
            # All keys are exhausted — find the one with the shortest cooldown
            soonest = self._soonest_available()
            if soonest:
                return soonest.key
            return None

    def _soonest_available(self) -> Optional[_KeyEntry]:
        """Among non-disabled entries, return the one whose cooldown expires soonest."""
        best = None
        for entry in self._entries:
            if entry.disabled:
                continue
            if best is None or entry.cooldown_until < best.cooldown_until:
                best = entry
        return best

    def report_error(self, key: str, status_code: int, retry_after: Optional[int] = None):
        """React to an error from the upstream provider for this key."""
        with self._lock:
            entry = self._key_map.get(key)
            if entry is None:
                return

            if status_code in (401, 403):
                entry.disabled = True
                entry.disabled_reason = f"HTTP {status_code} — key invalid or revoked"
                logger.warning(
                    f"Key pool: disabled key (label={entry.label}, id={entry.db_id}) "
                    f"for provider due to {status_code}"
                )
            elif status_code == 429:
                cooldown = retry_after if retry_after and retry_after > 0 else DEFAULT_429_COOLDOWN
                entry.cooldown_until = time.time() + cooldown
                logger.info(
                    f"Key pool: key (label={entry.label}, id={entry.db_id}) "
                    f"in 429 cooldown for {cooldown}s"
                )

    def re_enable(self, key: str):
        """Manually re-enable a disabled key (e.g. after replacing it)."""
        with self._lock:
            entry = self._key_map.get(key)
            if entry:
                entry.disabled = False
                entry.disabled_reason = None
                entry.cooldown_until = 0.0

    @property
    def size(self) -> int:
        return len(self._entries)

    @property
    def available_count(self) -> int:
        return sum(1 for e in self._entries if e.available)

    def get_key_statuses(self) -> List[dict]:
        """Return per-key status for admin visibility (keys are masked)."""
        now = time.time()
        statuses = []
        for e in self._entries:
            remaining_cooldown = max(0, e.cooldown_until - now)
            statuses.append(
                {
                    "db_id": e.db_id,
                    "label": e.label,
                    "weight": e.weight,
                    "disabled": e.disabled,
                    "disabled_reason": e.disabled_reason,
                    "cooldown_remaining_s": round(remaining_cooldown, 1)
                    if remaining_cooldown > 0
                    else 0,
                    "available": e.available,
                    "key_suffix": f"...{e.key[-4:]}" if len(e.key) >= 4 else "****",
                }
            )
        return statuses


class KeyPool:
    """Global key pool manager across all providers."""

    def __init__(self):
        self._pools: Dict[str, _ProviderPool] = {}
        self._lock = Lock()

    def configure(self, provider_id: str, entries: List[_KeyEntry]):
        """Set or replace the key pool for a provider."""
        with self._lock:
            self._pools[provider_id] = _ProviderPool(entries)
        if entries:
            total_weight = sum(e.weight for e in entries)
            logger.info(
                f"Key pool for {provider_id}: {len(entries)} keys, total weight {total_weight}"
            )

    def next_key(self, provider_id: str) -> Optional[str]:
        """Get the next API key for a provider via weighted round-robin.

        Returns None if no pool is configured (adapter uses its default key).
        """
        with self._lock:
            pool = self._pools.get(provider_id)
        if pool is None:
            return None
        return pool.next()

    def report_key_error(
        self,
        provider_id: str,
        api_key: str,
        status_code: int,
        retry_after: Optional[int] = None,
    ):
        """Report an error for a specific key so the pool can react."""
        with self._lock:
            pool = self._pools.get(provider_id)
        if pool is None:
            return
        pool.report_error(api_key, status_code, retry_after)

    def get_stats(self, provider_id: str) -> dict:
        with self._lock:
            pool = self._pools.get(provider_id)
        if pool is None:
            return {"provider_id": provider_id, "pool_size": 0, "available": 0, "keys": []}
        return {
            "provider_id": provider_id,
            "pool_size": pool.size,
            "available": pool.available_count,
            "keys": pool.get_key_statuses(),
        }

    def get_all_stats(self) -> Dict[str, dict]:
        with self._lock:
            providers = list(self._pools.keys())
        return {pid: self.get_stats(pid) for pid in providers}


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
                weight INTEGER NOT NULL DEFAULT 1,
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
            "SELECT id, provider_id, api_key, label, weight FROM provider_key_pool "
            "WHERE enabled = 1 ORDER BY provider_id, id"
        )
        rows = await cursor.fetchall()

    pools: Dict[str, List[_KeyEntry]] = {}
    for db_id, provider_id, api_key, label, weight in rows:
        entry = _KeyEntry(key=api_key, weight=weight or 1, label=label, db_id=db_id)
        pools.setdefault(provider_id, []).append(entry)

    for provider_id, entries in pools.items():
        key_pool.configure(provider_id, entries)

    if pools:
        logger.info(
            f"Key pools synced: {', '.join(f'{k}({len(v)} keys)' for k, v in pools.items())}"
        )


async def add_key(
    provider_id: str,
    api_key: str,
    label: Optional[str] = None,
    weight: int = 1,
) -> dict:
    from app.config import settings
    from app.db import get_db_connection

    now = int(time.time() * 1000)
    async with get_db_connection(settings.database_path) as db:
        cursor = await db.execute(
            """
            INSERT INTO provider_key_pool
                (provider_id, api_key, label, weight, enabled, created_at, updated_at)
            VALUES (?, ?, ?, ?, 1, ?, ?)
            """,
            (provider_id, api_key, label, weight, now, now),
        )
        await db.commit()
        key_id = cursor.lastrowid

    await sync_pools_from_db()
    return {"id": key_id, "provider_id": provider_id, "label": label, "weight": weight}


async def update_key(key_id: int, data: dict) -> Optional[dict]:
    from app.config import settings
    from app.db import get_db_connection

    now = int(time.time() * 1000)
    fields = []
    values = []
    for col in ["label", "weight", "enabled"]:
        if col in data:
            fields.append(f"{col} = ?")
            values.append(data[col])
    if not fields:
        return None
    fields.append("updated_at = ?")
    values.append(now)
    values.append(key_id)

    async with get_db_connection(settings.database_path) as db:
        await db.execute(
            f"UPDATE provider_key_pool SET {', '.join(fields)} WHERE id = ?",
            values,
        )
        await db.commit()

    await sync_pools_from_db()
    return {"id": key_id, **data}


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
                "SELECT id, provider_id, label, weight, enabled, created_at "
                "FROM provider_key_pool WHERE provider_id = ? ORDER BY id",
                (provider_id,),
            )
        else:
            cursor = await db.execute(
                "SELECT id, provider_id, label, weight, enabled, created_at "
                "FROM provider_key_pool ORDER BY provider_id, id"
            )
        rows = await cursor.fetchall()
        cols = [d[0] for d in cursor.description]
        return [dict(zip(cols, r)) for r in rows]
