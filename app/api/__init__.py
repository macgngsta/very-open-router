"""API routes for LLM Gateway."""

from typing import Optional


def routing_headers(metadata: Optional[dict]) -> dict:
    """Convert routing metadata to X-Router-* response headers."""
    if not metadata:
        return {}
    headers = {}
    mapping = {
        "request_id": "X-Router-Request-Id",
        "routing_mode": "X-Router-Routing-Mode",
        "provider_id": "X-Router-Provider",
        "model_id": "X-Router-Model",
        "attempt_count": "X-Router-Attempt-Count",
        "latency_ms": "X-Router-Latency-Ms",
        "logical_model": "X-Router-Logical-Model",
        "cache_hit": "X-Router-Cache-Hit",
        "cache_age_ms": "X-Router-Cache-Age-Ms",
    }
    for key, header in mapping.items():
        val = metadata.get(key)
        if val is not None:
            headers[header] = str(val)
    return headers
