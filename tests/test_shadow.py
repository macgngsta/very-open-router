"""Tests for shadow mode / A/B testing."""

from unittest.mock import patch

import pytest

from app.models.canonical import (
    CanonicalMessage,
    CanonicalRequest,
)
from app.shadow import (
    _prompt_hash,
    create_experiment,
    delete_experiment,
    get_active_experiments,
    get_experiment,
    init_shadow_tables,
    list_experiments,
    match_experiment,
    redact,
    update_experiment,
)


@pytest.fixture
async def _ensure_shadow_db(tmp_path):
    """Create a temporary metrics DB with shadow tables."""
    db_path = str(tmp_path / "test_metrics.db")
    with patch("app.shadow.get_metrics_db_path", return_value=db_path):
        await init_shadow_tables()
        yield db_path


class TestRedact:
    def test_passthrough(self):
        assert redact("hello world") == "hello world"

    def test_none(self):
        assert redact(None) is None


class TestPromptHash:
    def test_deterministic(self):
        req = CanonicalRequest(
            request_id="r1",
            model="test",
            messages=[CanonicalMessage(role="user", content="hello")],
            ingress_protocol="openai_chat",
        )
        h1 = _prompt_hash(req)
        h2 = _prompt_hash(req)
        assert h1 == h2
        assert len(h1) == 16

    def test_different_content(self):
        req1 = CanonicalRequest(
            request_id="r1",
            model="test",
            messages=[CanonicalMessage(role="user", content="hello")],
            ingress_protocol="openai_chat",
        )
        req2 = CanonicalRequest(
            request_id="r1",
            model="test",
            messages=[CanonicalMessage(role="user", content="world")],
            ingress_protocol="openai_chat",
        )
        assert _prompt_hash(req1) != _prompt_hash(req2)


class TestMatchExperiment:
    def test_basic_match(self):
        experiments = [
            {
                "name": "test",
                "sample_rate": 1.0,
                "ingress_filter": None,
                "model_filter": None,
            }
        ]
        req = CanonicalRequest(
            request_id="r1",
            model="gpt-4o",
            messages=[CanonicalMessage(role="user", content="hi")],
            ingress_protocol="openai_chat",
        )
        result = match_experiment(experiments, req)
        assert result is not None
        assert result["name"] == "test"

    def test_model_filter_miss(self):
        experiments = [
            {
                "name": "test",
                "sample_rate": 1.0,
                "ingress_filter": None,
                "model_filter": "claude-3",
            }
        ]
        req = CanonicalRequest(
            request_id="r1",
            model="gpt-4o",
            messages=[CanonicalMessage(role="user", content="hi")],
            ingress_protocol="openai_chat",
        )
        assert match_experiment(experiments, req) is None

    def test_sample_rate_zero(self):
        experiments = [
            {
                "name": "test",
                "sample_rate": 0.0,
                "ingress_filter": None,
                "model_filter": None,
            }
        ]
        req = CanonicalRequest(
            request_id="r1",
            model="gpt-4o",
            messages=[CanonicalMessage(role="user", content="hi")],
            ingress_protocol="openai_chat",
        )
        assert match_experiment(experiments, req) is None


class TestExperimentCRUD:
    @pytest.mark.asyncio
    async def test_create_and_get(self, _ensure_shadow_db):
        with patch("app.shadow.get_metrics_db_path", return_value=_ensure_shadow_db):
            exp = await create_experiment(
                {
                    "name": "test-exp",
                    "primary_provider_id": "openai",
                    "primary_model_id": "gpt-4o",
                    "shadow_provider_id": "anthropic",
                    "shadow_model_id": "claude-3-sonnet",
                    "sample_rate": 0.5,
                }
            )
            assert exp["name"] == "test-exp"
            assert exp["sample_rate"] == 0.5

            fetched = await get_experiment(exp["id"])
            assert fetched is not None
            assert fetched["name"] == "test-exp"

    @pytest.mark.asyncio
    async def test_list(self, _ensure_shadow_db):
        with patch("app.shadow.get_metrics_db_path", return_value=_ensure_shadow_db):
            await create_experiment(
                {
                    "name": "exp-a",
                    "primary_provider_id": "p1",
                    "primary_model_id": "m1",
                    "shadow_provider_id": "p2",
                    "shadow_model_id": "m2",
                }
            )
            await create_experiment(
                {
                    "name": "exp-b",
                    "primary_provider_id": "p1",
                    "primary_model_id": "m1",
                    "shadow_provider_id": "p2",
                    "shadow_model_id": "m2",
                }
            )
            exps = await list_experiments()
            assert len(exps) == 2

    @pytest.mark.asyncio
    async def test_update(self, _ensure_shadow_db):
        with patch("app.shadow.get_metrics_db_path", return_value=_ensure_shadow_db):
            exp = await create_experiment(
                {
                    "name": "update-test",
                    "primary_provider_id": "p1",
                    "primary_model_id": "m1",
                    "shadow_provider_id": "p2",
                    "shadow_model_id": "m2",
                }
            )
            updated = await update_experiment(exp["id"], {"sample_rate": 0.9, "enabled": False})
            assert updated["sample_rate"] == 0.9
            assert updated["enabled"] == 0

    @pytest.mark.asyncio
    async def test_delete(self, _ensure_shadow_db):
        with patch("app.shadow.get_metrics_db_path", return_value=_ensure_shadow_db):
            exp = await create_experiment(
                {
                    "name": "del-test",
                    "primary_provider_id": "p1",
                    "primary_model_id": "m1",
                    "shadow_provider_id": "p2",
                    "shadow_model_id": "m2",
                }
            )
            assert await delete_experiment(exp["id"])
            assert await get_experiment(exp["id"]) is None


class TestGetActiveExperiments:
    @pytest.mark.asyncio
    async def test_only_enabled(self, _ensure_shadow_db):
        with patch("app.shadow.get_metrics_db_path", return_value=_ensure_shadow_db):
            await create_experiment(
                {
                    "name": "enabled",
                    "primary_provider_id": "p1",
                    "primary_model_id": "m1",
                    "shadow_provider_id": "p2",
                    "shadow_model_id": "m2",
                    "enabled": True,
                }
            )
            await create_experiment(
                {
                    "name": "disabled",
                    "primary_provider_id": "p1",
                    "primary_model_id": "m1",
                    "shadow_provider_id": "p2",
                    "shadow_model_id": "m2",
                    "enabled": False,
                }
            )
            active = await get_active_experiments()
            assert len(active) == 1
            assert active[0]["name"] == "enabled"
