"""Efficient SQLite queries for admin dashboard metrics."""
import aiosqlite
import time
from typing import Dict, List, Any
from app.config import settings


async def get_summary_metrics(window_ms: int) -> Dict[str, Any]:
    """
    Get summary metrics for the dashboard.

    Args:
        window_ms: Time window in milliseconds to analyze

    Returns:
        Dict with keys:
        - total_calls: Total number of requests
        - success_count: Number of successful requests
        - error_count: Number of failed requests
        - success_rate: Percentage of successful requests
        - avg_latency_ms: Average latency in milliseconds
        - p50_latency_ms: Median latency in milliseconds
        - p95_latency_ms: 95th percentile latency in milliseconds
    """
    cutoff_time = int(time.time() * 1000) - window_ms

    async with aiosqlite.connect(settings.database_path) as db:
        db.row_factory = aiosqlite.Row

        # Get counts and basic stats
        async with db.execute("""
            SELECT
                COUNT(*) as total_calls,
                SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END) as success_count,
                SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) as error_count,
                AVG(CASE WHEN ended_at IS NOT NULL THEN ended_at - started_at END) as avg_latency_ms
            FROM request_log
            WHERE started_at >= ?
        """, (cutoff_time,)) as cursor:
            row = await cursor.fetchone()

            total_calls = row['total_calls'] or 0
            success_count = row['success_count'] or 0
            error_count = row['error_count'] or 0
            avg_latency_ms = row['avg_latency_ms'] or 0

        # Calculate success rate
        success_rate = (success_count / total_calls * 100) if total_calls > 0 else 0.0

        # Get percentile latencies (p50 and p95)
        p50_latency_ms = 0.0
        p95_latency_ms = 0.0

        if total_calls > 0:
            # Get p50 (median)
            async with db.execute("""
                SELECT (ended_at - started_at) as latency_ms
                FROM request_log
                WHERE started_at >= ? AND ended_at IS NOT NULL
                ORDER BY latency_ms
                LIMIT 1 OFFSET (
                    SELECT COUNT(*) FROM request_log
                    WHERE started_at >= ? AND ended_at IS NOT NULL
                ) / 2
            """, (cutoff_time, cutoff_time)) as cursor:
                row = await cursor.fetchone()
                if row and row['latency_ms'] is not None:
                    p50_latency_ms = float(row['latency_ms'])

            # Get p95
            async with db.execute("""
                SELECT (ended_at - started_at) as latency_ms
                FROM request_log
                WHERE started_at >= ? AND ended_at IS NOT NULL
                ORDER BY latency_ms
                LIMIT 1 OFFSET (
                    SELECT COUNT(*) FROM request_log
                    WHERE started_at >= ? AND ended_at IS NOT NULL
                ) * 95 / 100
            """, (cutoff_time, cutoff_time)) as cursor:
                row = await cursor.fetchone()
                if row and row['latency_ms'] is not None:
                    p95_latency_ms = float(row['latency_ms'])

        return {
            'total_calls': total_calls,
            'success_count': success_count,
            'error_count': error_count,
            'success_rate': round(success_rate, 2),
            'avg_latency_ms': round(avg_latency_ms, 2),
            'p50_latency_ms': round(p50_latency_ms, 2),
            'p95_latency_ms': round(p95_latency_ms, 2)
        }


async def get_provider_metrics(window_ms: int) -> List[Dict[str, Any]]:
    """
    Get per-provider metrics with current health status.

    Args:
        window_ms: Time window in milliseconds to analyze

    Returns:
        List of dicts with keys:
        - provider_id: Provider identifier
        - total_calls: Total number of requests
        - success_count: Number of successful requests
        - error_count: Number of failed requests
        - success_rate: Percentage of successful requests
        - avg_latency_ms: Average latency in milliseconds
        - current_health: Current health status (ok/error)
        - last_checked_at: Timestamp of last health check
        - last_error_message: Most recent error message if unhealthy
    """
    cutoff_time = int(time.time() * 1000) - window_ms

    async with aiosqlite.connect(settings.database_path) as db:
        db.row_factory = aiosqlite.Row

        # Get request stats per provider
        async with db.execute("""
            SELECT
                rl.routed_provider_id as provider_id,
                COUNT(*) as total_calls,
                SUM(CASE WHEN rl.status = 'success' THEN 1 ELSE 0 END) as success_count,
                SUM(CASE WHEN rl.status = 'error' THEN 1 ELSE 0 END) as error_count,
                AVG(CASE WHEN rl.ended_at IS NOT NULL THEN rl.ended_at - rl.started_at END) as avg_latency_ms,
                ss.ok as current_health,
                ss.checked_at as last_checked_at,
                ss.error_message as last_error_message
            FROM request_log rl
            LEFT JOIN strategy_state ss ON rl.routed_provider_id = ss.provider_id
            WHERE rl.started_at >= ? AND rl.routed_provider_id IS NOT NULL
            GROUP BY rl.routed_provider_id
            ORDER BY total_calls DESC
        """, (cutoff_time,)) as cursor:
            rows = await cursor.fetchall()

            results = []
            for row in rows:
                total_calls = row['total_calls'] or 0
                success_count = row['success_count'] or 0
                error_count = row['error_count'] or 0
                success_rate = (success_count / total_calls * 100) if total_calls > 0 else 0.0

                results.append({
                    'provider_id': row['provider_id'],
                    'total_calls': total_calls,
                    'success_count': success_count,
                    'error_count': error_count,
                    'success_rate': round(success_rate, 2),
                    'avg_latency_ms': round(row['avg_latency_ms'] or 0, 2),
                    'current_health': 'ok' if row['current_health'] else 'error',
                    'last_checked_at': row['last_checked_at'],
                    'last_error_message': row['last_error_message']
                })

            return results


async def get_model_metrics(window_ms: int) -> List[Dict[str, Any]]:
    """
    Get per-model metrics (top 20 models by usage).

    Args:
        window_ms: Time window in milliseconds to analyze

    Returns:
        List of dicts with keys:
        - model_id: Model identifier
        - total_calls: Total number of requests
        - success_count: Number of successful requests
        - error_count: Number of failed requests
        - success_rate: Percentage of successful requests
        - avg_latency_ms: Average latency in milliseconds
        - total_prompt_tokens: Total prompt tokens used
        - total_completion_tokens: Total completion tokens used
    """
    cutoff_time = int(time.time() * 1000) - window_ms

    async with aiosqlite.connect(settings.database_path) as db:
        db.row_factory = aiosqlite.Row

        async with db.execute("""
            SELECT
                routed_model_id as model_id,
                COUNT(*) as total_calls,
                SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END) as success_count,
                SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) as error_count,
                AVG(CASE WHEN ended_at IS NOT NULL THEN ended_at - started_at END) as avg_latency_ms,
                SUM(COALESCE(provider_prompt_tokens, prompt_tokens_est, 0)) as total_prompt_tokens,
                SUM(COALESCE(provider_completion_tokens, completion_tokens_est, 0)) as total_completion_tokens
            FROM request_log
            WHERE started_at >= ? AND routed_model_id IS NOT NULL
            GROUP BY routed_model_id
            ORDER BY total_calls DESC
            LIMIT 20
        """, (cutoff_time,)) as cursor:
            rows = await cursor.fetchall()

            results = []
            for row in rows:
                total_calls = row['total_calls'] or 0
                success_count = row['success_count'] or 0
                error_count = row['error_count'] or 0
                success_rate = (success_count / total_calls * 100) if total_calls > 0 else 0.0

                results.append({
                    'model_id': row['model_id'],
                    'total_calls': total_calls,
                    'success_count': success_count,
                    'error_count': error_count,
                    'success_rate': round(success_rate, 2),
                    'avg_latency_ms': round(row['avg_latency_ms'] or 0, 2),
                    'total_prompt_tokens': row['total_prompt_tokens'] or 0,
                    'total_completion_tokens': row['total_completion_tokens'] or 0
                })

            return results


async def get_recent_errors(window_ms: int, limit: int = 50) -> List[Dict[str, Any]]:
    """
    Get recent error logs with details.

    Args:
        window_ms: Time window in milliseconds to analyze
        limit: Maximum number of errors to return (default: 50)

    Returns:
        List of dicts with keys:
        - request_id: Request identifier
        - started_at: Request start timestamp
        - provider_id: Provider that was used
        - model_id: Model that was used
        - tier: Complexity tier
        - error_type: Type of error
        - error_message: Detailed error message
        - latency_ms: Request latency (if available)
    """
    cutoff_time = int(time.time() * 1000) - window_ms

    async with aiosqlite.connect(settings.database_path) as db:
        db.row_factory = aiosqlite.Row

        async with db.execute("""
            SELECT
                request_id,
                started_at,
                routed_provider_id as provider_id,
                routed_model_id as model_id,
                tier,
                error_type,
                error_message,
                CASE WHEN ended_at IS NOT NULL
                    THEN ended_at - started_at
                    ELSE NULL
                END as latency_ms
            FROM request_log
            WHERE started_at >= ? AND status = 'error'
            ORDER BY started_at DESC
            LIMIT ?
        """, (cutoff_time, limit)) as cursor:
            rows = await cursor.fetchall()

            return [{
                'request_id': row['request_id'],
                'started_at': row['started_at'],
                'provider_id': row['provider_id'],
                'model_id': row['model_id'],
                'tier': row['tier'],
                'error_type': row['error_type'],
                'error_message': row['error_message'],
                'latency_ms': row['latency_ms']
            } for row in rows]


async def create_dashboard_indexes():
    """
    Create additional indexes for dashboard query performance.
    These indexes optimize the dashboard queries for filtering and aggregation.
    """
    async with aiosqlite.connect(settings.database_path) as db:
        # Index for filtering by status and time window
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_request_log_status_started
            ON request_log(status, started_at DESC)
        """)

        # Index for model metrics aggregation
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_request_log_model_started
            ON request_log(routed_model_id, started_at DESC)
        """)

        # Index for latency calculations (where ended_at is not null)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_request_log_ended_started
            ON request_log(ended_at, started_at) WHERE ended_at IS NOT NULL
        """)

        # Composite index for provider metrics
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_request_log_provider_status_started
            ON request_log(routed_provider_id, status, started_at DESC)
        """)

        await db.commit()
