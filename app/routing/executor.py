"""Execution engine for routing with attempt tracking."""

import asyncio
import json
import logging
import time
from typing import Any, AsyncGenerator, Dict, List, Optional, Tuple

from app.models.canonical import CanonicalRequest, CanonicalResponse, CanonicalStreamChunk
from app.routing.failover import is_retryable_error

logger = logging.getLogger(__name__)

# Circuit breaker tracking for timeout enforcement
_timeout_counters: Dict[str, int] = {}  # provider_id -> consecutive timeout count
_circuit_open: Dict[str, bool] = {}  # provider_id -> is circuit open
_circuit_opened_at: Dict[str, float] = {}  # provider_id -> timestamp when circuit opened

# Circuit breaker recovery TTL: after this many seconds, allow a probe request
CIRCUIT_BREAKER_TTL_SECONDS = 60


def _report_key_pool_error(
    provider_id: str,
    provider_config: Optional[Dict],
    exc: Exception,
):
    """If the request used a pooled key, report the error so the pool can
    disable the key (401/403) or put it in cooldown (429)."""
    if not provider_config:
        return
    pooled_key = provider_config.get("_pooled_key")
    if not pooled_key:
        return

    status = getattr(exc, "status_code", None)
    if status not in (401, 403, 429):
        return

    from app.key_pool import key_pool

    retry_after = getattr(exc, "retry_after", None)
    key_pool.report_key_error(provider_id, pooled_key, status, retry_after)


class ExecutionAttempt:
    """Record of a single routing attempt."""

    def __init__(self, provider_id: str, model_id: str):
        self.provider_id = provider_id
        self.model_id = model_id
        self.started_at = time.time()
        self.ended_at: Optional[float] = None
        self.ok = False
        self.status_code: Optional[int] = None
        self.error_message: Optional[str] = None
        self.latency_ms: Optional[float] = None

    def finish(
        self, ok: bool, status_code: Optional[int] = None, error_message: Optional[str] = None
    ):
        """Mark attempt as finished."""
        self.ended_at = time.time()
        self.ok = ok
        self.status_code = status_code
        self.error_message = error_message
        self.latency_ms = (self.ended_at - self.started_at) * 1000

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for logging."""
        return {
            "provider_id": self.provider_id,
            "model_id": self.model_id,
            "ok": self.ok,
            "status_code": self.status_code,
            "latency_ms": round(self.latency_ms, 2) if self.latency_ms else None,
            "error_message": self.error_message,
        }


class ExecutionResult:
    """Result of executing a routing plan."""

    def __init__(self, routing_mode: str, logical_model: Optional[str] = None):
        self.routing_mode = routing_mode
        self.logical_model = logical_model
        self.attempts: List[ExecutionAttempt] = []
        self.response: Optional[CanonicalResponse] = None
        self.final_provider_id: Optional[str] = None
        self.final_model_id: Optional[str] = None

    def add_attempt(self, attempt: ExecutionAttempt):
        """Add an attempt record."""
        self.attempts.append(attempt)

    @property
    def attempt_count(self) -> int:
        """Get total number of attempts."""
        return len(self.attempts)

    @property
    def attempts_json(self) -> str:
        """Get attempts as JSON string for logging."""
        return json.dumps([attempt.to_dict() for attempt in self.attempts])


async def execute_single_attempt(
    provider_id: str,
    model_id: str,
    request: CanonicalRequest,
    config_snapshot: Any,
    settings_snapshot: Dict[str, Any],
    timeout_ms: Optional[int] = None,
) -> Tuple[Optional[CanonicalResponse], ExecutionAttempt]:
    """
    Execute a single routing attempt.

    Args:
        provider_id: Provider to use
        model_id: Model to use
        request: Request to execute
        config_snapshot: Config snapshot
        settings_snapshot: Settings snapshot
        timeout_ms: Optional per-attempt timeout

    Returns:
        Tuple of (response, attempt_record)
        Response is None if attempt failed
    """
    from app.rate_limiter import rate_limiter
    from app.routing.router import create_adapter

    attempt = ExecutionAttempt(provider_id, model_id)
    provider_config_dict: Optional[Dict] = None

    try:
        # Check rate limits before creating adapter
        allowed, retry_after = rate_limiter.check(provider_id)
        if not allowed:
            logger.warning(f"Rate limit exceeded for {provider_id}, retry after {retry_after}s")
            attempt.finish(
                ok=False,
                status_code=429,
                error_message=f"Rate limit exceeded, retry after {retry_after}s",
            )
            return None, attempt

        # Get provider config
        provider_config_obj = config_snapshot.get_provider(provider_id) if config_snapshot else None
        provider_config_dict = provider_config_obj.model_dump() if provider_config_obj else None

        # Create adapter
        adapter = await create_adapter(provider_id, model_id, provider_config_dict)

        # Check circuit breaker (with half-open recovery)
        if _circuit_open.get(provider_id, False):
            opened_at = _circuit_opened_at.get(provider_id, 0)
            elapsed = time.time() - opened_at
            if elapsed < CIRCUIT_BREAKER_TTL_SECONDS:
                logger.warning(
                    f"Circuit breaker open for {provider_id} ({elapsed:.0f}s/{CIRCUIT_BREAKER_TTL_SECONDS}s), skipping attempt"
                )
                attempt.finish(
                    ok=False, error_message="Circuit breaker open (too many consecutive timeouts)"
                )
                return None, attempt
            else:
                logger.info(
                    f"Circuit breaker half-open for {provider_id} after {elapsed:.0f}s, allowing probe request"
                )

        # Execute request with timeout enforcement
        try:
            if timeout_ms and timeout_ms > 0:
                timeout_seconds = timeout_ms / 1000.0
                response = await asyncio.wait_for(adapter.execute(request), timeout=timeout_seconds)
            else:
                response = await adapter.execute(request)

            # Reset timeout counter and close circuit on success
            _timeout_counters[provider_id] = 0
            _circuit_open[provider_id] = False
            _circuit_opened_at.pop(provider_id, None)

        except asyncio.TimeoutError:
            logger.error(f"Request timeout for {provider_id}/{model_id} after {timeout_ms}ms")

            # Track consecutive timeouts
            _timeout_counters[provider_id] = _timeout_counters.get(provider_id, 0) + 1

            # Open circuit breaker after 3 consecutive timeouts
            if _timeout_counters[provider_id] >= 3:
                _circuit_open[provider_id] = True
                _circuit_opened_at[provider_id] = time.time()
                logger.error(
                    f"Circuit breaker opened for {provider_id} after 3 consecutive timeouts"
                )

            attempt.finish(
                ok=False, status_code=408, error_message=f"Request timeout after {timeout_ms}ms"
            )
            return None, attempt

        # Check if response has error
        if response.error:
            attempt.finish(ok=False, status_code=500, error_message=response.error)
            return None, attempt
        else:
            attempt.finish(ok=True, status_code=200)
            # Record request for rate limiting
            pt = response.usage.prompt_tokens if response.usage else 0
            ct = response.usage.completion_tokens if response.usage else 0
            rate_limiter.record_request(provider_id, pt, ct)
            return response, attempt

    except Exception as e:
        logger.error(f"Attempt failed for {provider_id}/{model_id}: {e}")
        status = getattr(e, "status_code", None)
        attempt.finish(ok=False, status_code=status, error_message=str(e))

        # Feed error back to key pool for 401/403/429 handling
        _report_key_pool_error(provider_id, provider_config_dict, e)
        return None, attempt


async def execute_single_attempt_stream(
    provider_id: str,
    model_id: str,
    request: CanonicalRequest,
    config_snapshot: Any,
    settings_snapshot: Dict[str, Any],
    timeout_ms: Optional[int] = None,
) -> Tuple[Optional[AsyncGenerator[CanonicalStreamChunk, None]], ExecutionAttempt]:
    """
    Execute a single streaming routing attempt.
    """
    from app.rate_limiter import rate_limiter
    from app.routing.router import create_adapter

    attempt = ExecutionAttempt(provider_id, model_id)
    provider_config_dict: Optional[Dict] = None

    try:
        # Check rate limits
        allowed, retry_after = rate_limiter.check(provider_id)
        if not allowed:
            logger.warning(f"Rate limit exceeded for {provider_id}, retry after {retry_after}s")
            attempt.finish(
                ok=False,
                status_code=429,
                error_message=f"Rate limit exceeded, retry after {retry_after}s",
            )
            return None, attempt

        # Get provider config
        provider_config_obj = config_snapshot.get_provider(provider_id) if config_snapshot else None
        provider_config_dict = provider_config_obj.model_dump() if provider_config_obj else None

        # Create adapter
        adapter = await create_adapter(provider_id, model_id, provider_config_dict)

        # Check circuit breaker (with half-open recovery)
        if _circuit_open.get(provider_id, False):
            opened_at = _circuit_opened_at.get(provider_id, 0)
            elapsed = time.time() - opened_at
            if elapsed < CIRCUIT_BREAKER_TTL_SECONDS:
                logger.warning(
                    f"Circuit breaker open for {provider_id} ({elapsed:.0f}s/{CIRCUIT_BREAKER_TTL_SECONDS}s), skipping streaming attempt"
                )
                attempt.finish(
                    ok=False, error_message="Circuit breaker open (too many consecutive timeouts)"
                )
                return None, attempt
            else:
                logger.info(
                    f"Circuit breaker half-open for {provider_id} after {elapsed:.0f}s, allowing probe request"
                )

        # Execute streaming request with timeout for initial connection
        # Note: We return the generator directly. Success/Failure of the stream
        # itself will be handled by the caller during iteration.
        try:
            if timeout_ms and timeout_ms > 0:
                timeout_seconds = timeout_ms / 1000.0
                stream = await asyncio.wait_for(
                    adapter.execute_stream(request), timeout=timeout_seconds
                )
            else:
                stream = adapter.execute_stream(request)

            # Reset timeout counter and close circuit on successful connection
            _timeout_counters[provider_id] = 0
            _circuit_open[provider_id] = False
            _circuit_opened_at.pop(provider_id, None)

        except asyncio.TimeoutError:
            logger.error(f"Streaming timeout for {provider_id}/{model_id} after {timeout_ms}ms")

            # Track consecutive timeouts
            _timeout_counters[provider_id] = _timeout_counters.get(provider_id, 0) + 1

            # Open circuit breaker after 3 consecutive timeouts
            if _timeout_counters[provider_id] >= 3:
                _circuit_open[provider_id] = True
                _circuit_opened_at[provider_id] = time.time()
                logger.error(
                    f"Circuit breaker opened for {provider_id} after 3 consecutive timeouts"
                )

            attempt.finish(
                ok=False, status_code=408, error_message=f"Streaming timeout after {timeout_ms}ms"
            )
            return None, attempt

        # Mark attempt OK — stream was established. Record 1 request for RPM tracking.
        # Token counts are tracked when the stream completes (in router._logged_stream).
        attempt.finish(ok=True, status_code=200)
        rate_limiter.record_request(provider_id)
        return stream, attempt

    except Exception as e:
        logger.error(f"Streaming attempt failed for {provider_id}/{model_id}: {e}")
        status = getattr(e, "status_code", None)
        attempt.finish(ok=False, status_code=status, error_message=str(e))

        _report_key_pool_error(provider_id, provider_config_dict, e)
        return None, attempt


async def execute_passthrough(
    provider_id: str,
    model_id: str,
    request: CanonicalRequest,
    config_snapshot: Any,
    settings_snapshot: Dict[str, Any],
) -> ExecutionResult:
    """
    Execute pass-through routing (single attempt, no retry).

    Args:
        provider_id: Provider to use
        model_id: Model to use
        request: Request to execute
        config_snapshot: Config snapshot
        settings_snapshot: Settings snapshot

    Returns:
        ExecutionResult with response and attempt info
    """
    result = ExecutionResult(routing_mode="passthrough")

    # Single attempt
    response, attempt = await execute_single_attempt(
        provider_id, model_id, request, config_snapshot, settings_snapshot
    )

    result.add_attempt(attempt)
    result.response = response
    result.final_provider_id = provider_id
    result.final_model_id = model_id

    return result


async def execute_passthrough_stream(
    provider_id: str,
    model_id: str,
    request: CanonicalRequest,
    config_snapshot: Any,
    settings_snapshot: Dict[str, Any],
) -> Tuple[AsyncGenerator[CanonicalStreamChunk, None], ExecutionResult]:
    """
    Execute pass-through streaming routing.
    """
    result = ExecutionResult(routing_mode="passthrough")

    stream, attempt = await execute_single_attempt_stream(
        provider_id, model_id, request, config_snapshot, settings_snapshot
    )

    result.add_attempt(attempt)
    result.final_provider_id = provider_id
    result.final_model_id = model_id

    if not stream:
        raise Exception(f"Passthrough streaming failed: {attempt.error_message}")

    return stream, result


async def execute_failover(
    chain: List[Tuple[str, str]],
    logical_model: str,
    request: CanonicalRequest,
    config_snapshot: Any,
    settings_snapshot: Dict[str, Any],
    health_states: Dict[str, Any],
) -> ExecutionResult:
    """
    Execute failover routing (try chain in order until success).

    Args:
        chain: Ordered list of (provider_id, model_id) tuples
        logical_model: Logical model name
        request: Request to execute
        config_snapshot: Config snapshot
        settings_snapshot: Settings snapshot
        health_states: Provider health states

    Returns:
        ExecutionResult with response and attempt info
    """
    result = ExecutionResult(routing_mode="failover", logical_model=logical_model)

    max_attempts = settings_snapshot.get("routing.failover.max_attempts", 0)
    per_attempt_timeout_ms = settings_snapshot.get(
        "routing.failover.per_attempt_timeout_ms", 120000
    )

    for idx, (provider_id, model_id) in enumerate(chain):
        # Check if we've hit max attempts
        if max_attempts > 0 and idx >= max_attempts:
            logger.info(f"Hit max_attempts limit ({max_attempts}), stopping failover")
            break

        # Skip unhealthy providers (but allow if it's the last option)
        health = health_states.get(provider_id, {})
        if not health.get("ok") and idx < len(chain) - 1:
            logger.debug(f"Skipping unhealthy provider {provider_id}")
            continue

        logger.info(f"Failover attempt {idx + 1}/{len(chain)}: {provider_id}/{model_id}")

        # Execute attempt
        response, attempt = await execute_single_attempt(
            provider_id,
            model_id,
            request,
            config_snapshot,
            settings_snapshot,
            per_attempt_timeout_ms,
        )

        result.add_attempt(attempt)

        if response:
            # Success!
            result.response = response
            result.final_provider_id = provider_id
            result.final_model_id = model_id
            logger.info(f"Failover succeeded on attempt {idx + 1}")
            return result

        # Check if error is retryable
        if not is_retryable_error(attempt.status_code, None, settings_snapshot):
            logger.info(f"Non-retryable error, stopping failover: {attempt.error_message}")
            break

        logger.info(f"Retryable error, trying next candidate: {attempt.error_message}")

    # All attempts failed
    logger.error(f"All failover attempts failed ({result.attempt_count} attempts)")
    return result


async def execute_failover_stream(
    chain: List[Tuple[str, str]],
    logical_model: str,
    request: CanonicalRequest,
    config_snapshot: Any,
    settings_snapshot: Dict[str, Any],
    health_states: Dict[str, Any],
) -> Tuple[AsyncGenerator[CanonicalStreamChunk, None], ExecutionResult]:
    """
    Execute failover streaming routing.
    Note: Failover for streaming is tricky. Once a stream starts yielding,
    we can't easily fail over to another provider if it breaks mid-stream.
    This implementation fails over on the initial connection attempt.
    """
    result = ExecutionResult(routing_mode="failover", logical_model=logical_model)

    max_attempts = settings_snapshot.get("routing.failover.max_attempts", 0)

    for idx, (provider_id, model_id) in enumerate(chain):
        if max_attempts > 0 and idx >= max_attempts:
            break

        health = health_states.get(provider_id, {})
        if not health.get("ok") and idx < len(chain) - 1:
            continue

        stream, attempt = await execute_single_attempt_stream(
            provider_id, model_id, request, config_snapshot, settings_snapshot
        )

        result.add_attempt(attempt)

        if stream:
            result.final_provider_id = provider_id
            result.final_model_id = model_id
            return stream, result

        if not is_retryable_error(attempt.status_code, None, settings_snapshot):
            break

    raise Exception(f"All failover streaming attempts failed. Attempts: {result.attempt_count}")


async def execute_smart(
    candidates: List[Tuple[str, str, float]],
    logical_model: str,
    tier: str,
    request: CanonicalRequest,
    config_snapshot: Any,
    settings_snapshot: Dict[str, Any],
    health_states: Dict[str, Any],
    classification: Optional[Dict[str, Any]] = None,
) -> ExecutionResult:
    """
    Execute smart routing (try scored candidates with tier fallback).

    Args:
        candidates: List of (provider_id, model_id, score) tuples, ordered by score
        logical_model: Logical model name
        tier: Selected tier
        request: Request to execute
        config_snapshot: Config snapshot
        settings_snapshot: Settings snapshot
        health_states: Provider health states
        classification: Optional classification result for logging

    Returns:
        ExecutionResult with response and attempt info
    """
    result = ExecutionResult(routing_mode="smart", logical_model=logical_model)

    # Try candidates in order (best score first)
    for idx, (provider_id, model_id, score) in enumerate(candidates):
        logger.info(
            f"Smart routing attempt {idx + 1}/{len(candidates)}: {provider_id}/{model_id} (score: {score:.2f})"
        )

        # Execute attempt
        response, attempt = await execute_single_attempt(
            provider_id, model_id, request, config_snapshot, settings_snapshot
        )

        result.add_attempt(attempt)

        if response:
            # Success!
            result.response = response
            result.final_provider_id = provider_id
            result.final_model_id = model_id
            logger.info(f"Smart routing succeeded on attempt {idx + 1}")
            return result

        # Check if error is retryable
        if not is_retryable_error(attempt.status_code, None, settings_snapshot):
            logger.info(f"Non-retryable error, stopping: {attempt.error_message}")
            break

        logger.info(f"Retryable error, trying next candidate: {attempt.error_message}")

    # All attempts failed
    logger.error(f"All smart routing attempts failed ({result.attempt_count} attempts)")
    return result


async def execute_smart_stream(
    candidates: List[Tuple[str, str, float]],
    logical_model: str,
    tier: str,
    request: CanonicalRequest,
    config_snapshot: Any,
    settings_snapshot: Dict[str, Any],
    health_states: Dict[str, Any],
    classification: Optional[Dict[str, Any]] = None,
) -> Tuple[AsyncGenerator[CanonicalStreamChunk, None], ExecutionResult]:
    """
    Execute smart streaming routing.
    """
    result = ExecutionResult(routing_mode="smart", logical_model=logical_model)

    for idx, (provider_id, model_id, score) in enumerate(candidates):
        stream, attempt = await execute_single_attempt_stream(
            provider_id, model_id, request, config_snapshot, settings_snapshot
        )

        result.add_attempt(attempt)

        if stream:
            result.final_provider_id = provider_id
            result.final_model_id = model_id
            return stream, result

        if not is_retryable_error(attempt.status_code, None, settings_snapshot):
            break

    raise Exception(f"All smart streaming attempts failed. Attempts: {result.attempt_count}")
