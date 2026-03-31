#!/usr/bin/env python3
"""Daily metrics snapshot for dogfood validation.

Collects health and metrics data from the Very Open Router admin API
and appends a JSONL summary to data/dogfood-metrics.jsonl.

Usage:
    python scripts/dogfood_snapshot.py --token YOUR_TOKEN
    ROUTER_ADMIN_TOKEN=xxx python scripts/dogfood_snapshot.py
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
METRICS_FILE = DATA_DIR / "dogfood-metrics.jsonl"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Collect a metrics snapshot from Very Open Router"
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


def fetch_health(client: httpx.Client, base_url: str) -> dict:
    """Fetch latest provider health status."""
    resp = client.get(f"{base_url}/admin/api/health/latest")
    resp.raise_for_status()
    return resp.json()


def fetch_metrics(client: httpx.Client, base_url: str) -> dict:
    """Fetch metrics summary."""
    resp = client.get(f"{base_url}/admin/api/metrics/summary")
    resp.raise_for_status()
    return resp.json()


def build_snapshot(health_data: dict, metrics_data: dict) -> dict:
    """Build a snapshot record from health and metrics responses."""
    provider_health = health_data.get("health", {})
    provider_distribution = {}
    for provider_id, status in provider_health.items():
        provider_distribution[provider_id] = {
            "status": status.get("status", "unknown") if isinstance(status, dict) else str(status),
        }

    return {
        "timestamp": datetime.now(UTC).isoformat(),
        "request_count": metrics_data.get("total_requests", 0),
        "cache_hit_rate": metrics_data.get("cache_hit_rate", 0.0),
        "error_count": metrics_data.get("error_count", 0),
        "provider_distribution": provider_distribution,
    }


def append_jsonl(record: dict) -> None:
    """Append a record as one JSONL line."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(METRICS_FILE, "a") as f:
        f.write(json.dumps(record) + "\n")


def print_summary(snapshot: dict) -> None:
    """Print a human-readable summary to stdout."""
    print("=" * 50)
    print("  Very Open Router — Dogfood Snapshot")
    print("=" * 50)
    print(f"  Timestamp:     {snapshot['timestamp']}")
    print(f"  Requests:      {snapshot['request_count']}")
    print(f"  Cache Hit Rate:{snapshot['cache_hit_rate']:.1%}")
    print(f"  Errors:        {snapshot['error_count']}")
    print()
    print("  Provider Status:")
    for pid, info in snapshot["provider_distribution"].items():
        print(f"    {pid}: {info['status']}")
    print("=" * 50)
    print(f"  Saved to {METRICS_FILE}")


def main() -> None:
    args = parse_args()

    if not args.token:
        print(
            "Error: Admin token required. Use --token or set ROUTER_ADMIN_TOKEN.",
            file=sys.stderr,
        )
        sys.exit(1)

    with httpx.Client(timeout=10.0) as client:
        login(client, args.url, args.token)

        try:
            health_data = fetch_health(client, args.url)
            metrics_data = fetch_metrics(client, args.url)
        except httpx.ConnectError:
            print(f"Error: Router not running at {args.url}", file=sys.stderr)
            sys.exit(1)
        except httpx.HTTPStatusError as exc:
            print(
                f"Error: API request failed with status {exc.response.status_code}",
                file=sys.stderr,
            )
            sys.exit(1)

        snapshot = build_snapshot(health_data, metrics_data)
        append_jsonl(snapshot)
        print_summary(snapshot)


if __name__ == "__main__":
    main()
