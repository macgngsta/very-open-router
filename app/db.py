"""Database setup and queries for Very Open Router."""

import asyncio
import contextlib
import logging
import time
from pathlib import Path
from typing import Any

import aiosqlite

import app.config

logger = logging.getLogger(__name__)


def get_metrics_db_path() -> str:
    """Get the path to the metrics database."""
    return app.config.settings.metrics_database_path


async def _apply_sqlite_optimizations(db: aiosqlite.Connection):
    """Apply PRAGMA settings for performance and integrity."""
    await db.execute("PRAGMA journal_mode=WAL")
    await db.execute("PRAGMA synchronous=NORMAL")
    await db.execute("PRAGMA busy_timeout=5000")
    await db.execute("PRAGMA cache_size=10000")
    await db.execute("PRAGMA mmap_size=30000000")
    await db.execute("PRAGMA foreign_keys = ON")


def get_db_connection(path: str) -> aiosqlite.Connection:
    """Get a SQLite connection with optimizations applied.

    Usage: async with get_db_connection(path) as db: ...
    """

    class OptimizedConnection:
        def __init__(self, db_path: str):
            self.path = db_path
            self.conn: aiosqlite.Connection | None = None

        async def __aenter__(self) -> aiosqlite.Connection:
            self.conn = await aiosqlite.connect(self.path)
            await _apply_sqlite_optimizations(self.conn)
            return self.conn

        async def __aexit__(self, exc_type, exc_val, exc_tb):  # type: ignore[no-untyped-def]
            if self.conn is not None:
                await self.conn.close()

    return OptimizedConnection(path)


async def init_db():
    """Initialize database with required tables."""
    import logging

    logger = logging.getLogger(__name__)
    settings = app.config.settings

    # Ensure parent directories exist
    db_path = Path(settings.database_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    metrics_path = Path(get_metrics_db_path())
    metrics_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. Initialize Configuration Database
    async with get_db_connection(settings.database_path) as db:
        await _apply_sqlite_optimizations(db)

        # Create api_keys table (multi-tenant access control)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS api_keys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key_prefix TEXT NOT NULL,
                hashed_key TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                quota_usd REAL,
                used_usd REAL DEFAULT 0,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                last_used_at INTEGER
            )
        """)

        # Create app_settings table (key-value store for global settings)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                value_type TEXT NOT NULL,
                description TEXT,
                updated_at INTEGER NOT NULL,
                updated_by TEXT
            )
        """)

        # Create providers table (provider/strategy definitions)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS providers (
                provider_id TEXT PRIMARY KEY,
                provider_type TEXT NOT NULL,
                display_name TEXT NOT NULL,
                base_url TEXT,
                api_key TEXT,
                api_key_env TEXT,
                region TEXT,
                enabled INTEGER NOT NULL DEFAULT 1,
                priority INTEGER NOT NULL DEFAULT 100,
                max_retries INTEGER NOT NULL DEFAULT 3,
                timeout_seconds INTEGER NOT NULL DEFAULT 30,
                rate_limit_rpm INTEGER,
                rate_limit_tpm INTEGER,
                metadata TEXT,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )
        """)

        # Create logical_models table (logical model names like "auto", "fast", "smart")
        await db.execute("""
            CREATE TABLE IF NOT EXISTS logical_models (
                model_name TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                description TEXT,
                tier TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )
        """)

        # Create model_candidates table (provider-specific model mappings)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS model_candidates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                logical_model TEXT NOT NULL,
                provider_id TEXT NOT NULL,
                provider_model_id TEXT NOT NULL,
                tier TEXT NOT NULL,
                priority INTEGER NOT NULL DEFAULT 100,
                enabled INTEGER NOT NULL DEFAULT 1,
                cost_per_1k_prompt_tokens REAL,
                cost_per_1k_completion_tokens REAL,
                max_tokens INTEGER,
                supports_streaming INTEGER NOT NULL DEFAULT 1,
                supports_tools INTEGER NOT NULL DEFAULT 0,
                supports_vision INTEGER NOT NULL DEFAULT 0,
                metadata TEXT,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                UNIQUE(logical_model, provider_id, provider_model_id),
                FOREIGN KEY(logical_model) REFERENCES logical_models(model_name),
                FOREIGN KEY(provider_id) REFERENCES providers(provider_id)
            )
        """)

        # Create audit_log table (configuration change tracking)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp INTEGER NOT NULL,
                action TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                changed_by TEXT,
                changes TEXT,
                reason TEXT
            )
        """)

        # Create indexes for performance
        await db.execute("CREATE INDEX IF NOT EXISTS idx_api_keys_hashed ON api_keys(hashed_key)")
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_providers_enabled ON providers(enabled, priority)"
        )
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_model_candidates_logical ON model_candidates(logical_model, enabled, tier, priority)"
        )
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_model_candidates_provider ON model_candidates(provider_id, enabled)"
        )
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_audit_log_entity ON audit_log(entity_type, entity_id, timestamp DESC)"
        )
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_audit_log_timestamp ON audit_log(timestamp DESC)"
        )

        await db.commit()

    # 2. Initialize Metrics Database
    async with get_db_connection(get_metrics_db_path()) as db:
        await _apply_sqlite_optimizations(db)

        # Create health_checks table (historical data)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS health_checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider_id TEXT NOT NULL,
                checked_at INTEGER NOT NULL,
                ok INTEGER NOT NULL,
                latency_ms REAL,
                error_message TEXT
            )
        """)

        # Create strategy_state table (latest snapshot)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS strategy_state (
                provider_id TEXT PRIMARY KEY,
                ok INTEGER NOT NULL,
                latency_ms REAL,
                checked_at INTEGER NOT NULL,
                error_message TEXT
            )
        """)

        # Create request_log table
        await db.execute("""
            CREATE TABLE IF NOT EXISTS request_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL UNIQUE,
                started_at INTEGER NOT NULL,
                ended_at INTEGER,
                ingress_protocol TEXT NOT NULL,
                requested_model TEXT,
                routed_provider_id TEXT,
                routed_model_id TEXT,
                tier TEXT,
                stream INTEGER NOT NULL DEFAULT 0,
                prompt_tokens_est INTEGER,
                completion_tokens_est INTEGER,
                provider_prompt_tokens INTEGER,
                provider_completion_tokens INTEGER,
                status TEXT,
                error_type TEXT,
                error_message TEXT,
                routing_mode TEXT,
                logical_model TEXT,
                final_provider_id TEXT,
                final_provider_model_id TEXT,
                attempt_count INTEGER DEFAULT 1,
                attempts_json TEXT,
                classification_json TEXT,
                api_key_id INTEGER
            )
        """)

        # v0.2 migration: Add routing columns if they don't exist
        try:
            cursor = await db.execute("PRAGMA table_info(request_log)")
            columns = await cursor.fetchall()
            column_names = [col[1] for col in columns]

            for col in [
                "routing_mode",
                "logical_model",
                "final_provider_id",
                "final_provider_model_id",
                "attempt_count",
                "attempts_json",
                "classification_json",
                "api_key_id",
            ]:
                if col not in column_names:
                    await db.execute(f"ALTER TABLE request_log ADD COLUMN {col} TEXT")
        except Exception:
            pass

        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_request_log_started ON request_log(started_at DESC)"
        )
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_request_log_provider ON request_log(routed_provider_id, started_at DESC)"
        )

        # metrics_counters: portable metric store mirroring Prometheus counter shape.
        # Always written to regardless of external telemetry configuration.
        await db.execute("""
            CREATE TABLE IF NOT EXISTS metrics_counters (
                name TEXT NOT NULL,
                labels_json TEXT NOT NULL DEFAULT '{}',
                value REAL NOT NULL DEFAULT 0,
                updated_at INTEGER NOT NULL,
                PRIMARY KEY (name, labels_json)
            )
        """)
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_metrics_counters_name ON metrics_counters(name)"
        )

        await db.commit()

    # Initialize shadow mode tables
    from app.shadow import init_shadow_tables

    await init_shadow_tables()

    # Run database migrations before seed data so schema is up-to-date
    from app.migrations.migration_manager import MigrationManager

    migration_manager = MigrationManager(settings.database_path)
    try:
        await migration_manager.run_migrations()
    except Exception as e:
        logger.error(f"Error running migrations: {e}", exc_info=True)

    # Initialize seed data if tables are empty (must run after migrations)
    from app.admin.seed import init_seed_data

    await init_seed_data()


async def write_health(
    provider_id: str,
    ok: bool,
    latency_ms: float | None = None,
    error_message: str | None = None,
):
    """Write health check result to database."""
    checked_at = int(time.time() * 1000)  # milliseconds

    async with get_db_connection(get_metrics_db_path()) as db:
        # Insert into history table
        await db.execute(
            """
            INSERT INTO health_checks (provider_id, checked_at, ok, latency_ms, error_message)
            VALUES (?, ?, ?, ?, ?)
        """,
            (provider_id, checked_at, int(ok), latency_ms, error_message),
        )

        # Update latest snapshot
        await db.execute(
            """
            INSERT OR REPLACE INTO strategy_state
            (provider_id, ok, latency_ms, checked_at, error_message)
            VALUES (?, ?, ?, ?, ?)
        """,
            (provider_id, int(ok), latency_ms, checked_at, error_message),
        )

        await db.commit()


async def batch_write_health(results: dict[str, dict[str, Any]]):
    """Write multiple health check results in a single transaction.

    This function is optimized for batch writes to reduce database I/O.
    Instead of opening N connections and performing N commits (one per provider),
    it opens a single connection and commits all results in one transaction.

    Args:
        results: Dictionary mapping provider_id to health check result
                 {
                     "provider_id": {
                         "ok": bool,
                         "latency_ms": float or None,
                         "error_message": str or None,
                         "checked_at": int (unix timestamp ms)
                     }
                 }
    """
    if not results:
        return

    async with get_db_connection(get_metrics_db_path()) as db:
        # Prepare batch data for history inserts
        history_rows = [
            (
                provider_id,
                result["checked_at"],
                int(result["ok"]),
                result.get("latency_ms"),
                result.get("error_message"),
            )
            for provider_id, result in results.items()
        ]

        # Prepare batch data for state updates
        state_rows = [
            (
                provider_id,
                int(result["ok"]),
                result.get("latency_ms"),
                result["checked_at"],
                result.get("error_message"),
            )
            for provider_id, result in results.items()
        ]

        # Batch insert into history table
        await db.executemany(
            """
            INSERT INTO health_checks (provider_id, checked_at, ok, latency_ms, error_message)
            VALUES (?, ?, ?, ?, ?)
        """,
            history_rows,
        )

        # Batch update latest snapshot
        await db.executemany(
            """
            INSERT OR REPLACE INTO strategy_state
            (provider_id, ok, latency_ms, checked_at, error_message)
            VALUES (?, ?, ?, ?, ?)
        """,
            state_rows,
        )

        # Single commit for all operations
        await db.commit()


async def get_latest_states() -> dict[str, dict[str, Any]]:
    """Get latest health state for all providers."""
    async with get_db_connection(get_metrics_db_path()) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT provider_id, ok, latency_ms, checked_at, error_message
            FROM strategy_state
        """) as cursor:
            rows = await cursor.fetchall()

            result = {}
            for row in rows:
                result[row["provider_id"]] = {
                    "ok": bool(row["ok"]),
                    "latency_ms": row["latency_ms"],
                    "checked_at": row["checked_at"],
                    "error_message": row["error_message"],
                }
            return result


async def get_health_history(
    provider_id: str, limit: int = 100, page: int = 1, page_size: int = 50
) -> tuple[list[dict[str, Any]], int]:
    """Get health check history for a provider with pagination.

    Args:
        provider_id: Provider ID to filter by
        limit: Maximum total records (for backward compatibility)
        page: Page number (1-indexed)
        page_size: Number of records per page

    Returns:
        Tuple of (health_checks, total_count)
    """
    async with get_db_connection(get_metrics_db_path()) as db:
        db.row_factory = aiosqlite.Row

        # Get total count
        async with db.execute(
            """
            SELECT COUNT(*) as total
            FROM health_checks
            WHERE provider_id = ?
        """,
            (provider_id,),
        ) as cursor:
            row = await cursor.fetchone()
            total_count = row["total"] if row else 0

        # Get paginated results
        offset = (page - 1) * page_size
        async with db.execute(
            """
            SELECT checked_at, ok, latency_ms, error_message
            FROM health_checks
            WHERE provider_id = ?
            ORDER BY checked_at DESC
            LIMIT ? OFFSET ?
        """,
            (provider_id, page_size, offset),
        ) as cursor:
            rows = await cursor.fetchall()

            health_checks = [
                {
                    "checked_at": row["checked_at"],
                    "ok": bool(row["ok"]),
                    "latency_ms": row["latency_ms"],
                    "error_message": row["error_message"],
                }
                for row in rows
            ]

            return health_checks, total_count


# Shared column list for request_log INSERT statements (single source of truth)
_REQUEST_LOG_COLUMNS = (
    "request_id",
    "started_at",
    "ended_at",
    "ingress_protocol",
    "requested_model",
    "routed_provider_id",
    "routed_model_id",
    "tier",
    "stream",
    "prompt_tokens_est",
    "completion_tokens_est",
    "provider_prompt_tokens",
    "provider_completion_tokens",
    "status",
    "error_type",
    "error_message",
    "routing_mode",
    "logical_model",
    "final_provider_id",
    "final_provider_model_id",
    "attempt_count",
    "attempts_json",
    "classification_json",
    "api_key_id",
)

_REQUEST_LOG_INSERT_SQL = f"""
    INSERT INTO request_log ({", ".join(_REQUEST_LOG_COLUMNS)})
    VALUES ({", ".join("?" for _ in _REQUEST_LOG_COLUMNS)})
"""


def _entry_to_row(entry: dict[str, Any]) -> tuple:
    """Convert a log entry dict to a row tuple matching _REQUEST_LOG_COLUMNS."""
    return (
        entry.get("request_id"),
        entry.get("started_at"),
        entry.get("ended_at"),
        entry.get("ingress_protocol"),
        entry.get("requested_model"),
        entry.get("routed_provider_id"),
        entry.get("routed_model_id"),
        entry.get("tier"),
        int(entry.get("stream", False)),
        entry.get("prompt_tokens_est"),
        entry.get("completion_tokens_est"),
        entry.get("provider_prompt_tokens"),
        entry.get("provider_completion_tokens"),
        entry.get("status"),
        entry.get("error_type"),
        entry.get("error_message"),
        entry.get("routing_mode"),
        entry.get("logical_model"),
        entry.get("final_provider_id"),
        entry.get("final_provider_model_id"),
        entry.get("attempt_count", 1),
        entry.get("attempts_json"),
        entry.get("classification_json"),
        entry.get("api_key_id"),
    )


async def write_request_log(log_entry: dict[str, Any]):
    """Write a single request log entry to database.

    For production use, prefer RequestLogQueue.enqueue() for batched writes.
    """
    await batch_write_request_logs([log_entry])


async def batch_write_request_logs(log_entries: list[dict[str, Any]]):
    """Write multiple request log entries in a single transaction.

    This function is optimized for batch writes to reduce SQLite lock contention.
    Similar to batch_write_health(), it groups multiple writes into one transaction.

    Args:
        log_entries: List of log entry dictionaries
    """
    if not log_entries:
        return

    async with get_db_connection(get_metrics_db_path()) as db:
        rows = [_entry_to_row(entry) for entry in log_entries]
        await db.executemany(_REQUEST_LOG_INSERT_SQL, rows)
        await db.commit()

        logger.debug(f"Batch wrote {len(log_entries)} request logs")


class RequestLogQueue:
    """
    Queue manager for batched request log writes.

    Accumulates request logs and writes them in batches to reduce
    SQLite write contention. Flushes either when batch size is reached
    or after flush interval timeout.
    """

    def __init__(self, batch_size: int = 100, flush_interval: float = 5.0):
        """
        Initialize the request log queue.

        Args:
            batch_size: Maximum entries per batch before auto-flush
            flush_interval: Seconds to wait before auto-flush
        """
        self.batch_size = batch_size
        self.flush_interval = flush_interval
        self._queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._writer_task: asyncio.Task | None = None
        self._running = False

    def enqueue(self, log_entry: dict[str, Any]):
        """
        Add a log entry to the queue (non-blocking).

        Args:
            log_entry: Log entry dictionary
        """
        try:
            self._queue.put_nowait(log_entry)
        except asyncio.QueueFull:
            logger.error("Request log queue full, dropping entry")

    async def start_writer(self):
        """Start the background batch writer task."""
        if self._running:
            return

        self._running = True
        self._writer_task = asyncio.create_task(self._batch_writer())
        logger.info(
            f"Request log batch writer started (batch_size={self.batch_size}, flush_interval={self.flush_interval}s)"
        )

    async def stop_writer(self):
        """Stop the background writer and flush remaining entries."""
        if not self._running:
            return

        self._running = False

        # Cancel writer task
        if self._writer_task:
            self._writer_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._writer_task

        # Flush remaining entries
        await self.flush()
        logger.info("Request log batch writer stopped")

    async def flush(self):
        """Flush all queued entries immediately."""
        entries = []

        # Drain queue
        while not self._queue.empty():
            try:
                entry = self._queue.get_nowait()
                entries.append(entry)
            except asyncio.QueueEmpty:
                break

        if entries:
            try:
                await batch_write_request_logs(entries)
                logger.debug(f"Flushed {len(entries)} request logs")
            except Exception as e:
                logger.error(f"Error flushing request logs: {e}", exc_info=True)

    async def _batch_writer(self):
        """Background task that periodically flushes batches."""
        batch = []
        last_flush = time.time()

        while self._running:
            try:
                # Wait for next entry or timeout
                try:
                    entry = await asyncio.wait_for(
                        self._queue.get(),
                        timeout=1.0,  # Check running flag every second
                    )
                    batch.append(entry)
                except TimeoutError:
                    pass

                # Check if we should flush
                should_flush = len(batch) >= self.batch_size or (
                    batch and time.time() - last_flush >= self.flush_interval
                )

                if should_flush and batch:
                    try:
                        await batch_write_request_logs(batch)
                        logger.debug(f"Batch wrote {len(batch)} request logs")
                        batch = []
                        last_flush = time.time()
                    except Exception as e:
                        logger.error(f"Error in batch writer: {e}", exc_info=True)
                        # Keep entries in batch for retry
                        await asyncio.sleep(1)

            except Exception as e:
                logger.error(f"Unexpected error in batch writer: {e}", exc_info=True)
                await asyncio.sleep(1)


# Global request log queue instance
_request_log_queue: RequestLogQueue | None = None


def get_request_log_queue() -> RequestLogQueue:
    """Get or create the global request log queue instance."""
    global _request_log_queue
    if _request_log_queue is None:
        _request_log_queue = RequestLogQueue()
    return _request_log_queue


async def get_recent_requests(limit: int = 100) -> list[dict[str, Any]]:
    """Get recent request logs for debugging."""
    async with get_db_connection(get_metrics_db_path()) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT
                request_id, started_at, ended_at, ingress_protocol,
                requested_model, routed_provider_id, routed_model_id, tier,
                stream, prompt_tokens_est, completion_tokens_est,
                provider_prompt_tokens, provider_completion_tokens,
                status, error_type, error_message,
                (ended_at - started_at) as latency_ms
            FROM request_log
            ORDER BY started_at DESC
            LIMIT ?
        """,
            (limit,),
        ) as cursor:
            rows = await cursor.fetchall()

            return [
                {
                    "request_id": row["request_id"],
                    "started_at": row["started_at"],
                    "ended_at": row["ended_at"],
                    "latency_ms": row["latency_ms"],
                    "ingress_protocol": row["ingress_protocol"],
                    "requested_model": row["requested_model"],
                    "routed_provider_id": row["routed_provider_id"],
                    "routed_model_id": row["routed_model_id"],
                    "tier": row["tier"],
                    "stream": bool(row["stream"]),
                    "prompt_tokens_est": row["prompt_tokens_est"],
                    "completion_tokens_est": row["completion_tokens_est"],
                    "provider_prompt_tokens": row["provider_prompt_tokens"],
                    "provider_completion_tokens": row["provider_completion_tokens"],
                    "status": row["status"],
                    "error_type": row["error_type"],
                    "error_message": row["error_message"],
                }
                for row in rows
            ]


async def get_request_by_id(request_id: str) -> dict[str, Any] | None:
    """Get a specific request log by ID."""
    async with get_db_connection(get_metrics_db_path()) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT
                request_id, started_at, ended_at, ingress_protocol,
                requested_model, routed_provider_id, routed_model_id, tier,
                stream, prompt_tokens_est, completion_tokens_est,
                provider_prompt_tokens, provider_completion_tokens,
                status, error_type, error_message,
                (ended_at - started_at) as latency_ms
            FROM request_log
            WHERE request_id = ?
        """,
            (request_id,),
        ) as cursor:
            row = await cursor.fetchone()

            if not row:
                return None

            return {
                "request_id": row["request_id"],
                "started_at": row["started_at"],
                "ended_at": row["ended_at"],
                "latency_ms": row["latency_ms"],
                "ingress_protocol": row["ingress_protocol"],
                "requested_model": row["requested_model"],
                "routed_provider_id": row["routed_provider_id"],
                "routed_model_id": row["routed_model_id"],
                "tier": row["tier"],
                "stream": bool(row["stream"]),
                "prompt_tokens_est": row["prompt_tokens_est"],
                "completion_tokens_est": row["completion_tokens_est"],
                "provider_prompt_tokens": row["provider_prompt_tokens"],
                "provider_completion_tokens": row["provider_completion_tokens"],
                "status": row["status"],
                "error_type": row["error_type"],
                "error_message": row["error_message"],
            }


async def get_provider_stats(provider_id: str, window_minutes: int = 60) -> dict[str, Any]:
    """Get provider statistics for the scoring system."""
    cutoff_time = int((time.time() - window_minutes * 60) * 1000)

    async with get_db_connection(get_metrics_db_path()) as db:
        db.row_factory = aiosqlite.Row

        # Get request counts and error rates
        async with db.execute(
            """
            SELECT
                COUNT(*) as total_requests,
                SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) as error_count,
                AVG(ended_at - started_at) as avg_latency_ms
            FROM request_log
            WHERE routed_provider_id = ? AND started_at > ?
        """,
            (provider_id, cutoff_time),
        ) as cursor:
            row = await cursor.fetchone()

            total = row["total_requests"] or 0
            errors = row["error_count"] or 0
            avg_latency = row["avg_latency_ms"] or 0

            return {
                "total_requests": total,
                "error_count": errors,
                "error_rate": errors / total if total > 0 else 0.0,
                "avg_latency_ms": avg_latency,
            }


# ============================================================================
# Settings Management
# ============================================================================


async def get_setting(key: str) -> Any | None:
    """Get a setting value by key, converting to appropriate Python type."""
    async with get_db_connection(app.config.settings.database_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT value, value_type FROM app_settings WHERE key = ?
        """,
            (key,),
        ) as cursor:
            row = await cursor.fetchone()

            if not row:
                return None

            value = row["value"]
            value_type = row["value_type"]

            # Convert string value to appropriate type
            if value_type == "int":
                return int(value)
            elif value_type == "float":
                return float(value)
            elif value_type == "bool":
                return value.lower() in ("true", "1", "yes")
            elif value_type == "json":
                import json

                return json.loads(value)
            else:  # string
                return value


async def set_setting(
    key: str, value: Any, description: str | None = None, updated_by: str | None = None
) -> None:
    """Set a setting value, automatically detecting type."""
    import json

    # Determine value type and convert to string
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

    updated_at = int(time.time() * 1000)

    async with get_db_connection(app.config.settings.database_path) as db:
        await db.execute(
            """
            INSERT OR REPLACE INTO app_settings
            (key, value, value_type, description, updated_at, updated_by)
            VALUES (?, ?, ?, ?, ?, ?)
        """,
            (key, value_str, value_type, description, updated_at, updated_by),
        )
        await db.commit()


async def get_all_settings() -> dict[str, dict[str, Any]]:
    """Get all settings as a dictionary with metadata."""
    async with get_db_connection(app.config.settings.database_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT key, value, value_type, description, updated_at, updated_by
            FROM app_settings
            ORDER BY key
        """) as cursor:
            rows = await cursor.fetchall()

            result = {}
            for row in rows:
                key = row["key"]
                value = row["value"]
                value_type = row["value_type"]

                # Convert string value to appropriate type
                if value_type == "int":
                    parsed_value = int(value)
                elif value_type == "float":
                    parsed_value = float(value)
                elif value_type == "bool":
                    parsed_value = value.lower() in ("true", "1", "yes")
                elif value_type == "json":
                    import json

                    parsed_value = json.loads(value)
                else:
                    parsed_value = value

                result[key] = {
                    "value": parsed_value,
                    "type": value_type,
                    "description": row["description"],
                    "updated_at": row["updated_at"],
                    "updated_by": row["updated_by"],
                }

            return result


# ============================================================================
# Provider Management
# ============================================================================


async def get_providers(enabled_only: bool = False) -> list[dict[str, Any]]:
    """Get all providers, optionally filtering to enabled only."""
    async with get_db_connection(app.config.settings.database_path) as db:
        db.row_factory = aiosqlite.Row

        query = """
            SELECT provider_id, provider_type, display_name, base_url,
                   api_key, api_key_env,
                   region, enabled, priority, max_retries, timeout_seconds,
                   rate_limit_rpm, rate_limit_tpm, metadata, created_at, updated_at
            FROM providers
        """

        if enabled_only:
            query += " WHERE enabled = 1"

        query += " ORDER BY enabled DESC, provider_id ASC"

        async with db.execute(query) as cursor:
            rows = await cursor.fetchall()

            result = []
            for row in rows:
                import json

                result.append(
                    {
                        "provider_id": row["provider_id"],
                        "provider_type": row["provider_type"],
                        "display_name": row["display_name"],
                        "base_url": row["base_url"],
                        "api_key": row["api_key"],
                        "api_key_env": row["api_key_env"],
                        "region": row["region"],
                        "enabled": bool(row["enabled"]),
                        "priority": row["priority"],
                        "max_retries": row["max_retries"],
                        "timeout_seconds": row["timeout_seconds"],
                        "rate_limit_rpm": row["rate_limit_rpm"],
                        "rate_limit_tpm": row["rate_limit_tpm"],
                        "metadata": json.loads(row["metadata"]) if row["metadata"] else None,
                        "created_at": row["created_at"],
                        "updated_at": row["updated_at"],
                    }
                )

            return result


async def get_provider(provider_id: str) -> dict[str, Any] | None:
    """Get a single provider by ID."""
    async with get_db_connection(app.config.settings.database_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT provider_id, provider_type, display_name, base_url,
                   api_key, api_key_env,
                   region, enabled, priority, max_retries, timeout_seconds,
                   rate_limit_rpm, rate_limit_tpm, metadata, created_at, updated_at
            FROM providers
            WHERE provider_id = ?
        """,
            (provider_id,),
        ) as cursor:
            row = await cursor.fetchone()

            if not row:
                return None

            import json

            return {
                "provider_id": row["provider_id"],
                "provider_type": row["provider_type"],
                "display_name": row["display_name"],
                "base_url": row["base_url"],
                "api_key": row["api_key"],
                "api_key_env": row["api_key_env"],
                "region": row["region"],
                "enabled": bool(row["enabled"]),
                "priority": row["priority"],
                "max_retries": row["max_retries"],
                "timeout_seconds": row["timeout_seconds"],
                "rate_limit_rpm": row["rate_limit_rpm"],
                "rate_limit_tpm": row["rate_limit_tpm"],
                "metadata": json.loads(row["metadata"]) if row["metadata"] else None,
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }


async def create_provider(provider_data: dict[str, Any]) -> str:
    """Create a new provider. Returns provider_id."""
    import json

    now = int(time.time() * 1000)
    provider_id = provider_data["provider_id"]

    async with get_db_connection(app.config.settings.database_path) as db:
        await db.execute(
            """
            INSERT INTO providers (
                provider_id, provider_type, display_name, base_url,
                api_key, api_key_env,
                region, enabled, priority, max_retries, timeout_seconds,
                rate_limit_rpm, rate_limit_tpm, metadata, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
            (
                provider_id,
                provider_data["provider_type"],
                provider_data["display_name"],
                provider_data.get("base_url"),
                provider_data.get("api_key"),
                provider_data.get("api_key_env"),
                provider_data.get("region"),
                int(provider_data.get("enabled", True)),
                provider_data.get("priority", 100),
                provider_data.get("max_retries", 3),
                provider_data.get("timeout_seconds", 30),
                provider_data.get("rate_limit_rpm"),
                provider_data.get("rate_limit_tpm"),
                json.dumps(provider_data.get("metadata"))
                if provider_data.get("metadata")
                else None,
                now,
                now,
            ),
        )
        await db.commit()

    return provider_id


async def update_provider(provider_id: str, updates: dict[str, Any]) -> bool:
    """Update an existing provider. Returns True if updated, False if not found."""
    import json

    # Build dynamic UPDATE query based on provided fields
    allowed_fields = {
        "provider_type",
        "display_name",
        "base_url",
        "api_key",
        "api_key_env",
        "region",
        "enabled",
        "priority",
        "max_retries",
        "timeout_seconds",
        "rate_limit_rpm",
        "rate_limit_tpm",
        "metadata",
    }

    update_fields = []
    values = []

    for field, value in updates.items():
        if field in allowed_fields:
            update_fields.append(f"{field} = ?")
            if field == "enabled":
                values.append(int(value))
            elif field == "metadata":
                # Merge metadata additively: read existing, merge new keys, write back
                # This preserves capability metadata (auto_initialized, supports_streaming)
                # while updating config fields
                existing_metadata = {}
                existing_provider = await get_provider(provider_id)
                if existing_provider and existing_provider.get("metadata"):
                    existing_meta = existing_provider["metadata"]
                    if isinstance(existing_meta, str):
                        existing_metadata = json.loads(existing_meta)
                    elif isinstance(existing_meta, dict):
                        existing_metadata = existing_meta

                if isinstance(value, dict):
                    # Deep merge: for nested dicts like "config", merge keys
                    for k, v in value.items():
                        if isinstance(v, dict) and isinstance(existing_metadata.get(k), dict):
                            existing_metadata[k].update(v)
                        else:
                            existing_metadata[k] = v
                    values.append(json.dumps(existing_metadata))
                else:
                    values.append(json.dumps(value) if value else None)
            else:
                values.append(value)

    if not update_fields:
        return False

    # Always update timestamp
    update_fields.append("updated_at = ?")
    values.append(int(time.time() * 1000))
    values.append(provider_id)

    query = f"UPDATE providers SET {', '.join(update_fields)} WHERE provider_id = ?"

    async with get_db_connection(app.config.settings.database_path) as db_conn:
        cursor = await db_conn.execute(query, values)
        await db_conn.commit()
        return cursor.rowcount > 0


async def delete_provider(provider_id: str) -> bool:
    """Delete a provider. Returns True if deleted, False if not found."""
    async with get_db_connection(app.config.settings.database_path) as db:
        cursor = await db.execute(
            """
            DELETE FROM providers WHERE provider_id = ?
        """,
            (provider_id,),
        )
        await db.commit()
        return cursor.rowcount > 0


# ============================================================================
# Logical Models and Candidates Management
# ============================================================================


async def get_logical_models(enabled_only: bool = False) -> list[dict[str, Any]]:
    """Get all logical models."""
    async with get_db_connection(app.config.settings.database_path) as db:
        db.row_factory = aiosqlite.Row

        query = """
            SELECT model_name, display_name, description, tier, enabled,
                   created_at, updated_at
            FROM logical_models
        """

        if enabled_only:
            query += " WHERE enabled = 1"

        query += " ORDER BY model_name ASC"

        async with db.execute(query) as cursor:
            rows = await cursor.fetchall()

            return [
                {
                    "model_name": row["model_name"],
                    "display_name": row["display_name"],
                    "description": row["description"],
                    "tier": row["tier"],
                    "enabled": bool(row["enabled"]),
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                }
                for row in rows
            ]


async def get_candidates(
    logical_model: str | None = None,
    provider_id: str | None = None,
    tier: str | None = None,
    enabled_only: bool = False,
) -> list[dict[str, Any]]:
    """Get model candidates with optional filters."""
    async with get_db_connection(app.config.settings.database_path) as db:
        db.row_factory = aiosqlite.Row

        query = """
            SELECT id, logical_model, provider_id, provider_model_id, tier,
                   priority, enabled, cost_per_1k_prompt_tokens,
                   cost_per_1k_completion_tokens, max_tokens,
                   supports_streaming, supports_tools, supports_vision,
                   metadata, created_at, updated_at
            FROM model_candidates
            WHERE 1=1
        """

        params = []

        if logical_model:
            query += " AND logical_model = ?"
            params.append(logical_model)

        if provider_id:
            query += " AND provider_id = ?"
            params.append(provider_id)

        if tier:
            query += " AND tier = ?"
            params.append(tier)

        if enabled_only:
            query += " AND enabled = 1"

        query += " ORDER BY provider_id ASC, logical_model ASC, priority ASC"

        async with db.execute(query, params) as cursor:
            rows = await cursor.fetchall()

            result = []
            for row in rows:
                import json

                result.append(
                    {
                        "id": row["id"],
                        "logical_model": row["logical_model"],
                        "provider_id": row["provider_id"],
                        "provider_model_id": row["provider_model_id"],
                        "tier": row["tier"],
                        "priority": row["priority"],
                        "enabled": bool(row["enabled"]),
                        "cost_per_1k_prompt_tokens": row["cost_per_1k_prompt_tokens"],
                        "cost_per_1k_completion_tokens": row["cost_per_1k_completion_tokens"],
                        "max_tokens": row["max_tokens"],
                        "supports_streaming": bool(row["supports_streaming"]),
                        "supports_tools": bool(row["supports_tools"]),
                        "supports_vision": bool(row["supports_vision"]),
                        "metadata": json.loads(row["metadata"]) if row["metadata"] else None,
                        "created_at": row["created_at"],
                        "updated_at": row["updated_at"],
                    }
                )

            return result


async def create_candidate(candidate_data: dict[str, Any]) -> int:
    """Create a new model candidate. Returns candidate ID."""
    import json

    now = int(time.time() * 1000)

    async with get_db_connection(app.config.settings.database_path) as db:
        cursor = await db.execute(
            """
            INSERT INTO model_candidates (
                logical_model, provider_id, provider_model_id, tier, priority,
                enabled, cost_per_1k_prompt_tokens, cost_per_1k_completion_tokens,
                max_tokens, supports_streaming, supports_tools, supports_vision,
                metadata, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
            (
                candidate_data["logical_model"],
                candidate_data["provider_id"],
                candidate_data["provider_model_id"],
                candidate_data["tier"],
                candidate_data.get("priority", 100),
                int(candidate_data.get("enabled", True)),
                candidate_data.get("cost_per_1k_prompt_tokens"),
                candidate_data.get("cost_per_1k_completion_tokens"),
                candidate_data.get("max_tokens"),
                int(candidate_data.get("supports_streaming", True)),
                int(candidate_data.get("supports_tools", False)),
                int(candidate_data.get("supports_vision", False)),
                json.dumps(candidate_data.get("metadata"))
                if candidate_data.get("metadata")
                else None,
                now,
                now,
            ),
        )
        await db.commit()
        return cursor.lastrowid


async def update_candidate(candidate_id: int, updates: dict[str, Any]) -> bool:
    """Update an existing model candidate. Returns True if updated, False if not found."""
    import json

    # Build dynamic UPDATE query based on provided fields
    allowed_fields = {
        "logical_model",
        "provider_id",
        "provider_model_id",
        "tier",
        "priority",
        "enabled",
        "cost_per_1k_prompt_tokens",
        "cost_per_1k_completion_tokens",
        "max_tokens",
        "supports_streaming",
        "supports_tools",
        "supports_vision",
        "metadata",
    }

    update_fields = []
    values = []

    for field, value in updates.items():
        if field in allowed_fields:
            update_fields.append(f"{field} = ?")
            if field in ("enabled", "supports_streaming", "supports_tools", "supports_vision"):
                values.append(int(value))
            elif field == "metadata":
                values.append(json.dumps(value) if value else None)
            else:
                values.append(value)

    if not update_fields:
        return False

    # Always update timestamp
    update_fields.append("updated_at = ?")
    values.append(int(time.time() * 1000))
    values.append(candidate_id)

    query = f"UPDATE model_candidates SET {', '.join(update_fields)} WHERE id = ?"

    async with get_db_connection(app.config.settings.database_path) as db:
        cursor = await db.execute(query, values)
        await db.commit()
        return cursor.rowcount > 0


async def get_candidate(candidate_id: int) -> dict[str, Any] | None:
    """Get a single model candidate by ID."""
    candidates = await get_candidates()
    for candidate in candidates:
        if candidate["id"] == candidate_id:
            return candidate
    return None


async def delete_candidate(candidate_id: int) -> bool:
    """Delete a model candidate. Returns True if deleted, False if not found."""
    async with get_db_connection(app.config.settings.database_path) as db:
        cursor = await db.execute(
            """
            DELETE FROM model_candidates WHERE id = ?
        """,
            (candidate_id,),
        )
        await db.commit()
        return cursor.rowcount > 0


# ============================================================================
# Audit Log
# ============================================================================


async def write_audit_log(
    action: str,
    entity_type: str,
    entity_id: str,
    changes: dict[str, Any] | None = None,
    changed_by: str | None = None,
    reason: str | None = None,
) -> None:
    """Write an audit log entry for configuration changes."""
    import json

    timestamp = int(time.time() * 1000)
    changes_json = json.dumps(changes) if changes else None

    async with get_db_connection(app.config.settings.database_path) as db:
        await db.execute(
            """
            INSERT INTO audit_log (
                timestamp, action, entity_type, entity_id,
                changed_by, changes, reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
            (timestamp, action, entity_type, entity_id, changed_by, changes_json, reason),
        )
        await db.commit()


async def get_audit_log(
    entity_type: str | None = None, entity_id: str | None = None, limit: int = 100
) -> list[dict[str, Any]]:
    """Get audit log entries with optional filters."""
    async with get_db_connection(app.config.settings.database_path) as db:
        db.row_factory = aiosqlite.Row

        query = """
            SELECT id, timestamp, action, entity_type, entity_id,
                   changed_by, changes, reason
            FROM audit_log
            WHERE 1=1
        """

        params = []

        if entity_type:
            query += " AND entity_type = ?"
            params.append(entity_type)

        if entity_id:
            query += " AND entity_id = ?"
            params.append(entity_id)

        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)

        async with db.execute(query, params) as cursor:
            rows = await cursor.fetchall()

            result = []
            for row in rows:
                import json

                result.append(
                    {
                        "id": row["id"],
                        "timestamp": row["timestamp"],
                        "action": row["action"],
                        "entity_type": row["entity_type"],
                        "entity_id": row["entity_id"],
                        "changed_by": row["changed_by"],
                        "changes": json.loads(row["changes"]) if row["changes"] else None,
                        "reason": row["reason"],
                    }
                )

            return result


# ============================================================================
# API Key Management
# ============================================================================


async def get_api_keys() -> list[dict[str, Any]]:
    """Get all API keys."""
    async with get_db_connection(app.config.settings.database_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT id, key_prefix, name, enabled, quota_usd, used_usd, created_at, last_used_at
            FROM api_keys
            ORDER BY created_at DESC
        """) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]


async def create_api_key(
    name: str, hashed_key: str, key_prefix: str, quota_usd: float | None = None
) -> int:
    """Create a new API key."""
    now = int(time.time() * 1000)
    async with get_db_connection(app.config.settings.database_path) as db:
        cursor = await db.execute(
            """
            INSERT INTO api_keys (name, hashed_key, key_prefix, quota_usd, created_at, updated_at, enabled)
            VALUES (?, ?, ?, ?, ?, ?, 1)
        """,
            (name, hashed_key, key_prefix, quota_usd, now, now),
        )
        await db.commit()
        return cursor.lastrowid


async def delete_api_key(key_id: int) -> bool:
    """Delete an API key."""
    async with get_db_connection(app.config.settings.database_path) as db:
        cursor = await db.execute("DELETE FROM api_keys WHERE id = ?", (key_id,))
        await db.commit()
        return cursor.rowcount > 0


async def update_api_key(key_id: int, updates: dict[str, Any]) -> bool:
    """Update an API key."""
    allowed_fields = {"name", "enabled", "quota_usd"}
    fields = []
    values = []

    for k, v in updates.items():
        if k in allowed_fields:
            fields.append(f"{k} = ?")
            values.append(v)

    if not fields:
        return False

    fields.append("updated_at = ?")
    values.append(int(time.time() * 1000))
    values.append(key_id)

    query = f"UPDATE api_keys SET {', '.join(fields)} WHERE id = ?"

    async with get_db_connection(app.config.settings.database_path) as db:
        cursor = await db.execute(query, values)
        await db.commit()
        return cursor.rowcount > 0
