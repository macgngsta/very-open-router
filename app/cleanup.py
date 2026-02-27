"""Log cleanup utilities for Very Open Router."""

import logging
import time

import aiosqlite

from app.db import get_db_connection, get_setting, set_setting

logger = logging.getLogger(__name__)


async def cleanup_old_logs(force: bool = False) -> dict:
    """
    Clean up old request logs and health checks based on retention policy.

    Args:
        force: If True, run cleanup even if it was recently run

    Returns:
        Dict with cleanup statistics
    """
    # Get retention settings
    retention_days = await get_setting("log_retention_days")
    if retention_days is None:
        retention_days = 90  # Default to 90 days

    if retention_days <= 0:
        logger.info("Log retention is disabled (retention_days = 0), skipping cleanup")
        return {"skipped": True, "reason": "retention_disabled"}

    # Check if we need to run cleanup (once per day unless forced)
    last_cleanup = await get_setting("last_log_cleanup_at")
    if last_cleanup is None:
        last_cleanup = 0

    now_ms = int(time.time() * 1000)
    one_day_ms = 24 * 60 * 60 * 1000

    if not force and (now_ms - last_cleanup) < one_day_ms:
        logger.debug("Cleanup ran recently, skipping")
        return {"skipped": True, "reason": "ran_recently", "last_cleanup": last_cleanup}

    # Calculate cutoff timestamp
    cutoff_time = now_ms - (retention_days * 24 * 60 * 60 * 1000)

    logger.info(f"Running log cleanup: deleting logs older than {retention_days} days")

    from app.db import get_metrics_db_path

    metrics_db_path = get_metrics_db_path()

    async with get_db_connection(metrics_db_path) as db:
        # Count records before cleanup
        cursor = await db.execute(
            """
            SELECT COUNT(*) FROM request_log WHERE started_at < ?
        """,
            (cutoff_time,),
        )
        request_logs_to_delete = (await cursor.fetchone())[0]

        cursor = await db.execute(
            """
            SELECT COUNT(*) FROM health_checks WHERE checked_at < ?
        """,
            (cutoff_time,),
        )
        health_checks_to_delete = (await cursor.fetchone())[0]

        # Delete old request logs
        await db.execute(
            """
            DELETE FROM request_log WHERE started_at < ?
        """,
            (cutoff_time,),
        )

        # Delete old health checks
        await db.execute(
            """
            DELETE FROM health_checks WHERE checked_at < ?
        """,
            (cutoff_time,),
        )

        await db.commit()

        # Vacuum to reclaim space
        logger.info(f"Running VACUUM on {metrics_db_path} to reclaim disk space")
        await db.execute("VACUUM")

    # Update last cleanup timestamp (Config DB)
    await set_setting("last_log_cleanup_at", now_ms, updated_by="system_cleanup")

    result = {
        "skipped": False,
        "retention_days": retention_days,
        "cutoff_time": cutoff_time,
        "request_logs_deleted": request_logs_to_delete,
        "health_checks_deleted": health_checks_to_delete,
        "completed_at": now_ms,
    }

    logger.info(
        f"Cleanup completed: deleted {request_logs_to_delete} request logs, "
        f"{health_checks_to_delete} health checks"
    )

    return result


async def get_log_stats() -> dict:
    """Get statistics about log storage."""
    from app.db import get_metrics_db_path

    metrics_db_path = get_metrics_db_path()

    async with get_db_connection(metrics_db_path) as db:
        db.row_factory = aiosqlite.Row

        # Get request log stats
        cursor = await db.execute("""
            SELECT
                COUNT(*) as total_logs,
                MIN(started_at) as oldest_log,
                MAX(started_at) as newest_log
            FROM request_log
        """)
        request_log_stats = await cursor.fetchone()

        # Get health check stats
        cursor = await db.execute("""
            SELECT
                COUNT(*) as total_checks,
                MIN(checked_at) as oldest_check,
                MAX(checked_at) as newest_check
            FROM health_checks
        """)
        health_check_stats = await cursor.fetchone()

        # Get database file size
        import os

        db_size_bytes = os.path.getsize(metrics_db_path) if os.path.exists(metrics_db_path) else 0
        db_size_mb = db_size_bytes / (1024 * 1024)

        return {
            "request_logs": {
                "total": request_log_stats["total_logs"],
                "oldest": request_log_stats["oldest_log"],
                "newest": request_log_stats["newest_log"],
            },
            "health_checks": {
                "total": health_check_stats["total_checks"],
                "oldest": health_check_stats["oldest_check"],
                "newest": health_check_stats["newest_check"],
            },
            "database": {"size_bytes": db_size_bytes, "size_mb": round(db_size_mb, 2)},
        }
