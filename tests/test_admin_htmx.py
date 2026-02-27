"""Integration tests for admin console HTMX functionality.

Tests the critical bug fixes:
1. Dashboard auto-refresh returns partial HTML (not full page)
2. Routing config requires authentication (no bypass)
3. HTMX requests work correctly without recursion
"""

import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch
from app.main import app

# Remove global client to avoid uninitialized services
# client = TestClient(app)


# ============================================================================
# Fixtures and Helpers
# ============================================================================

@pytest.fixture
def mock_auth_success():
    """Mock successful authentication."""
    with patch("app.admin.web_routes.check_auth", new_callable=AsyncMock) as mock:
        mock.return_value = True
        yield mock


@pytest.fixture
def mock_auth_failure():
    """Mock failed authentication."""
    with patch("app.admin.web_routes.check_auth", new_callable=AsyncMock) as mock:
        mock.return_value = False
        yield mock


@pytest.fixture
def mock_dashboard_data():
    """Mock dashboard data queries."""
    with patch("app.admin.web_routes.get_summary_metrics", new_callable=AsyncMock) as mock_summary, \
         patch("app.admin.web_routes.get_provider_metrics", new_callable=AsyncMock) as mock_providers, \
         patch("app.admin.web_routes.get_model_metrics", new_callable=AsyncMock) as mock_models, \
         patch("app.admin.web_routes.get_recent_errors", new_callable=AsyncMock) as mock_errors, \
         patch("app.admin.web_routes.get_routing_mode_stats", new_callable=AsyncMock) as mock_routing, \
         patch("app.admin.web_routes.get_smart_routing_stats", new_callable=AsyncMock) as mock_smart, \
         patch("app.admin.web_routes.get_failover_stats", new_callable=AsyncMock) as mock_failover:

        # Set up mock return values
        mock_summary.return_value = {
            "total_calls": 100,
            "success_rate": 95.0,
            "success_count": 95,
            "error_count": 5,
            "avg_latency_ms": 250,
            "p50_latency_ms": 200,
            "p95_latency_ms": 500,
        }
        mock_providers.return_value = [
            {
                "provider_id": "openai",
                "current_health": "healthy",
                "total_calls": 50,
                "success_rate": 98.0,
                "avg_latency_ms": 200,
                "error_count": 1,
                "last_checked_at": 1640000000000,
            }
        ]
        mock_models.return_value = [
            {
                "model_id": "gpt-4",
                "total_calls": 50,
                "success_rate": 98.0,
                "avg_latency_ms": 200,
                "total_prompt_tokens": 1000,
                "total_completion_tokens": 500,
            }
        ]
        mock_errors.return_value = []
        mock_routing.return_value = {
            "smart_count": 50,
            "smart_pct": 50.0,
            "failover_count": 30,
            "failover_pct": 30.0,
            "passthrough_count": 20,
            "passthrough_pct": 20.0,
        }
        mock_smart.return_value = {
            "low_count": 10,
            "low_pct": 20.0,
            "mid_count": 20,
            "mid_pct": 40.0,
            "high_count": 20,
            "high_pct": 40.0,
            "classifier_used_count": 40,
            "classifier_used_pct": 80.0,
        }
        mock_failover.return_value = {
            "multi_attempt_count": 5,
            "multi_attempt_pct": 16.7,
            "avg_attempts": 1.2,
            "max_attempts": 3,
            "top_reasons": [],
        }

        yield {
            "summary": mock_summary,
            "providers": mock_providers,
            "models": mock_models,
            "errors": mock_errors,
            "routing": mock_routing,
            "smart": mock_smart,
            "failover": mock_failover,
        }


# ============================================================================
# Test: Dashboard HTMX Partial Loading (Bug Fix #2)
# ============================================================================

def test_dashboard_initial_load_returns_full_page(test_client, mock_auth_success, mock_dashboard_data):
    """Test that initial dashboard load returns full HTML page."""
    response = test_client.get(
        "/admin",
        cookies={"admin_session": "test-session-cookie"}
    )

    assert response.status_code == 200

    # Should contain full page structure
    assert b"<!DOCTYPE html>" in response.content or b"<html" in response.content
    assert b"<nav" in response.content  # Navigation menu
    assert b"Dashboard" in response.content
    assert b"Total Requests" in response.content


def test_dashboard_htmx_refresh_returns_partial(test_client, mock_auth_success, mock_dashboard_data):
    """Test that HTMX auto-refresh returns partial HTML (not full page).

    This tests the fix for Bug #2: Dashboard auto-refresh recursion.
    HTMX requests should receive only the dashboard content, not the full page
    with navigation, footer, etc.
    """
    response = test_client.get(
        "/admin?window=3600000",
        headers={"HX-Request": "true"},
        cookies={"admin_session": "test-session-cookie"}
    )

    assert response.status_code == 200

    # Should NOT contain full page structure
    assert b"<!DOCTYPE html>" not in response.content
    assert b"<html" not in response.content
    assert b"<nav" not in response.content  # No navigation
    assert b"<footer" not in response.content  # No footer

    # Should contain dashboard content
    assert b"Total Requests" in response.content
    assert b"Provider Health" in response.content
    assert b"metrics-cards" in response.content


def test_dashboard_time_window_selector_htmx(test_client, mock_auth_success, mock_dashboard_data):
    """Test that time window selector triggers partial reload.

    This tests the fix for Bug #3: Time window selector recursion.
    Changing the time window should return partial content, not full page.
    """
    response = test_client.get(
        "/admin?window=86400000",  # 24 hours
        headers={"HX-Request": "true"},
        cookies={"admin_session": "test-session-cookie"}
    )

    assert response.status_code == 200

    # Should be partial HTML
    assert b"<!DOCTYPE html>" not in response.content
    assert b"<nav" not in response.content

    # Should contain dashboard metrics
    assert b"metrics-cards" in response.content


# ============================================================================
# Test: Routing Config Authentication (Bug Fix #1)
# ============================================================================

def test_routing_config_requires_authentication(test_client, mock_auth_failure):
    """Test that routing config redirects when not authenticated.

    This tests the fix for Bug #1: Authentication bypass vulnerability.
    The endpoint should properly await the async auth check and redirect
    unauthenticated users.
    """
    response = test_client.get("/admin/routing", follow_redirects=False)

    assert response.status_code == 303
    assert "/admin/login" in response.headers["location"]


def test_routing_config_allows_authenticated_users(test_client, mock_auth_success):
    """Test that routing config loads for authenticated users."""
    from unittest.mock import MagicMock

    # Mock config_manager with proper config structure
    with patch("app.main.config_manager") as mock_config:
        mock_snapshot = MagicMock()
        mock_snapshot.settings = {
            "routing.mode.global": "smart",
            "routing.smart.classifier_enabled": True,
            "routing.smart.classifier_timeout_ms": 1000,
            "routing.smart.fallback_tier_when_classifier_down": "mid",
            "routing.smart.weights.cost": 0.3,
            "routing.smart.weights.latency": 0.3,
            "routing.smart.weights.error": 0.4,
            "routing.failover.per_attempt_timeout_ms": 30000,
            "routing.failover.max_attempts": 3,
            "routing.failover.retryable_status_codes": [429, 500, 502, 503, 504],
            "routing.failover.non_retryable_status_codes": [400, 401, 403, 404, 422],
        }
        mock_snapshot.providers = {}
        mock_snapshot.logical_models = {}
        mock_snapshot.model_registry = {}
        mock_config.get_snapshot.return_value = mock_snapshot

        response = test_client.get(
            "/admin/routing",
            cookies={"admin_session": "test-session-cookie"}
        )

        assert response.status_code == 200
        assert b"Routing Configuration" in response.content


# ============================================================================
# Test: CSRF Token Generation
# ============================================================================

def test_routing_config_includes_csrf_token(test_client, mock_auth_success):
    """Test that routing config page includes CSRF token in forms."""
    from unittest.mock import MagicMock

    with patch("app.admin.web_routes.generate_csrf_token") as mock_csrf:
        mock_csrf.return_value = "test-csrf-token-12345"

        # Mock config_manager with proper config structure
        with patch("app.main.config_manager") as mock_config:
            mock_snapshot = MagicMock()
            mock_snapshot.settings = {
                "routing.mode.global": "smart",
                "routing.smart.classifier_enabled": True,
                "routing.smart.classifier_timeout_ms": 1000,
                "routing.smart.fallback_tier_when_classifier_down": "mid",
                "routing.smart.weights.cost": 0.3,
                "routing.smart.weights.latency": 0.3,
                "routing.smart.weights.error": 0.4,
                "routing.failover.per_attempt_timeout_ms": 30000,
                "routing.failover.max_attempts": 3,
                "routing.failover.retryable_status_codes": [429, 500, 502, 503, 504],
                "routing.failover.non_retryable_status_codes": [400, 401, 403, 404, 422],
            }
            mock_snapshot.providers = {}
            mock_snapshot.logical_models = {}
            mock_snapshot.model_registry = {}
            mock_config.get_snapshot.return_value = mock_snapshot

            response = test_client.get(
                "/admin/routing",
                cookies={"admin_session": "test-session-cookie"}
            )

            assert response.status_code == 200
            assert b'name="csrf_token"' in response.content
            assert b"test-csrf-token-12345" in response.content


# ============================================================================
# Test: Error Handling
# ============================================================================

def test_dashboard_handles_data_fetch_errors(test_client, mock_auth_success):
    """Test that dashboard handles errors gracefully."""
    with patch("app.admin.web_routes.get_summary_metrics", new_callable=AsyncMock) as mock:
        mock.side_effect = Exception("Database connection failed")

        response = test_client.get(
            "/admin",
            cookies={"admin_session": "test-session-cookie"}
        )

        assert response.status_code == 500
        assert b"Failed to load dashboard" in response.content


def test_unauthenticated_dashboard_redirects(test_client):
    """Test that unauthenticated requests to dashboard redirect to login."""
    with patch("app.admin.web_routes.check_auth", new_callable=AsyncMock) as mock:
        mock.return_value = False

        response = test_client.get("/admin", follow_redirects=False)

        assert response.status_code == 303
        assert "/admin/login" in response.headers["location"]


# ============================================================================
# Test: Multiple Window Sizes
# ============================================================================

@pytest.mark.parametrize("window_ms", [3600000, 21600000, 86400000, 604800000])
def test_dashboard_supports_multiple_time_windows(test_client, window_ms, mock_auth_success, mock_dashboard_data):
    """Test that dashboard works with different time window sizes."""
    response = test_client.get(
        f"/admin?window={window_ms}",
        headers={"HX-Request": "true"},
        cookies={"admin_session": "test-session-cookie"}
    )

    assert response.status_code == 200
    assert b"metrics-cards" in response.content


# ============================================================================
# Test: Session Cookie Validation
# ============================================================================

def test_invalid_session_cookie_redirects(test_client):
    """Test that invalid session cookies are rejected."""
    with patch("app.admin.web_routes.check_auth", new_callable=AsyncMock) as mock:
        mock.return_value = False

        response = test_client.get(
            "/admin",
            cookies={"admin_session": "invalid-cookie"},
            follow_redirects=False
        )

        assert response.status_code == 303
        assert "/admin/login" in response.headers["location"]


def test_missing_session_cookie_redirects(test_client):
    """Test that missing session cookies trigger redirect."""
    with patch("app.admin.web_routes.check_auth", new_callable=AsyncMock) as mock:
        mock.return_value = False

        response = test_client.get("/admin", follow_redirects=False)

        assert response.status_code == 303
        assert "/admin/login" in response.headers["location"]
