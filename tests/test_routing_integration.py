"""Integration tests for v0.2 routing system."""

import pytest
import json
import aiosqlite
from app.config import settings
from app.routing.modes import determine_routing_mode, RoutingMode
from app.routing.smart_routing import route_smart
from app.routing.failover import route_failover
from app.routing.passthrough import route_passthrough
from app.models.canonical import CanonicalRequest, CanonicalMessage
from app.db import write_request_log, get_recent_requests, get_request_log_queue


@pytest.fixture
async def clean_request_log():
    """Clean request_log table before tests to avoid UNIQUE constraint errors."""
    from app.db import get_metrics_db_path
    async with aiosqlite.connect(get_metrics_db_path()) as db:
        await db.execute("DELETE FROM request_log")
        await db.commit()
    yield
    # Flush the request log queue after each test to ensure logs are written
    queue = get_request_log_queue()
    await queue.flush()


@pytest.mark.asyncio
class TestRoutingIntegration:
    """End-to-end integration tests for v0.2 routing."""

    async def test_smart_routing_end_to_end(
        self, test_db, mock_config_snapshot, clean_request_log
    ):
        """Test complete smart routing flow with database logging."""
        request = CanonicalRequest(
            request_id="test-integration-1",
            ingress_protocol="openai_chat",
            model="low",
            messages=[CanonicalMessage(role="user", content="Test smart routing")],
            stream=False
        )

        settings_snapshot = {
            "routing.mode.global": "smart",
            "routing.mode.by_ingress": {},
            "routing.default_logical_model.by_ingress": {"openai_chat": "low"},
            "routing.smart.classifier_enabled": False,
            "routing.smart.weights": {"cost": 0.5, "latency": 0.3, "error": 0.2},
            "routing.smart.fallback_tier_when_classifier_down": "mid",
            "routing.smart.tier_fallback_order": ["local", "mid", "premium"]
        }

        health_states = {
            "openai-test": {"ok": True},
            "anthropic-test": {"ok": True}
        }

        # Step 1: Determine mode
        mode = await determine_routing_mode(request, settings_snapshot)
        assert mode == RoutingMode.SMART

        # Step 2: Route request
        logical_model, candidates, classification = await route_smart(
            request, settings_snapshot, mock_config_snapshot, health_states
        )

        assert logical_model == "low"
        assert len(candidates) > 0

        # Step 3: Log request
        await write_request_log({
            "request_id": request.request_id,
            "started_at": 1000000,
            "ended_at": 1001000,
            "ingress_protocol": request.ingress_protocol,
            "requested_model": request.model,
            "routed_provider_id": candidates[0][0],
            "routed_model_id": candidates[0][1],
            "tier": logical_model,
            "stream": False,
            "status": "success",
            # v0.2 fields
            "routing_mode": "smart",
            "logical_model": logical_model,
            "final_provider_id": candidates[0][0],
            "final_provider_model_id": candidates[0][1],
            "attempt_count": 1,
            "classification_json": json.dumps(classification) if classification else None
        })

        # Step 4: Verify database entry
        from app.db import get_metrics_db_path
        async with aiosqlite.connect(get_metrics_db_path()) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM request_log WHERE request_id = ?",
                (request.request_id,)
            ) as cursor:
                row = await cursor.fetchone()

                assert row is not None
                assert row["routing_mode"] == "smart"
                assert row["logical_model"] == "low"
                assert row["final_provider_id"] == candidates[0][0]
                assert row["attempt_count"] == 1

    async def test_failover_routing_end_to_end(
        self, test_db, mock_config_snapshot, clean_request_log
    ):
        """Test complete failover routing flow."""
        request = CanonicalRequest(
            request_id="test-integration-2",
            ingress_protocol="openai_chat",
            model="mid",
            messages=[CanonicalMessage(role="user", content="Test failover")],
            stream=False
        )

        settings_snapshot = {
            "routing.mode.global": "failover",
            "routing.mode.by_ingress": {},
            "routing.default_logical_model.by_ingress": {"openai_chat": "low"},
            "routing.failover.per_attempt_timeout_ms": 120000,
            "routing.failover.max_attempts": 0,
            "routing.failover.retryable_status_codes": [429, 500, 502, 503, 504],
            "routing.failover.non_retryable_status_codes": [400, 401, 403, 404, 422]
        }

        health_states = {
            "openai-test": {"ok": True},
            "anthropic-test": {"ok": True}
        }

        # Step 1: Determine mode
        mode = await determine_routing_mode(request, settings_snapshot)
        assert mode == RoutingMode.FAILOVER

        # Step 2: Route request
        logical_model, first_provider, chain = await route_failover(
            request, settings_snapshot, mock_config_snapshot, health_states
        )

        assert logical_model == "mid"
        assert first_provider in ["openai-test", "anthropic-test"]
        assert len(chain) == 2  # Both providers have mid tier

        # Step 3: Log request
        await write_request_log({
            "request_id": request.request_id,
            "started_at": 2000000,
            "ended_at": 2001000,
            "ingress_protocol": request.ingress_protocol,
            "requested_model": request.model,
            "routed_provider_id": chain[0][0],
            "routed_model_id": chain[0][1],
            "tier": logical_model,
            "stream": False,
            "status": "success",
            # v0.2 fields
            "routing_mode": "failover",
            "logical_model": logical_model,
            "final_provider_id": chain[0][0],
            "final_provider_model_id": chain[0][1],
            "attempt_count": 1
        })

        # Step 4: Verify database entry
        from app.db import get_metrics_db_path
        async with aiosqlite.connect(get_metrics_db_path()) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM request_log WHERE request_id = ?",
                (request.request_id,)
            ) as cursor:
                row = await cursor.fetchone()

                assert row is not None
                assert row["routing_mode"] == "failover"
                assert row["logical_model"] == "mid"

    async def test_passthrough_routing_end_to_end(
        self, test_db, clean_request_log
    ):
        """Test complete passthrough routing flow."""
        request = CanonicalRequest(
            request_id="test-integration-3",
            ingress_protocol="openai_chat",
            model="gpt-4-turbo",
            messages=[CanonicalMessage(role="user", content="Test passthrough")],
            stream=False
        )

        settings_snapshot = {
            "routing.mode.global": "passthrough",
            "routing.mode.by_ingress": {},
            "routing.passthrough.provider_by_ingress": {
                "openai_chat": "openai-test"
            },
            "routing.passthrough.model_map.by_ingress": {
                "openai_chat": {}
            }
        }

        # Step 1: Determine mode
        mode = await determine_routing_mode(request, settings_snapshot)
        assert mode == RoutingMode.PASSTHROUGH

        # Step 2: Route request
        provider_id, model_id, logical_model = await route_passthrough(
            request, settings_snapshot, None
        )

        assert provider_id == "openai-test"
        assert model_id == "gpt-4-turbo"
        assert logical_model is None

        # Step 3: Log request
        await write_request_log({
            "request_id": request.request_id,
            "started_at": 3000000,
            "ended_at": 3001000,
            "ingress_protocol": request.ingress_protocol,
            "requested_model": request.model,
            "routed_provider_id": provider_id,
            "routed_model_id": model_id,
            "stream": False,
            "status": "success",
            # v0.2 fields
            "routing_mode": "passthrough",
            "logical_model": logical_model,
            "final_provider_id": provider_id,
            "final_provider_model_id": model_id,
            "attempt_count": 1
        })

        # Step 4: Verify database entry
        from app.db import get_metrics_db_path
        async with aiosqlite.connect(get_metrics_db_path()) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM request_log WHERE request_id = ?",
                (request.request_id,)
            ) as cursor:
                row = await cursor.fetchone()

                assert row is not None
                assert row["routing_mode"] == "passthrough"
                assert row["logical_model"] is None
                assert row["final_provider_id"] == "openai-test"

    async def test_mode_switching(
        self, test_db, mock_config_snapshot
    ):
        """Test switching between routing modes without restart."""
        request = CanonicalRequest(
            request_id="test-integration-4",
            ingress_protocol="openai_chat",
            model="mid",
            messages=[CanonicalMessage(role="user", content="Test mode switching")],
            stream=False
        )

        health_states = {
            "openai-test": {"ok": True},
            "anthropic-test": {"ok": True}
        }

        # Test smart mode
        settings_smart = {
            "routing.mode.global": "smart",
            "routing.mode.by_ingress": {},
            "routing.default_logical_model.by_ingress": {"openai_chat": "mid"},
            "routing.smart.classifier_enabled": False,
            "routing.smart.weights": {"cost": 0.5, "latency": 0.3, "error": 0.2},
            "routing.smart.fallback_tier_when_classifier_down": "mid",
            "routing.smart.tier_fallback_order": ["local", "mid", "premium"]
        }

        mode = await determine_routing_mode(request, settings_smart)
        assert mode == RoutingMode.SMART

        # Switch to failover mode
        settings_failover = {
            "routing.mode.global": "failover",
            "routing.mode.by_ingress": {},
            "routing.default_logical_model.by_ingress": {"openai_chat": "mid"},
            "routing.failover.per_attempt_timeout_ms": 120000,
            "routing.failover.max_attempts": 0
        }

        mode = await determine_routing_mode(request, settings_failover)
        assert mode == RoutingMode.FAILOVER

        # Switch to passthrough mode
        settings_passthrough = {
            "routing.mode.global": "passthrough",
            "routing.mode.by_ingress": {},
            "routing.passthrough.provider_by_ingress": {
                "openai_chat": "openai-test"
            },
            "routing.passthrough.model_map.by_ingress": {
                "openai_chat": {}
            }
        }

        mode = await determine_routing_mode(request, settings_passthrough)
        assert mode == RoutingMode.PASSTHROUGH

    async def test_per_ingress_mode_override(
        self, test_db, mock_config_snapshot
    ):
        """Test that different ingress protocols can use different modes."""
        health_states = {
            "openai-test": {"ok": True},
            "anthropic-test": {"ok": True}
        }

        settings_snapshot = {
            "routing.mode.global": "smart",
            "routing.mode.by_ingress": {
                "openai_chat": "passthrough",
                "anthropic_messages": "failover"
            },
            "routing.default_logical_model.by_ingress": {
                "openai_chat": "low",
                "anthropic_messages": "mid"
            },
            "routing.passthrough.provider_by_ingress": {
                "openai_chat": "openai-test"
            },
            "routing.passthrough.model_map.by_ingress": {
                "openai_chat": {}
            },
            "routing.failover.per_attempt_timeout_ms": 120000,
            "routing.failover.max_attempts": 0
        }

        # OpenAI Chat should use passthrough
        request_openai = CanonicalRequest(
            request_id="test-integration-5a",
            ingress_protocol="openai_chat",
            model="gpt-4",
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        mode = await determine_routing_mode(request_openai, settings_snapshot)
        assert mode == RoutingMode.PASSTHROUGH

        # Anthropic Messages should use failover
        request_anthropic = CanonicalRequest(
            request_id="test-integration-5b",
            ingress_protocol="anthropic_messages",
            model="claude-3-opus",
            messages=[CanonicalMessage(role="user", content="Test")],
            stream=False
        )

        mode = await determine_routing_mode(request_anthropic, settings_snapshot)
        assert mode == RoutingMode.FAILOVER

    async def test_database_v02_fields_populated(
        self, test_db, clean_request_log
    ):
        """Test that all v0.2 database fields are properly populated."""
        # Write a request log with all v0.2 fields
        classification = {
            "tier": "mid",
            "confidence": 0.85,
            "used_classifier": True
        }

        attempts = [
            {
                "provider_id": "openai-test",
                "model_id": "gpt-4o-mini",
                "started_at": 1000000,
                "ended_at": 1001000,
                "ok": True,
                "status_code": 200
            }
        ]

        await write_request_log({
            "request_id": "test-v02-fields",
            "started_at": 1000000,
            "ended_at": 1001000,
            "ingress_protocol": "openai_chat",
            "requested_model": "mid",
            "routed_provider_id": "openai-test",
            "routed_model_id": "gpt-4o-mini",
            "tier": "mid",
            "stream": False,
            "status": "success",
            # v0.2 fields
            "routing_mode": "smart",
            "logical_model": "mid",
            "final_provider_id": "openai-test",
            "final_provider_model_id": "gpt-4o-mini",
            "attempt_count": 1,
            "attempts_json": json.dumps(attempts),
            "classification_json": json.dumps(classification)
        })

        # Verify all fields
        from app.db import get_metrics_db_path
        async with aiosqlite.connect(get_metrics_db_path()) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM request_log WHERE request_id = ?",
                ("test-v02-fields",)
            ) as cursor:
                row = await cursor.fetchone()

                assert row is not None
                assert row["routing_mode"] == "smart"
                assert row["logical_model"] == "mid"
                assert row["final_provider_id"] == "openai-test"
                assert row["final_provider_model_id"] == "gpt-4o-mini"
                assert row["attempt_count"] == 1
                assert row["attempts_json"] is not None
                assert row["classification_json"] is not None

                # Verify JSON fields can be parsed
                parsed_attempts = json.loads(row["attempts_json"])
                assert len(parsed_attempts) == 1
                assert parsed_attempts[0]["provider_id"] == "openai-test"

                parsed_classification = json.loads(row["classification_json"])
                assert parsed_classification["tier"] == "mid"
                assert parsed_classification["confidence"] == 0.85
