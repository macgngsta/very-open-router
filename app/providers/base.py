"""Base provider adapter interface."""
from abc import ABC, abstractmethod
from typing import AsyncGenerator, Dict, Any, Optional
import httpx
from app.models.canonical import CanonicalRequest, CanonicalResponse, CanonicalStreamChunk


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
        self._client: Optional[httpx.AsyncClient] = None
        self.timeout: float = 60.0  # Default timeout in seconds

    async def initialize(self, client_type: str = 'default', timeout: Optional[float] = None):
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
        pass

    @classmethod
    def get_config_schema(cls):
        """Return configuration schema for this provider type.

        This method should be overridden by provider implementations to
        declare their configuration requirements.

        Returns:
            ProviderConfigSchema with provider metadata and config fields

        Note:
            This method is optional for backward compatibility.
            Providers without schemas will still work with direct config passing.
        """
        return None

    @classmethod
    def validate_config(cls, config: Dict[str, Any]) -> Dict[str, str]:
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

    async def test_connection(self) -> Dict[str, Any]:
        """Test provider connectivity and credentials.

        Default implementation sends a minimal test request.
        Override this method for provider-specific testing.

        Returns:
            Dictionary with test results:
            - success (bool): Whether test succeeded
            - latency_ms (float): Response latency in milliseconds
            - error (str): Error message if failed
            - details (dict): Additional provider-specific details
        """
        import time
        from app.models.canonical import CanonicalRequest, Message

        start_time = time.time()

        try:
            # Create minimal test request
            test_request = CanonicalRequest(
                messages=[
                    Message(role="user", content="Hello")
                ],
                model=self.model_id,
                stream=False,
                max_tokens=10,
                temperature=0.5
            )

            # Execute test request
            response = await self.execute(test_request)

            latency_ms = (time.time() - start_time) * 1000

            return {
                "success": True,
                "latency_ms": round(latency_ms, 2),
                "error": None,
                "details": {
                    "model": self.model_id,
                    "response_received": True
                }
            }

        except Exception as e:
            latency_ms = (time.time() - start_time) * 1000

            return {
                "success": False,
                "latency_ms": round(latency_ms, 2),
                "error": str(e),
                "details": {
                    "model": self.model_id,
                    "exception_type": type(e).__name__
                }
            }

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(provider_id='{self.provider_id}', model_id='{self.model_id}')"
