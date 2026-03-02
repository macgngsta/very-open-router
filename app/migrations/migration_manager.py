"""Migration manager for database schema changes."""

import importlib.util
import logging
import sys
from pathlib import Path

import aiosqlite

logger = logging.getLogger(__name__)


class Migration:
    """Base class for migrations."""

    def __init__(self, version: int, name: str):
        self.version = version
        self.name = name

    async def up(self, db: aiosqlite.Connection) -> None:
        """Apply the migration."""
        raise NotImplementedError

    async def down(self, db: aiosqlite.Connection) -> None:
        """Rollback the migration (optional)."""
        pass


class MigrationManager:
    """Manages database migrations."""

    def __init__(self, db_path: str, migrations_dir: str | None = None):
        self.db_path = db_path
        if migrations_dir is None:
            migrations_dir = str(Path(__file__).parent)
        self.migrations_dir = Path(migrations_dir)

    async def init_migration_table(self):
        """Create the migration tracking table."""
        from app.db import get_db_connection

        async with get_db_connection(self.db_path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    applied_at INTEGER NOT NULL
                )
            """)
            await db.commit()

    async def get_applied_migrations(self) -> list[int]:
        """Get list of applied migration versions."""
        from app.db import get_db_connection

        async with get_db_connection(self.db_path) as db:
            cursor = await db.execute("""
                SELECT version FROM schema_migrations ORDER BY version
            """)
            rows = await cursor.fetchall()
            return [row[0] for row in rows]

    async def get_pending_migrations(self) -> list[Migration]:
        """Get list of migrations that haven't been applied."""
        applied = await self.get_applied_migrations()
        all_migrations = await self.discover_migrations()

        pending = [m for m in all_migrations if m.version not in applied]
        pending.sort(key=lambda m: m.version)
        return pending

    async def discover_migrations(self) -> list[Migration]:
        """Discover all migration files in the migrations directory."""
        migrations = []

        # Look for Python files matching pattern: NNNN_description.py
        for path in sorted(self.migrations_dir.glob("[0-9][0-9][0-9][0-9]_*.py")):
            if path.stem == "__init__":
                continue

            try:
                # Extract version from filename
                version_str = path.stem.split("_")[0]
                int(version_str)

                # Import the module
                spec = importlib.util.spec_from_file_location(path.stem, path)
                if spec is None or spec.loader is None:
                    logger.warning(f"Could not load migration spec for {path}")
                    continue
                module = importlib.util.module_from_spec(spec)
                sys.modules[path.stem] = module
                spec.loader.exec_module(module)

                # Get the migration class (should be named 'migration')
                if hasattr(module, "migration"):
                    migration = module.migration
                    migrations.append(migration)
                    logger.debug(f"Discovered migration: {migration.version} - {migration.name}")
                else:
                    logger.warning(f"Migration file {path} does not define 'migration' variable")

            except Exception as e:
                logger.error(f"Error loading migration {path}: {e}")

        return migrations

    async def apply_migration(self, migration: Migration):
        """Apply a single migration."""
        import time

        logger.info(f"Applying migration {migration.version}: {migration.name}")

        from app.db import get_db_connection

        async with get_db_connection(self.db_path) as db:
            try:
                # Apply the migration
                await migration.up(db)

                # Record that it was applied
                await db.execute(
                    """
                    INSERT INTO schema_migrations (version, name, applied_at)
                    VALUES (?, ?, ?)
                """,
                    (migration.version, migration.name, int(time.time() * 1000)),
                )

                await db.commit()
                logger.info(f"Successfully applied migration {migration.version}")

            except Exception as e:
                await db.rollback()
                logger.error(f"Failed to apply migration {migration.version}: {e}")
                raise

    async def run_migrations(self):
        """Run all pending migrations."""
        await self.init_migration_table()

        pending = await self.get_pending_migrations()

        if not pending:
            logger.info("No pending migrations")
            return

        logger.info(f"Found {len(pending)} pending migrations")

        for migration in pending:
            await self.apply_migration(migration)

        logger.info("All migrations applied successfully")
