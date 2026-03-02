import asyncio
import hashlib
import logging
import secrets
import time
from typing import Any, Dict, Optional, Tuple

import aiosqlite

import app.config
from app.db import get_db_connection

logger = logging.getLogger(__name__)


async def verify_api_key(api_key: str) -> Optional[Dict[str, Any]]:
    """
    Verify an API key and return tenant info if valid.

    Keys are in format: vor_<prefix>_<random_string>
    """
    if not api_key:
        return None

    # Hash the full key for comparison
    hashed_key = hashlib.sha256(api_key.encode()).hexdigest()

    async with get_db_connection(app.config.settings.database_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT id, name, enabled, quota_usd, used_usd
            FROM api_keys
            WHERE hashed_key = ?
        """,
            (hashed_key,),
        ) as cursor:
            row = await cursor.fetchone()

            if not row:
                return None

            if not row["enabled"]:
                return {"error": "API key disabled"}

            # Check quota
            if row["quota_usd"] is not None and row["used_usd"] >= row["quota_usd"]:
                return {"error": "Quota exceeded"}

            # Fire-and-forget last_used_at update (non-blocking)
            # This prevents SQLite write contention on every request
            key_id = row["id"]
            asyncio.create_task(update_api_key_last_used(key_id))

            return {
                "id": row["id"],
                "name": row["name"],
                "quota_usd": row["quota_usd"],
                "used_usd": row["used_usd"],
            }


async def update_api_key_last_used(key_id: int):
    """
    Update the last_used_at timestamp for an API key.

    This runs as a background task (fire-and-forget) to avoid blocking
    request processing. Errors are logged but don't fail the request.

    Args:
        key_id: API key ID to update
    """
    try:
        async with get_db_connection(app.config.settings.database_path) as db:
            await db.execute(
                """
                UPDATE api_keys SET last_used_at = ? WHERE id = ?
            """,
                (int(time.time() * 1000), key_id),
            )
            await db.commit()
    except Exception as e:
        # Log error but don't fail the request
        logger.error(f"Failed to update API key last_used_at: {e}")


def generate_api_key(name: str) -> Tuple[str, str]:
    """
    Generate a new API key and its hash.

    Returns: (raw_key, hashed_key)
    """
    prefix = secrets.token_hex(4)
    random_part = secrets.token_urlsafe(32)
    raw_key = f"vor_{prefix}_{random_part}"
    hashed_key = hashlib.sha256(raw_key.encode()).hexdigest()
    return raw_key, hashed_key


async def get_tenant(
    credentials=None,
) -> Dict[str, Any]:
    """Validate bearer token and return tenant info.

    Designed to be called from route-level dependency wrappers that
    first resolve ``credentials`` via ``Depends(HTTPBearer())``.
    """
    from fastapi import HTTPException

    if credentials is None:
        raise HTTPException(status_code=401, detail="Missing authorization header")
    tenant = await verify_api_key(credentials.credentials)
    if not tenant:
        raise HTTPException(status_code=401, detail="Invalid API key")
    if "error" in tenant:
        raise HTTPException(status_code=403, detail=tenant["error"])
    return tenant
