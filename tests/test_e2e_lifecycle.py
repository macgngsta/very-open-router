"""End-to-end lifecycle tests for Very Open Router.

Tests the full request lifecycle using FastAPI TestClient with mocked
providers so no real API keys are needed. Covers:

1. Health and info endpoints (no mocking needed)
2. Admin console login/access
3. OpenAI chat completions (non-streaming and streaming)
4. Anthropic messages (non-streaming)
5. Request logging verification
6. Models endpoint
"""

import asyncio
import hashlib
import json
import time

import aiosqlite
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.models.canonical import (
    CanonicalResponse,
    CanonicalStreamChunk,
    CanonicalUsage,
)


# ---------------------------------------------------------------------------
# Helper: seed a valid API key so Bearer-auth passes
# ---------------------------------------------------------------------------

async def _seed_api_key(db_path: str, raw_key: str = "vor_test_fake-key-for-e2e") -> int:
    """Insert a test API key into the database and return its id."""
    hashed = hashlib.sha256(raw_key.encode()).hexdigest()
    now = int(time.time() * 1000)
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            """
            INSERT OR IGNORE INTO api_keys
                (key_prefix, hashed_key, name, enabled, quota_usd, used_usd,
                 created_at, updated_at)
            VALUES (?, ?, ?, 1, NULL, 0, ?, ?)
            """,
            ("vor_test", hashed, "e2e-test-key", now, now),
        )
        await db.commit()
        # Retrieve the id (handles INSERT OR IGNORE returning lastrowid=0)
        async with db.execute(
            "SELECT id FROM api_keys WHERE hashed_key = ?", (hashed,)
        ) as cur:
            row = await cur.fetchone()
            return row[0]


async def _set_routing_mode_passthrough(db_path: str):
    """Override the global routing mode to 'passthrough' in the database.

    Passthrough mode forwards requests directly to the configured provider
    without invoking the smart-routing classifier, which keeps the E2E test
    focused on the HTTP translation layer rather than routing internals.
    """
    now = int(time.time() * 1000)
    overrides = {
        "routing.mode.global": ("passthrough", "string"),
        "routing.mode.by_ingress": (
            json.dumps({"openai_chat": "passthrough", "anthropic_messages": "passthrough"}),
            "json",
        ),
    }
    async with aiosqlite.connect(db_path) as db:
        for key, (value_str, value_type) in overrides.items():
            await db.execute(
                """
                INSERT OR REPLACE INTO app_settings
                    (key, value, value_type, description, updated_at, updated_by)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (key, value_str, value_type, f"E2E override for {key}", now, "test"),
            )
        await db.commit()


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

TEST_API_KEY = "vor_test_fake-key-for-e2e"


@pytest.fixture
def api_key_header():
    """Return an Authorization header dict for the test API key."""
    return {"Authorization": f"Bearer {TEST_API_KEY}"}


@pytest.fixture
def seeded_client(test_client, seed_v02_settings, seed_v02_candidates):
    """A test_client whose database has been seeded with routing data.

    After seeding the DB we:
    1. Override routing mode to passthrough (avoids smart-routing internals).
    2. Reload the ConfigManager so the in-memory snapshot reflects changes.
    3. Seed a test API key for Bearer authentication.
    """
    import app.main
    from app.config import settings

    loop = asyncio.get_event_loop()

    # Switch routing to passthrough so we only need to mock create_adapter
    loop.run_until_complete(_set_routing_mode_passthrough(settings.database_path))

    # Reload config so snapshot reflects seeded data + overrides
    loop.run_until_complete(app.main.config_manager.load_config())

    # Seed an API key for Bearer auth
    loop.run_until_complete(_seed_api_key(settings.database_path))

    return test_client


# ============================================================================
# 1. Health & Info endpoints
# ============================================================================


class TestHealthAndInfo:
    """Tests for health-check and informational endpoints."""

    def test_healthz_returns_ok(self, test_client):
        """GET /healthz returns 200 with status ok."""
        response = test_client.get("/healthz")
        assert response.status_code == 200
        body = response.json()
        assert body == {"status": "ok"}

    def test_root_returns_api_info(self, test_client):
        """GET / returns 200 with name, version, and endpoints."""
        response = test_client.get("/")
        assert response.status_code == 200
        body = response.json()
        assert "name" in body
        assert "version" in body
        assert "endpoints" in body
        assert body["name"] == "Very Open Router"

    def test_root_has_correct_version(self, test_client):
        """Verify the version returned by / matches app.__version__."""
        from app import __version__

        response = test_client.get("/")
        assert response.status_code == 200
        body = response.json()
        assert body["version"] == __version__


# ============================================================================
# 2. Admin console
# ============================================================================


class TestAdminConsole:
    """Tests for admin authentication and page access."""

    def test_admin_login_with_valid_token(self, test_client):
        """POST /admin/api/auth/login with correct token returns 200 and session cookie."""
        response = test_client.post(
            "/admin/api/auth/login",
            json={"token": "test-admin-token-secure-123"},
        )
        assert response.status_code == 200
        assert "admin_session" in response.cookies

    def test_admin_login_with_invalid_token(self, test_client):
        """POST /admin/api/auth/login with wrong token returns 401."""
        response = test_client.post(
            "/admin/api/auth/login",
            json={"token": "wrong-token"},
        )
        assert response.status_code == 401

    def test_admin_dashboard_accessible(self, authenticated_client):
        """GET /admin returns 200 HTML."""
        response = authenticated_client.get("/admin")
        assert response.status_code == 200
        assert "text/html" in response.headers.get("content-type", "")

    def test_admin_providers_page(self, authenticated_client):
        """GET /admin/providers returns 200."""
        response = authenticated_client.get("/admin/providers")
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_admin_api_providers_list(self, authenticated_client, seed_providers):
        """GET /admin/api/providers returns 200 JSON list with seeded providers."""
        response = authenticated_client.get("/admin/api/providers")
        assert response.status_code == 200
        body = response.json()
        assert "providers" in body
        provider_ids = [p["provider_id"] for p in body["providers"]]
        assert "openai-test" in provider_ids
        assert "anthropic-test" in provider_ids


# ============================================================================
# 3. OpenAI chat completions -- full lifecycle
# ============================================================================


class TestOpenAIChatCompletions:
    """Tests for /v1/chat/completions with mocked provider adapters."""

    @staticmethod
    def _make_mock_adapter(model_id="gpt-4o-mini", provider_id="openai-test"):
        """Build a mock adapter that returns a canned CanonicalResponse."""
        adapter = MagicMock()
        adapter.model_id = model_id

        async def mock_execute(request):
            return CanonicalResponse(
                request_id=request.request_id,
                content="Hello from mock!",
                model=model_id,
                provider_id=provider_id,
                tier="mid",
                finish_reason="stop",
                usage=CanonicalUsage(
                    prompt_tokens=10,
                    completion_tokens=5,
                    total_tokens=15,
                ),
            )

        adapter.execute = mock_execute

        async def mock_execute_stream(request):
            """Yield a single chunk then a finish chunk."""
            yield CanonicalStreamChunk(
                request_id=request.request_id,
                delta="Hello ",
                finish_reason=None,
            )
            yield CanonicalStreamChunk(
                request_id=request.request_id,
                delta="from mock!",
                finish_reason="stop",
                usage=CanonicalUsage(
                    prompt_tokens=10,
                    completion_tokens=5,
                    total_tokens=15,
                ),
            )

        adapter.execute_stream = mock_execute_stream
        return adapter

    def test_openai_chat_completion_non_streaming(
        self, seeded_client, api_key_header
    ):
        """POST /v1/chat/completions (stream=false) returns OpenAI-format response."""
        mock_adapter = self._make_mock_adapter()

        with patch(
            "app.routing.router.create_adapter",
            new_callable=AsyncMock,
            return_value=mock_adapter,
        ):
            response = seeded_client.post(
                "/v1/chat/completions",
                json={
                    "model": "mid",
                    "messages": [{"role": "user", "content": "Say hello"}],
                    "stream": False,
                },
                headers=api_key_header,
            )

        assert response.status_code == 200
        body = response.json()

        # Validate OpenAI response structure
        assert "id" in body
        assert "choices" in body
        assert len(body["choices"]) >= 1
        choice = body["choices"][0]
        assert "message" in choice
        assert choice["message"]["role"] == "assistant"
        assert choice["message"]["content"] == "Hello from mock!"
        assert choice["finish_reason"] == "stop"

    def test_openai_chat_completion_streaming(
        self, seeded_client, api_key_header
    ):
        """POST /v1/chat/completions (stream=true) returns SSE-formatted response."""
        mock_adapter = self._make_mock_adapter()

        with patch(
            "app.routing.router.create_adapter",
            new_callable=AsyncMock,
            return_value=mock_adapter,
        ):
            response = seeded_client.post(
                "/v1/chat/completions",
                json={
                    "model": "mid",
                    "messages": [{"role": "user", "content": "Say hello"}],
                    "stream": True,
                },
                headers=api_key_header,
            )

        assert response.status_code == 200
        # SSE responses should contain "data:" lines
        body_text = response.text
        assert "data:" in body_text
        # The stream should end with [DONE]
        assert "data: [DONE]" in body_text


# ============================================================================
# 4. Anthropic messages -- full lifecycle
# ============================================================================


class TestAnthropicMessages:
    """Tests for /v1/messages with mocked provider adapters."""

    @staticmethod
    def _make_mock_adapter(model_id="claude-3-haiku", provider_id="anthropic-test"):
        """Build a mock adapter for Anthropic-style responses."""
        adapter = MagicMock()
        adapter.model_id = model_id

        async def mock_execute(request):
            return CanonicalResponse(
                request_id=request.request_id,
                content="Bonjour from mock!",
                model=model_id,
                provider_id=provider_id,
                tier="mid",
                finish_reason="end_turn",
                usage=CanonicalUsage(
                    prompt_tokens=12,
                    completion_tokens=6,
                    total_tokens=18,
                ),
            )

        adapter.execute = mock_execute
        return adapter

    def test_anthropic_messages_non_streaming(
        self, seeded_client, api_key_header
    ):
        """POST /v1/messages (non-streaming) returns Anthropic-format response."""
        mock_adapter = self._make_mock_adapter()

        with patch(
            "app.routing.router.create_adapter",
            new_callable=AsyncMock,
            return_value=mock_adapter,
        ):
            response = seeded_client.post(
                "/v1/messages",
                json={
                    "model": "mid",
                    "max_tokens": 256,
                    "messages": [{"role": "user", "content": "Dis bonjour"}],
                },
                headers=api_key_header,
            )

        assert response.status_code == 200
        body = response.json()

        # Validate Anthropic response structure
        assert body.get("role") == "assistant"
        assert "content" in body
        assert len(body["content"]) >= 1
        assert body["content"][0]["type"] == "text"
        assert body["content"][0]["text"] == "Bonjour from mock!"
        assert body.get("stop_reason") == "end_turn"
        assert "usage" in body
        assert body["usage"]["input_tokens"] == 12
        assert body["usage"]["output_tokens"] == 6


# ============================================================================
# 5. Request logging verification
# ============================================================================


class TestRequestLogging:
    """Verify that completed requests are logged to the request_log table."""

    @pytest.mark.asyncio
    async def test_request_log_written_after_completion(
        self, seeded_client, api_key_header
    ):
        """After a mocked request, flush the log queue and verify a row exists."""
        mock_adapter = MagicMock()
        mock_adapter.model_id = "gpt-4o-mini"

        async def mock_execute(request):
            return CanonicalResponse(
                request_id=request.request_id,
                content="Logged response",
                model="gpt-4o-mini",
                provider_id="openai-test",
                tier="mid",
                finish_reason="stop",
            )

        mock_adapter.execute = mock_execute

        with patch(
            "app.routing.router.create_adapter",
            new_callable=AsyncMock,
            return_value=mock_adapter,
        ):
            response = seeded_client.post(
                "/v1/chat/completions",
                json={
                    "model": "mid",
                    "messages": [{"role": "user", "content": "Log me"}],
                    "stream": False,
                },
                headers=api_key_header,
            )

        assert response.status_code == 200

        # Flush the request log queue so entries are written to the database
        from app.db import get_request_log_queue, get_metrics_db_path

        queue = get_request_log_queue()
        await queue.flush()

        # Check that at least one row was written
        async with aiosqlite.connect(get_metrics_db_path()) as db:
            async with db.execute(
                "SELECT COUNT(*) FROM request_log"
            ) as cursor:
                row = await cursor.fetchone()
                count = row[0]

        assert count >= 1, "Expected at least one request_log entry after flush"


# ============================================================================
# 6. Models endpoint
# ============================================================================


class TestModelsEndpoint:
    """Tests for the /v1/models listing endpoint."""

    def test_models_endpoint_returns_list(self, test_client):
        """GET /v1/models returns a list of model objects."""
        response = test_client.get("/v1/models")
        assert response.status_code == 200
        body = response.json()
        # OpenAI format: {"object": "list", "data": [...]}
        assert "data" in body
        assert isinstance(body["data"], list)
        assert len(body["data"]) > 0
        # Each model should have an 'id' field
        for model in body["data"]:
            assert "id" in model
