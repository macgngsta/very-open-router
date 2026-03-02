"""Shadow mode / A/B testing for Very Open Router.

Runs a second "shadow" request alongside the primary, logs both responses
in a dedicated table for side-by-side comparison.  The shadow request is
fire-and-forget — it never affects the response returned to the caller.

Tables (metrics DB):
  shadow_experiments  — experiment definitions (which providers to compare)
  shadow_results      — one row per comparison with full metadata

Redaction:
  All content passes through ``redact()`` before being stored.  The default
  implementation is a no-op.  Drop in a regex/PII scrubber later without
  changing the schema.
"""

import hashlib
import json
import logging
import random
import time
from dataclasses import dataclass
from typing import Any

from app.db import get_db_connection, get_metrics_db_path
from app.models.canonical import CanonicalRequest, CanonicalResponse

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Redaction hook — replace with a real scrubber when needed
# ---------------------------------------------------------------------------


def redact(text: str | None) -> str | None:
    """Strip PII / sensitive data from text before storage.

    Current implementation is a pass-through.  Swap in a regex-based or
    NER-based scrubber here without touching any callers.
    """
    return text


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class ShadowExperiment:
    id: int
    name: str
    mode: str  # "shadow" | "ab"
    primary_provider_id: str
    primary_model_id: str
    shadow_provider_id: str
    shadow_model_id: str
    sample_rate: float  # 0.0–1.0
    ingress_filter: str | None  # null = all
    model_filter: str | None  # null = all
    enabled: bool
    created_at: int
    updated_at: int


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------


async def init_shadow_tables():
    """Create shadow tables in the metrics DB (called from init_db)."""
    async with get_db_connection(get_metrics_db_path()) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS shadow_experiments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                mode TEXT NOT NULL DEFAULT 'shadow',
                primary_provider_id TEXT NOT NULL,
                primary_model_id TEXT NOT NULL,
                shadow_provider_id TEXT NOT NULL,
                shadow_model_id TEXT NOT NULL,
                sample_rate REAL NOT NULL DEFAULT 0.1,
                ingress_filter TEXT,
                model_filter TEXT,
                enabled INTEGER NOT NULL DEFAULT 1,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS shadow_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                experiment_id INTEGER NOT NULL,
                experiment_name TEXT NOT NULL,
                request_id TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                prompt_hash TEXT NOT NULL,

                -- request context
                ingress_protocol TEXT,
                requested_model TEXT,
                messages_json TEXT,
                system_prompt TEXT,
                temperature REAL,
                max_tokens INTEGER,

                -- primary side
                primary_provider_id TEXT NOT NULL,
                primary_model_id TEXT NOT NULL,
                primary_content TEXT,
                primary_finish_reason TEXT,
                primary_latency_ms REAL,
                primary_prompt_tokens INTEGER,
                primary_completion_tokens INTEGER,
                primary_error TEXT,

                -- shadow side
                shadow_provider_id TEXT NOT NULL,
                shadow_model_id TEXT NOT NULL,
                shadow_content TEXT,
                shadow_finish_reason TEXT,
                shadow_latency_ms REAL,
                shadow_prompt_tokens INTEGER,
                shadow_completion_tokens INTEGER,
                shadow_error TEXT,

                -- which response was returned to the caller
                selected TEXT NOT NULL DEFAULT 'primary',

                FOREIGN KEY(experiment_id) REFERENCES shadow_experiments(id)
            )
        """)

        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_shadow_results_experiment "
            "ON shadow_results(experiment_id, created_at DESC)"
        )
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_shadow_results_created "
            "ON shadow_results(created_at DESC)"
        )
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_shadow_results_prompt ON shadow_results(prompt_hash)"
        )

        await db.commit()


# ---------------------------------------------------------------------------
# Experiment CRUD
# ---------------------------------------------------------------------------


async def list_experiments() -> list[dict]:
    async with get_db_connection(get_metrics_db_path()) as db:
        cursor = await db.execute("SELECT * FROM shadow_experiments ORDER BY created_at DESC")
        cols = [d[0] for d in cursor.description]
        rows = await cursor.fetchall()
        return [dict(zip(cols, r, strict=False)) for r in rows]


async def get_experiment(experiment_id: int) -> dict | None:
    async with get_db_connection(get_metrics_db_path()) as db:
        cursor = await db.execute("SELECT * FROM shadow_experiments WHERE id = ?", (experiment_id,))
        cols = [d[0] for d in cursor.description]
        row = await cursor.fetchone()
        return dict(zip(cols, row, strict=False)) if row else None


async def create_experiment(data: dict) -> dict:
    now = int(time.time() * 1000)
    async with get_db_connection(get_metrics_db_path()) as db:
        cursor = await db.execute(
            """
            INSERT INTO shadow_experiments
                (name, mode, primary_provider_id, primary_model_id,
                 shadow_provider_id, shadow_model_id, sample_rate,
                 ingress_filter, model_filter, enabled, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["name"],
                data.get("mode", "shadow"),
                data["primary_provider_id"],
                data["primary_model_id"],
                data["shadow_provider_id"],
                data["shadow_model_id"],
                data.get("sample_rate", 0.1),
                data.get("ingress_filter"),
                data.get("model_filter"),
                1 if data.get("enabled", True) else 0,
                now,
                now,
            ),
        )
        await db.commit()
        return await get_experiment(cursor.lastrowid)


async def update_experiment(experiment_id: int, data: dict) -> dict | None:
    now = int(time.time() * 1000)
    fields = []
    values = []
    for key in [
        "name",
        "mode",
        "primary_provider_id",
        "primary_model_id",
        "shadow_provider_id",
        "shadow_model_id",
        "sample_rate",
        "ingress_filter",
        "model_filter",
    ]:
        if key in data:
            fields.append(f"{key} = ?")
            values.append(data[key])
    if "enabled" in data:
        fields.append("enabled = ?")
        values.append(1 if data["enabled"] else 0)
    if not fields:
        return await get_experiment(experiment_id)
    fields.append("updated_at = ?")
    values.append(now)
    values.append(experiment_id)
    async with get_db_connection(get_metrics_db_path()) as db:
        await db.execute(
            f"UPDATE shadow_experiments SET {', '.join(fields)} WHERE id = ?",
            values,
        )
        await db.commit()
    return await get_experiment(experiment_id)


async def delete_experiment(experiment_id: int) -> bool:
    async with get_db_connection(get_metrics_db_path()) as db:
        cursor = await db.execute("DELETE FROM shadow_experiments WHERE id = ?", (experiment_id,))
        await db.commit()
        return cursor.rowcount > 0


# ---------------------------------------------------------------------------
# Experiment matching
# ---------------------------------------------------------------------------


async def get_active_experiments() -> list[dict]:
    """Return all enabled experiments (cached in config_manager in future)."""
    async with get_db_connection(get_metrics_db_path()) as db:
        cursor = await db.execute("SELECT * FROM shadow_experiments WHERE enabled = 1")
        cols = [d[0] for d in cursor.description]
        rows = await cursor.fetchall()
        return [dict(zip(cols, r, strict=False)) for r in rows]


def match_experiment(
    experiments: list[dict],
    request: CanonicalRequest,
) -> dict | None:
    """Find the first experiment that matches this request and passes the sample coin flip."""
    for exp in experiments:
        # Ingress filter
        if exp.get("ingress_filter") and exp["ingress_filter"] != request.ingress_protocol:
            continue
        # Model filter
        if exp.get("model_filter") and exp["model_filter"] != request.model:
            continue
        # Sample rate coin flip
        if random.random() > exp.get("sample_rate", 0.1):
            continue
        return exp
    return None


# ---------------------------------------------------------------------------
# Shadow execution
# ---------------------------------------------------------------------------


def _prompt_hash(request: CanonicalRequest) -> str:
    """Deterministic hash of the prompt for grouping comparisons."""
    parts = json.dumps(
        [{"role": m.role, "content": m.content} for m in request.messages],
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(parts.encode()).hexdigest()[:16]


async def _execute_shadow_request(
    provider_id: str,
    model_id: str,
    request: CanonicalRequest,
    config_snapshot: Any,
    settings_snapshot: dict[str, Any],
) -> CanonicalResponse:
    """Execute a single non-streaming request against the shadow provider."""
    from app.routing.executor import execute_single_attempt

    # Override the model on the request for the shadow provider
    shadow_req = request.model_copy()
    shadow_req.model = model_id
    shadow_req.stream = False

    response, attempt = await execute_single_attempt(
        provider_id, model_id, shadow_req, config_snapshot, settings_snapshot
    )
    if response:
        return response

    # Return an error response if the attempt failed
    return CanonicalResponse(
        request_id=request.request_id,
        content="",
        model=model_id,
        provider_id=provider_id,
        tier="",
        error=attempt.error_message or "Shadow request failed",
    )


async def run_shadow(
    experiment: dict,
    request: CanonicalRequest,
    primary_response: CanonicalResponse,
    primary_latency_ms: float,
    config_snapshot: Any,
    settings_snapshot: dict[str, Any],
    selected: str = "primary",
):
    """Execute the shadow request and log both results.

    This is meant to be called via asyncio.create_task() so it runs in the
    background without blocking the primary response.
    """
    shadow_start = time.time()
    try:
        shadow_response = await _execute_shadow_request(
            experiment["shadow_provider_id"],
            experiment["shadow_model_id"],
            request,
            config_snapshot,
            settings_snapshot,
        )
    except Exception as e:
        logger.error(f"Shadow request failed for experiment {experiment['name']}: {e}")
        shadow_response = CanonicalResponse(
            request_id=request.request_id,
            content="",
            model=experiment["shadow_model_id"],
            provider_id=experiment["shadow_provider_id"],
            tier="",
            error=str(e),
        )
    shadow_latency_ms = (time.time() - shadow_start) * 1000

    # Build the messages JSON for storage
    messages_json = json.dumps(
        [{"role": m.role, "content": redact(m.content)} for m in request.messages],
        ensure_ascii=False,
    )

    now = int(time.time() * 1000)
    try:
        async with get_db_connection(get_metrics_db_path()) as db:
            await db.execute(
                """
                INSERT INTO shadow_results (
                    experiment_id, experiment_name, request_id, created_at, prompt_hash,
                    ingress_protocol, requested_model, messages_json, system_prompt,
                    temperature, max_tokens,
                    primary_provider_id, primary_model_id, primary_content,
                    primary_finish_reason, primary_latency_ms,
                    primary_prompt_tokens, primary_completion_tokens, primary_error,
                    shadow_provider_id, shadow_model_id, shadow_content,
                    shadow_finish_reason, shadow_latency_ms,
                    shadow_prompt_tokens, shadow_completion_tokens, shadow_error,
                    selected
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    experiment["id"],
                    experiment["name"],
                    request.request_id,
                    now,
                    _prompt_hash(request),
                    request.ingress_protocol,
                    request.model,
                    messages_json,
                    redact(request.system),
                    request.temperature,
                    request.max_tokens,
                    # primary
                    experiment["primary_provider_id"],
                    experiment["primary_model_id"],
                    redact(primary_response.content),
                    primary_response.finish_reason,
                    primary_latency_ms,
                    primary_response.usage.prompt_tokens if primary_response.usage else None,
                    primary_response.usage.completion_tokens if primary_response.usage else None,
                    primary_response.error,
                    # shadow
                    experiment["shadow_provider_id"],
                    experiment["shadow_model_id"],
                    redact(shadow_response.content),
                    shadow_response.finish_reason,
                    shadow_latency_ms,
                    shadow_response.usage.prompt_tokens if shadow_response.usage else None,
                    shadow_response.usage.completion_tokens if shadow_response.usage else None,
                    shadow_response.error,
                    # selected
                    selected,
                ),
            )
            await db.commit()
    except Exception as e:
        logger.error(f"Failed to log shadow result: {e}")

    logger.debug(
        f"Shadow result logged: experiment={experiment['name']} "
        f"primary={primary_latency_ms:.0f}ms shadow={shadow_latency_ms:.0f}ms"
    )


# ---------------------------------------------------------------------------
# Results queries
# ---------------------------------------------------------------------------


async def get_results(
    experiment_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:
    async with get_db_connection(get_metrics_db_path()) as db:
        if experiment_id:
            cursor = await db.execute(
                "SELECT * FROM shadow_results WHERE experiment_id = ? "
                "ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (experiment_id, limit, offset),
            )
        else:
            cursor = await db.execute(
                "SELECT * FROM shadow_results ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            )
        cols = [d[0] for d in cursor.description]
        rows = await cursor.fetchall()
        return [dict(zip(cols, r, strict=False)) for r in rows]


async def get_result(result_id: int) -> dict | None:
    async with get_db_connection(get_metrics_db_path()) as db:
        cursor = await db.execute("SELECT * FROM shadow_results WHERE id = ?", (result_id,))
        cols = [d[0] for d in cursor.description]
        row = await cursor.fetchone()
        return dict(zip(cols, row, strict=False)) if row else None


async def get_experiment_stats(experiment_id: int) -> dict:
    """Aggregate stats for an experiment."""
    async with get_db_connection(get_metrics_db_path()) as db:
        cursor = await db.execute(
            """
            SELECT
                COUNT(*) as total_comparisons,
                AVG(primary_latency_ms) as avg_primary_latency_ms,
                AVG(shadow_latency_ms) as avg_shadow_latency_ms,
                SUM(CASE WHEN primary_error IS NOT NULL THEN 1 ELSE 0 END) as primary_errors,
                SUM(CASE WHEN shadow_error IS NOT NULL THEN 1 ELSE 0 END) as shadow_errors,
                SUM(COALESCE(primary_prompt_tokens, 0)) as total_primary_prompt_tokens,
                SUM(COALESCE(primary_completion_tokens, 0)) as total_primary_completion_tokens,
                SUM(COALESCE(shadow_prompt_tokens, 0)) as total_shadow_prompt_tokens,
                SUM(COALESCE(shadow_completion_tokens, 0)) as total_shadow_completion_tokens
            FROM shadow_results
            WHERE experiment_id = ?
            """,
            (experiment_id,),
        )
        row = await cursor.fetchone()
        cols = [d[0] for d in cursor.description]
        stats = dict(zip(cols, row, strict=False))

        # Round averages
        for key in ["avg_primary_latency_ms", "avg_shadow_latency_ms"]:
            if stats.get(key) is not None:
                stats[key] = round(stats[key], 1)

        return stats
