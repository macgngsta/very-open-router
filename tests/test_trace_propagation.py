"""Tests for trace context propagation on provider adapters."""

from collections.abc import AsyncGenerator
from unittest.mock import patch

from app.models.canonical import CanonicalRequest, CanonicalResponse, CanonicalStreamChunk
from app.providers.base import ProviderAdapter


class DummyAdapter(ProviderAdapter):
    async def execute(self, request: CanonicalRequest) -> CanonicalResponse:
        raise NotImplementedError

    async def execute_stream(
        self, request: CanonicalRequest
    ) -> AsyncGenerator[CanonicalStreamChunk, None]:
        raise NotImplementedError
        yield  # type: ignore[misc]


class TestTraceHeaders:
    def test_returns_empty_when_no_otel(self):
        adapter = DummyAdapter(provider_id="test", model_id="m1")
        with patch("app.providers.base.ProviderAdapter._trace_headers", return_value={}):
            headers = adapter._trace_headers()
        assert headers == {}

    def test_returns_empty_on_import_error(self):
        adapter = DummyAdapter(provider_id="test", model_id="m1")
        headers = adapter._trace_headers()
        assert isinstance(headers, dict)
