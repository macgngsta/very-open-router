#!/usr/bin/env python3
"""Chaos test for failover validation.

Finds an existing failover chain with 2+ providers, misconfigures the primary
provider, sends requests through the router, and verifies that failover works
correctly. Restores original config on exit.

Usage:
    python scripts/test_failover_chaos.py --token YOUR_TOKEN
    ROUTER_ADMIN_TOKEN=xxx python scripts/test_failover_chaos.py
"""

from __future__ import annotations

import argparse
import os
import sys
import time

import httpx

NUM_REQUESTS = 5
MAX_P95_LATENCY_S = 5.0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Chaos test for Very Open Router failover"
    )
    parser.add_argument(
        "--url",
        default="http://localhost:6001",
        help="Router base URL (default: http://localhost:6001)",
    )
    parser.add_argument(
        "--token",
        default=os.environ.get("ROUTER_ADMIN_TOKEN"),
        help="Admin token (or set ROUTER_ADMIN_TOKEN env var)",
    )
    return parser.parse_args()


def login(client: httpx.Client, base_url: str, token: str) -> None:
    """Authenticate and store session cookie on the client."""
    try:
        resp = client.post(
            f"{base_url}/admin/api/auth/login",
            json={"token": token},
        )
    except httpx.ConnectError:
        print(f"Error: Router not running at {base_url}", file=sys.stderr)
        sys.exit(1)

    if resp.status_code == 401:
        print(
            "Error: Authentication failed: check ROUTER_ADMIN_TOKEN",
            file=sys.stderr,
        )
        sys.exit(1)

    resp.raise_for_status()


def get_providers(client: httpx.Client, base_url: str) -> list[dict]:
    """Fetch all providers from the admin API."""
    resp = client.get(f"{base_url}/admin/api/providers")
    resp.raise_for_status()
    return resp.json().get("providers", [])


def find_failover_chain(providers: list[dict]) -> list[dict]:
    """Find a group of 2+ enabled providers that share a provider_type (failover chain).

    Returns providers sorted by priority (lowest first = primary).
    """
    enabled = [p for p in providers if p.get("enabled", False)]

    # Group by provider_type
    by_type: dict[str, list[dict]] = {}
    for p in enabled:
        ptype = p.get("provider_type", "")
        by_type.setdefault(ptype, []).append(p)

    # Find any group with 2+ providers
    for _ptype, group in by_type.items():
        if len(group) >= 2:
            return sorted(group, key=lambda p: p.get("priority", 100))

    return []


def get_provider_detail(client: httpx.Client, base_url: str, provider_id: str) -> dict:
    """Fetch full provider detail including api_key field."""
    resp = client.get(f"{base_url}/admin/api/providers/{provider_id}")
    resp.raise_for_status()
    return resp.json()


def update_provider(
    client: httpx.Client,
    base_url: str,
    provider_id: str,
    updates: dict,
) -> None:
    """Update a provider via the admin API."""
    resp = client.put(
        f"{base_url}/admin/api/providers/{provider_id}",
        json=updates,
    )
    resp.raise_for_status()


def send_chat_request(client: httpx.Client, base_url: str) -> tuple[int, float]:
    """Send a chat completion request and return (status_code, latency_seconds)."""
    payload = {
        "model": "gpt-4o-mini",
        "messages": [{"role": "user", "content": "Say hello."}],
        "max_tokens": 10,
    }

    start = time.perf_counter()
    resp = client.post(
        f"{base_url}/v1/chat/completions",
        json=payload,
        headers={"Content-Type": "application/json"},
    )
    elapsed = time.perf_counter() - start

    return resp.status_code, elapsed


def percentile(data: list[float], pct: float) -> float:
    """Calculate the given percentile."""
    sorted_data = sorted(data)
    idx = (len(sorted_data) - 1) * pct / 100.0
    lower = int(idx)
    upper = lower + 1
    if upper >= len(sorted_data):
        return sorted_data[lower]
    weight = idx - lower
    return sorted_data[lower] * (1 - weight) + sorted_data[upper] * weight


def main() -> None:
    args = parse_args()

    if not args.token:
        print(
            "Error: Admin token required. Use --token or set ROUTER_ADMIN_TOKEN.",
            file=sys.stderr,
        )
        sys.exit(1)

    with httpx.Client(timeout=30.0) as client:
        # Step 1: Authenticate
        print("Authenticating with admin API...")
        login(client, args.url, args.token)

        # Step 2: Find failover chain
        print("Fetching providers...")
        providers = get_providers(client, args.url)

        chain = find_failover_chain(providers)
        if len(chain) < 2:
            print(
                "Error: No failover chain found. Need 2+ enabled providers "
                "of the same type.",
                file=sys.stderr,
            )
            sys.exit(1)

        primary = chain[0]
        primary_id = primary.get("provider_id", primary.get("id", ""))
        print(
            f"Found failover chain: {[p.get('provider_id', p.get('id', '')) for p in chain]}"
        )
        print(f"Primary provider: {primary_id}")

        # Step 3: Save original config and misconfigure primary
        original_detail = get_provider_detail(client, args.url, primary_id)
        original_api_key = original_detail.get("api_key")
        original_api_key_env = original_detail.get("api_key_env")

        print(f"Misconfiguring primary provider {primary_id}...")
        update_provider(
            client,
            args.url,
            primary_id,
            {"api_key": "sk-INTENTIONALLY-BROKEN-FOR-CHAOS-TEST", "api_key_env": None},
        )

        statuses: list[int] = []
        latencies: list[float] = []

        try:
            # Step 4: Send requests through the router
            print(f"Sending {NUM_REQUESTS} requests through the router...")
            for i in range(NUM_REQUESTS):
                status, elapsed = send_chat_request(client, args.url)
                statuses.append(status)
                latencies.append(elapsed)
                print(f"  Request {i + 1}/{NUM_REQUESTS}: status={status}, latency={elapsed:.2f}s")

        finally:
            # Step 5: Restore original config (always, even on failure)
            print(f"Restoring original config for {primary_id}...")
            restore_updates: dict = {}
            if original_api_key is not None:
                restore_updates["api_key"] = original_api_key
            if original_api_key_env is not None:
                restore_updates["api_key_env"] = original_api_key_env
            elif "api_key_env" in original_detail:
                # Restore the env var reference even if it was None
                restore_updates["api_key_env"] = original_api_key_env

            if restore_updates:
                update_provider(client, args.url, primary_id, restore_updates)
            print("Original config restored.")

        # Step 6: Evaluate results
        print()
        print("=" * 50)
        print("  Chaos Test Results")
        print("=" * 50)

        success_count = sum(1 for s in statuses if s == 200)
        error_500_count = sum(1 for s in statuses if s >= 500)
        p95_latency = percentile(latencies, 95)

        print(f"  Requests sent:  {NUM_REQUESTS}")
        print(f"  Successes (200):{success_count}")
        print(f"  Server errors:  {error_500_count}")
        print(f"  p95 latency:    {p95_latency:.2f}s")
        print("=" * 50)

        # Assertions
        passed = True

        if success_count != NUM_REQUESTS:
            print(f"FAIL: Expected all {NUM_REQUESTS} requests to return 200, got {success_count}")
            passed = False

        if error_500_count > 0:
            print(f"FAIL: Got {error_500_count} server errors (500+)")
            passed = False

        if p95_latency > MAX_P95_LATENCY_S:
            print(f"FAIL: p95 latency {p95_latency:.2f}s exceeds {MAX_P95_LATENCY_S}s threshold")
            passed = False

        if passed:
            print("PASS: All assertions passed. Failover is working correctly.")
        else:
            sys.exit(1)


if __name__ == "__main__":
    main()
