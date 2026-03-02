#!/usr/bin/env python3
"""
Setup script to configure all providers for E2E testing.

This script will:
1. Enable OpenAI provider (for Codex)
2. Add Gemini provider
3. Configure model candidates for all providers
4. Verify configuration
"""

import asyncio
import sys
import time
from pathlib import Path

import aiosqlite

DB_PATH = "./data/router.sqlite"


async def enable_openai_provider():
    """Enable the OpenAI provider"""
    print("Enabling OpenAI provider (for Codex)...")
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            UPDATE providers
            SET enabled = 1,
                updated_at = ?
            WHERE provider_id = 'openai'
        """,
            (int(time.time() * 1_000_000),),
        )
        await db.commit()
        print("✓ OpenAI provider enabled")


async def add_gemini_provider():
    """Add Gemini provider (uses OpenAI-compatible API)"""
    print("Adding Gemini provider...")
    async with aiosqlite.connect(DB_PATH) as db:
        # Check if gemini provider exists
        cursor = await db.execute("SELECT provider_id FROM providers WHERE provider_id = 'gemini'")
        existing = await cursor.fetchone()

        now = int(time.time() * 1_000_000)

        if existing:
            print("  Gemini provider already exists, updating...")
            await db.execute(
                """
                UPDATE providers
                SET provider_type = 'openai',
                    display_name = 'Google Gemini',
                    base_url = 'https://generativelanguage.googleapis.com/v1beta',
                    api_key_env = 'GEMINI_API_KEY',
                    enabled = 1,
                    updated_at = ?
                WHERE provider_id = 'gemini'
            """,
                (now,),
            )
        else:
            print("  Creating new Gemini provider...")
            await db.execute(
                """
                INSERT INTO providers (
                    provider_id, provider_type, display_name,
                    base_url, api_key_env, enabled,
                    priority, max_retries, timeout_seconds,
                    created_at, updated_at
                ) VALUES (
                    'gemini', 'openai', 'Google Gemini',
                    'https://generativelanguage.googleapis.com/v1beta', 'GEMINI_API_KEY', 1,
                    100, 3, 30,
                    ?, ?
                )
            """,
                (now, now),
            )

        await db.commit()
        print("✓ Gemini provider configured")


async def add_gemini_models():
    """Add Gemini model candidates"""
    print("Adding Gemini model candidates...")
    async with aiosqlite.connect(DB_PATH) as db:
        now = int(time.time() * 1_000_000)

        # Gemini models to add
        models = [
            # (logical_model, provider_model_id, tier, priority, cost_prompt, cost_completion)
            ("high", "gemini-1.5-pro", "high", 90, 0.00125, 0.00500),  # $1.25 / $5.00 per 1M tokens
            ("mid", "gemini-1.5-flash", "mid", 90, 0.00025, 0.00100),  # $0.25 / $1.00 per 1M tokens
            (
                "low",
                "gemini-1.5-flash-8b",
                "low",
                90,
                0.00010,
                0.00040,
            ),  # $0.10 / $0.40 per 1M tokens
        ]

        for (
            logical_model,
            provider_model_id,
            tier,
            priority,
            cost_prompt,
            cost_completion,
        ) in models:
            # Check if exists
            cursor = await db.execute(
                """
                SELECT id FROM model_candidates
                WHERE logical_model = ? AND provider_id = 'gemini' AND provider_model_id = ?
            """,
                (logical_model, provider_model_id),
            )
            existing = await cursor.fetchone()

            if existing:
                print(f"  Updating {logical_model} -> gemini/{provider_model_id}")
                await db.execute(
                    """
                    UPDATE model_candidates
                    SET tier = ?,
                        priority = ?,
                        cost_per_1k_prompt_tokens = ?,
                        cost_per_1k_completion_tokens = ?,
                        supports_streaming = 1,
                        supports_tools = 1,
                        enabled = 1,
                        updated_at = ?
                    WHERE id = ?
                """,
                    (tier, priority, cost_prompt, cost_completion, now, existing[0]),
                )
            else:
                print(f"  Adding {logical_model} -> gemini/{provider_model_id}")
                await db.execute(
                    """
                    INSERT INTO model_candidates (
                        logical_model, provider_id, provider_model_id,
                        tier, priority, enabled,
                        cost_per_1k_prompt_tokens, cost_per_1k_completion_tokens,
                        supports_streaming, supports_tools, supports_vision,
                        created_at, updated_at
                    ) VALUES (?, 'gemini', ?, ?, ?, 1, ?, ?, 1, 1, 1, ?, ?)
                """,
                    (
                        logical_model,
                        provider_model_id,
                        tier,
                        priority,
                        cost_prompt,
                        cost_completion,
                        now,
                        now,
                    ),
                )

        await db.commit()
        print("✓ Gemini models configured")


async def add_codex_models():
    """Add Codex-specific OpenAI models"""
    print("Adding Codex model candidates...")
    async with aiosqlite.connect(DB_PATH) as db:
        now = int(time.time() * 1_000_000)

        # Check if gpt-4o exists for high tier
        cursor = await db.execute("""
            SELECT id FROM model_candidates
            WHERE logical_model = 'high' AND provider_id = 'openai' AND provider_model_id = 'gpt-4o'
        """)
        if await cursor.fetchone():
            print("  OpenAI models already configured")
        else:
            print("  Adding gpt-4o for high tier")
            await db.execute(
                """
                INSERT INTO model_candidates (
                    logical_model, provider_id, provider_model_id,
                    tier, priority, enabled,
                    cost_per_1k_prompt_tokens, cost_per_1k_completion_tokens,
                    supports_streaming, supports_tools, supports_vision,
                    created_at, updated_at
                ) VALUES ('high', 'openai', 'gpt-4o', 'high', 100, 1,
                          0.00250, 0.01000, 1, 1, 1, ?, ?)
            """,
                (now, now),
            )
            await db.commit()
            print("✓ Codex models configured")


async def verify_configuration():
    """Verify all providers are configured correctly"""
    print("\nVerifying configuration...")
    async with aiosqlite.connect(DB_PATH) as db:
        # Check providers
        print("\nEnabled Providers:")
        async with db.execute("""
            SELECT provider_id, provider_type, display_name, base_url
            FROM providers
            WHERE enabled = 1
            ORDER BY provider_id
        """) as cursor:
            async for row in cursor:
                print(f"  ✓ {row[0]:15} ({row[1]:10}) - {row[2]}")
                if row[3]:
                    print(f"    Base URL: {row[3]}")

        # Check model candidates by tier
        print("\nModel Candidates by Tier:")
        for tier in ["low", "mid", "high"]:
            print(f"\n  {tier.upper()} Tier:")
            async with db.execute(
                """
                SELECT provider_id, provider_model_id, priority, enabled
                FROM model_candidates
                WHERE tier = ?
                ORDER BY priority, provider_id
            """,
                (tier,),
            ) as cursor:
                async for row in cursor:
                    status = "✓" if row[3] else "✗"
                    print(f"    {status} {row[0]:15} → {row[1]:40} (priority: {row[2]})")


async def update_env_template():
    """Update .env.example with Gemini configuration"""
    print("\nUpdating .env.example...")
    env_example_path = Path(".env.example")

    if env_example_path.exists():
        content = env_example_path.read_text()

        if "GEMINI_API_KEY" not in content:
            # Add Gemini section after OpenAI
            lines = content.split("\n")
            new_lines = []
            for _i, line in enumerate(lines):
                new_lines.append(line)
                if line.startswith("OPENAI_BASE_URL"):
                    new_lines.append("")
                    new_lines.append("# Google Gemini")
                    new_lines.append("GEMINI_API_KEY=your-gemini-api-key-here")
                    new_lines.append(
                        "GEMINI_BASE_URL=https://generativelanguage.googleapis.com/v1beta"
                    )

            env_example_path.write_text("\n".join(new_lines))
            print("✓ .env.example updated")
        else:
            print("  .env.example already contains Gemini configuration")
    else:
        print("  .env.example not found, skipping")


async def main():
    """Run all setup tasks"""
    print("=" * 80)
    print("Very Open Router - Provider Setup")
    print("=" * 80)
    print()

    db_path = Path(DB_PATH)
    if not db_path.exists():
        print(f"ERROR: Database not found at {DB_PATH}")
        print("Please start the server first to initialize the database.")
        sys.exit(1)

    try:
        await enable_openai_provider()
        await add_gemini_provider()
        await add_gemini_models()
        await add_codex_models()
        await verify_configuration()
        await update_env_template()

        print("\n" + "=" * 80)
        print("Setup Complete!")
        print("=" * 80)
        print()
        print("Next steps:")
        print("1. Add your Gemini API key to .env:")
        print("   GEMINI_API_KEY=your-actual-api-key")
        print()
        print("2. Restart the server to load the new configuration:")
        print("   # Stop current server (Ctrl+C)")
        print("   uvicorn app.main:app --host 0.0.0.0 --port 8080")
        print()
        print("3. Run the E2E test:")
        print("   python test_all_providers.py")
        print()

    except Exception as e:
        print(f"\nERROR: Setup failed: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
