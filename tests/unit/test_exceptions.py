"""Unit tests for typed exception hierarchy."""
import pytest
from app.exceptions import (
    ProviderError,
    AuthenticationError,
    RateLimitError,
    QuotaExceededError,
    NetworkError,
    TimeoutError,
    ModelNotFoundError,
    InvalidRequestError,
    ProviderUnavailableError,
    UnknownProviderError,
    classify_http_error
)


class TestProviderErrorBase:
    """Tests for base ProviderError class."""

    def test_basic_error_creation(self):
        """Test creating a basic provider error."""
        error = ProviderError(
            message="Test error",
            retryable=True,
            error_code="TEST001",
            status_code=500,
            provider_id="test-provider"
        )

        assert str(error) == "Test error [provider=test-provider] [code=TEST001] [status=500]"
        assert error.retryable is True
        assert error.error_code == "TEST001"
        assert error.status_code == 500
        assert error.provider_id == "test-provider"

    def test_minimal_error(self):
        """Test error with minimal fields."""
        error = ProviderError("Simple error")

        assert str(error) == "Simple error"
        assert error.retryable is False
        assert error.error_code is None
        assert error.status_code is None
        assert error.provider_id is None


class TestAuthenticationError:
    """Tests for AuthenticationError."""

    def test_authentication_error_defaults(self):
        """Test authentication error with defaults."""
        error = AuthenticationError()

        assert "Authentication failed" in str(error)
        assert error.retryable is False
        assert error.status_code == 401

    def test_authentication_error_custom(self):
        """Test authentication error with custom message."""
        error = AuthenticationError(
            message="Invalid API key",
            error_code="AUTH001",
            provider_id="openai"
        )

        assert "Invalid API key" in str(error)
        assert error.retryable is False
        assert error.error_code == "AUTH001"


class TestRateLimitError:
    """Tests for RateLimitError."""

    def test_rate_limit_is_retryable(self):
        """Test that rate limit errors are retryable."""
        error = RateLimitError()

        assert error.retryable is True
        assert error.status_code == 429

    def test_rate_limit_with_retry_after(self):
        """Test rate limit error with retry_after field."""
        error = RateLimitError(
            message="Rate limit exceeded",
            retry_after=60
        )

        assert error.retryable is True
        assert error.retry_after == 60


class TestQuotaExceededError:
    """Tests for QuotaExceededError."""

    def test_quota_is_not_retryable(self):
        """Test that quota errors are not retryable."""
        error = QuotaExceededError()

        assert error.retryable is False
        assert error.status_code == 429


class TestNetworkError:
    """Tests for NetworkError."""

    def test_network_error_is_retryable(self):
        """Test that network errors are retryable."""
        error = NetworkError(message="Connection refused")

        assert error.retryable is True
        assert "Connection refused" in str(error)


class TestTimeoutError:
    """Tests for TimeoutError."""

    def test_timeout_is_retryable(self):
        """Test that timeout errors are retryable."""
        error = TimeoutError()

        assert error.retryable is True
        assert error.status_code == 408

    def test_timeout_with_duration(self):
        """Test timeout error with duration."""
        error = TimeoutError(
            message="Request timed out after 30s",
            timeout_seconds=30.0
        )

        assert error.timeout_seconds == 30.0


class TestModelNotFoundError:
    """Tests for ModelNotFoundError."""

    def test_model_not_found_is_not_retryable(self):
        """Test that model not found errors are not retryable."""
        error = ModelNotFoundError()

        assert error.retryable is False
        assert error.status_code == 404

    def test_model_not_found_with_model_id(self):
        """Test model not found with model_id."""
        error = ModelNotFoundError(
            message="Model gpt-5 not found",
            model_id="gpt-5"
        )

        assert error.model_id == "gpt-5"


class TestInvalidRequestError:
    """Tests for InvalidRequestError."""

    def test_invalid_request_is_not_retryable(self):
        """Test that invalid requests are not retryable."""
        error = InvalidRequestError()

        assert error.retryable is False
        assert error.status_code == 400


class TestProviderUnavailableError:
    """Tests for ProviderUnavailableError."""

    def test_provider_unavailable_is_retryable(self):
        """Test that provider unavailable errors are retryable."""
        error = ProviderUnavailableError()

        assert error.retryable is True
        assert error.status_code == 503


class TestUnknownProviderError:
    """Tests for UnknownProviderError."""

    def test_unknown_error_default_not_retryable(self):
        """Test that unknown errors default to not retryable."""
        error = UnknownProviderError()

        assert error.retryable is False
        assert error.status_code == 500

    def test_unknown_error_can_be_retryable(self):
        """Test that unknown errors can be set as retryable."""
        error = UnknownProviderError(
            message="Unknown error",
            retryable=True
        )

        assert error.retryable is True


class TestClassifyHttpError:
    """Tests for classify_http_error helper function."""

    def test_classify_400_bad_request(self):
        """Test classification of 400 Bad Request."""
        error = classify_http_error(400, provider_id="test")

        assert isinstance(error, InvalidRequestError)
        assert error.retryable is False

    def test_classify_401_unauthorized(self):
        """Test classification of 401 Unauthorized."""
        error = classify_http_error(401, provider_id="test")

        assert isinstance(error, AuthenticationError)
        assert error.retryable is False

    def test_classify_403_forbidden(self):
        """Test classification of 403 Forbidden."""
        error = classify_http_error(403, provider_id="test")

        assert isinstance(error, AuthenticationError)
        assert error.retryable is False

    def test_classify_404_not_found(self):
        """Test classification of 404 Not Found."""
        error = classify_http_error(404, provider_id="test")

        assert isinstance(error, ModelNotFoundError)
        assert error.retryable is False

    def test_classify_408_timeout(self):
        """Test classification of 408 Timeout."""
        error = classify_http_error(408, provider_id="test")

        assert isinstance(error, TimeoutError)
        assert error.retryable is True

    def test_classify_429_rate_limit(self):
        """Test classification of 429 Rate Limit."""
        error = classify_http_error(429, provider_id="test")

        assert isinstance(error, RateLimitError)
        assert error.retryable is True

    def test_classify_429_quota(self):
        """Test classification of 429 with quota keywords."""
        error = classify_http_error(
            429,
            response_body={"message": "Quota exceeded for this month"},
            provider_id="test"
        )

        assert isinstance(error, QuotaExceededError)
        assert error.retryable is False

    def test_classify_429_with_retry_after(self):
        """Test rate limit with retry_after in response."""
        error = classify_http_error(
            429,
            response_body={"message": "Rate limit", "retry_after": 30},
            provider_id="test"
        )

        assert isinstance(error, RateLimitError)
        assert error.retry_after == 30

    def test_classify_503_service_unavailable(self):
        """Test classification of 503 Service Unavailable."""
        error = classify_http_error(503, provider_id="test")

        assert isinstance(error, ProviderUnavailableError)
        assert error.retryable is True

    def test_classify_500_server_error(self):
        """Test classification of 500 Server Error."""
        error = classify_http_error(500, provider_id="test")

        assert isinstance(error, UnknownProviderError)
        assert error.retryable is True  # 5xx errors are retryable

    def test_classify_with_custom_message(self):
        """Test classification preserves custom error message."""
        error = classify_http_error(
            400,
            response_body={"message": "Missing required field: temperature"},
            provider_id="test"
        )

        assert "Missing required field" in error.message

    def test_classify_unknown_status_code(self):
        """Test classification of unknown status code."""
        error = classify_http_error(418, provider_id="test")  # I'm a teapot

        assert isinstance(error, UnknownProviderError)
        assert error.retryable is False
        assert error.status_code == 418


class TestRetryableLogic:
    """Tests to verify retryable logic is correct across all exception types."""

    @pytest.mark.parametrize("exception_class,expected_retryable", [
        (AuthenticationError, False),
        (RateLimitError, True),
        (QuotaExceededError, False),
        (NetworkError, True),
        (TimeoutError, True),
        (ModelNotFoundError, False),
        (InvalidRequestError, False),
        (ProviderUnavailableError, True),
    ])
    def test_retryable_flags(self, exception_class, expected_retryable):
        """Test that each exception type has correct default retryable flag."""
        error = exception_class()
        assert error.retryable == expected_retryable
