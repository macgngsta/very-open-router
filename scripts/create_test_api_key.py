#!/usr/bin/env python3
"""Create a test API key for E2E testing."""

import asyncio
import hashlib
import secrets
import time

import aiosqlite

DB_PATH = "./data/router.sqlite"


async def create_test_key():
    """Create a test API key."""
    # Generate a random API key
    raw_key = f"test-{secrets.token_urlsafe(32)}"

    # Hash the key for storage
    hashed_key = hashlib.sha256(raw_key.encode()).hexdigest()

    # Get key prefix (first 8 chars)
    key_prefix = raw_key[:8]

    now = int(time.time() * 1_000_000)

    async with aiosqlite.connect(DB_PATH) as db:
        # Insert the API key
        await db.execute(
            """
            INSERT INTO api_keys (
                key_prefix, hashed_key, name,
                enabled, quota_usd, used_usd,
                created_at, updated_at
            ) VALUES (?, ?, ?, 1, NULL, 0, ?, ?)
        """,
            (key_prefix, hashed_key, "E2E Test Key", now, now),
        )

        await db.commit()

        print("✓ Test API key created successfully!")
        print()
        print("=" * 80)
        print("API KEY (save this - it won't be shown again):")
        print("=" * 80)
        print()
        print(f"  {raw_key}")
        print()
        print("=" * 80)
        print()
        print("Add this to your test script or use it with curl:")
        print()
        print("  curl -H 'Authorization: Bearer test-...' \\")
        print("       http://localhost:8080/v1/chat/completions \\")
        print("       -d '{...}'")
        print()
        print("To save for testing, create .env.test:")
        print()
        print(f"  echo 'TEST_API_KEY={raw_key}' > .env.test")
        print()


async def main():
    """Main function."""
    import sys
    from pathlib import Path

    db_path = Path(DB_PATH)
    if not db_path.exists():
        print(f"ERROR: Database not found at {DB_PATH}")
        print("Please start the server first to initialize the database.")
        sys.exit(1)

    await create_test_key()


if __name__ == "__main__":
    asyncio.run(main())
