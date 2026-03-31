"""Shared pytest fixtures and configuration for admin console tests."""

import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="session")
def event_loop():
    """Create an instance of the default event loop for each test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(autouse=True)
def test_env(monkeypatch, tmp_path):
    """Set up test environment variables for all tests.

    tmp_path is function-scoped, so each test gets its own directory.
    """
    # Use tmp_path which is unique per test function
    import time

    test_db_path = tmp_path / f"test_router_{time.time_ns()}.sqlite"
    test_metrics_path = tmp_path / f"test_metrics_{time.time_ns()}.sqlite"

    # Set test authentication secrets
    monkeypatch.setenv("ROUTER_ADMIN_TOKEN", "test-admin-token-secure-123")
    monkeypatch.setenv("ROUTER_COOKIE_SECRET", "test-cookie-secret-secure-456")
    monkeypatch.setenv("DATABASE_PATH", str(test_db_path))
    monkeypatch.setenv("METRICS_DATABASE_PATH", str(test_metrics_path))

    # Set minimal provider API keys to avoid warnings
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key-fake")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key-fake")

    # Reload settings with test values
    from app import config
    from app.config import Settings

    # Force reload of settings
    config.settings = Settings()

    yield

    # Cleanup is handled by monkeypatch and tmp_path automatically


@pytest.fixture
async def test_db(test_env, monkeypatch):
    """Initialize test database with schema.

    Depends on test_env to ensure settings are properly loaded first.
    """
    from app import db
    from app.admin import seed

    # Mock init_seed_data to prevent automatic seeding
    async def mock_init_seed_data():
        pass

    monkeypatch.setattr(seed, "init_seed_data", mock_init_seed_data)

    # Initialize database (creates schema but no seed data)
    # This now initializes both config and metrics DBs
    await db.init_db()

    yield db

    # Cleanup: database file is automatically cleaned up by tmp_path


@pytest.fixture
def test_client(test_env, test_db):
    """FastAPI test client without authentication."""
    import app.main
    from app.config import settings
    from app.config_manager import ConfigManager
    from app.main import app as fastapi_app
    from app.providers.loader import discover_and_load_providers
    from app.services import AppServices

    discover_and_load_providers()

    # Initialize components for testing
    async def init_test_services(app_instance):

        # Create configuration manager
        config_mgr = ConfigManager(db_path=settings.database_path)
        await config_mgr.load_config()
        app.main.config_manager = config_mgr

        # Create services container and attach to app state
        app_instance.state.services = AppServices(config_manager=config_mgr)

    # Run initialization
    asyncio.get_event_loop().run_until_complete(init_test_services(fastapi_app))

    # Import the app with lifespan disabled for testing
    import contextlib

    @contextlib.asynccontextmanager
    async def no_lifespan(app):
        yield

    # Temporarily replace lifespan
    original_lifespan = fastapi_app.router.lifespan_context
    fastapi_app.router.lifespan_context = no_lifespan

    client = TestClient(fastapi_app)

    yield client

    # Restore original lifespan
    fastapi_app.router.lifespan_context = original_lifespan


@pytest.fixture
def authenticated_client(test_client):
    """Test client with valid session cookie."""
    # Login to get session cookie
    response = test_client.post(
        "/admin/api/auth/login", json={"token": "test-admin-token-secure-123"}
    )
    assert response.status_code == 200, f"Login failed: {response.text}"

    # Extract and explicitly set the session cookie
    session_cookie = response.cookies.get("admin_session")
    assert session_cookie is not None, "No session cookie returned from login"

    # Set the cookie in the test client for all subsequent requests
    test_client.cookies.set("admin_session", session_cookie)

    yield test_client


@pytest.fixture
async def seed_providers(test_db) -> list[dict[str, Any]]:
    """Seed test database with sample providers."""
    import json

    import aiosqlite

    from app.config import settings

    providers = [
        {
            "provider_id": "openai-test",
            "provider_type": "openai",
            "display_name": "OpenAI Test",
            "base_url": "https://api.openai.com/v1",
            "api_key_env": "OPENAI_API_KEY",
            "enabled": True,
            "priority": 100,
            "max_retries": 3,
            "timeout_seconds": 30,
            "metadata": json.dumps({"test": True}),
            "created_at": (1000000000 * 1000),
            "updated_at": (1000000000 * 1000),
        },
        {
            "provider_id": "anthropic-test",
            "provider_type": "anthropic",
            "display_name": "Anthropic Test",
            "api_key_env": "ANTHROPIC_API_KEY",
            "enabled": True,
            "priority": 90,
            "max_retries": 3,
            "timeout_seconds": 30,
            "metadata": json.dumps({"test": True}),
            "created_at": (1000000000 * 1000),
            "updated_at": (1000000000 * 1000),
        },
    ]

    async with aiosqlite.connect(settings.database_path) as db:
        for provider in providers:
            # Use INSERT OR REPLACE to handle duplicate provider_ids
            await db.execute(
                """
                INSERT OR REPLACE INTO providers
                (provider_id, provider_type, display_name, base_url, api_key_env,
                 enabled, priority, max_retries, timeout_seconds, metadata, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
                (
                    provider["provider_id"],
                    provider["provider_type"],
                    provider["display_name"],
                    provider.get("base_url"),
                    provider.get("api_key_env"),
                    1 if provider["enabled"] else 0,
                    provider["priority"],
                    provider["max_retries"],
                    provider["timeout_seconds"],
                    provider.get("metadata"),
                    provider["created_at"],
                    provider["updated_at"],
                ),
            )
        await db.commit()

    return providers


@pytest.fixture
async def seed_logical_models(test_db) -> list[dict[str, Any]]:
    """Seed test database with logical models."""
    import time

    import aiosqlite

    from app.config import settings

    models = [
        {
            "model_name": "gpt-4",
            "display_name": "GPT-4",
            "description": "GPT-4 model",
            "tier": "high",
            "enabled": True,
        },
        {
            "model_name": "claude-3-opus",
            "display_name": "Claude 3 Opus",
            "description": "Claude 3 Opus model",
            "tier": "high",
            "enabled": True,
        },
        {
            "model_name": "gpt-3.5-turbo",
            "display_name": "GPT-3.5 Turbo",
            "description": "GPT-3.5 Turbo model",
            "tier": "mid",
            "enabled": True,
        },
    ]

    now = int(time.time() * 1000)

    async with aiosqlite.connect(settings.database_path) as db:
        for model in models:
            await db.execute(
                """
                INSERT OR IGNORE INTO logical_models
                (model_name, display_name, description, tier, enabled, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
                (
                    model["model_name"],
                    model["display_name"],
                    model.get("description", ""),
                    model["tier"],
                    1 if model["enabled"] else 0,
                    now,
                    now,
                ),
            )
        await db.commit()

    return models


@pytest.fixture
async def seed_candidates(test_db, seed_providers, seed_logical_models) -> list[dict[str, Any]]:
    """Seed test database with model candidates."""
    import time

    import aiosqlite

    from app.config import settings

    candidates = [
        {
            "logical_model": "gpt-4",
            "provider_id": "openai-test",
            "provider_model_id": "gpt-4-turbo",
            "tier": "high",
            "priority": 100,
            "enabled": True,
            "cost_per_1k_prompt_tokens": 0.01,
            "cost_per_1k_completion_tokens": 0.03,
            "supports_streaming": True,
            "supports_tools": True,
            "supports_vision": True,
        },
        {
            "logical_model": "claude-3-opus",
            "provider_id": "anthropic-test",
            "provider_model_id": "claude-3-opus-20240229",
            "tier": "high",
            "priority": 95,
            "enabled": True,
            "cost_per_1k_prompt_tokens": 0.015,
            "cost_per_1k_completion_tokens": 0.075,
            "supports_streaming": True,
            "supports_tools": True,
            "supports_vision": False,
        },
        {
            "logical_model": "gpt-3.5-turbo",
            "provider_id": "openai-test",
            "provider_model_id": "gpt-3.5-turbo-0125",
            "tier": "mid",
            "priority": 80,
            "enabled": True,
            "cost_per_1k_prompt_tokens": 0.0005,
            "cost_per_1k_completion_tokens": 0.0015,
            "supports_streaming": True,
            "supports_tools": True,
            "supports_vision": False,
        },
    ]

    now = int(time.time() * 1000)
    created_candidates = []

    async with aiosqlite.connect(settings.database_path) as db:
        for candidate in candidates:
            # Insert candidate
            cursor = await db.execute(
                """
                INSERT INTO model_candidates
                (logical_model, provider_id, provider_model_id, tier, priority, enabled,
                 cost_per_1k_prompt_tokens, cost_per_1k_completion_tokens,
                 supports_streaming, supports_tools, supports_vision, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
                (
                    candidate["logical_model"],
                    candidate["provider_id"],
                    candidate["provider_model_id"],
                    candidate["tier"],
                    candidate["priority"],
                    1 if candidate["enabled"] else 0,
                    candidate.get("cost_per_1k_prompt_tokens"),
                    candidate.get("cost_per_1k_completion_tokens"),
                    1 if candidate.get("supports_streaming", True) else 0,
                    1 if candidate.get("supports_tools", False) else 0,
                    1 if candidate.get("supports_vision", False) else 0,
                    now,
                    now,
                ),
            )
            candidate_id = cursor.lastrowid
            created_candidates.append({**candidate, "id": candidate_id})

        await db.commit()

    return created_candidates


@pytest.fixture
async def seed_settings(test_db) -> dict[str, Any]:
    """Seed test database with default settings."""
    import json
    import time

    import aiosqlite

    from app.config import settings as app_settings

    settings = {
        "routing.weights": {"cost": 0.4, "latency": 0.3, "error_rate": 0.2, "health": 0.1},
        "health.interval_seconds": 1.0,
        "health.timeout_ms": 600,
        "classifier.enabled": True,
        "classifier.ollama_model": "llama3.2:3b",
        "classifier.fallback_tier": "mid",
    }

    now = int(time.time() * 1000)

    async with aiosqlite.connect(app_settings.database_path) as db:
        for key, value in settings.items():
            # Determine value type
            if isinstance(value, bool):
                value_type = "bool"
                value_str = "true" if value else "false"
            elif isinstance(value, int):
                value_type = "int"
                value_str = str(value)
            elif isinstance(value, float):
                value_type = "float"
                value_str = str(value)
            elif isinstance(value, (dict, list)):
                value_type = "json"
                value_str = json.dumps(value)
            else:
                value_type = "string"
                value_str = str(value)

            await db.execute(
                """
                INSERT OR REPLACE INTO app_settings
                (key, value, value_type, description, updated_at, updated_by)
                VALUES (?, ?, ?, ?, ?, ?)
            """,
                (key, value_str, value_type, f"Test setting for {key}", now, "test"),
            )

        await db.commit()

    return settings


# ============================================================================
# v0.2 Routing Test Fixtures
# ============================================================================


@pytest.fixture
async def seed_v02_settings(test_db) -> dict[str, Any]:
    """Seed test database with v0.2 routing settings."""
    import json
    import time

    import aiosqlite

    from app.config import settings as app_settings

    settings = {
        # Routing mode settings
        "routing.mode.global": "smart",
        "routing.mode.by_ingress": {"openai_chat": "smart", "anthropic_messages": "smart"},
        "routing.default_logical_model.by_ingress": {
            "openai_chat": "low",
            "anthropic_messages": "low",
        },
        # Passthrough settings
        "routing.passthrough.provider_by_ingress": {
            "openai_chat": "openai-test",
            "anthropic_messages": "anthropic-test",
        },
        "routing.passthrough.model_map.by_ingress": {"openai_chat": {}, "anthropic_messages": {}},
        # Failover settings
        "routing.failover.retryable_status_codes": [429, 500, 502, 503, 504],
        "routing.failover.non_retryable_status_codes": [400, 401, 403, 404, 422],
        "routing.failover.per_attempt_timeout_ms": 120000,
        "routing.failover.max_attempts": 0,
        # Smart routing settings
        "routing.smart.weights": {"cost": 0.5, "latency": 0.3, "error": 0.2},
        "routing.smart.tier_fallback_order": ["local", "mid", "premium"],
        "routing.smart.classifier_enabled": True,
        "routing.smart.classifier_timeout_ms": 400,
        "routing.smart.fallback_tier_when_classifier_down": "mid",
    }

    now = int(time.time() * 1000)

    async with aiosqlite.connect(app_settings.database_path) as db:
        for key, value in settings.items():
            # Determine value type
            if isinstance(value, bool):
                value_type = "bool"
                value_str = "true" if value else "false"
            elif isinstance(value, int):
                value_type = "int"
                value_str = str(value)
            elif isinstance(value, float):
                value_type = "float"
                value_str = str(value)
            elif isinstance(value, (dict, list)):
                value_type = "json"
                value_str = json.dumps(value)
            else:
                value_type = "string"
                value_str = str(value)

            await db.execute(
                """
                INSERT OR REPLACE INTO app_settings
                (key, value, value_type, description, updated_at, updated_by)
                VALUES (?, ?, ?, ?, ?, ?)
            """,
                (key, value_str, value_type, f"v0.2 test setting for {key}", now, "test"),
            )

        await db.commit()

    return settings


@pytest.fixture
async def seed_v02_logical_models(test_db) -> list[dict[str, Any]]:
    """Seed test database with v0.2 logical models (low, mid, high)."""
    import time

    import aiosqlite

    from app.config import settings

    models = [
        {
            "model_name": "low",
            "display_name": "Low Cost",
            "description": "Low-cost models for simple tasks",
            "tier": "low",
            "enabled": True,
        },
        {
            "model_name": "mid",
            "display_name": "Mid-Tier",
            "description": "Mid-tier models balancing cost and performance",
            "tier": "mid",
            "enabled": True,
        },
        {
            "model_name": "high",
            "display_name": "High Performance",
            "description": "High-performance models for complex tasks",
            "tier": "high",
            "enabled": True,
        },
    ]

    now = int(time.time() * 1000)

    async with aiosqlite.connect(settings.database_path) as db:
        for model in models:
            await db.execute(
                """
                INSERT OR IGNORE INTO logical_models
                (model_name, display_name, description, tier, enabled, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
                (
                    model["model_name"],
                    model["display_name"],
                    model.get("description", ""),
                    model["tier"],
                    1 if model["enabled"] else 0,
                    now,
                    now,
                ),
            )
        await db.commit()

    return models


@pytest.fixture
async def seed_v02_candidates(
    test_db, seed_providers, seed_v02_logical_models
) -> list[dict[str, Any]]:
    """Seed test database with v0.2 model candidates for all tiers."""
    import time

    import aiosqlite

    from app.config import settings

    candidates = [
        # Low tier
        {
            "logical_model": "low",
            "provider_id": "openai-test",
            "provider_model_id": "gpt-3.5-turbo",
            "tier": "low",
            "priority": 100,
            "enabled": True,
            "cost_per_1k_prompt_tokens": 0.0005,
            "cost_per_1k_completion_tokens": 0.0015,
        },
        # Mid tier
        {
            "logical_model": "mid",
            "provider_id": "openai-test",
            "provider_model_id": "gpt-4o-mini",
            "tier": "mid",
            "priority": 100,
            "enabled": True,
            "cost_per_1k_prompt_tokens": 0.00015,
            "cost_per_1k_completion_tokens": 0.0006,
        },
        {
            "logical_model": "mid",
            "provider_id": "anthropic-test",
            "provider_model_id": "claude-3-haiku",
            "tier": "mid",
            "priority": 95,
            "enabled": True,
            "cost_per_1k_prompt_tokens": 0.00025,
            "cost_per_1k_completion_tokens": 0.00125,
        },
        # High tier
        {
            "logical_model": "high",
            "provider_id": "openai-test",
            "provider_model_id": "gpt-4-turbo",
            "tier": "high",
            "priority": 100,
            "enabled": True,
            "cost_per_1k_prompt_tokens": 0.01,
            "cost_per_1k_completion_tokens": 0.03,
        },
        {
            "logical_model": "high",
            "provider_id": "anthropic-test",
            "provider_model_id": "claude-3-opus",
            "tier": "high",
            "priority": 95,
            "enabled": True,
            "cost_per_1k_prompt_tokens": 0.015,
            "cost_per_1k_completion_tokens": 0.075,
        },
    ]

    now = int(time.time() * 1000)
    created_candidates = []

    async with aiosqlite.connect(settings.database_path) as db:
        for candidate in candidates:
            cursor = await db.execute(
                """
                INSERT INTO model_candidates
                (logical_model, provider_id, provider_model_id, tier, priority, enabled,
                 cost_per_1k_prompt_tokens, cost_per_1k_completion_tokens,
                 supports_streaming, supports_tools, supports_vision, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
                (
                    candidate["logical_model"],
                    candidate["provider_id"],
                    candidate["provider_model_id"],
                    candidate["tier"],
                    candidate["priority"],
                    1 if candidate["enabled"] else 0,
                    candidate.get("cost_per_1k_prompt_tokens"),
                    candidate.get("cost_per_1k_completion_tokens"),
                    1,  # supports_streaming
                    0,  # supports_tools
                    0,  # supports_vision
                    now,
                    now,
                ),
            )
            candidate_id = cursor.lastrowid
            created_candidates.append({**candidate, "id": candidate_id})

        await db.commit()

    return created_candidates


@pytest.fixture
def mock_config_snapshot():
    """Create a mock configuration snapshot for routing tests without database dependencies."""
    from app.config_manager import ModelConfig, ProviderConfig

    class MockConfigSnapshot:
        def __init__(self):
            # Build model registry with test data
            self.model_registry = {
                "low": {
                    "openai-test": ModelConfig(
                        id=1,
                        logical_model="low",
                        provider_id="openai-test",
                        provider_model_id="gpt-3.5-turbo",
                        tier="low",
                        priority=100,
                        enabled=True,
                        cost_per_1k_prompt_tokens=0.0005,
                        cost_per_1k_completion_tokens=0.0015,
                        supports_streaming=True,
                        supports_tools=False,
                        supports_vision=False,
                        created_at=1000000,
                        updated_at=1000000,
                    )
                },
                "mid": {
                    "openai-test": ModelConfig(
                        id=2,
                        logical_model="mid",
                        provider_id="openai-test",
                        provider_model_id="gpt-4o-mini",
                        tier="mid",
                        priority=100,
                        enabled=True,
                        cost_per_1k_prompt_tokens=0.00015,
                        cost_per_1k_completion_tokens=0.0006,
                        supports_streaming=True,
                        supports_tools=False,
                        supports_vision=False,
                        created_at=1000000,
                        updated_at=1000000,
                    ),
                    "anthropic-test": ModelConfig(
                        id=3,
                        logical_model="mid",
                        provider_id="anthropic-test",
                        provider_model_id="claude-3-haiku",
                        tier="mid",
                        priority=95,
                        enabled=True,
                        cost_per_1k_prompt_tokens=0.00025,
                        cost_per_1k_completion_tokens=0.00125,
                        supports_streaming=True,
                        supports_tools=False,
                        supports_vision=False,
                        created_at=1000000,
                        updated_at=1000000,
                    ),
                },
                "high": {
                    "openai-test": ModelConfig(
                        id=4,
                        logical_model="high",
                        provider_id="openai-test",
                        provider_model_id="gpt-4-turbo",
                        tier="high",
                        priority=100,
                        enabled=True,
                        cost_per_1k_prompt_tokens=0.01,
                        cost_per_1k_completion_tokens=0.03,
                        supports_streaming=True,
                        supports_tools=False,
                        supports_vision=False,
                        created_at=1000000,
                        updated_at=1000000,
                    ),
                    "anthropic-test": ModelConfig(
                        id=5,
                        logical_model="high",
                        provider_id="anthropic-test",
                        provider_model_id="claude-3-opus",
                        tier="high",
                        priority=95,
                        enabled=True,
                        cost_per_1k_prompt_tokens=0.015,
                        cost_per_1k_completion_tokens=0.075,
                        supports_streaming=True,
                        supports_tools=False,
                        supports_vision=False,
                        created_at=1000000,
                        updated_at=1000000,
                    ),
                },
            }

            # Build providers dict
            self.providers = {
                "openai-test": ProviderConfig(
                    provider_id="openai-test",
                    provider_type="openai",
                    display_name="OpenAI Test",
                    base_url="https://api.openai.com/v1",
                    api_key_env="OPENAI_API_KEY",
                    enabled=True,
                    priority=100,
                    max_retries=3,
                    timeout_seconds=30,
                    created_at=1000000,
                    updated_at=1000000,
                ),
                "anthropic-test": ProviderConfig(
                    provider_id="anthropic-test",
                    provider_type="anthropic",
                    display_name="Anthropic Test",
                    base_url=None,
                    api_key_env="ANTHROPIC_API_KEY",
                    enabled=True,
                    priority=90,
                    max_retries=3,
                    timeout_seconds=30,
                    created_at=1000000,
                    updated_at=1000000,
                ),
            }

            # Build logical models dict
            self.logical_models = {
                "low": {"model_name": "low", "tier": "low", "enabled": True},
                "mid": {"model_name": "mid", "tier": "mid", "enabled": True},
                "high": {"model_name": "high", "tier": "high", "enabled": True},
            }

        def get_provider(self, provider_id: str):
            return self.providers.get(provider_id)

    return MockConfigSnapshot()
