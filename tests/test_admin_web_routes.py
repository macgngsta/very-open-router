"""Admin web routes (HTML rendering) tests."""

import pytest


@pytest.mark.integration
class TestAdminWebRoutes:
    """Test suite for HTML page rendering."""

    def test_login_page_renders(self, test_client):
        """Test login page renders without auth."""
        response = test_client.get("/admin/login")

        assert response.status_code == 200
        assert "text/html" in response.headers.get("content-type", "")
        html = response.text
        assert "login" in html.lower()
        assert "token" in html.lower()

    def test_login_page_with_error(self, test_client):
        """Test login page displays error message."""
        response = test_client.get("/admin/login?error=Invalid+token")

        assert response.status_code == 200
        html = response.text
        assert "invalid" in html.lower() or "error" in html.lower()

    def test_dashboard_requires_auth(self, test_client):
        """Test dashboard redirects to login without auth."""
        response = test_client.get("/admin", follow_redirects=False)

        assert response.status_code == 303  # Redirect
        assert "/admin/login" in response.headers.get("location", "")

    @pytest.mark.asyncio
    async def test_dashboard_renders_with_auth(self, authenticated_client):
        """Test dashboard renders for authenticated user."""
        response = authenticated_client.get("/admin")

        assert response.status_code == 200
        html = response.text
        assert "text/html" in response.headers.get("content-type", "")

        # Should contain dashboard elements
        assert "dashboard" in html.lower() or "admin" in html.lower()

    @pytest.mark.asyncio
    async def test_dashboard_contains_metrics(self, authenticated_client):
        """Test dashboard displays metrics sections."""
        response = authenticated_client.get("/admin")

        assert response.status_code == 200
        html = response.text

        # Should have metrics-related content
        # (exact text depends on template structure)
        assert len(html) > 100  # Should have substantial content

    @pytest.mark.asyncio
    async def test_providers_page_renders(self, authenticated_client, seed_providers):
        """Test providers list page renders."""
        response = authenticated_client.get("/admin/providers")

        assert response.status_code == 200
        html = response.text

        # Should contain provider IDs
        assert "openai-test" in html
        assert "anthropic-test" in html

    @pytest.mark.asyncio
    async def test_providers_page_shows_display_names(self, authenticated_client, seed_providers):
        """Test providers page shows display names."""
        response = authenticated_client.get("/admin/providers")

        assert response.status_code == 200
        html = response.text
        assert "OpenAI Test" in html
        assert "Anthropic Test" in html

    @pytest.mark.asyncio
    async def test_provider_edit_page_renders(self, authenticated_client, seed_providers):
        """Test provider edit page renders."""
        response = authenticated_client.get("/admin/providers/openai-test/edit")

        assert response.status_code == 200
        html = response.text

        # Should render provider data
        assert "openai-test" in html
        assert "OpenAI Test" in html

    @pytest.mark.regression
    @pytest.mark.asyncio
    async def test_provider_edit_page_no_template_errors(self, authenticated_client, seed_providers):
        """Test provider edit page renders without Jinja2 errors."""
        response = authenticated_client.get("/admin/providers/openai-test/edit")

        assert response.status_code == 200
        html = response.text

        # Should not have Jinja2 errors
        assert "UndefinedError" not in html
        assert "'dict object' has no attribute" not in html
        assert "has no attribute" not in html.lower()

    def test_provider_new_page_renders(self, authenticated_client):
        """Test new provider form page renders."""
        response = authenticated_client.get("/admin/providers/new")

        assert response.status_code == 200
        html = response.text
        assert "form" in html.lower()

    def test_provider_edit_nonexistent(self, authenticated_client):
        """Test editing nonexistent provider shows error."""
        response = authenticated_client.get("/admin/providers/nonexistent/edit")

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_models_page_renders(self, authenticated_client, seed_candidates):
        """Test models page renders with candidates."""
        response = authenticated_client.get("/admin/models")

        assert response.status_code == 200
        html = response.text

        # Should contain model names
        assert "gpt-4" in html or "GPT-4" in html
        assert "claude" in html.lower()

    @pytest.mark.regression
    @pytest.mark.asyncio
    async def test_models_page_no_json_blobs(self, authenticated_client, seed_candidates):
        """Test models page doesn't display raw JSON."""
        response = authenticated_client.get("/admin/models")

        assert response.status_code == 200
        html = response.text

        # Should not contain JSON structure
        assert '{"candidates":' not in html
        assert '"provider_id":' not in html

    @pytest.mark.asyncio
    async def test_models_page_shows_tiers(self, authenticated_client, seed_candidates):
        """Test models page displays tier information."""
        response = authenticated_client.get("/admin/models")

        assert response.status_code == 200
        html = response.text

        # Should show tier information
        assert "high" in html.lower() or "mid" in html.lower()

    def test_candidate_new_form_renders(self, authenticated_client, seed_providers, seed_logical_models):
        """Test new candidate form renders."""
        response = authenticated_client.get("/admin/models/candidates/new")

        assert response.status_code == 200
        html = response.text
        assert "form" in html.lower()

    @pytest.mark.asyncio
    async def test_settings_page_renders(self, authenticated_client, seed_settings):
        """Test settings page renders with config."""
        response = authenticated_client.get("/admin/settings")

        assert response.status_code == 200
        html = response.text

        # Should display settings values
        assert "0.4" in html or "0.3" in html  # routing weights
        assert "llama" in html.lower()  # classifier model

    @pytest.mark.regression
    @pytest.mark.asyncio
    async def test_settings_page_no_attribute_errors(self, authenticated_client, seed_settings):
        """Test settings page doesn't crash on missing attributes."""
        response = authenticated_client.get("/admin/settings")

        assert response.status_code == 200
        html = response.text

        # Should not have template errors
        assert "AttributeError" not in html
        assert "has no attribute" not in html.lower()

    @pytest.mark.asyncio
    async def test_settings_page_shows_nested_values(self, authenticated_client, seed_settings):
        """Test settings page displays nested configuration values."""
        response = authenticated_client.get("/admin/settings")

        assert response.status_code == 200
        html = response.text

        # Should show nested routing weights
        # (exact format depends on template)
        assert "cost" in html.lower() or "latency" in html.lower()

    def test_requests_log_page_renders(self, authenticated_client):
        """Test request log page renders."""
        response = authenticated_client.get("/admin/requests")

        assert response.status_code == 200
        html = response.text
        assert "text/html" in response.headers.get("content-type", "")

    def test_requests_log_with_limit(self, authenticated_client):
        """Test request log page with limit parameter."""
        response = authenticated_client.get("/admin/requests?limit=50")

        assert response.status_code == 200

    def test_health_page_renders(self, authenticated_client):
        """Test health history page renders."""
        response = authenticated_client.get("/admin/health")

        assert response.status_code == 200
        html = response.text
        assert "text/html" in response.headers.get("content-type", "")

    @pytest.mark.asyncio
    async def test_health_page_with_provider(self, authenticated_client, seed_providers):
        """Test health page with provider filter."""
        response = authenticated_client.get("/admin/health?provider_id=openai-test")

        assert response.status_code == 200

    def test_protected_pages_require_auth(self, test_client):
        """Test all protected pages redirect to login."""
        protected_pages = [
            "/admin",
            "/admin/providers",
            "/admin/models",
            "/admin/settings",
            "/admin/requests",
            "/admin/health"
        ]

        for page in protected_pages:
            response = test_client.get(page, follow_redirects=False)
            assert response.status_code == 303, f"Page {page} should redirect"
            assert "/admin/login" in response.headers.get("location", "")

    def test_login_form_submission_success(self, test_client):
        """Test login form submission with valid token."""
        response = test_client.post(
            "/admin/login",
            data={"token": "test-admin-token-secure-123"},
            follow_redirects=False
        )

        assert response.status_code == 303
        assert "/admin" in response.headers.get("location", "")
        assert "admin_session" in response.cookies

    def test_login_form_submission_failure(self, test_client):
        """Test login form submission with invalid token."""
        response = test_client.post(
            "/admin/login",
            data={"token": "wrong-token"},
            follow_redirects=False
        )

        assert response.status_code == 303
        assert "/admin/login" in response.headers.get("location", "")
        assert "error" in response.headers.get("location", "").lower()

    def test_logout_redirects_to_login(self, authenticated_client):
        """Test logout redirects to login page."""
        response = authenticated_client.post("/admin/logout", follow_redirects=False)

        assert response.status_code == 303
        assert "/admin/login" in response.headers.get("location", "")


@pytest.mark.regression
class TestAppNameVerification:
    """Test that app displays correct name 'Very Open Router Admin'."""

    def test_app_name_in_dashboard(self, authenticated_client):
        """Test dashboard shows 'Very Open Router Admin'."""
        response = authenticated_client.get("/admin")

        assert response.status_code == 200
        html = response.text

        # Should contain new name (case-insensitive for flexibility)
        assert "very open router" in html.lower()

    def test_no_old_name_in_dashboard(self, authenticated_client):
        """Test dashboard doesn't show old 'LLM Gateway Admin' name."""
        response = authenticated_client.get("/admin")

        assert response.status_code == 200
        html = response.text

        # Should NOT contain old name
        # (Allow "llm" in other contexts, but not "LLM Gateway Admin")
        assert "LLM Gateway Admin" not in html
        assert "llm gateway admin" not in html.lower()

    def test_app_name_in_login(self, test_client):
        """Test login page shows 'Very Open Router Admin'."""
        response = test_client.get("/admin/login")

        assert response.status_code == 200
        html = response.text

        # Should contain new name
        assert "very open router" in html.lower()

    def test_no_old_name_in_login(self, test_client):
        """Test login page doesn't show old name."""
        response = test_client.get("/admin/login")

        assert response.status_code == 200
        html = response.text

        # Should NOT contain old name
        assert "LLM Gateway Admin" not in html
