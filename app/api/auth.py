import hashlib
import secrets
import time
import aiosqlite
from typing import Optional, Dict, Any, Tuple
import app.config

async def verify_api_key(api_key: str) -> Optional[Dict[str, Any]]:
    """
    Verify an API key and return tenant info if valid.
    
    Keys are in format: vor_<prefix>_<random_string>
    """
    if not api_key:
        return None
        
    # Hash the full key for comparison
    hashed_key = hashlib.sha256(api_key.encode()).hexdigest()
    
    async with aiosqlite.connect(app.config.settings.database_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT id, name, enabled, quota_usd, used_usd
            FROM api_keys
            WHERE hashed_key = ?
        """, (hashed_key,)) as cursor:
            row = await cursor.fetchone()
            
            if not row:
                return None
                
            if not row['enabled']:
                return {"error": "API key disabled"}
                
            # Check quota
            if row['quota_usd'] is not None and row['used_usd'] >= row['quota_usd']:
                return {"error": "Quota exceeded"}
                
            # Update last used
            await db.execute("""
                UPDATE api_keys SET last_used_at = ? WHERE id = ?
            """, (int(time.time() * 1000), row['id']))
            await db.commit()
            
            return {
                "id": row['id'],
                "name": row['name'],
                "quota_usd": row['quota_usd'],
                "used_usd": row['used_usd']
            }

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
