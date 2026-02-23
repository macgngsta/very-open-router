"""Base provider adapter interface."""
from abc import ABC, abstractmethod
from typing import AsyncGenerator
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

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(provider_id='{self.provider_id}', model_id='{self.model_id}')"
