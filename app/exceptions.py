"""Typed exception hierarchy for provider error handling.

This module defines a comprehensive exception hierarchy that allows the routing
layer to make intelligent decisions about retries, fallbacks, and error reporting.

Exception categories:
- ProviderError: Base class for all provider errors
  - AuthenticationError: API key invalid, expired, or missing
  - RateLimitError: Rate limit exceeded (retryable with backoff)
  - QuotaExceededError: Quota/billing limit reached (not retryable)
  - NetworkError: Network connectivity issues (retryable)
  - TimeoutError: Request timed out (retryable)
  - ModelNotFoundError: Requested model doesn't exist
  - InvalidRequestError: Malformed request or unsupported parameters
  - ProviderUnavailableError: Provider service is down
  - UnknownProviderError: Unknown or fatal provider error
"""

from typing import Any, Dict, Optional


class ProviderError(Exception):
    """Base exception for all provider errors.

    This is the parent class for all provider-specific exceptions.
    It includes metadata about retryability and error details.

    Attributes:
        message: Human-readable error message
        retryable: Whether this error can be retried
        error_code: Provider-specific error code (if available)
        status_code: HTTP status code (if applicable)
        details: Additional error context
        provider_id: ID of the provider that raised the error
    """

    def __init__(
        self,
        message: str,
        retryable: bool = False,
        error_code: Optional[str] = None,
        status_code: Optional[int] = None,
        details: Optional[Dict[str, Any]] = None,
        provider_id: Optional[str] = None,
    ):
        super().__init__(message)
        self.message = message
        self.retryable = retryable
        self.error_code = error_code
        self.status_code = status_code
        self.details = details or {}
        self.provider_id = provider_id

    def __str__(self):
        parts = [self.message]
        if self.provider_id:
            parts.append(f"[provider={self.provider_id}]")
        if self.error_code:
            parts.append(f"[code={self.error_code}]")
        if self.status_code:
            parts.append(f"[status={self.status_code}]")
        return " ".join(parts)


class AuthenticationError(ProviderError):
    """Authentication or authorization failure.

    Raised when:
    - API key is invalid, expired, or missing
    - Insufficient permissions for requested resource
    - Token validation failed

    This error is NOT retryable as credentials need to be fixed.
    """

    def __init__(
        self,
        message: str = "Authentication failed",
        error_code: Optional[str] = None,
        status_code: Optional[int] = 401,
        details: Optional[Dict[str, Any]] = None,
        provider_id: Optional[str] = None,
    ):
        super().__init__(
            message=message,
            retryable=False,  # Auth errors are not retryable
            error_code=error_code,
            status_code=status_code,
            details=details,
            provider_id=provider_id,
        )


class RateLimitError(ProviderError):
    """Rate limit exceeded.

    Raised when:
    - Too many requests per minute/second
    - Concurrent request limit exceeded
    - Burst limit exceeded

    This error IS retryable with exponential backoff.

    Attributes:
        retry_after: Seconds to wait before retrying (if provided by API)
    """

    def __init__(
        self,
        message: str = "Rate limit exceeded",
        retry_after: Optional[int] = None,
        error_code: Optional[str] = None,
        status_code: Optional[int] = 429,
        details: Optional[Dict[str, Any]] = None,
        provider_id: Optional[str] = None,
    ):
        super().__init__(
            message=message,
            retryable=True,  # Rate limits are retryable
            error_code=error_code,
            status_code=status_code,
            details=details,
            provider_id=provider_id,
        )
        self.retry_after = retry_after


class QuotaExceededError(ProviderError):
    """Quota or billing limit exceeded.

    Raised when:
    - Monthly/daily quota exhausted
    - Billing limit reached
    - Free tier limit exceeded

    This error is NOT retryable as quota needs to be increased or reset.
    """

    def __init__(
        self,
        message: str = "Quota exceeded",
        error_code: Optional[str] = None,
        status_code: Optional[int] = 429,
        details: Optional[Dict[str, Any]] = None,
        provider_id: Optional[str] = None,
    ):
        super().__init__(
            message=message,
            retryable=False,  # Quota errors require manual intervention
            error_code=error_code,
            status_code=status_code,
            details=details,
            provider_id=provider_id,
        )


class NetworkError(ProviderError):
    """Network connectivity or DNS resolution failure.

    Raised when:
    - Connection refused or failed
    - DNS resolution failed
    - SSL/TLS handshake failed
    - Connection reset by peer

    This error IS retryable as network issues may be transient.
    """

    def __init__(
        self,
        message: str = "Network error",
        error_code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        provider_id: Optional[str] = None,
    ):
        super().__init__(
            message=message,
            retryable=True,  # Network errors are retryable
            error_code=error_code,
            status_code=None,
            details=details,
            provider_id=provider_id,
        )


class TimeoutError(ProviderError):
    """Request timeout.

    Raised when:
    - HTTP request timed out
    - Read timeout exceeded
    - Connection timeout exceeded

    This error IS retryable as timeouts may be transient.

    Attributes:
        timeout_seconds: The timeout value that was exceeded
    """

    def __init__(
        self,
        message: str = "Request timed out",
        timeout_seconds: Optional[float] = None,
        error_code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        provider_id: Optional[str] = None,
    ):
        super().__init__(
            message=message,
            retryable=True,  # Timeouts are retryable
            error_code=error_code,
            status_code=408,
            details=details,
            provider_id=provider_id,
        )
        self.timeout_seconds = timeout_seconds


class ModelNotFoundError(ProviderError):
    """Requested model does not exist or is not available.

    Raised when:
    - Model ID is invalid
    - Model has been deprecated
    - Model is not available in the requested region

    This error is NOT retryable as the model needs to be changed.
    """

    def __init__(
        self,
        message: str = "Model not found",
        model_id: Optional[str] = None,
        error_code: Optional[str] = None,
        status_code: Optional[int] = 404,
        details: Optional[Dict[str, Any]] = None,
        provider_id: Optional[str] = None,
    ):
        super().__init__(
            message=message,
            retryable=False,  # Model errors require configuration change
            error_code=error_code,
            status_code=status_code,
            details=details,
            provider_id=provider_id,
        )
        self.model_id = model_id


class InvalidRequestError(ProviderError):
    """Request validation failed or contains unsupported parameters.

    Raised when:
    - Required parameters are missing
    - Parameter values are out of range
    - Unsupported features requested (e.g., tools on model that doesn't support them)
    - Malformed request body

    This error is NOT retryable as the request needs to be fixed.
    """

    def __init__(
        self,
        message: str = "Invalid request",
        error_code: Optional[str] = None,
        status_code: Optional[int] = 400,
        details: Optional[Dict[str, Any]] = None,
        provider_id: Optional[str] = None,
    ):
        super().__init__(
            message=message,
            retryable=False,  # Invalid requests won't succeed on retry
            error_code=error_code,
            status_code=status_code,
            details=details,
            provider_id=provider_id,
        )


class ProviderUnavailableError(ProviderError):
    """Provider service is temporarily unavailable.

    Raised when:
    - Provider API returns 503 Service Unavailable
    - Provider is in maintenance mode
    - Provider experiencing outage

    This error IS retryable after a delay.
    """

    def __init__(
        self,
        message: str = "Provider temporarily unavailable",
        error_code: Optional[str] = None,
        status_code: Optional[int] = 503,
        details: Optional[Dict[str, Any]] = None,
        provider_id: Optional[str] = None,
    ):
        super().__init__(
            message=message,
            retryable=True,  # Service outages may recover
            error_code=error_code,
            status_code=status_code,
            details=details,
            provider_id=provider_id,
        )


class UnknownProviderError(ProviderError):
    """Unknown or unexpected provider error.

    Raised when:
    - Provider returns unexpected error format
    - Unhandled HTTP status code
    - Internal provider error
    - Unknown exception during provider execution

    This error MAY be retryable depending on context (default: False).
    """

    def __init__(
        self,
        message: str = "Unknown provider error",
        retryable: bool = False,
        error_code: Optional[str] = None,
        status_code: Optional[int] = 500,
        details: Optional[Dict[str, Any]] = None,
        provider_id: Optional[str] = None,
    ):
        super().__init__(
            message=message,
            retryable=retryable,
            error_code=error_code,
            status_code=status_code,
            details=details,
            provider_id=provider_id,
        )


def classify_http_error(
    status_code: int,
    response_body: Optional[Dict[str, Any]] = None,
    provider_id: Optional[str] = None,
) -> ProviderError:
    """Classify an HTTP error into a specific exception type.

    This helper function maps HTTP status codes to appropriate exception types.
    It can be used by provider adapters to consistently handle HTTP errors.

    Args:
        status_code: HTTP status code from provider response
        response_body: Parsed JSON response body (if available)
        provider_id: Provider identifier for context

    Returns:
        Appropriate ProviderError subclass instance
    """
    message = response_body.get("message", "") if response_body else ""
    error_code = response_body.get("code", "") if response_body else None

    # 4xx Client Errors
    if status_code == 400:
        return InvalidRequestError(
            message=message or "Bad request",
            error_code=error_code,
            status_code=status_code,
            details=response_body,
            provider_id=provider_id,
        )
    elif status_code in (401, 403):
        return AuthenticationError(
            message=message or "Authentication failed",
            error_code=error_code,
            status_code=status_code,
            details=response_body,
            provider_id=provider_id,
        )
    elif status_code == 404:
        return ModelNotFoundError(
            message=message or "Model not found",
            error_code=error_code,
            status_code=status_code,
            details=response_body,
            provider_id=provider_id,
        )
    elif status_code == 408:
        return TimeoutError(
            message=message or "Request timeout",
            error_code=error_code,
            details=response_body,
            provider_id=provider_id,
        )
    elif status_code == 429:
        # Check if it's rate limit or quota
        if response_body and ("quota" in message.lower() or "billing" in message.lower()):
            return QuotaExceededError(
                message=message,
                error_code=error_code,
                status_code=status_code,
                details=response_body,
                provider_id=provider_id,
            )
        else:
            retry_after = None
            if response_body and "retry_after" in response_body:
                retry_after = response_body["retry_after"]
            return RateLimitError(
                message=message or "Rate limit exceeded",
                retry_after=retry_after,
                error_code=error_code,
                status_code=status_code,
                details=response_body,
                provider_id=provider_id,
            )

    # 5xx Server Errors
    elif status_code == 503:
        return ProviderUnavailableError(
            message=message or "Service unavailable",
            error_code=error_code,
            status_code=status_code,
            details=response_body,
            provider_id=provider_id,
        )
    elif status_code >= 500:
        return UnknownProviderError(
            message=message or f"Server error (HTTP {status_code})",
            retryable=True,  # 5xx errors are generally retryable
            error_code=error_code,
            status_code=status_code,
            details=response_body,
            provider_id=provider_id,
        )

    # Unknown status code
    else:
        return UnknownProviderError(
            message=message or f"Unexpected HTTP status {status_code}",
            retryable=False,
            error_code=error_code,
            status_code=status_code,
            details=response_body,
            provider_id=provider_id,
        )
