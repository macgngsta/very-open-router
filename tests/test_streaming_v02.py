from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.models.canonical import CanonicalMessage, CanonicalRequest, CanonicalStreamChunk
from app.routing.router import execute_stream_with_v02_routing


@pytest.fixture
def mock_settings():
    return {
        "routing.mode.global": "smart",
        "routing.mode.by_ingress": {},
        "routing.default_logical_model.by_ingress": {"openai_chat": "low"},
        "routing.smart.classifier_enabled": False,
        "routing.smart.weights": {"cost": 0.5, "latency": 0.3, "error": 0.2},
        "routing.smart.fallback_tier_when_classifier_down": "mid",
        "routing.smart.tier_fallback_order": ["local", "mid", "premium"],
        "routing.failover.max_attempts": 3,
        "routing.failover.retryable_status_codes": [429, 500],
        "routing.passthrough.provider_by_ingress": {"openai_chat": "openai-test"},
        "routing.passthrough.model_map.by_ingress": {"openai_chat": {}},
    }


@pytest.fixture
def mock_cm(mock_config_snapshot, mock_settings):
    """Create a mock config manager that returns the mock snapshot."""
    cm = MagicMock()
    mock_config_snapshot.settings = mock_settings
    cm.get_snapshot.return_value = mock_config_snapshot
    return cm


@pytest.fixture
def mock_log_queue():
    """Create a mock request log queue."""
    queue = MagicMock()
    queue.enqueue = MagicMock()
    return queue


@pytest.mark.asyncio
async def test_execute_stream_smart_routing(test_db, mock_cm, mock_log_queue):
    """Test that smart routing works for streaming requests."""

    request = CanonicalRequest(
        messages=[CanonicalMessage(role="user", content="Hello")],
        model="mid",
        stream=True,
        ingress_protocol="openai_chat",
    )

    mock_chunk = CanonicalStreamChunk(request_id=request.request_id, delta="Hello world")

    async def mock_stream(*args, **kwargs):
        yield mock_chunk

    mock_adapter = MagicMock()
    mock_adapter.model_id = "gpt-4o-mini"
    mock_adapter.execute_stream = mock_stream

    with patch(
        "app.routing.router.create_adapter", new_callable=AsyncMock, return_value=mock_adapter
    ):
        with patch("app.routing.router.get_request_log_queue", return_value=mock_log_queue):
            with patch(
                "app.routing.router.get_latest_states", new_callable=AsyncMock
            ) as mock_health:
                mock_health.return_value = {}

                metadata, stream = await execute_stream_with_v02_routing(
                    request, config_manager=mock_cm
                )

                chunks = []
                async for chunk in stream:
                    chunks.append(chunk)

                assert len(chunks) == 1
                assert chunks[0].delta == "Hello world"
                assert metadata["routing_mode"] == "smart"
                assert mock_log_queue.enqueue.called
                log_data = mock_log_queue.enqueue.call_args[0][0]
                assert log_data["routing_mode"] == "smart"


@pytest.mark.asyncio
async def test_execute_stream_failover_routing(test_db, mock_cm, mock_log_queue):
    """Test that failover routing works for streaming requests."""

    request = CanonicalRequest(
        messages=[CanonicalMessage(role="user", content="Hello")],
        model="high",
        stream=True,
        ingress_protocol="openai_chat",
        forced_mode="failover",
    )

    mock_chunk = CanonicalStreamChunk(request_id=request.request_id, delta="Failover success")

    async def mock_stream(*args, **kwargs):
        yield mock_chunk

    mock_adapter = MagicMock()
    mock_adapter.model_id = "gpt-4-turbo"
    mock_adapter.execute_stream = mock_stream

    with patch(
        "app.routing.router.create_adapter", new_callable=AsyncMock, return_value=mock_adapter
    ):
        with patch("app.routing.router.get_request_log_queue", return_value=mock_log_queue):
            with patch(
                "app.routing.router.get_latest_states", new_callable=AsyncMock
            ) as mock_health:
                mock_health.return_value = {}

                metadata, stream = await execute_stream_with_v02_routing(
                    request, config_manager=mock_cm
                )

                chunks = []
                async for chunk in stream:
                    chunks.append(chunk)

                assert len(chunks) == 1
                assert chunks[0].delta == "Failover success"
                assert metadata["routing_mode"] == "failover"
                log_data = mock_log_queue.enqueue.call_args[0][0]
                assert log_data["routing_mode"] == "failover"


@pytest.mark.asyncio
async def test_execute_stream_passthrough_routing(test_db, mock_cm, mock_log_queue):
    """Test that passthrough routing works for streaming requests."""

    request = CanonicalRequest(
        messages=[CanonicalMessage(role="user", content="Hello")],
        model="gpt-4o",
        stream=True,
        ingress_protocol="openai_chat",
        forced_mode="passthrough",
    )

    mock_chunk = CanonicalStreamChunk(request_id=request.request_id, delta="Passthrough success")

    async def mock_stream(*args, **kwargs):
        yield mock_chunk

    mock_adapter = MagicMock()
    mock_adapter.model_id = "gpt-4o"
    mock_adapter.execute_stream = mock_stream

    with patch(
        "app.routing.router.create_adapter", new_callable=AsyncMock, return_value=mock_adapter
    ):
        with patch("app.routing.router.get_request_log_queue", return_value=mock_log_queue):
            with patch(
                "app.routing.router.get_latest_states", new_callable=AsyncMock
            ) as mock_health:
                mock_health.return_value = {}

                metadata, stream = await execute_stream_with_v02_routing(
                    request, config_manager=mock_cm
                )

                chunks = []
                async for chunk in stream:
                    chunks.append(chunk)

                assert len(chunks) == 1
                assert chunks[0].delta == "Passthrough success"
                assert metadata["routing_mode"] == "passthrough"
                log_data = mock_log_queue.enqueue.call_args[0][0]
                assert log_data["routing_mode"] == "passthrough"
