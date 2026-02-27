"""Unit tests for new features: circuit breaker TTL recovery, config deletion
detection, and consolidated SQL helpers."""
import pytest
import asyncio
import time
import aiosqlite
from unittest.mock import AsyncMock, patch

from app.routing.executor import (
    execute_single_attempt,
    _timeout_counters,
    _circuit_open,
    _circuit_opened_at,
    CIRCUIT_BREAKER_TTL_SECONDS,
)
from app.models.canonical import (
    CanonicalRequest,
    CanonicalMessage,
    CanonicalResponse,
)
from app.config_manager import ConfigManager
from app.config import settings
from app.db import (
    write_request_log,
    batch_write_request_logs,
    _entry_to_row,
    _REQUEST_LOG_COLUMNS,
    get_metrics_db_path,
    get_db_connection,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_request(request_id: str = "test-req-1") -> CanonicalRequest:
    """Build a minimal CanonicalRequest for testing."""
    return CanonicalRequest(
        request_id=request_id,
        ingress_protocol="openai_chat",
        model="gpt-4",
        messages=[CanonicalMessage(role="user", content="Hello")],
        stream=False,
    )


def _make_response(request_id: str = "test-req-1") -> CanonicalResponse:
    """Build a minimal successful CanonicalResponse."""
    return CanonicalResponse(
        request_id=request_id,
        content="Hi there",
        model="gpt-4",
        provider_id="test-provider",
        tier="high",
    )


# ===================================================================
# 1. Circuit Breaker TTL Recovery
# ===================================================================

@pytest.mark.asyncio
class TestCircuitBreakerTTL:
    """Tests for half-open / TTL-based circuit breaker recovery."""

    @pytest.fixture(autouse=True)
    async def reset_circuit_state(self):
        """Clear all circuit breaker state before and after each test."""
        _timeout_counters.clear()
        _circuit_open.clear()
        _circuit_opened_at.clear()
        yield
        _timeout_counters.clear()
        _circuit_open.clear()
        _circuit_opened_at.clear()

    # ------------------------------------------------------------------

    async def test_circuit_breaker_half_open_after_ttl(self, mock_config_snapshot):
        """After TTL expires, the circuit enters half-open and allows a probe."""
        provider = "openai-test"

        # Open the circuit with a timestamp far enough in the past.
        _circuit_open[provider] = True
        _circuit_opened_at[provider] = time.time() - CIRCUIT_BREAKER_TTL_SECONDS - 10

        request = _make_request()
        response_obj = _make_response(request.request_id)

        with patch(
            "app.routing.router.create_adapter", new_callable=AsyncMock
        ) as mock_factory:
            mock_adapter = AsyncMock()

            async def successful_execute(*args, **kwargs):
                return response_obj

            mock_adapter.execute = successful_execute
            mock_factory.return_value = mock_adapter

            response, attempt = await execute_single_attempt(
                provider_id=provider,
                model_id="gpt-4",
                request=request,
                config_snapshot=mock_config_snapshot,
                settings_snapshot={},
            )

            # The request should have gone through (half-open probe).
            assert response is not None
            assert attempt.ok

    # ------------------------------------------------------------------

    async def test_circuit_breaker_stays_closed_within_ttl(self, mock_config_snapshot):
        """Within TTL the circuit stays open and blocks the request."""
        provider = "openai-test"

        # Open the circuit very recently.
        _circuit_open[provider] = True
        _circuit_opened_at[provider] = time.time()  # just now

        request = _make_request()

        with patch(
            "app.routing.router.create_adapter", new_callable=AsyncMock
        ) as mock_factory:
            mock_adapter = AsyncMock()
            mock_factory.return_value = mock_adapter

            response, attempt = await execute_single_attempt(
                provider_id=provider,
                model_id="gpt-4",
                request=request,
                config_snapshot=mock_config_snapshot,
                settings_snapshot={},
            )

            # Request should be blocked.
            assert response is None
            assert not attempt.ok
            assert "circuit breaker" in attempt.error_message.lower()

    # ------------------------------------------------------------------

    async def test_circuit_breaker_closes_on_probe_success(self, mock_config_snapshot):
        """A successful probe request closes the circuit."""
        provider = "openai-test"

        # Expired TTL -- circuit is half-open.
        _circuit_open[provider] = True
        _circuit_opened_at[provider] = time.time() - CIRCUIT_BREAKER_TTL_SECONDS - 10

        request = _make_request()
        response_obj = _make_response(request.request_id)

        with patch(
            "app.routing.router.create_adapter", new_callable=AsyncMock
        ) as mock_factory:
            mock_adapter = AsyncMock()

            async def successful_execute(*args, **kwargs):
                return response_obj

            mock_adapter.execute = successful_execute
            mock_factory.return_value = mock_adapter

            response, attempt = await execute_single_attempt(
                provider_id=provider,
                model_id="gpt-4",
                request=request,
                config_snapshot=mock_config_snapshot,
                settings_snapshot={},
            )

            assert response is not None
            assert attempt.ok

            # Circuit should now be closed.
            assert _circuit_open[provider] is False
            assert provider not in _circuit_opened_at

    # ------------------------------------------------------------------

    async def test_circuit_breaker_reopens_on_probe_failure(self, mock_config_snapshot):
        """A timeout during the probe re-opens the circuit with a fresh timestamp."""
        provider = "openai-test"

        # Expired TTL -- circuit is half-open.
        _circuit_open[provider] = True
        old_opened_at = time.time() - CIRCUIT_BREAKER_TTL_SECONDS - 10
        _circuit_opened_at[provider] = old_opened_at
        # Pre-set counter just below threshold so a single timeout trips it.
        _timeout_counters[provider] = 2

        request = _make_request()

        with patch(
            "app.routing.router.create_adapter", new_callable=AsyncMock
        ) as mock_factory:
            mock_adapter = AsyncMock()

            async def slow_execute(*args, **kwargs):
                await asyncio.sleep(5.0)  # longer than the timeout we pass
                return _make_response()

            mock_adapter.execute = slow_execute
            mock_factory.return_value = mock_adapter

            response, attempt = await execute_single_attempt(
                provider_id=provider,
                model_id="gpt-4",
                request=request,
                config_snapshot=mock_config_snapshot,
                settings_snapshot={},
                timeout_ms=100,  # very short timeout to trigger TimeoutError
            )

            # The probe should have timed out.
            assert response is None
            assert not attempt.ok

            # Circuit should be re-opened with a fresh timestamp.
            assert _circuit_open[provider] is True
            assert _circuit_opened_at[provider] > old_opened_at


# ===================================================================
# 2. Config Manager Deletion Detection
# ===================================================================

@pytest.mark.asyncio
class TestConfigDeletionDetection:
    """Tests for ConfigManager._check_for_changes() row-count detection."""

    async def test_config_detects_deletion(self, test_db):
        """Deleting a provider row should be detected as a change."""
        now = int(time.time() * 1000)

        # Insert a test provider.
        async with aiosqlite.connect(settings.database_path) as db:
            await db.execute(
                """
                INSERT INTO providers
                (provider_id, provider_type, display_name, enabled, priority,
                 max_retries, timeout_seconds, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "test-prov",
                    "openai",
                    "Test Provider",
                    1,
                    100,
                    3,
                    30,
                    now,
                    now,
                ),
            )
            await db.commit()

        manager = ConfigManager(db_path=settings.database_path)
        await manager.load_config()

        # Sanity: no changes right after load.
        assert await manager._check_for_changes() is False

        # Delete the provider.
        async with aiosqlite.connect(settings.database_path) as db:
            await db.execute(
                "DELETE FROM providers WHERE provider_id = ?", ("test-prov",)
            )
            await db.commit()

        # Now changes should be detected (row count mismatch).
        assert await manager._check_for_changes() is True

    # ------------------------------------------------------------------

    async def test_config_no_change_returns_false(self, test_db):
        """When nothing has changed, _check_for_changes returns False."""
        manager = ConfigManager(db_path=settings.database_path)
        await manager.load_config()

        assert await manager._check_for_changes() is False

    # ------------------------------------------------------------------

    async def test_config_counts_updated_on_load(self, test_db):
        """After load, _last_providers_count matches actual provider count."""
        now = int(time.time() * 1000)

        # Insert two providers using INSERT OR REPLACE to avoid conflicts
        # with any providers that init_db may have seeded.
        async with aiosqlite.connect(settings.database_path) as db:
            for pid in ("count-prov-a", "count-prov-b"):
                await db.execute(
                    """
                    INSERT OR REPLACE INTO providers
                    (provider_id, provider_type, display_name, enabled, priority,
                     max_retries, timeout_seconds, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (pid, "openai", f"Provider {pid}", 1, 100, 3, 30, now, now),
                )
            await db.commit()

        # Count actual rows in the table after our inserts.
        async with aiosqlite.connect(settings.database_path) as db:
            async with db.execute("SELECT COUNT(*) FROM providers") as cur:
                (actual_count,) = await cur.fetchone()

        manager = ConfigManager(db_path=settings.database_path)
        snapshot = await manager.load_config()

        # The internal count must match both the snapshot size and the DB row count.
        assert manager._last_providers_count == len(snapshot.providers)
        assert manager._last_providers_count == actual_count


# ===================================================================
# 3. Consolidated SQL Helpers (db.py)
# ===================================================================

@pytest.mark.asyncio
class TestConsolidatedSQL:
    """Tests for write_request_log delegation and _entry_to_row consistency."""

    async def test_write_request_log_delegates_to_batch(self, test_db):
        """write_request_log writes via batch_write_request_logs and the row is readable."""
        log_entry = {
            "request_id": "sql-test-1",
            "started_at": int(time.time()),
            "ended_at": int(time.time()),
            "ingress_protocol": "openai_chat",
            "requested_model": "gpt-4",
            "routed_provider_id": "openai-test",
            "routed_model_id": "gpt-4-turbo",
            "status": "ok",
            "routing_mode": "passthrough",
            "attempt_count": 1,
        }

        await write_request_log(log_entry)

        # Read back from the metrics database.
        async with get_db_connection(get_metrics_db_path()) as db:
            async with db.execute(
                "SELECT request_id, status FROM request_log WHERE request_id = ?",
                ("sql-test-1",),
            ) as cursor:
                row = await cursor.fetchone()

        assert row is not None
        assert row[0] == "sql-test-1"
        assert row[1] == "ok"

    # ------------------------------------------------------------------

    def test_entry_to_row_column_count(self):
        """_entry_to_row({}) must return a tuple whose length matches _REQUEST_LOG_COLUMNS."""
        row = _entry_to_row({})
        assert isinstance(row, tuple)
        assert len(row) == len(_REQUEST_LOG_COLUMNS)
