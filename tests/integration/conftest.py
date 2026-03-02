"""Shared fixtures for integration tests.

These tests exercise the full request lifecycle — HTTP ingress through
routing, adapter serialization, provider HTTP calls (intercepted by respx),
and response formatting.  No real API keys are needed.
"""

import asyncio
import hashlib
import json
import time
from typing import Dict

import aiosqlite
import pytest

# ---------------------------------------------------------------------------
# Mock provider response payloads
# ---------------------------------------------------------------------------

OPENAI_CHAT_RESPONSE = {
    "id": "chatcmpl-integration-test",
    "object": "chat.completion",
    "created": 1700000000,
    "model": "gpt-4o-mini",
    "choices": [
        {
            "index": 0,
            "message": {"role": "assistant", "content": "Hello from mock OpenAI!"},
            "finish_reason": "stop",
        }
    ],
    "usage": {"prompt_tokens": 12, "completion_tokens": 6, "total_tokens": 18},
}

OPENAI_STREAM_LINES = [
    'data: {"id":"chatcmpl-stream-test","object":"chat.completion.chunk","created":1700000000,"model":"gpt-4o-mini","choices":[{"index":0,"delta":{"role":"assistant","content":"Hello"},"finish_reason":null}]}\n\n',
    'data: {"id":"chatcmpl-stream-test","object":"chat.completion.chunk","created":1700000000,"model":"gpt-4o-mini","choices":[{"index":0,"delta":{"content":" from"},"finish_reason":null}]}\n\n',
    'data: {"id":"chatcmpl-stream-test","object":"chat.completion.chunk","created":1700000000,"model":"gpt-4o-mini","choices":[{"index":0,"delta":{"content":" mock!"},"finish_reason":null}]}\n\n',
    'data: {"id":"chatcmpl-stream-test","object":"chat.completion.chunk","created":1700000000,"model":"gpt-4o-mini","choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}\n\n',
    "data: [DONE]\n\n",
]

OPENAI_MODELS_RESPONSE = {
    "object": "list",
    "data": [
        {"id": "gpt-4o-mini", "object": "model", "owned_by": "openai"},
        {"id": "gpt-4o", "object": "model", "owned_by": "openai"},
    ],
}

OPENAI_ERROR_RESPONSE = {
    "error": {
        "message": "Rate limit exceeded",
        "type": "rate_limit_error",
        "code": "rate_limit_exceeded",
    }
}

# ---------------------------------------------------------------------------
# Test constants
# ---------------------------------------------------------------------------

TEST_API_KEY_RAW = "vor_test_integration-key-12345"
TEST_ADMIN_TOKEN = "test-admin-token-secure-123"

OPENAI_BASE_URL = "https://api.openai.com/v1"

# ---------------------------------------------------------------------------
# DB seeding helpers
# ---------------------------------------------------------------------------


async def _seed_api_key(db_path: str):
    """Insert a test API key for bearer auth."""
    hashed = hashlib.sha256(TEST_API_KEY_RAW.encode()).hexdigest()
    now = int(time.time() * 1000)
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            """
            INSERT OR IGNORE INTO api_keys
                (key_prefix, hashed_key, name, enabled, quota_usd, used_usd,
                 created_at, updated_at)
            VALUES (?, ?, ?, 1, NULL, 0, ?, ?)
            """,
            ("vor_test", hashed, "integration-test", now, now),
        )
        await db.commit()


async def _seed_provider(db_path: str):
    """Insert an OpenAI provider with a fake API key stored in the DB."""
    now = int(time.time() * 1000)
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            """
            INSERT OR REPLACE INTO providers (
                provider_id, provider_type, display_name, base_url,
                api_key, api_key_env,
                enabled, priority, max_retries, timeout_seconds,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "openai",
                "openai",
                "OpenAI (mock)",
                OPENAI_BASE_URL,
                "sk-fake-integration-key",
                "OPENAI_API_KEY",
                1,
                100,
                3,
                30,
                now,
                now,
            ),
        )
        await db.commit()


async def _seed_passthrough_settings(db_path: str):
    """Configure passthrough routing for the OpenAI ingress."""
    now = int(time.time() * 1000)
    settings_data = {
        "routing.mode.global": ("passthrough", "string"),
        "routing.mode.by_ingress": (
            json.dumps({"openai_chat": "passthrough", "anthropic_messages": "passthrough"}),
            "json",
        ),
        "routing.passthrough.provider_by_ingress": (
            json.dumps({"openai_chat": "openai", "anthropic_messages": "anthropic"}),
            "json",
        ),
        "routing.passthrough.model_map.by_ingress": (
            json.dumps({"openai_chat": {}, "anthropic_messages": {}}),
            "json",
        ),
        "routing.default_logical_model.by_ingress": (
            json.dumps({"openai_chat": "auto", "anthropic_messages": "auto"}),
            "json",
        ),
    }
    async with aiosqlite.connect(db_path) as db:
        for key, (value, vtype) in settings_data.items():
            await db.execute(
                """
                INSERT OR REPLACE INTO app_settings
                    (key, value, value_type, description, updated_at, updated_by)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (key, value, vtype, f"Integration test: {key}", now, "test"),
            )
        await db.commit()


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def integration_client(test_env, test_db, monkeypatch):
    """Full TestClient backed by a seeded database for integration tests.

    Sets up:
    - Provider plugins loaded (so factory knows about openai, anthropic, etc.)
    - Passthrough routing to an OpenAI provider
    - A test API key for bearer auth
    - ConfigManager snapshot reflecting seeded data
    """
    import app.main
    from app.config import settings
    from app.config_manager import ConfigManager
    from app.main import app as fastapi_app
    from app.providers.client_manager import ProviderClientManager
    from app.providers.loader import discover_and_load_providers
    from app.services import AppServices

    loop = asyncio.get_event_loop()

    # Load provider plugins (registers adapters in the registry)
    discover_and_load_providers()

    # Seed database
    loop.run_until_complete(_seed_provider(settings.database_path))
    loop.run_until_complete(_seed_passthrough_settings(settings.database_path))
    loop.run_until_complete(_seed_api_key(settings.database_path))

    # Reset singleton so it re-initializes with fresh clients
    loop.run_until_complete(ProviderClientManager.reset())

    # Init config manager
    config_mgr = ConfigManager(db_path=settings.database_path)
    loop.run_until_complete(config_mgr.load_config())
    app.main.config_manager = config_mgr

    fastapi_app.state.services = AppServices(config_manager=config_mgr)

    import contextlib

    @contextlib.asynccontextmanager
    async def no_lifespan(app):
        yield

    original_lifespan = fastapi_app.router.lifespan_context
    fastapi_app.router.lifespan_context = no_lifespan

    from fastapi.testclient import TestClient

    # Clear response cache so tests don't leak state
    from app.cache import response_cache

    response_cache.clear()

    client = TestClient(fastapi_app)

    yield client

    fastapi_app.router.lifespan_context = original_lifespan

    # Clean up client manager singleton
    loop.run_until_complete(ProviderClientManager.reset())


@pytest.fixture
def auth_header() -> Dict[str, str]:
    """Authorization header using the test API key."""
    return {"Authorization": f"Bearer {TEST_API_KEY_RAW}"}
