#!/usr/bin/env python3
"""Provider switch test harness.

Sends a continuous stream of chat completions through the router, switches
the upstream provider mid-run via the admin API, and prints a timeline
showing latency, success/failure, and which provider served each request.

This tests real-world scenarios like:
- Hot-swapping from Bedrock to Ollama (cloud → local)
- Measuring latency differences between providers
- Verifying no requests are dropped during the switch
- Observing config-reload propagation delay

Prerequisites:
    1. Router running:  uvicorn app.main:app --port 5001
    2. API key created: python scripts/create_test_api_key.py
    3. Admin token set:  ROUTER_ADMIN_TOKEN in .env
    4. Bedrock configured with valid AWS creds
    5. Ollama running locally with a model pulled

Usage:
    # Basic: 20 requests, switch at request 10
    python scripts/provider_switch_test.py

    # Custom
    python scripts/provider_switch_test.py \\
        --total 30 --switch-at 15 --delay 0.5 \\
        --router-url http://localhost:5001 \\
        --api-key "your-api-key"

    # Only Bedrock (no switch)
    python scripts/provider_switch_test.py --no-switch --provider bedrock --model anthropic.claude-3-5-haiku-20241022-v1:0

    # Only Ollama (no switch)
    python scripts/provider_switch_test.py --no-switch --provider ollama --model llama3.2:latest
"""

import argparse
import sys
import time

import requests

# ── Defaults ────────────────────────────────────────────────────────────────

ROUTER_URL = "http://localhost:5001"
ADMIN_TOKEN = None  # Read from args or .env

PHASE_A_PROVIDER = "bedrock"
PHASE_A_MODEL = "anthropic.claude-3-5-haiku-20241022-v1:0"

PHASE_B_PROVIDER = "ollama"
PHASE_B_MODEL = "llama3.2:latest"

PROMPT = "Respond with exactly one sentence: what is 2+2?"

# ── Colors ──────────────────────────────────────────────────────────────────

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
DIM = "\033[2m"
BOLD = "\033[1m"
RESET = "\033[0m"

# ── Helpers ─────────────────────────────────────────────────────────────────


def admin_login(router_url: str, admin_token: str) -> requests.Session:
    """Log in to the admin API and return an authenticated session."""
    session = requests.Session()
    resp = session.post(
        f"{router_url}/admin/api/auth/login",
        json={"token": admin_token},
        timeout=5,
    )
    if resp.status_code != 200:
        print(f"{RED}Admin login failed ({resp.status_code}): {resp.text}{RESET}")
        sys.exit(1)
    return session


def switch_passthrough_provider(
    session: requests.Session,
    router_url: str,
    provider_id: str,
):
    """Switch the passthrough provider for the openai_chat ingress."""
    resp = session.put(
        f"{router_url}/admin/api/settings/routing.passthrough.provider_by_ingress",
        json={
            "value": {"openai_chat": provider_id, "anthropic_messages": provider_id},
        },
        timeout=5,
    )
    if resp.status_code != 200:
        print(f"{RED}Failed to switch provider ({resp.status_code}): {resp.text}{RESET}")
    else:
        print(f"\n{BOLD}{YELLOW}──── SWITCHED passthrough → {provider_id} ────{RESET}\n")


def send_chat_request(
    router_url: str,
    api_key: str,
    model: str,
    timeout: float = 30.0,
) -> dict:
    """Send a single chat completion request and return timing info."""
    t0 = time.perf_counter()
    error = None
    status = None
    content = ""
    provider_header = ""

    try:
        resp = requests.post(
            f"{router_url}/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [{"role": "user", "content": PROMPT}],
                "max_tokens": 64,
                "temperature": 0,
            },
            timeout=timeout,
        )
        status = resp.status_code
        if status == 200:
            body = resp.json()
            choices = body.get("choices", [])
            if choices:
                content = choices[0].get("message", {}).get("content", "")[:80]
            provider_header = resp.headers.get("X-Router-Provider", "")
        else:
            try:
                error = resp.json().get("detail", resp.text[:120])
            except Exception:
                error = resp.text[:120]
    except requests.exceptions.Timeout:
        error = "TIMEOUT"
    except requests.exceptions.ConnectionError:
        error = "CONNECTION_ERROR"
    except Exception as e:
        error = str(e)[:120]

    elapsed_ms = (time.perf_counter() - t0) * 1000

    router_headers = {}
    if status is not None and not error:
        for h in (
            "X-Router-Provider",
            "X-Router-Model",
            "X-Router-Routing-Mode",
            "X-Router-Latency-Ms",
            "X-Router-Attempt-Count",
            "X-Router-Request-Id",
        ):
            val = resp.headers.get(h) if resp else None
            if val is not None:
                router_headers[h] = val

    return {
        "status": status,
        "latency_ms": round(elapsed_ms, 1),
        "content": content,
        "error": error,
        "provider_header": provider_header,
        "router_headers": router_headers,
    }


# ── Main ────────────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(description="Provider switch test harness")
    parser.add_argument("--router-url", default=ROUTER_URL, help="Router base URL")
    parser.add_argument("--api-key", default=None, help="API key for bearer auth")
    parser.add_argument("--admin-token", default=None, help="Admin token for config changes")
    parser.add_argument("--total", type=int, default=20, help="Total requests to send")
    parser.add_argument("--switch-at", type=int, default=10, help="Switch after this many requests")
    parser.add_argument("--delay", type=float, default=1.0, help="Seconds between requests")
    parser.add_argument("--no-switch", action="store_true", help="Skip the provider switch")
    parser.add_argument("--provider", default=None, help="Single provider (with --no-switch)")
    parser.add_argument("--model", default=None, help="Single model (with --no-switch)")
    parser.add_argument(
        "--provider-a", default=PHASE_A_PROVIDER, help="Phase A provider (before switch)"
    )
    parser.add_argument("--model-a", default=PHASE_A_MODEL, help="Phase A model")
    parser.add_argument(
        "--provider-b", default=PHASE_B_PROVIDER, help="Phase B provider (after switch)"
    )
    parser.add_argument("--model-b", default=PHASE_B_MODEL, help="Phase B model")

    args = parser.parse_args()

    # Resolve API key
    api_key = args.api_key
    if not api_key:
        try:
            from pathlib import Path

            for line in Path(".env.test").read_text().splitlines():
                if line.startswith("TEST_API_KEY="):
                    api_key = line.split("=", 1)[1].strip()
                    break
        except FileNotFoundError:
            pass
    if not api_key:
        import os

        api_key = os.getenv("TEST_API_KEY")
    if not api_key:
        print(f"{RED}No API key. Use --api-key, TEST_API_KEY env var, or .env.test{RESET}")
        sys.exit(1)

    # Resolve admin token
    admin_token = args.admin_token
    if not admin_token:
        import os

        admin_token = os.getenv("ROUTER_ADMIN_TOKEN")
    if not admin_token and not args.no_switch:
        print(f"{RED}No admin token. Use --admin-token or ROUTER_ADMIN_TOKEN env var{RESET}")
        sys.exit(1)

    # Resolve single-provider mode
    if args.no_switch:
        provider_a = args.provider or args.provider_a
        model_a = args.model or args.model_a
        provider_b = provider_a
        model_b = model_a
    else:
        provider_a = args.provider_a
        model_a = args.model_a
        provider_b = args.provider_b
        model_b = args.model_b

    # ── Pre-flight ──────────────────────────────────────────────────────────

    print(f"{BOLD}{CYAN}{'═' * 72}{RESET}")
    print(f"{BOLD}{CYAN}  Provider Switch Test{RESET}")
    print(f"{BOLD}{CYAN}{'═' * 72}{RESET}")
    print(f"  Router:      {args.router_url}")
    print(f"  Total:       {args.total} requests, {args.delay}s apart")
    if not args.no_switch:
        print(f"  Phase A:     {provider_a} / {model_a}  (requests 1–{args.switch_at})")
        print(
            f"  Phase B:     {provider_b} / {model_b}  (requests {args.switch_at + 1}–{args.total})"
        )
    else:
        print(f"  Provider:    {provider_a} / {model_a}  (no switch)")
    print()

    # Verify router is up
    try:
        r = requests.get(f"{args.router_url}/healthz", timeout=3)
        if r.status_code != 200:
            print(f"{RED}Router health check failed: {r.status_code}{RESET}")
            sys.exit(1)
    except Exception as e:
        print(f"{RED}Cannot reach router at {args.router_url}: {e}{RESET}")
        sys.exit(1)

    # Admin login (for switching)
    admin_session = None
    if not args.no_switch:
        admin_session = admin_login(args.router_url, admin_token)
        # Ensure we start in phase A
        switch_passthrough_provider(admin_session, args.router_url, provider_a)
        time.sleep(0.5)  # Let config reload propagate

    # ── Run ──────────────────────────────────────────────────────────────────

    results = []
    print(f"{'#':>3}  {'Status':>6}  {'Latency':>9}  {'Provider':>10}  {'Model':<40}  Response")
    print(f"{'─' * 3}  {'─' * 6}  {'─' * 9}  {'─' * 10}  {'─' * 40}  {'─' * 30}")

    for i in range(1, args.total + 1):
        # Determine which model/provider to send
        if i <= args.switch_at or args.no_switch:
            current_model = model_a
            current_provider = provider_a
            phase = "A"
        else:
            current_model = model_b
            current_provider = provider_b
            phase = "B"

        # Switch provider at the boundary
        if i == args.switch_at + 1 and not args.no_switch:
            switch_passthrough_provider(admin_session, args.router_url, provider_b)
            time.sleep(0.3)  # Brief pause for config propagation

        # Send request
        result = send_chat_request(args.router_url, api_key, current_model)
        result["request_num"] = i
        result["phase"] = phase
        result["target_provider"] = current_provider
        result["target_model"] = current_model
        results.append(result)

        # Print row
        rh = result["router_headers"]
        routed_provider = rh.get("X-Router-Provider", current_provider)
        routed_model = rh.get("X-Router-Model", current_model)
        attempts = rh.get("X-Router-Attempt-Count", "")

        if result["error"]:
            status_str = f"{RED}{'ERR':>6}{RESET}"
            content_str = f"{RED}{result['error'][:50]}{RESET}"
        else:
            status_str = f"{GREEN}{result['status']:>6}{RESET}"
            content_str = f"{DIM}{result['content'][:50]}{RESET}"

        latency_str = f"{result['latency_ms']:>7.0f}ms"
        attempt_str = f"  [{attempts} try]" if attempts else ""
        print(
            f"{i:>3}  {status_str}  {latency_str}  {routed_provider:>10}  {routed_model:<40}  {content_str}{attempt_str}"
        )

        if i < args.total:
            time.sleep(args.delay)

    # ── Report ──────────────────────────────────────────────────────────────

    print(f"\n{BOLD}{CYAN}{'═' * 72}{RESET}")
    print(f"{BOLD}{CYAN}  Results{RESET}")
    print(f"{BOLD}{CYAN}{'═' * 72}{RESET}")

    for phase_label, phase_key in [("Phase A", "A"), ("Phase B", "B")]:
        phase_results = [r for r in results if r["phase"] == phase_key]
        if not phase_results:
            continue

        successes = [r for r in phase_results if r["error"] is None]
        failures = [r for r in phase_results if r["error"] is not None]
        latencies = [r["latency_ms"] for r in successes]

        provider_name = phase_results[0]["target_provider"]
        model_name = phase_results[0]["target_model"]

        print(f"\n  {BOLD}{phase_label}: {provider_name} / {model_name}{RESET}")
        print(f"    Requests:    {len(phase_results)}")
        print(f"    Successes:   {GREEN}{len(successes)}{RESET}")
        if failures:
            print(f"    Failures:    {RED}{len(failures)}{RESET}")
        else:
            print("    Failures:    0")

        if latencies:
            avg = sum(latencies) / len(latencies)
            mn = min(latencies)
            mx = max(latencies)
            p50 = sorted(latencies)[len(latencies) // 2]
            print(f"    Latency avg: {avg:.0f}ms")
            print(f"    Latency p50: {p50:.0f}ms")
            print(f"    Latency min: {mn:.0f}ms")
            print(f"    Latency max: {mx:.0f}ms")

    # Transition summary
    if not args.no_switch and args.switch_at < args.total:
        boundary = args.switch_at
        before = results[boundary - 1] if boundary > 0 else None
        after = results[boundary] if boundary < len(results) else None

        print(f"\n  {BOLD}Transition (request {boundary} → {boundary + 1}):{RESET}")
        if before:
            b_status = f"{GREEN}OK{RESET}" if not before["error"] else f"{RED}ERR{RESET}"
            print(
                f"    Last A:  {before['target_provider']:>10} | {before['latency_ms']:>7.0f}ms | {b_status}"
            )
        if after:
            a_status = f"{GREEN}OK{RESET}" if not after["error"] else f"{RED}ERR{RESET}"
            print(
                f"    First B: {after['target_provider']:>10} | {after['latency_ms']:>7.0f}ms | {a_status}"
            )

    # Overall
    total_success = sum(1 for r in results if r["error"] is None)
    total_fail = sum(1 for r in results if r["error"] is not None)
    print(f"\n  {BOLD}Overall: {total_success}/{len(results)} succeeded")
    if total_fail:
        print(f"  {RED}{total_fail} failed{RESET}")
    else:
        print(f"  {GREEN}Zero failures{RESET}")
    print()


if __name__ == "__main__":
    main()
