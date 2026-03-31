#!/usr/bin/env python3
"""Latency overhead benchmark for Very Open Router.

Sends identical chat completion requests directly to a provider and through
the router, then reports p50, p95, and average latency for both paths.

Usage:
    python scripts/benchmark_overhead.py \\
        --provider-url https://api.openai.com \\
        --router-url http://localhost:6001 \\
        --model gpt-4o-mini \\
        --api-key $OPENAI_API_KEY
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
RESULTS_FILE = DATA_DIR / "benchmark-results.jsonl"

CHAT_PAYLOAD = {
    "model": "",  # filled at runtime
    "messages": [{"role": "user", "content": "Say hello in exactly three words."}],
    "max_tokens": 20,
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Benchmark latency overhead of Very Open Router"
    )
    parser.add_argument(
        "--provider-url",
        required=True,
        help="Direct provider base URL (e.g. https://api.openai.com)",
    )
    parser.add_argument(
        "--router-url",
        default="http://localhost:6001",
        help="Router base URL (default: http://localhost:6001)",
    )
    parser.add_argument(
        "--model",
        required=True,
        help="Model name (e.g. gpt-4o-mini)",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("OPENAI_API_KEY"),
        help="Provider API key (or set OPENAI_API_KEY env var)",
    )
    parser.add_argument(
        "-n",
        type=int,
        default=20,
        help="Number of requests per path (default: 20)",
    )
    return parser.parse_args()


def percentile(data: list[float], pct: float) -> float:
    """Calculate the given percentile from sorted data."""
    sorted_data = sorted(data)
    idx = (len(sorted_data) - 1) * pct / 100.0
    lower = int(idx)
    upper = lower + 1
    if upper >= len(sorted_data):
        return sorted_data[lower]
    weight = idx - lower
    return sorted_data[lower] * (1 - weight) + sorted_data[upper] * weight


def send_request(
    client: httpx.Client,
    url: str,
    api_key: str,
    model: str,
) -> float:
    """Send one chat completion request and return latency in milliseconds."""
    payload = {**CHAT_PAYLOAD, "model": model}
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    start = time.perf_counter()
    resp = client.post(
        f"{url}/v1/chat/completions",
        json=payload,
        headers=headers,
    )
    elapsed_ms = (time.perf_counter() - start) * 1000.0

    resp.raise_for_status()
    return elapsed_ms


def run_benchmark(
    client: httpx.Client,
    url: str,
    api_key: str,
    model: str,
    n: int,
    label: str,
) -> list[float]:
    """Run N requests and return list of latencies in ms."""
    latencies: list[float] = []
    for i in range(n):
        try:
            ms = send_request(client, url, api_key, model)
            latencies.append(ms)
            sys.stdout.write(f"\r  {label}: {i + 1}/{n}")
            sys.stdout.flush()
        except httpx.ConnectError:
            print(f"\nError: Cannot connect to {url}", file=sys.stderr)
            sys.exit(1)
        except httpx.HTTPStatusError as exc:
            print(
                f"\nError: {label} request {i + 1} failed with status {exc.response.status_code}",
                file=sys.stderr,
            )
            sys.exit(1)
    print()  # newline after progress
    return latencies


def compute_stats(latencies: list[float]) -> dict:
    """Compute p50, p95, and avg from latency list."""
    return {
        "p50_ms": round(percentile(latencies, 50), 1),
        "p95_ms": round(percentile(latencies, 95), 1),
        "avg_ms": round(statistics.mean(latencies), 1),
    }


def print_table(
    direct_stats: dict,
    router_stats: dict,
    n: int,
    model: str,
) -> None:
    """Print a human-readable comparison table."""
    print()
    print("=" * 60)
    print(f"  Benchmark Results — {model} ({n} requests each)")
    print("=" * 60)
    print(f"  {'Metric':<12} {'Direct':>10} {'Router':>10} {'Overhead':>10}")
    print(f"  {'-' * 12} {'-' * 10} {'-' * 10} {'-' * 10}")

    for metric_key, label in [
        ("p50_ms", "p50"),
        ("p95_ms", "p95"),
        ("avg_ms", "avg"),
    ]:
        d = direct_stats[metric_key]
        r = router_stats[metric_key]
        delta = r - d
        sign = "+" if delta >= 0 else ""
        print(f"  {label:<12} {d:>8.1f}ms {r:>8.1f}ms {sign}{delta:>7.1f}ms")

    print("=" * 60)


def append_jsonl(record: dict) -> None:
    """Append a record as one JSONL line."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(RESULTS_FILE, "a") as f:
        f.write(json.dumps(record) + "\n")


def main() -> None:
    args = parse_args()

    if not args.api_key:
        print(
            "Error: API key required. Use --api-key or set OPENAI_API_KEY.",
            file=sys.stderr,
        )
        sys.exit(1)

    with httpx.Client(timeout=60.0) as client:
        print(f"Benchmarking {args.model} with {args.n} requests per path...\n")

        direct_latencies = run_benchmark(
            client, args.provider_url, args.api_key, args.model, args.n, "Direct"
        )
        router_latencies = run_benchmark(
            client, args.router_url, args.api_key, args.model, args.n, "Router"
        )

    direct_stats = compute_stats(direct_latencies)
    router_stats = compute_stats(router_latencies)

    print_table(direct_stats, router_stats, args.n, args.model)

    record = {
        "timestamp": datetime.now(UTC).isoformat(),
        "model": args.model,
        "n": args.n,
        "direct": direct_stats,
        "router": router_stats,
        "overhead": {
            "p50_ms": round(router_stats["p50_ms"] - direct_stats["p50_ms"], 1),
            "p95_ms": round(router_stats["p95_ms"] - direct_stats["p95_ms"], 1),
            "avg_ms": round(router_stats["avg_ms"] - direct_stats["avg_ms"], 1),
        },
    }
    append_jsonl(record)
    print(f"\n  Saved to {RESULTS_FILE}")


if __name__ == "__main__":
    main()
