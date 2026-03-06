"""Tests to verify DaisyUI 5 migration is complete and functional.

Checks that:
- All pages render without template errors
- DaisyUI 5 CDN links are present
- Removed DaisyUI 4 class names are absent from rendered HTML
- New DaisyUI 5 patterns are used correctly
- Form generator produces v5-compatible HTML
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

DEPRECATED_V4_CLASSES = [
    "input-bordered",
    "select-bordered",
    "textarea-bordered",
    "form-control",
    "label-text-alt",
    "card-bordered",
    "card-compact",
    "tabs-lifted",
    "tabs-bordered",
    "tabs-boxed",
    "btn-group",
    "file-input-bordered",
    "btm-nav",
]


@pytest.fixture
def mock_auth():
    with patch("app.admin.web_routes.check_auth", new_callable=AsyncMock) as mock:
        mock.return_value = True
        yield mock


@pytest.fixture
def mock_routing_config():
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
        yield mock_config


@pytest.fixture
def mock_dashboard_data():
    with (
        patch("app.admin.web_routes.get_summary_metrics", new_callable=AsyncMock) as mock_summary,
        patch(
            "app.admin.web_routes.get_provider_metrics", new_callable=AsyncMock
        ) as mock_providers,
        patch("app.admin.web_routes.get_model_metrics", new_callable=AsyncMock) as mock_models,
        patch("app.admin.web_routes.get_recent_errors", new_callable=AsyncMock) as mock_errors,
        patch(
            "app.admin.web_routes.get_routing_mode_stats", new_callable=AsyncMock
        ) as mock_routing,
        patch("app.admin.web_routes.get_smart_routing_stats", new_callable=AsyncMock) as mock_smart,
        patch("app.admin.web_routes.get_failover_stats", new_callable=AsyncMock) as mock_failover,
    ):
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
        yield


def _assert_no_v4_classes(html: str, page_name: str):
    """Assert that no deprecated DaisyUI v4 class names remain."""
    for cls in DEPRECATED_V4_CLASSES:
        assert cls not in html, f"Deprecated DaisyUI v4 class '{cls}' found on {page_name}"


def _assert_no_template_errors(html: str, page_name: str):
    """Assert no Jinja2 template errors are in the rendered HTML."""
    error_markers = [
        "UndefinedError",
        "TemplateSyntaxError",
        "TemplateNotFound",
        "has no attribute",
        "is undefined",
        "Traceback (most recent call last)",
    ]
    for marker in error_markers:
        assert marker not in html, f"Template error '{marker}' found on {page_name}"


# ============================================================================
# CDN and Base Template
# ============================================================================


class TestDaisyUI5CDN:
    """Verify correct CDN references."""

    def test_login_page_has_daisyui5_cdn(self, test_client):
        response = test_client.get("/admin/login")
        assert response.status_code == 200
        html = response.text
        assert "daisyui@5" in html
        assert "@tailwindcss/browser@4" in html

    def test_login_page_no_old_cdn(self, test_client):
        response = test_client.get("/admin/login")
        html = response.text
        assert "daisyui@4" not in html
        assert "cdn.tailwindcss.com" not in html
        assert "picocss" not in html

    def test_dashboard_has_daisyui5_cdn(self, test_client, mock_auth, mock_dashboard_data):
        response = test_client.get("/admin", cookies={"admin_session": "test-session"})
        assert response.status_code == 200
        html = response.text
        assert "daisyui@5" in html
        assert "@tailwindcss/browser@4" in html


# ============================================================================
# Navigation (menu-active)
# ============================================================================


class TestNavigation:
    """Verify navbar uses DaisyUI 5 menu-active pattern."""

    def test_dashboard_nav_active(self, test_client, mock_auth, mock_dashboard_data):
        response = test_client.get("/admin", cookies={"admin_session": "test-session"})
        html = response.text
        assert "menu-active" in html
        # Old pattern should be gone: <a ... class="active">
        # menu-active goes on <li>, not <a>
        assert 'class="active"' not in html

    def test_providers_nav_active(self, test_client, mock_auth, seed_providers):
        response = test_client.get("/admin/providers", cookies={"admin_session": "test-session"})
        html = response.text
        assert "menu-active" in html

    def test_routing_nav_active(self, test_client, mock_auth, mock_routing_config):
        response = test_client.get("/admin/routing", cookies={"admin_session": "test-session"})
        html = response.text
        assert "menu-active" in html


# ============================================================================
# Login Page
# ============================================================================


class TestLoginPage:
    """Verify login page renders with v5 components."""

    def test_login_renders(self, test_client):
        response = test_client.get("/admin/login")
        assert response.status_code == 200
        html = response.text
        _assert_no_v4_classes(html, "login")
        _assert_no_template_errors(html, "login")

    def test_login_uses_fieldset(self, test_client):
        response = test_client.get("/admin/login")
        html = response.text
        assert "<fieldset" in html
        assert "fieldset" in html

    def test_login_input_no_bordered(self, test_client):
        response = test_client.get("/admin/login")
        html = response.text
        assert 'class="input w-full"' in html
        assert "input-bordered" not in html

    def test_login_form_submission_still_works(self, test_client):
        response = test_client.post(
            "/admin/login",
            data={"token": "test-admin-token-secure-123"},
            follow_redirects=False,
        )
        assert response.status_code == 303
        assert "/admin" in response.headers.get("location", "")

    def test_login_error_display(self, test_client):
        response = test_client.get("/admin/login?error=Bad+token")
        assert response.status_code == 200
        html = response.text
        assert "alert" in html


# ============================================================================
# Dashboard
# ============================================================================


class TestDashboard:
    """Verify dashboard page renders with v5 components."""

    def test_dashboard_renders_without_v4(self, test_client, mock_auth, mock_dashboard_data):
        response = test_client.get("/admin", cookies={"admin_session": "test-session"})
        assert response.status_code == 200
        html = response.text
        _assert_no_v4_classes(html, "dashboard")
        _assert_no_template_errors(html, "dashboard")

    def test_dashboard_stat_cards_have_background(
        self, test_client, mock_auth, mock_dashboard_data
    ):
        response = test_client.get("/admin", cookies={"admin_session": "test-session"})
        html = response.text
        assert "stat-title" in html
        assert "bg-base-100" in html or "bg-base-200" in html

    def test_dashboard_htmx_partial_no_v4(self, test_client, mock_auth, mock_dashboard_data):
        response = test_client.get(
            "/admin?window=3600000",
            headers={"HX-Request": "true"},
            cookies={"admin_session": "test-session"},
        )
        assert response.status_code == 200
        html = response.text
        _assert_no_v4_classes(html, "dashboard partial")

    def test_dashboard_table_hover(self, test_client, mock_auth, mock_dashboard_data):
        response = test_client.get("/admin", cookies={"admin_session": "test-session"})
        html = response.text
        assert 'class="hover"' not in html


# ============================================================================
# Providers
# ============================================================================


class TestProviders:
    """Verify provider pages render with v5 components."""

    @pytest.mark.asyncio
    async def test_providers_list_no_v4(self, test_client, mock_auth, seed_providers):
        response = test_client.get("/admin/providers", cookies={"admin_session": "test-session"})
        assert response.status_code == 200
        html = response.text
        _assert_no_v4_classes(html, "providers list")
        _assert_no_template_errors(html, "providers list")
        assert "hover:bg-base-300" in html

    def test_provider_new_form_no_v4(self, test_client, mock_auth):
        response = test_client.get(
            "/admin/providers/new",
            cookies={"admin_session": "test-session"},
        )
        assert response.status_code == 200
        html = response.text
        _assert_no_v4_classes(html, "provider new form")
        _assert_no_template_errors(html, "provider new form")
        assert "<fieldset" in html

    @pytest.mark.asyncio
    async def test_provider_edit_form_no_v4(self, test_client, mock_auth, seed_providers):
        response = test_client.get(
            "/admin/providers/openai-test/edit",
            cookies={"admin_session": "test-session"},
        )
        assert response.status_code == 200
        html = response.text
        _assert_no_v4_classes(html, "provider edit form")
        _assert_no_template_errors(html, "provider edit form")

    def test_provider_form_fields_endpoint(self, test_client, mock_auth):
        """Test the HTMX endpoint that returns provider-specific form fields."""
        response = test_client.get(
            "/admin/providers/form-fields?provider_type=openai",
            cookies={"admin_session": "test-session"},
        )
        assert response.status_code == 200
        html = response.text
        _assert_no_v4_classes(html, "openai form fields")

    def test_provider_toggle_still_works(self, authenticated_client, seed_providers):
        response = authenticated_client.post("/admin/api/providers/openai-test/toggle")
        assert response.status_code == 200
        data = response.json()
        assert "enabled" in data


# ============================================================================
# Models / Candidates
# ============================================================================


class TestModels:
    """Verify models pages render with v5 components."""

    @pytest.mark.asyncio
    async def test_models_list_no_v4(self, test_client, mock_auth, seed_candidates):
        response = test_client.get("/admin/models", cookies={"admin_session": "test-session"})
        assert response.status_code == 200
        html = response.text
        _assert_no_v4_classes(html, "models list")
        _assert_no_template_errors(html, "models list")

    def test_candidate_new_form_no_v4(
        self, authenticated_client, seed_providers, seed_logical_models
    ):
        response = authenticated_client.get("/admin/models/candidates/new")
        assert response.status_code == 200
        html = response.text
        _assert_no_v4_classes(html, "candidate new form")
        _assert_no_template_errors(html, "candidate new form")
        assert "<fieldset" in html

    @pytest.mark.asyncio
    async def test_models_table_hover(self, test_client, mock_auth, seed_candidates):
        response = test_client.get("/admin/models", cookies={"admin_session": "test-session"})
        html = response.text
        assert 'class="hover"' not in html


# ============================================================================
# Routing
# ============================================================================


class TestRouting:
    """Verify routing page renders with v5 components."""

    def test_routing_page_no_v4(self, test_client, mock_auth, mock_routing_config):
        response = test_client.get("/admin/routing", cookies={"admin_session": "test-session"})
        assert response.status_code == 200
        html = response.text
        _assert_no_v4_classes(html, "routing")
        _assert_no_template_errors(html, "routing")

    def test_routing_uses_fieldsets(self, test_client, mock_auth, mock_routing_config):
        response = test_client.get("/admin/routing", cookies={"admin_session": "test-session"})
        html = response.text
        assert "<fieldset" in html
        assert "fieldset" in html


# ============================================================================
# Settings
# ============================================================================


class TestSettings:
    """Verify settings page renders with v5 components."""

    @pytest.mark.asyncio
    async def test_settings_page_no_v4(self, test_client, mock_auth, seed_settings):
        response = test_client.get("/admin/settings", cookies={"admin_session": "test-session"})
        assert response.status_code == 200
        html = response.text
        _assert_no_v4_classes(html, "settings")
        _assert_no_template_errors(html, "settings")

    @pytest.mark.asyncio
    async def test_settings_form_functional(self, authenticated_client):
        """Settings can still be saved via API."""
        response = authenticated_client.post(
            "/admin/api/settings",
            json={"health.interval_seconds": "5.0"},
        )
        assert response.status_code == 200


# ============================================================================
# Requests / Logs
# ============================================================================


class TestRequests:
    """Verify request log pages render with v5 components."""

    def test_requests_page_no_v4(self, test_client, mock_auth):
        response = test_client.get("/admin/requests", cookies={"admin_session": "test-session"})
        assert response.status_code == 200
        html = response.text
        _assert_no_v4_classes(html, "requests")
        _assert_no_template_errors(html, "requests")


# ============================================================================
# Health
# ============================================================================


class TestHealth:
    """Verify health page renders with v5 components."""

    def test_health_page_no_v4(self, test_client, mock_auth):
        response = test_client.get("/admin/health", cookies={"admin_session": "test-session"})
        assert response.status_code == 200
        html = response.text
        _assert_no_v4_classes(html, "health")
        _assert_no_template_errors(html, "health")


# ============================================================================
# Maintenance
# ============================================================================


class TestMaintenance:
    """Verify maintenance page renders with v5 components."""

    def test_maintenance_page_no_v4(self, test_client, mock_auth):
        response = test_client.get(
            "/admin/maintenance",
            cookies={"admin_session": "test-session"},
        )
        assert response.status_code == 200
        html = response.text
        _assert_no_v4_classes(html, "maintenance")
        _assert_no_template_errors(html, "maintenance")


# ============================================================================
# Form Generator
# ============================================================================


class TestFormGenerator:
    """Verify form_generator.py produces DaisyUI 5 HTML."""

    def _generate(self):
        from app.admin.form_generator import _generate_field_html
        from app.providers.registry import ConfigField

        field = ConfigField(
            name="api_key",
            label="API Key",
            type="password",
            required=True,
            description="Your API key",
            env_var_name="OPENAI_API_KEY",
        )
        return _generate_field_html(field, {})

    def test_form_generator_uses_fieldset(self):
        html = self._generate()
        assert "<fieldset" in html
        assert "</fieldset>" in html
        assert "form-control" not in html

    def test_form_generator_no_input_bordered(self):
        html = self._generate()
        assert "input-bordered" not in html
        assert "select-bordered" not in html
        assert 'class="input input-sm w-full"' in html

    def test_form_generator_no_label_text_alt(self):
        html = self._generate()
        assert "label-text-alt" not in html
        assert "label-text" not in html

    def test_form_generator_all_field_types(self):
        """Verify different field types generate valid v5 HTML."""
        from app.admin.form_generator import _generate_field_html
        from app.providers.registry import ConfigField

        for ft in ["string", "password", "integer", "url"]:
            field = ConfigField(
                name=f"test_{ft}",
                label=f"Test {ft}",
                type=ft,
                required=False,
                description=f"A {ft} field",
            )
            html = _generate_field_html(field, {})
            _assert_no_v4_classes(html, f"form_generator ({ft})")
            assert "<fieldset" in html

    def test_form_generator_select_field(self):
        """Verify select fields also use v5 patterns."""
        from app.admin.form_generator import _generate_field_html
        from app.providers.registry import ConfigField

        field = ConfigField(
            name="region",
            label="Region",
            type="select",
            required=True,
            options=["us-east-1", "us-west-2", "eu-west-1"],
        )
        html = _generate_field_html(field, {})
        _assert_no_v4_classes(html, "form_generator (select)")
        assert "<fieldset" in html
        assert "select-bordered" not in html


# ============================================================================
# Footer
# ============================================================================


class TestFooter:
    """Verify footer uses v5 horizontal pattern."""

    def test_footer_horizontal(self, test_client, mock_auth, mock_dashboard_data):
        response = test_client.get("/admin", cookies={"admin_session": "test-session"})
        html = response.text
        assert "footer-horizontal" in html


# ============================================================================
# Full Page Render Smoke Tests
# ============================================================================


class TestFullPageRenders:
    """Smoke tests: every admin page renders 200 and has no v4 leftovers."""

    PAGES_NO_DATA = [
        "/admin/login",
    ]

    PAGES_WITH_AUTH = [
        "/admin/requests",
        "/admin/health",
        "/admin/maintenance",
        "/admin/providers/new",
    ]

    def test_unauthenticated_pages(self, test_client):
        for page in self.PAGES_NO_DATA:
            response = test_client.get(page)
            assert response.status_code == 200, f"{page} failed"
            _assert_no_v4_classes(response.text, page)

    def test_authenticated_pages(self, test_client, mock_auth):
        for page in self.PAGES_WITH_AUTH:
            response = test_client.get(page, cookies={"admin_session": "test-session"})
            assert response.status_code == 200, f"{page} failed"
            _assert_no_v4_classes(response.text, page)
            _assert_no_template_errors(response.text, page)

    def test_dashboard_page(self, test_client, mock_auth, mock_dashboard_data):
        response = test_client.get("/admin", cookies={"admin_session": "test-session"})
        assert response.status_code == 200
        _assert_no_v4_classes(response.text, "/admin")
        _assert_no_template_errors(response.text, "/admin")

    def test_routing_page(self, test_client, mock_auth, mock_routing_config):
        response = test_client.get("/admin/routing", cookies={"admin_session": "test-session"})
        assert response.status_code == 200
        _assert_no_v4_classes(response.text, "/admin/routing")
        _assert_no_template_errors(response.text, "/admin/routing")

    @pytest.mark.asyncio
    async def test_providers_page(self, test_client, mock_auth, seed_providers):
        response = test_client.get("/admin/providers", cookies={"admin_session": "test-session"})
        assert response.status_code == 200
        _assert_no_v4_classes(response.text, "/admin/providers")
        _assert_no_template_errors(response.text, "/admin/providers")

    @pytest.mark.asyncio
    async def test_models_page(self, test_client, mock_auth, seed_candidates):
        response = test_client.get("/admin/models", cookies={"admin_session": "test-session"})
        assert response.status_code == 200
        _assert_no_v4_classes(response.text, "/admin/models")
        _assert_no_template_errors(response.text, "/admin/models")

    @pytest.mark.asyncio
    async def test_settings_page(self, test_client, mock_auth, seed_settings):
        response = test_client.get("/admin/settings", cookies={"admin_session": "test-session"})
        assert response.status_code == 200
        _assert_no_v4_classes(response.text, "/admin/settings")
        _assert_no_template_errors(response.text, "/admin/settings")
