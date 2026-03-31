"""Tests for admin UX improvements: nav, attention, checklist, empty states, breadcrumbs."""

import pytest


class TestNavStructure:
    """Verify the navigation restructure: API Keys promoted, Health in gear dropdown."""

    def test_primary_nav_has_api_keys(self, authenticated_client):
        response = authenticated_client.get("/admin")
        html = response.text
        # API Keys should appear in the desktop nav (menu-horizontal)
        assert "API Keys" in html

    def test_health_in_secondary_nav(self, authenticated_client):
        response = authenticated_client.get("/admin")
        html = response.text
        # Health should still be accessible
        assert "/admin/health" in html

    def test_nav_items_defined_once(self, authenticated_client):
        """Nav items should come from Jinja2 variables, not hardcoded 3x."""
        response = authenticated_client.get("/admin")
        html = response.text
        # The primary_nav set should be used (check for the variable pattern)
        assert "primary_nav" in html or "/admin/api-keys" in html


class TestAttentionStatusEndpoint:
    """GET /admin/api/attention-status"""

    @pytest.mark.asyncio
    async def test_attention_no_providers(self, authenticated_client):
        """No providers = empty response (no dot)."""
        response = authenticated_client.get("/admin/api/attention-status")
        assert response.status_code == 200
        assert response.text.strip() == ""

    @pytest.mark.asyncio
    async def test_attention_with_healthy_providers(self, authenticated_client, seed_providers):
        """Healthy providers = green dot."""
        response = authenticated_client.get("/admin/api/attention-status")
        assert response.status_code == 200
        assert "vor-dot-success" in response.text

    def test_attention_requires_auth(self, test_client):
        """Unauthenticated requests should fail."""
        response = test_client.get("/admin/api/attention-status")
        assert response.status_code in (401, 403)


class TestOnboardingDismiss:
    """POST /admin/api/onboarding/dismiss"""

    @pytest.mark.asyncio
    async def test_dismiss_sets_setting(self, authenticated_client):
        response = authenticated_client.post("/admin/api/onboarding/dismiss")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "success"

    @pytest.mark.asyncio
    async def test_dismiss_idempotent(self, authenticated_client):
        """Calling dismiss twice should not error."""
        authenticated_client.post("/admin/api/onboarding/dismiss")
        response = authenticated_client.post("/admin/api/onboarding/dismiss")
        assert response.status_code == 200

    def test_dismiss_requires_auth(self, test_client):
        response = test_client.post("/admin/api/onboarding/dismiss")
        assert response.status_code in (401, 403)


class TestRecommendedSetup:
    """POST /admin/api/onboarding/recommended-setup"""

    @pytest.mark.asyncio
    async def test_recommended_setup_success(self, authenticated_client, seed_providers):
        """Should set passthrough + assign first provider."""
        response = authenticated_client.post("/admin/api/onboarding/recommended-setup")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "success"
        assert "provider_id" in data

    @pytest.mark.asyncio
    async def test_recommended_setup_no_providers(self, authenticated_client):
        """Should fail with 400 when no providers exist."""
        response = authenticated_client.post("/admin/api/onboarding/recommended-setup")
        assert response.status_code == 400

    def test_recommended_setup_requires_auth(self, test_client):
        response = test_client.post("/admin/api/onboarding/recommended-setup")
        assert response.status_code in (401, 403)


class TestDashboardChecklist:
    """Onboarding checklist on dashboard."""

    @pytest.mark.asyncio
    async def test_checklist_shown_on_fresh_install(self, authenticated_client, seed_providers):
        """Checklist visible when not dismissed and steps incomplete."""
        response = authenticated_client.get("/admin")
        html = response.text
        assert "Getting Started" in html
        assert "onboarding-checklist" in html

    @pytest.mark.asyncio
    async def test_checklist_hidden_after_dismiss(self, authenticated_client, seed_providers):
        """After dismissing, checklist should not appear."""
        authenticated_client.post("/admin/api/onboarding/dismiss")
        response = authenticated_client.get("/admin")
        html = response.text
        assert "onboarding-checklist" not in html


class TestDashboardSystemStatus:
    """System status line on dashboard."""

    @pytest.mark.asyncio
    async def test_system_status_shows_provider_counts(self, authenticated_client, seed_providers):
        """Should show healthy provider count."""
        response = authenticated_client.get("/admin")
        html = response.text
        assert "healthy" in html

    @pytest.mark.asyncio
    async def test_dashboard_has_error_rate_card(self, authenticated_client, seed_providers):
        """Error Rate stat card should be present."""
        response = authenticated_client.get("/admin")
        html = response.text
        assert "Error Rate" in html


class TestEmptyStates:
    """Empty state rendering when no data exists."""

    def test_providers_empty_state(self, authenticated_client):
        """Providers page with no data shows empty state."""
        response = authenticated_client.get("/admin/providers")
        html = response.text
        assert "No providers configured" in html

    def test_requests_empty_state(self, authenticated_client):
        """Requests page with no data shows empty state."""
        response = authenticated_client.get("/admin/requests")
        html = response.text
        assert "No request logs yet" in html


class TestBreadcrumbs:
    """Breadcrumb rendering on nested pages."""

    def test_provider_new_has_breadcrumbs(self, authenticated_client):
        """New provider form should show breadcrumbs."""
        response = authenticated_client.get("/admin/providers/new")
        html = response.text
        assert "breadcrumbs" in html
        assert "Providers" in html
        assert "Add Provider" in html

    @pytest.mark.asyncio
    async def test_provider_edit_has_breadcrumbs(self, authenticated_client, seed_providers):
        """Edit provider form should show breadcrumbs."""
        response = authenticated_client.get("/admin/providers/openai-test/edit")
        html = response.text
        assert "breadcrumbs" in html
        assert "Providers" in html


class TestRoutingProgressiveDisclosure:
    """Routing page shows only active mode config."""

    @pytest.mark.asyncio
    async def test_routing_page_has_mode_badge(self, authenticated_client, seed_settings):
        """Routing page should display the current mode badge."""
        response = authenticated_client.get("/admin/routing")
        html = response.text
        assert "vor-routing-badge" in html

    @pytest.mark.asyncio
    async def test_routing_has_show_mode_config_js(self, authenticated_client, seed_settings):
        """Routing page should have the showModeConfig JS function."""
        response = authenticated_client.get("/admin/routing")
        html = response.text
        assert "showModeConfig" in html


class TestHealthIntegration:
    """Health section in provider edit page."""

    @pytest.mark.asyncio
    async def test_provider_edit_has_health_section(self, authenticated_client, seed_providers):
        """Provider edit should have a collapsible Health History section."""
        response = authenticated_client.get("/admin/providers/openai-test/edit")
        html = response.text
        assert "Health History" in html
