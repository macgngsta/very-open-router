"""Efficient SQLite queries for admin dashboard metrics."""

import time
from typing import Any

import aiosqlite

from app.db import get_db_connection


async def get_summary_metrics(window_ms: int) -> dict[str, Any]:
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

    from app.db import get_metrics_db_path

    async with get_db_connection(get_metrics_db_path()) as db:
        db.row_factory = aiosqlite.Row

        # Get counts and basic stats
        async with db.execute(
            """
            SELECT
                COUNT(*) as total_calls,
                SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END) as success_count,
                SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) as error_count,
                AVG(CASE WHEN ended_at IS NOT NULL THEN ended_at - started_at END) as avg_latency_ms
            FROM request_log
            WHERE started_at >= ?
        """,
            (cutoff_time,),
        ) as cursor:
            row = await cursor.fetchone()

            total_calls = row["total_calls"] or 0
            success_count = row["success_count"] or 0
            error_count = row["error_count"] or 0
            avg_latency_ms = row["avg_latency_ms"] or 0

        # Calculate success rate
        success_rate = (success_count / total_calls * 100) if total_calls > 0 else 0.0

        # Get percentile latencies (p50 and p95) with a single sorted query
        p50_latency_ms = 0.0
        p95_latency_ms = 0.0

        if total_calls > 0:
            async with db.execute(
                """
                SELECT (ended_at - started_at) as latency_ms
                FROM request_log
                WHERE started_at >= ? AND ended_at IS NOT NULL
                ORDER BY latency_ms
            """,
                (cutoff_time,),
            ) as cursor:
                latencies = [row["latency_ms"] for row in await cursor.fetchall()]

                if latencies:
                    n = len(latencies)
                    p50_latency_ms = float(latencies[n // 2])
                    p95_latency_ms = float(latencies[min(n * 95 // 100, n - 1)])

        return {
            "total_calls": total_calls,
            "success_count": success_count,
            "error_count": error_count,
            "success_rate": round(success_rate, 2),
            "avg_latency_ms": round(avg_latency_ms, 2),
            "p50_latency_ms": round(p50_latency_ms, 2),
            "p95_latency_ms": round(p95_latency_ms, 2),
        }


async def get_provider_metrics(window_ms: int) -> list[dict[str, Any]]:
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

    from app.db import get_metrics_db_path

    async with get_db_connection(get_metrics_db_path()) as db:
        db.row_factory = aiosqlite.Row

        # Get request stats per provider
        async with db.execute(
            """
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
        """,
            (cutoff_time,),
        ) as cursor:
            rows = await cursor.fetchall()

            results = []
            for row in rows:
                total_calls = row["total_calls"] or 0
                success_count = row["success_count"] or 0
                error_count = row["error_count"] or 0
                success_rate = (success_count / total_calls * 100) if total_calls > 0 else 0.0

                results.append(
                    {
                        "provider_id": row["provider_id"],
                        "total_calls": total_calls,
                        "success_count": success_count,
                        "error_count": error_count,
                        "success_rate": round(success_rate, 2),
                        "avg_latency_ms": round(row["avg_latency_ms"] or 0, 2),
                        "current_health": "ok" if row["current_health"] else "error",
                        "last_checked_at": row["last_checked_at"],
                        "last_error_message": row["last_error_message"],
                    }
                )

            return results


async def get_model_metrics(window_ms: int) -> list[dict[str, Any]]:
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

    from app.db import get_metrics_db_path

    async with get_db_connection(get_metrics_db_path()) as db:
        db.row_factory = aiosqlite.Row

        async with db.execute(
            """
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
        """,
            (cutoff_time,),
        ) as cursor:
            rows = await cursor.fetchall()

            results = []
            for row in rows:
                total_calls = row["total_calls"] or 0
                success_count = row["success_count"] or 0
                error_count = row["error_count"] or 0
                success_rate = (success_count / total_calls * 100) if total_calls > 0 else 0.0

                results.append(
                    {
                        "model_id": row["model_id"],
                        "total_calls": total_calls,
                        "success_count": success_count,
                        "error_count": error_count,
                        "success_rate": round(success_rate, 2),
                        "avg_latency_ms": round(row["avg_latency_ms"] or 0, 2),
                        "total_prompt_tokens": row["total_prompt_tokens"] or 0,
                        "total_completion_tokens": row["total_completion_tokens"] or 0,
                    }
                )

            return results


async def get_recent_errors(window_ms: int, limit: int = 50) -> list[dict[str, Any]]:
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

    from app.db import get_metrics_db_path

    async with get_db_connection(get_metrics_db_path()) as db:
        db.row_factory = aiosqlite.Row

        async with db.execute(
            """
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
        """,
            (cutoff_time, limit),
        ) as cursor:
            rows = await cursor.fetchall()

            return [
                {
                    "request_id": row["request_id"],
                    "started_at": row["started_at"],
                    "provider_id": row["provider_id"],
                    "model_id": row["model_id"],
                    "tier": row["tier"],
                    "error_type": row["error_type"],
                    "error_message": row["error_message"],
                    "latency_ms": row["latency_ms"],
                }
                for row in rows
            ]


async def create_dashboard_indexes():
    """
    Create additional indexes for dashboard query performance.
    These indexes optimize the dashboard queries for filtering and aggregation.
    """
    from app.db import get_metrics_db_path

    async with get_db_connection(get_metrics_db_path()) as db:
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


async def get_routing_mode_stats(window_ms: int) -> dict[str, Any]:
    """
    Get v0.2 routing mode breakdown statistics.

    Args:
        window_ms: Time window in milliseconds to analyze

    Returns:
        Dict with counts and percentages for each routing mode
    """
    cutoff_time = int(time.time() * 1000) - window_ms

    from app.db import get_metrics_db_path

    async with get_db_connection(get_metrics_db_path()) as db:
        db.row_factory = aiosqlite.Row

        async with db.execute(
            """
            SELECT
                COUNT(*) as total_calls,
                SUM(CASE WHEN routing_mode = 'smart' THEN 1 ELSE 0 END) as smart_count,
                SUM(CASE WHEN routing_mode = 'failover' THEN 1 ELSE 0 END) as failover_count,
                SUM(CASE WHEN routing_mode = 'passthrough' THEN 1 ELSE 0 END) as passthrough_count
            FROM request_log
            WHERE started_at >= ? AND routing_mode IS NOT NULL
        """,
            (cutoff_time,),
        ) as cursor:
            row = await cursor.fetchone()

            total_calls = row["total_calls"] or 0
            smart_count = row["smart_count"] or 0
            failover_count = row["failover_count"] or 0
            passthrough_count = row["passthrough_count"] or 0

            return {
                "smart_count": smart_count,
                "smart_pct": round((smart_count / total_calls * 100) if total_calls > 0 else 0, 1),
                "failover_count": failover_count,
                "failover_pct": round(
                    (failover_count / total_calls * 100) if total_calls > 0 else 0, 1
                ),
                "passthrough_count": passthrough_count,
                "passthrough_pct": round(
                    (passthrough_count / total_calls * 100) if total_calls > 0 else 0, 1
                ),
            }


async def get_smart_routing_stats(window_ms: int) -> dict[str, Any]:
    """
    Get smart routing tier distribution and classifier usage statistics.

    Args:
        window_ms: Time window in milliseconds to analyze

    Returns:
        Dict with tier distribution and classifier usage stats
    """
    cutoff_time = int(time.time() * 1000) - window_ms

    from app.db import get_metrics_db_path

    async with get_db_connection(get_metrics_db_path()) as db:
        db.row_factory = aiosqlite.Row

        # Get tier distribution and classifier usage
        async with db.execute(
            """
            SELECT
                COUNT(*) as total_smart_requests,
                SUM(CASE WHEN logical_model = 'fast' THEN 1 ELSE 0 END) as fast_count,
                SUM(CASE WHEN logical_model = 'balanced' THEN 1 ELSE 0 END) as balanced_count,
                SUM(CASE WHEN logical_model = 'powerful' THEN 1 ELSE 0 END) as powerful_count,
                SUM(CASE WHEN logical_model = 'frontier' THEN 1 ELSE 0 END) as frontier_count,
                SUM(
                    CASE WHEN classification_json IS NOT NULL
                    AND json_extract(classification_json, '$.used_classifier') = 1
                    THEN 1 ELSE 0 END
                ) as classifier_used_count
            FROM request_log
            WHERE started_at >= ? AND routing_mode = 'smart'
        """,
            (cutoff_time,),
        ) as cursor:
            row = await cursor.fetchone()

            total = row["total_smart_requests"] or 0
            fast_count = row["fast_count"] or 0
            balanced_count = row["balanced_count"] or 0
            powerful_count = row["powerful_count"] or 0
            frontier_count = row["frontier_count"] or 0
            classifier_used_count = row["classifier_used_count"] or 0

            return {
                "fast_count": fast_count,
                "fast_pct": round((fast_count / total * 100) if total > 0 else 0, 1),
                "balanced_count": balanced_count,
                "balanced_pct": round((balanced_count / total * 100) if total > 0 else 0, 1),
                "powerful_count": powerful_count,
                "powerful_pct": round((powerful_count / total * 100) if total > 0 else 0, 1),
                "frontier_count": frontier_count,
                "frontier_pct": round((frontier_count / total * 100) if total > 0 else 0, 1),
                "classifier_used_count": classifier_used_count,
                "classifier_used_pct": round(
                    (classifier_used_count / total * 100) if total > 0 else 0, 1
                ),
            }


async def get_failover_stats(window_ms: int) -> dict[str, Any]:
    """
    Get failover statistics including multi-attempt requests and reasons.

    Args:
        window_ms: Time window in milliseconds to analyze

    Returns:
        Dict with failover statistics and top reasons
    """
    cutoff_time = int(time.time() * 1000) - window_ms

    from app.db import get_metrics_db_path

    async with get_db_connection(get_metrics_db_path()) as db:
        db.row_factory = aiosqlite.Row

        # Get attempt statistics
        async with db.execute(
            """
            SELECT
                COUNT(*) as total_requests,
                SUM(CASE WHEN attempt_count > 1 THEN 1 ELSE 0 END) as multi_attempt_count,
                AVG(CAST(attempt_count as FLOAT)) as avg_attempts,
                MAX(attempt_count) as max_attempts
            FROM request_log
            WHERE started_at >= ? AND attempt_count IS NOT NULL
        """,
            (cutoff_time,),
        ) as cursor:
            row = await cursor.fetchone()

            total = row["total_requests"] or 0
            multi_attempt_count = row["multi_attempt_count"] or 0
            avg_attempts = row["avg_attempts"] or 1.0
            max_attempts = row["max_attempts"] or 1

        # Get top failover reasons (from attempts_json)
        # This is a simplified version - in production you'd parse the JSON
        top_reasons = []

        stats = {
            "multi_attempt_count": multi_attempt_count,
            "multi_attempt_pct": round((multi_attempt_count / total * 100) if total > 0 else 0, 1),
            "avg_attempts": round(avg_attempts, 2),
            "max_attempts": max_attempts,
            "top_reasons": top_reasons,
        }

        return stats
