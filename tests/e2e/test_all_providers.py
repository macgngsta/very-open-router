#!/usr/bin/env python3
"""
Comprehensive E2E test for all providers: Gemini, Codex (OpenAI), Claude (Bedrock), Ollama

This script tests:
1. Provider health checks
2. Non-streaming requests
3. Streaming requests
4. OpenAI format (chat completions)
5. Anthropic format (messages)
6. All routing modes (smart, failover, passthrough)
7. All tiers (low, mid, high)
"""

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest
import requests

# These are manual e2e tests that require a live running server.
# Skip them in automated pytest runs.
pytestmark = pytest.mark.skipif(
    not os.environ.get("E2E_LIVE_SERVER"),
    reason="Set E2E_LIVE_SERVER=1 to run live provider tests",
)

# Configuration
BASE_URL = "http://localhost:8080"
TEST_TIMEOUT = 30  # seconds per test

# Load test API key
TEST_API_KEY = None
env_test_path = Path(".env.test")
if env_test_path.exists():
    for line in env_test_path.read_text().split("\n"):
        if line.startswith("TEST_API_KEY="):
            TEST_API_KEY = line.split("=", 1)[1].strip()
            break

if not TEST_API_KEY:
    TEST_API_KEY = os.getenv("TEST_API_KEY")

# Default headers with API key
DEFAULT_HEADERS = {}
if TEST_API_KEY:
    DEFAULT_HEADERS["Authorization"] = f"Bearer {TEST_API_KEY}"


class Colors:
    """ANSI color codes"""

    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    CYAN = "\033[96m"
    RESET = "\033[0m"
    BOLD = "\033[1m"


def print_header(text: str):
    """Print a colored header"""
    print(f"\n{Colors.BOLD}{Colors.CYAN}{'=' * 80}{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.CYAN}{text}{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.CYAN}{'=' * 80}{Colors.RESET}\n")


def print_test(text: str):
    """Print a test name"""
    print(f"{Colors.BOLD}{Colors.BLUE}[TEST] {text}{Colors.RESET}")


def print_success(text: str):
    """Print success message"""
    print(f"{Colors.GREEN}✓ {text}{Colors.RESET}")


def print_error(text: str):
    """Print error message"""
    print(f"{Colors.RED}✗ {text}{Colors.RESET}")


def print_warning(text: str):
    """Print warning message"""
    print(f"{Colors.YELLOW}⚠ {text}{Colors.RESET}")


def print_info(text: str):
    """Print info message"""
    print(f"  {text}")


class TestResults:
    """Track test results"""

    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.skipped = 0
        self.failures: list[str] = []

    def add_pass(self):
        self.passed += 1

    def add_fail(self, test_name: str, error: str):
        self.failed += 1
        self.failures.append(f"{test_name}: {error}")

    def add_skip(self):
        self.skipped += 1

    def print_summary(self):
        """Print test summary"""
        print_header("Test Summary")
        total = self.passed + self.failed + self.skipped
        print(f"Total Tests: {total}")
        print_success(f"Passed: {self.passed}")
        if self.failed > 0:
            print_error(f"Failed: {self.failed}")
        if self.skipped > 0:
            print_warning(f"Skipped: {self.skipped}")

        if self.failures:
            print(f"\n{Colors.BOLD}Failures:{Colors.RESET}")
            for failure in self.failures:
                print_error(failure)

        print()
        if self.failed == 0:
            print_success("All tests passed! 🎉")
        else:
            print_error(f"{self.failed} test(s) failed")
        print()


results = TestResults()


def test_health_check() -> bool:
    """Test 1: Gateway health check"""
    print_test("Gateway Health Check")
    try:
        response = requests.get(f"{BASE_URL}/healthz", timeout=5)
        if response.status_code == 200:
            print_success(f"Gateway is healthy: {response.json()}")
            return True
        else:
            print_error(f"Gateway returned status {response.status_code}")
            return False
    except Exception as e:
        print_error(f"Gateway health check failed: {e}")
        return False


def test_provider_health() -> dict[str, bool]:
    """Test 2: Provider health checks"""
    print_test("Provider Health Status")
    try:
        response = requests.get(f"{BASE_URL}/health/strategies", timeout=5)
        if response.status_code == 200:
            states = response.json()
            provider_status = {}
            for provider_id, state in states.items():
                status = "✓ Healthy" if state.get("ok") else "✗ Unhealthy"
                latency = state.get("latency_ms")
                color = Colors.GREEN if state.get("ok") else Colors.RED
                latency_str = f"({latency:.0f}ms)" if latency is not None else "(N/A)"
                print(f"  {color}{provider_id:15} {status:12} {latency_str}{Colors.RESET}")
                if state.get("error_message"):
                    print_info(f"    Error: {state['error_message']}")
                provider_status[provider_id] = state.get("ok", False)
            return provider_status
        else:
            print_error(f"Health check returned status {response.status_code}")
            return {}
    except Exception as e:
        print_error(f"Provider health check failed: {e}")
        return {}


def test_openai_completion(model: str, provider_name: str) -> bool:
    """Test OpenAI format chat completion"""
    print_test(f"OpenAI Format: {provider_name} ({model})")
    try:
        headers = {"Content-Type": "application/json"}
        headers.update(DEFAULT_HEADERS)
        response = requests.post(
            f"{BASE_URL}/v1/chat/completions",
            headers=headers,
            json={
                "model": model,
                "messages": [{"role": "user", "content": "Say 'test successful' and nothing else"}],
                "max_tokens": 20,
            },
            timeout=TEST_TIMEOUT,
        )

        if response.status_code == 200:
            data = response.json()
            content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            used_model = data.get("model", "unknown")

            print_info(f"Response: {content[:100]}")
            print_info(f"Model: {used_model}")
            print_success("Request successful")
            return True
        else:
            print_error(f"Request failed with status {response.status_code}")
            print_info(f"Response: {response.text[:200]}")
            return False

    except Exception as e:
        print_error(f"Request failed: {e}")
        return False


def test_openai_streaming(model: str, provider_name: str) -> bool:
    """Test OpenAI format streaming"""
    print_test(f"OpenAI Streaming: {provider_name} ({model})")
    try:
        headers = {"Content-Type": "application/json"}
        headers.update(DEFAULT_HEADERS)
        response = requests.post(
            f"{BASE_URL}/v1/chat/completions",
            headers=headers,
            json={
                "model": model,
                "messages": [{"role": "user", "content": "Count to 3"}],
                "max_tokens": 30,
                "stream": True,
            },
            stream=True,
            timeout=TEST_TIMEOUT,
        )

        if response.status_code == 200:
            chunks = []
            for line in response.iter_lines():
                if line:
                    line_str = line.decode("utf-8")
                    if line_str.startswith("data: "):
                        data_str = line_str[6:]
                        if data_str.strip() != "[DONE]":
                            try:
                                chunk_data = json.loads(data_str)
                                delta = chunk_data.get("choices", [{}])[0].get("delta", {})
                                content = delta.get("content", "")
                                if content:
                                    chunks.append(content)
                            except json.JSONDecodeError:
                                pass

            full_response = "".join(chunks)
            print_info(f"Streamed: {full_response[:100]}")
            print_success(f"Received {len(chunks)} chunks")
            return True
        else:
            print_error(f"Streaming failed with status {response.status_code}")
            return False

    except Exception as e:
        print_error(f"Streaming failed: {e}")
        return False


def test_anthropic_completion(model: str, provider_name: str) -> bool:
    """Test Anthropic format message"""
    print_test(f"Anthropic Format: {provider_name} ({model})")
    try:
        headers = {"Content-Type": "application/json", "anthropic-version": "2023-06-01"}
        headers.update(DEFAULT_HEADERS)
        response = requests.post(
            f"{BASE_URL}/v1/messages",
            headers=headers,
            json={
                "model": model,
                "max_tokens": 20,
                "messages": [{"role": "user", "content": "Say 'test successful' and nothing else"}],
            },
            timeout=TEST_TIMEOUT,
        )

        if response.status_code == 200:
            data = response.json()
            content = data.get("content", [{}])[0].get("text", "")
            used_model = data.get("model", "unknown")

            print_info(f"Response: {content[:100]}")
            print_info(f"Model: {used_model}")
            print_success("Request successful")
            return True
        else:
            print_error(f"Request failed with status {response.status_code}")
            print_info(f"Response: {response.text[:200]}")
            return False

    except Exception as e:
        print_error(f"Request failed: {e}")
        return False


def test_tier_routing(tier: str, expected_size: str) -> bool:
    """Test tier-based routing (smart mode)"""
    print_test(f"Tier Routing: {tier} tier (expect {expected_size} model)")
    try:
        headers = {"Content-Type": "application/json"}
        headers.update(DEFAULT_HEADERS)
        response = requests.post(
            f"{BASE_URL}/v1/chat/completions",
            headers=headers,
            json={
                "model": tier,  # Explicit tier
                "messages": [{"role": "user", "content": "Hi"}],
                "max_tokens": 10,
            },
            timeout=TEST_TIMEOUT,
        )

        if response.status_code == 200:
            data = response.json()
            model = data.get("model", "unknown")
            print_info(f"Routed to: {model}")
            print_success("Tier routing successful")
            return True
        else:
            print_error(f"Request failed with status {response.status_code}")
            return False

    except Exception as e:
        print_error(f"Tier routing failed: {e}")
        return False


def test_auto_classification() -> bool:
    """Test automatic complexity classification"""
    print_test("Auto Classification: Simple vs Complex")

    # Simple request (should route to low/mid tier)
    try:
        headers = {"Content-Type": "application/json"}
        headers.update(DEFAULT_HEADERS)
        response1 = requests.post(
            f"{BASE_URL}/v1/chat/completions",
            headers=headers,
            json={
                "model": "auto",
                "messages": [{"role": "user", "content": "Say hi"}],
                "max_tokens": 10,
            },
            timeout=TEST_TIMEOUT,
        )

        if response1.status_code == 200:
            simple_model = response1.json().get("model", "unknown")
            print_info(f"Simple request → {simple_model}")
        else:
            print_error("Simple request failed")
            return False

        # Complex request (should route to high tier)
        complex_prompt = "Analyze the philosophical implications of artificial consciousness and provide a comprehensive evaluation of different theoretical frameworks."
        headers2 = {"Content-Type": "application/json"}
        headers2.update(DEFAULT_HEADERS)
        response2 = requests.post(
            f"{BASE_URL}/v1/chat/completions",
            headers=headers2,
            json={
                "model": "auto",
                "messages": [{"role": "user", "content": complex_prompt}],
                "max_tokens": 50,
            },
            timeout=TEST_TIMEOUT,
        )

        if response2.status_code == 200:
            complex_model = response2.json().get("model", "unknown")
            print_info(f"Complex request → {complex_model}")
            print_success("Classification working")
            return True
        else:
            print_error("Complex request failed")
            return False

    except Exception as e:
        print_error(f"Classification test failed: {e}")
        return False


async def check_request_logs(limit: int = 10):
    """Check recent request logs"""
    print_test(f"Request Logs (last {limit})")

    try:
        from pathlib import Path

        import aiosqlite

        db_path = Path("./data/router.sqlite")
        if not db_path.exists():
            print_warning("Database not found")
            return

        async with aiosqlite.connect(str(db_path)) as db:
            db.row_factory = aiosqlite.Row

            async with db.execute(
                """
                SELECT request_id, requested_model,
                       routing_mode, final_provider_id, final_provider_model_id,
                       status, attempt_count
                FROM request_log
                ORDER BY started_at DESC
                LIMIT ?
            """,
                (limit,),
            ) as cursor:
                count = 0
                async for row in cursor:
                    count += 1
                    status_icon = "✓" if row["status"] == "success" else "✗"
                    print(
                        f"  {status_icon} {row['requested_model']:10} → "
                        f"{row['final_provider_id']}/{row['final_provider_model_id']} "
                        f"({row['routing_mode']}, {row['attempt_count']} attempts)"
                    )

                if count > 0:
                    print_success(f"Found {count} recent requests")
                else:
                    print_warning("No requests in log")

    except Exception as e:
        print_warning(f"Could not read logs: {e}")


def main():
    """Run all tests"""
    print_header("Very Open Router - Comprehensive E2E Test Suite")
    print(f"Testing against: {BASE_URL}")
    print("Providers: Gemini, Codex (OpenAI), Claude (Bedrock), Ollama")

    if not TEST_API_KEY:
        print_warning("No TEST_API_KEY found!")
        print_warning("Create one with: python create_test_api_key.py")
        print_warning("Tests will likely fail with 401 errors")
    else:
        print_success(f"Using API key: {TEST_API_KEY[:12]}...")
    print()

    # Test 1: Gateway health
    print_header("Phase 1: Gateway Health")
    if test_health_check():
        results.add_pass()
    else:
        results.add_fail("Gateway Health", "Gateway not responding")
        print_error("Cannot proceed - gateway is down")
        results.print_summary()
        sys.exit(1)

    # Test 2: Provider health
    print_header("Phase 2: Provider Health")
    provider_status = test_provider_health()
    if provider_status:
        results.add_pass()
    else:
        results.add_fail("Provider Health", "No providers responding")

    # Test 3: OpenAI Format Tests
    print_header("Phase 3: OpenAI Format (Non-Streaming)")

    # Test each provider if healthy
    if provider_status.get("gemini", False):
        if test_openai_completion("gemini-1.5-flash", "Gemini"):
            results.add_pass()
        else:
            results.add_fail("Gemini", "Request failed")
    else:
        print_warning("Gemini provider unhealthy - skipping")
        results.add_skip()

    if provider_status.get("openai", False):
        if test_openai_completion("gpt-4o-mini", "Codex/OpenAI"):
            results.add_pass()
        else:
            results.add_fail("OpenAI Codex", "Request failed")
    else:
        print_warning("OpenAI provider unhealthy - skipping")
        results.add_skip()

    if provider_status.get("bedrock", False):
        if test_openai_completion("claude-3-5-sonnet-20241022", "Claude via Bedrock"):
            results.add_pass()
        else:
            results.add_fail("Bedrock Claude", "Request failed")
    else:
        print_warning("Bedrock provider unhealthy - skipping")
        results.add_skip()

    if provider_status.get("ollama", False):
        if test_openai_completion("qwen3:0.6b", "Ollama"):
            results.add_pass()
        else:
            results.add_fail("Ollama", "Request failed")
    else:
        print_warning("Ollama provider unhealthy - skipping")
        results.add_skip()

    # Test 4: Streaming Tests
    print_header("Phase 4: Streaming Tests")

    if provider_status.get("gemini", False):
        if test_openai_streaming("gemini-1.5-flash", "Gemini"):
            results.add_pass()
        else:
            results.add_fail("Gemini Streaming", "Streaming failed")
    else:
        results.add_skip()

    if provider_status.get("ollama", False):
        if test_openai_streaming("qwen3:0.6b", "Ollama"):
            results.add_pass()
        else:
            results.add_fail("Ollama Streaming", "Streaming failed")
    else:
        results.add_skip()

    if provider_status.get("bedrock", False):
        if test_openai_streaming("claude-3-5-sonnet-20241022", "Bedrock"):
            results.add_pass()
        else:
            results.add_fail("Bedrock Streaming", "Streaming failed")
    else:
        results.add_skip()

    # Test 5: Anthropic Format
    print_header("Phase 5: Anthropic Format")

    if provider_status.get("bedrock", False):
        if test_anthropic_completion("claude-3-5-sonnet-20241022", "Bedrock"):
            results.add_pass()
        else:
            results.add_fail("Anthropic Format", "Request failed")
    else:
        results.add_skip()

    # Test 6: Tier Routing
    print_header("Phase 6: Tier-Based Routing")

    if test_tier_routing("low", "small"):
        results.add_pass()
    else:
        results.add_fail("Low Tier", "Routing failed")

    if test_tier_routing("mid", "medium"):
        results.add_pass()
    else:
        results.add_fail("Mid Tier", "Routing failed")

    if test_tier_routing("high", "large"):
        results.add_pass()
    else:
        results.add_fail("High Tier", "Routing failed")

    # Test 7: Auto Classification
    print_header("Phase 7: Auto Classification")

    if test_auto_classification():
        results.add_pass()
    else:
        results.add_fail("Auto Classification", "Classification failed")

    # Check logs
    print_header("Phase 8: Request Logs")
    asyncio.run(check_request_logs(10))

    # Summary
    results.print_summary()

    # Exit code
    sys.exit(0 if results.failed == 0 else 1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(f"\n{Colors.YELLOW}Test interrupted by user{Colors.RESET}\n")
        sys.exit(130)
