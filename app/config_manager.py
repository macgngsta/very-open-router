"""Hot-reload configuration management system.

This module provides runtime configuration loading from the database with
automatic hot-reload capabilities. Configuration changes in the database
are detected and loaded without requiring application restart.
"""

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from threading import RLock
from typing import Any, Dict, List, Optional

import aiosqlite
from pydantic import BaseModel

from app.db import get_db_connection

logger = logging.getLogger(__name__)


# Pydantic models for type-safe configuration
class ProviderConfig(BaseModel):
    """Provider/strategy configuration."""

    provider_id: str
    provider_type: str
    display_name: str
    base_url: Optional[str] = None
    api_key_env: Optional[str] = None
    region: Optional[str] = None
    enabled: bool = True
    priority: int = 100
    max_retries: int = 3
    timeout_seconds: int = 30
    rate_limit_rpm: Optional[int] = None
    rate_limit_tpm: Optional[int] = None
    metadata: Optional[Dict[str, Any]] = None
    created_at: int
    updated_at: int


class ModelConfig(BaseModel):
    """Model candidate configuration."""

    id: int
    logical_model: str
    provider_id: str
    provider_model_id: str
    tier: str
    priority: int = 100
    enabled: bool = True
    cost_per_1k_prompt_tokens: Optional[float] = None
    cost_per_1k_completion_tokens: Optional[float] = None
    max_tokens: Optional[int] = None
    supports_streaming: bool = True
    supports_tools: bool = False
    supports_vision: bool = False
    metadata: Optional[Dict[str, Any]] = None
    created_at: int
    updated_at: int


class LogicalModelConfig(BaseModel):
    """Logical model configuration."""

    model_name: str
    display_name: str
    description: Optional[str] = None
    tier: str
    enabled: bool = True
    created_at: int
    updated_at: int


@dataclass(frozen=True)
class ConfigSnapshot:
    """Immutable snapshot of current configuration.

    This class represents a point-in-time view of the system configuration.
    It is immutable to ensure thread-safety and prevent accidental modifications.

    Attributes:
        version: Monotonically increasing version number for change detection
        settings: Dictionary of app-level settings (key-value pairs)
        providers: Dictionary mapping provider_id to ProviderConfig
        logical_models: Dictionary mapping model_name to LogicalModelConfig
        model_registry: Dictionary mapping logical_model to List[ModelConfig]
        loaded_at: Unix timestamp (seconds) when this snapshot was created
    """

    version: int
    settings: Dict[str, Any] = field(default_factory=dict)
    providers: Dict[str, ProviderConfig] = field(default_factory=dict)
    logical_models: Dict[str, LogicalModelConfig] = field(default_factory=dict)
    model_registry: Dict[str, List[ModelConfig]] = field(default_factory=dict)
    loaded_at: float = field(default_factory=time.time)

    def get_setting(self, key: str, default: Any = None) -> Any:
        """Get a setting value with optional default."""
        return self.settings.get(key, default)

    def get_provider(self, provider_id: str) -> Optional[ProviderConfig]:
        """Get a provider configuration by ID."""
        return self.providers.get(provider_id)

    def get_enabled_providers(self) -> List[ProviderConfig]:
        """Get list of enabled providers, sorted by priority."""
        enabled = [p for p in self.providers.values() if p.enabled]
        return sorted(enabled, key=lambda p: p.priority)

    def get_models_for_logical(self, logical_model: str) -> List[ModelConfig]:
        """Get all model candidates for a logical model."""
        if logical_model not in self.model_registry:
            return []
        models = self.model_registry[logical_model]
        # Return enabled models sorted by priority
        enabled = [m for m in models if m.enabled]
        return sorted(enabled, key=lambda m: m.priority)

    def get_models_for_tier(self, tier: str) -> List[ModelConfig]:
        """Get all model candidates for a specific tier."""
        result = []
        for models_list in self.model_registry.values():
            for model in models_list:
                if model.tier == tier and model.enabled:
                    result.append(model)
        return sorted(result, key=lambda m: m.priority)


class ConfigManager:
    """Manages runtime configuration with hot-reload capabilities.

    This class loads configuration from the database and automatically detects
    changes, reloading the configuration without requiring application restart.

    The manager maintains a versioned ConfigSnapshot that can be accessed in
    a thread-safe manner. A background watch loop checks for database changes
    every 2 seconds and creates a new snapshot when changes are detected.

    Usage:
        manager = ConfigManager(db_path="/data/router.sqlite")
        await manager.load_config()  # Initial load
        asyncio.create_task(manager.start_watch_loop())  # Background reloading

        # Access current config (thread-safe)
        snapshot = manager.get_snapshot()
        provider = snapshot.get_provider("openai-1")
    """

    def __init__(self, db_path: str):
        """Initialize the configuration manager.

        Args:
            db_path: Path to SQLite database file
        """
        self.db_path = db_path
        self._current_snapshot: Optional[ConfigSnapshot] = None
        self._lock = RLock()
        self._version = 0
        self._watch_task: Optional[asyncio.Task] = None
        self._stop_watch = False

        # Track last known update times and row counts for change detection
        self._last_settings_update: int = 0
        self._last_providers_update: int = 0
        self._last_models_update: int = 0
        self._last_logical_models_update: int = 0
        self._last_settings_count: int = 0
        self._last_providers_count: int = 0
        self._last_models_count: int = 0
        self._last_logical_models_count: int = 0

    async def load_config(self) -> ConfigSnapshot:
        """Load configuration from database and create a new snapshot.

        This method reads all configuration tables from the database and
        constructs a new ConfigSnapshot. It's called during initialization
        and whenever changes are detected.

        Returns:
            ConfigSnapshot: New immutable configuration snapshot

        Raises:
            aiosqlite.Error: If database operations fail
        """
        async with get_db_connection(self.db_path) as db:
            db.row_factory = aiosqlite.Row

            # Load app settings
            settings = await self._load_settings(db)

            # Load providers
            providers = await self._load_providers(db)

            # Load logical models
            logical_models = await self._load_logical_models(db)

            # Load model candidates and build registry
            model_registry = await self._load_model_registry(db)

        # Update row counts for deletion detection
        self._last_settings_count = len(settings)
        self._last_providers_count = len(providers)
        self._last_logical_models_count = len(logical_models)
        self._last_models_count = sum(len(m) for m in model_registry.values())

        # Create new snapshot with incremented version
        with self._lock:
            self._version += 1
            snapshot = ConfigSnapshot(
                version=self._version,
                settings=settings,
                providers=providers,
                logical_models=logical_models,
                model_registry=model_registry,
                loaded_at=time.time(),
            )
            self._current_snapshot = snapshot

        logger.info(
            f"Configuration loaded: version={self._version}, "
            f"providers={len(providers)}, "
            f"logical_models={len(logical_models)}, "
            f"model_candidates={sum(len(m) for m in model_registry.values())}"
        )

        return snapshot

    async def _load_settings(self, db: aiosqlite.Connection) -> Dict[str, Any]:
        """Load app settings from database."""
        settings = {}

        async with db.execute(
            "SELECT key, value, value_type, updated_at FROM app_settings"
        ) as cursor:
            rows = await cursor.fetchall()

            for row in rows:
                key = row["key"]
                value = row["value"]
                value_type = row["value_type"]

                # Update last update time for change detection
                self._last_settings_update = max(self._last_settings_update, row["updated_at"])

                # Parse value based on type
                if value_type == "json":
                    settings[key] = json.loads(value)
                elif value_type == "int":
                    settings[key] = int(value)
                elif value_type == "float":
                    settings[key] = float(value)
                elif value_type == "bool":
                    settings[key] = value.lower() in ("true", "1", "yes")
                else:  # string
                    settings[key] = value

        return settings

    async def _load_providers(self, db: aiosqlite.Connection) -> Dict[str, ProviderConfig]:
        """Load provider configurations from database."""
        providers = {}

        async with db.execute("""
            SELECT provider_id, provider_type, display_name, base_url, api_key_env,
                   region, enabled, priority, max_retries, timeout_seconds,
                   rate_limit_rpm, rate_limit_tpm, metadata, created_at, updated_at
            FROM providers
        """) as cursor:
            rows = await cursor.fetchall()

            for row in rows:
                # Update last update time for change detection
                self._last_providers_update = max(self._last_providers_update, row["updated_at"])

                # Parse metadata if present
                metadata = None
                if row["metadata"]:
                    try:
                        metadata = json.loads(row["metadata"])
                    except json.JSONDecodeError:
                        logger.warning(
                            f"Failed to parse metadata for provider {row['provider_id']}"
                        )

                provider = ProviderConfig(
                    provider_id=row["provider_id"],
                    provider_type=row["provider_type"],
                    display_name=row["display_name"],
                    base_url=row["base_url"],
                    api_key_env=row["api_key_env"],
                    region=row["region"],
                    enabled=bool(row["enabled"]),
                    priority=row["priority"],
                    max_retries=row["max_retries"],
                    timeout_seconds=row["timeout_seconds"],
                    rate_limit_rpm=row["rate_limit_rpm"],
                    rate_limit_tpm=row["rate_limit_tpm"],
                    metadata=metadata,
                    created_at=row["created_at"],
                    updated_at=row["updated_at"],
                )
                providers[provider.provider_id] = provider

        return providers

    async def _load_logical_models(self, db: aiosqlite.Connection) -> Dict[str, LogicalModelConfig]:
        """Load logical model configurations from database."""
        logical_models = {}

        async with db.execute("""
            SELECT model_name, display_name, description, tier, enabled, created_at, updated_at
            FROM logical_models
        """) as cursor:
            rows = await cursor.fetchall()

            for row in rows:
                # Update last update time for change detection
                self._last_logical_models_update = max(
                    self._last_logical_models_update, row["updated_at"]
                )

                model = LogicalModelConfig(
                    model_name=row["model_name"],
                    display_name=row["display_name"],
                    description=row["description"],
                    tier=row["tier"],
                    enabled=bool(row["enabled"]),
                    created_at=row["created_at"],
                    updated_at=row["updated_at"],
                )
                logical_models[model.model_name] = model

        return logical_models

    async def _load_model_registry(self, db: aiosqlite.Connection) -> Dict[str, List[ModelConfig]]:
        """Load model candidates and build registry.

        Returns:
            Dictionary mapping logical_model -> List[ModelConfig]
        """
        registry: Dict[str, List[ModelConfig]] = {}

        async with db.execute("""
            SELECT id, logical_model, provider_id, provider_model_id, tier, priority, enabled,
                   cost_per_1k_prompt_tokens, cost_per_1k_completion_tokens, max_tokens,
                   supports_streaming, supports_tools, supports_vision,
                   metadata, created_at, updated_at
            FROM model_candidates
        """) as cursor:
            rows = await cursor.fetchall()

            for row in rows:
                # Update last update time for change detection
                self._last_models_update = max(self._last_models_update, row["updated_at"])

                # Parse metadata if present
                metadata = None
                if row["metadata"]:
                    try:
                        metadata = json.loads(row["metadata"])
                    except json.JSONDecodeError:
                        logger.warning(f"Failed to parse metadata for model candidate {row['id']}")

                model = ModelConfig(
                    id=row["id"],
                    logical_model=row["logical_model"],
                    provider_id=row["provider_id"],
                    provider_model_id=row["provider_model_id"],
                    tier=row["tier"],
                    priority=row["priority"],
                    enabled=bool(row["enabled"]),
                    cost_per_1k_prompt_tokens=row["cost_per_1k_prompt_tokens"],
                    cost_per_1k_completion_tokens=row["cost_per_1k_completion_tokens"],
                    max_tokens=row["max_tokens"],
                    supports_streaming=bool(row["supports_streaming"]),
                    supports_tools=bool(row["supports_tools"]),
                    supports_vision=bool(row["supports_vision"]),
                    metadata=metadata,
                    created_at=row["created_at"],
                    updated_at=row["updated_at"],
                )

                # Build registry structure (list of models per logical model)
                if model.logical_model not in registry:
                    registry[model.logical_model] = []
                registry[model.logical_model].append(model)

        return registry

    async def _check_for_changes(self) -> bool:
        """Check if any configuration has changed in the database.

        This method queries the database for the latest update timestamps
        and row counts, comparing them with the last known values to detect
        both additions/modifications and deletions.

        Returns:
            bool: True if changes detected, False otherwise
        """
        try:
            async with get_db_connection(self.db_path) as db:
                db.row_factory = aiosqlite.Row

                # Check settings (timestamp and count)
                async with db.execute(
                    "SELECT MAX(updated_at) as max_updated, COUNT(*) as cnt FROM app_settings"
                ) as cursor:
                    row = await cursor.fetchone()
                    if row:
                        if (
                            row["max_updated"] and row["max_updated"] > self._last_settings_update
                        ) or row["cnt"] != self._last_settings_count:
                            return True

                # Check providers
                async with db.execute(
                    "SELECT MAX(updated_at) as max_updated, COUNT(*) as cnt FROM providers"
                ) as cursor:
                    row = await cursor.fetchone()
                    if row:
                        if (
                            row["max_updated"] and row["max_updated"] > self._last_providers_update
                        ) or row["cnt"] != self._last_providers_count:
                            return True

                # Check logical models
                async with db.execute(
                    "SELECT MAX(updated_at) as max_updated, COUNT(*) as cnt FROM logical_models"
                ) as cursor:
                    row = await cursor.fetchone()
                    if row:
                        if (
                            row["max_updated"]
                            and row["max_updated"] > self._last_logical_models_update
                        ) or row["cnt"] != self._last_logical_models_count:
                            return True

                # Check model candidates
                async with db.execute(
                    "SELECT MAX(updated_at) as max_updated, COUNT(*) as cnt FROM model_candidates"
                ) as cursor:
                    row = await cursor.fetchone()
                    if row:
                        if (
                            row["max_updated"] and row["max_updated"] > self._last_models_update
                        ) or row["cnt"] != self._last_models_count:
                            return True

                return False

        except Exception as e:
            logger.error(f"Error checking for configuration changes: {e}")
            return False

    async def start_watch_loop(self):
        """Start the background watch loop for configuration changes.

        This method runs in the background and checks for database changes
        every 2 seconds. When changes are detected, it automatically reloads
        the configuration by creating a new snapshot.

        The loop runs until stop_watch() is called.
        """
        logger.info("Starting configuration watch loop (interval=2s)")

        while not self._stop_watch:
            try:
                await asyncio.sleep(2.0)

                # Check for changes
                if await self._check_for_changes():
                    logger.info("Configuration changes detected, reloading...")
                    await self.load_config()
                    logger.info("Configuration reloaded successfully")

            except asyncio.CancelledError:
                logger.info("Configuration watch loop cancelled")
                break
            except Exception as e:
                logger.error(f"Error in configuration watch loop: {e}", exc_info=True)
                # Continue watching despite errors

    def stop_watch(self):
        """Stop the background watch loop."""
        logger.info("Stopping configuration watch loop")
        self._stop_watch = True
        if self._watch_task:
            self._watch_task.cancel()

    def get_snapshot(self) -> ConfigSnapshot:
        """Get the current configuration snapshot (thread-safe).

        Returns:
            ConfigSnapshot: Current immutable configuration snapshot

        Raises:
            RuntimeError: If configuration has not been loaded yet
        """
        with self._lock:
            if self._current_snapshot is None:
                raise RuntimeError("Configuration not loaded. Call load_config() first.")
            return self._current_snapshot

    def get_version(self) -> int:
        """Get the current configuration version number.

        Returns:
            int: Current version number (0 if not loaded)
        """
        with self._lock:
            return self._version
