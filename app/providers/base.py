"""Base provider adapter interface."""

import logging
from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator
from typing import Any

import httpx

from app.models.canonical import CanonicalRequest, CanonicalResponse, CanonicalStreamChunk

logger = logging.getLogger(__name__)


class ProviderAdapter(ABC):
    """Abstract base class for LLM provider adapters."""

    def __init__(self, provider_id: str, model_id: str):
        """
        Initialize the provider adapter.

        Args:
            provider_id: Unique identifier for the provider (e.g., "openai", "anthropic")
            model_id: The specific model to use (e.g., "gpt-4", "claude-3-opus-20240229")
        """
        self.provider_id = provider_id
        self.model_id = model_id
        self._client: httpx.AsyncClient | None = None
        self.timeout: float = 60.0  # Default timeout in seconds

    async def initialize(self, client_type: str = "default", timeout: float | None = None):
        """
        Initialize the adapter with a shared HTTP client from the manager.

        Args:
            client_type: Type of client pool to use ('default', 'ollama', 'local')
            timeout: Override default timeout (seconds)
        """
        from app.providers.client_manager import ProviderClientManager

        manager = await ProviderClientManager.get_instance()
        self._client = manager.get_client(client_type)

        if timeout is not None:
            self.timeout = timeout

    def _trace_headers(self) -> dict[str, str]:
        """Return W3C trace context headers if OpenTelemetry is active.

        Adapters should merge these into their outgoing request headers
        so that upstream providers can correlate traces.
        """
        try:
            from app.telemetry import get_tracer

            if get_tracer() is None:
                return {}

            from opentelemetry import context
            from opentelemetry.trace.propagation.tracecontext import (
                TraceContextTextMapPropagator,
            )

            headers: dict[str, str] = {}
            TraceContextTextMapPropagator().inject(headers, context.get_current())
            return headers
        except Exception:
            return {}

    @abstractmethod
    async def execute(self, request: CanonicalRequest) -> CanonicalResponse:
        """
        Execute a non-streaming request.

        Args:
            request: Normalized canonical request

        Returns:
            CanonicalResponse with the completion result

        Raises:
            Exception: If the request fails
        """
        pass

    @abstractmethod
    async def execute_stream(
        self, request: CanonicalRequest
    ) -> AsyncGenerator[CanonicalStreamChunk, None]:
        """
        Execute a streaming request.

        Args:
            request: Normalized canonical request

        Yields:
            CanonicalStreamChunk objects as they arrive

        Raises:
            Exception: If the request fails
        """
        ...  # abstract

    @classmethod
    def get_config_schema(cls) -> Any:
        """Return configuration schema for this provider type.

        This method should be overridden by provider implementations to
        declare their configuration requirements.

        Returns:
            ProviderConfigSchema with provider metadata and config fields,
            or None if no schema is declared.

        Note:
            This method is optional for backward compatibility.
            Providers without schemas will still work with direct config passing.
        """
        return None

    @classmethod
    def validate_config(cls, config: dict[str, Any]) -> dict[str, str]:
        """Validate provider configuration.

        Default implementation validates against the config schema if available.
        Override this method for custom validation logic.

        Args:
            config: Configuration dictionary to validate

        Returns:
            Dictionary mapping field names to error messages.
            Empty dict if validation passes.
        """
        errors = {}
        schema = cls.get_config_schema()

        if schema is None:
            # No schema available, assume valid
            return errors

        # Validate required fields
        for field in schema.config_fields:
            if field.required and field.name not in config:
                if field.env_var_name:
                    errors[field.name] = (
                        f"Required field '{field.name}' is missing. "
                        f"Set it in config or via {field.env_var_name} environment variable."
                    )
                else:
                    errors[field.name] = f"Required field '{field.name}' is missing."

        return errors

    async def test_connection(self) -> dict[str, Any]:
        """Test provider connectivity with a lightweight HTTP probe.

        Default implementation hits the base URL with GET to verify
        network reachability and valid credentials. Subclasses can
        override for provider-specific checks.
        """
        import time

        start_time = time.time()

        if not self._client:
            return {
                "success": False,
                "latency_ms": 0,
                "error": "Adapter not initialized",
                "details": {},
            }

        try:
            base_url = getattr(self, "base_url", None)
            if not base_url:
                return {
                    "success": False,
                    "latency_ms": 0,
                    "error": "No base_url configured",
                    "details": {},
                }

            probe_url, headers = self._build_health_probe(base_url)

            response = await self._client.get(probe_url, headers=headers, timeout=10.0)

            latency_ms = (time.time() - start_time) * 1000

            # 2xx or 401/403 (auth error) still proves connectivity
            reachable = response.status_code < 500

            return {
                "success": reachable,
                "latency_ms": round(latency_ms, 2),
                "error": None if reachable else f"HTTP {response.status_code}",
                "details": {
                    "status_code": response.status_code,
                    "model": self.model_id,
                },
            }

        except Exception as e:
            latency_ms = (time.time() - start_time) * 1000
            return {
                "success": False,
                "latency_ms": round(latency_ms, 2),
                "error": str(e),
                "details": {"model": self.model_id, "exception_type": type(e).__name__},
            }

    def _build_health_probe(self, base_url: str) -> tuple:
        """Return (url, headers) for a lightweight health probe.

        Subclasses can override to use a provider-specific endpoint.
        Default: GET {base_url}/models with auth header if api_key is set.
        """
        url = f"{base_url.rstrip('/')}/models"
        headers = {}
        api_key = getattr(self, "api_key", None)
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return url, headers

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(provider_id='{self.provider_id}', model_id='{self.model_id}')"
