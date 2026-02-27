"""Metrics and analytics API tests for admin console."""

import pytest


@pytest.mark.metrics
class TestMetricsAPI:
    """Test suite for metrics endpoints."""

    def test_summary_metrics_default_window(self, authenticated_client):
        """Test summary metrics with default 1h window."""
        response = authenticated_client.get("/admin/api/metrics/summary")

        assert response.status_code == 200
        data = response.json()

        # Verify expected metric fields
        assert "total_calls" in data
        assert "success_rate" in data
        assert "avg_latency_ms" in data

        # Values should be numeric
        assert isinstance(data["total_calls"], (int, float))
        assert isinstance(data["success_rate"], (int, float))

    def test_summary_metrics_custom_window(self, authenticated_client):
        """Test summary metrics with custom time window."""
        response = authenticated_client.get("/admin/api/metrics/summary?window=24h")

        assert response.status_code == 200
        data = response.json()
        assert "total_calls" in data

    def test_summary_metrics_short_window(self, authenticated_client):
        """Test summary metrics with short time window."""
        response = authenticated_client.get("/admin/api/metrics/summary?window=5m")

        assert response.status_code == 200

    def test_summary_metrics_long_window(self, authenticated_client):
        """Test summary metrics with long time window."""
        response = authenticated_client.get("/admin/api/metrics/summary?window=7d")

        assert response.status_code == 200

    def test_summary_metrics_invalid_window(self, authenticated_client):
        """Test summary metrics with invalid time window format."""
        response = authenticated_client.get("/admin/api/metrics/summary?window=invalid")

        assert response.status_code == 400
        assert "detail" in response.json()

    def test_summary_metrics_invalid_window_no_unit(self, authenticated_client):
        """Test summary metrics with window missing unit."""
        response = authenticated_client.get("/admin/api/metrics/summary?window=24")

        assert response.status_code == 400

    def test_provider_metrics(self, authenticated_client):
        """Test per-provider metrics."""
        response = authenticated_client.get("/admin/api/metrics/providers?window=1h")

        assert response.status_code == 200
        data = response.json()
        assert "providers" in data
        assert isinstance(data["providers"], list)

    def test_provider_metrics_custom_window(self, authenticated_client):
        """Test provider metrics with custom window."""
        response = authenticated_client.get("/admin/api/metrics/providers?window=24h")

        assert response.status_code == 200
        data = response.json()
        assert "providers" in data

    @pytest.mark.asyncio
    async def test_provider_metrics_with_seeded_providers(
        self, authenticated_client, seed_providers
    ):
        """Test provider metrics returns data for seeded providers."""
        response = authenticated_client.get("/admin/api/metrics/providers?window=1h")

        assert response.status_code == 200
        data = response.json()

        # May be empty if no requests have been logged
        assert isinstance(data["providers"], list)

    def test_model_metrics(self, authenticated_client):
        """Test per-model metrics."""
        response = authenticated_client.get("/admin/api/metrics/models?window=1h")

        assert response.status_code == 200
        data = response.json()
        assert "models" in data
        assert isinstance(data["models"], list)

    def test_model_metrics_custom_window(self, authenticated_client):
        """Test model metrics with custom window."""
        response = authenticated_client.get("/admin/api/metrics/models?window=24h")

        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_model_metrics_with_seeded_models(self, authenticated_client, seed_candidates):
        """Test model metrics with seeded model candidates."""
        response = authenticated_client.get("/admin/api/metrics/models?window=1h")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data["models"], list)

    def test_recent_errors(self, authenticated_client):
        """Test recent errors endpoint."""
        response = authenticated_client.get("/admin/api/metrics/errors?window=1h&limit=50")

        assert response.status_code == 200
        data = response.json()
        assert "errors" in data
        assert isinstance(data["errors"], list)

    def test_recent_errors_custom_limit(self, authenticated_client):
        """Test recent errors with custom limit."""
        response = authenticated_client.get("/admin/api/metrics/errors?window=1h&limit=10")

        assert response.status_code == 200
        data = response.json()
        assert len(data["errors"]) <= 10

    def test_recent_errors_large_limit(self, authenticated_client):
        """Test recent errors with large limit."""
        response = authenticated_client.get("/admin/api/metrics/errors?window=24h&limit=500")

        assert response.status_code == 200

    def test_recent_errors_no_limit(self, authenticated_client):
        """Test recent errors with default limit."""
        response = authenticated_client.get("/admin/api/metrics/errors?window=1h")

        assert response.status_code == 200
        data = response.json()
        assert len(data["errors"]) <= 50  # Default limit

    def test_health_latest(self, authenticated_client):
        """Test getting latest health status."""
        response = authenticated_client.get("/admin/api/health/latest")

        assert response.status_code == 200
        data = response.json()
        assert "health" in data
        assert isinstance(data["health"], dict)

    @pytest.mark.asyncio
    async def test_health_latest_with_providers(self, authenticated_client, seed_providers):
        """Test health status with seeded providers."""
        response = authenticated_client.get("/admin/api/health/latest")

        assert response.status_code == 200
        data = response.json()

        # May be empty if no health checks have run
        assert isinstance(data["health"], dict)

    def test_requests_log(self, authenticated_client):
        """Test request log endpoint."""
        response = authenticated_client.get("/admin/api/requests")

        assert response.status_code == 200
        data = response.json()
        assert "requests" in data
        assert isinstance(data["requests"], list)

    def test_requests_log_with_limit(self, authenticated_client):
        """Test request log with custom limit."""
        response = authenticated_client.get("/admin/api/requests?limit=10")

        assert response.status_code == 200
        data = response.json()
        assert len(data["requests"]) <= 10

    def test_requests_log_with_status_filter(self, authenticated_client):
        """Test request log with status filter."""
        response = authenticated_client.get("/admin/api/requests?status=success")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data["requests"], list)

    def test_requests_log_with_provider_filter(self, authenticated_client):
        """Test request log with provider filter."""
        response = authenticated_client.get("/admin/api/requests?provider_id=openai-test")

        assert response.status_code == 200

    def test_requests_log_with_combined_filters(self, authenticated_client):
        """Test request log with multiple filters."""
        response = authenticated_client.get(
            "/admin/api/requests?status=error&provider_id=openai-test&limit=20"
        )

        assert response.status_code == 200
        data = response.json()
        assert len(data["requests"]) <= 20

    def test_request_detail_nonexistent(self, authenticated_client):
        """Test getting details for nonexistent request."""
        response = authenticated_client.get("/admin/api/requests/nonexistent-id")

        assert response.status_code == 404

    def test_metrics_require_authentication(self, test_client):
        """Test that all metrics endpoints require authentication."""
        endpoints = [
            "/admin/api/metrics/summary",
            "/admin/api/metrics/providers",
            "/admin/api/metrics/models",
            "/admin/api/metrics/errors",
            "/admin/api/health/latest",
            "/admin/api/requests",
        ]

        for endpoint in endpoints:
            response = test_client.get(endpoint)
            assert response.status_code == 401, f"Endpoint {endpoint} should require auth"
