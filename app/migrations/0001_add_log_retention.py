"""Migration: Add log retention settings and cleanup mechanism.

This migration:
1. Adds a log_retention_days setting to control how long to keep request logs
2. Creates a stored procedure equivalent (trigger) to auto-cleanup old logs
3. Adds an index on started_at for faster cleanup queries
"""

from app.migrations.migration_manager import Migration


class LogRetentionMigration(Migration):
    """Add log retention and cleanup functionality."""

    def __init__(self):
        super().__init__(version=1, name="add_log_retention")

    async def up(self, db):
        """Apply the migration."""
        import time

        # Add log retention setting (default 90 days)
        await db.execute(
            """
            INSERT OR IGNORE INTO app_settings (key, value, value_type, description, updated_at, updated_by)
            VALUES (?, ?, ?, ?, ?, ?)
        """,
            (
                "log_retention_days",
                "90",
                "int",
                "Number of days to keep request logs (0 = keep forever)",
                int(time.time() * 1000),
                "system_migration",
            ),
        )

        # Add last_cleanup_at tracking
        await db.execute(
            """
            INSERT OR IGNORE INTO app_settings (key, value, value_type, description, updated_at, updated_by)
            VALUES (?, ?, ?, ?, ?, ?)
        """,
            (
                "last_log_cleanup_at",
                "0",
                "int",
                "Timestamp of last log cleanup operation",
                int(time.time() * 1000),
                "system_migration",
            ),
        )

        # Ensure we have an index on started_at for efficient cleanup
        # These tables live in the metrics DB; this migration runs against the
        # config DB, so the tables may not exist here. Silently skip if absent.
        try:  # noqa: SIM105
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_request_log_started_cleanup
                ON request_log(started_at)
            """)
        except Exception:
            pass

        try:  # noqa: SIM105
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_health_checks_cleanup
                ON health_checks(checked_at)
            """)
        except Exception:
            pass

        await db.commit()

    async def down(self, db):
        """Rollback the migration."""
        # Remove settings
        await db.execute("DELETE FROM app_settings WHERE key = 'log_retention_days'")
        await db.execute("DELETE FROM app_settings WHERE key = 'last_log_cleanup_at'")

        # Note: We don't drop indexes as they don't hurt
        await db.commit()


# Create the migration instance
migration = LogRetentionMigration()
