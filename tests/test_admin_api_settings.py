"""Settings management API tests for admin console."""

import pytest


@pytest.mark.settings
class TestSettingsAPI:
    """Test suite for settings management."""

    @pytest.mark.asyncio
    async def test_get_all_settings(self, authenticated_client, seed_settings):
        """Test fetching all settings."""
        response = authenticated_client.get("/admin/api/settings")

        assert response.status_code == 200
        data = response.json()
        assert "settings" in data
        assert "routing.weights" in data["settings"]
        assert "health.interval_seconds" in data["settings"]
        assert "classifier.enabled" in data["settings"]

    @pytest.mark.asyncio
    async def test_update_single_setting(self, authenticated_client, seed_settings):
        """Test updating single setting."""
        update_data = {
            "value": 2.0,
            "description": "Updated interval"
        }

        response = authenticated_client.put(
            "/admin/api/settings/health.interval_seconds",
            json=update_data
        )

        assert response.status_code == 200
        data = response.json()
        assert data["key"] == "health.interval_seconds"
        assert data["value"] == 2.0

    @pytest.mark.asyncio
    async def test_update_boolean_setting(self, authenticated_client, seed_settings):
        """Test updating boolean setting."""
        update_data = {
            "value": False
        }

        response = authenticated_client.put(
            "/admin/api/settings/classifier.enabled",
            json=update_data
        )

        assert response.status_code == 200
        data = response.json()
        assert data["value"] is False

    @pytest.mark.asyncio
    async def test_update_string_setting(self, authenticated_client, seed_settings):
        """Test updating string setting."""
        update_data = {
            "value": "llama3.2:7b"
        }

        response = authenticated_client.put(
            "/admin/api/settings/classifier.ollama_model",
            json=update_data
        )

        assert response.status_code == 200
        data = response.json()
        assert data["value"] == "llama3.2:7b"

    @pytest.mark.asyncio
    async def test_bulk_update_settings(self, authenticated_client, seed_settings):
        """Test bulk settings update via form submission."""
        form_data = {
            "health.interval_seconds": "1.5",
            "health.timeout_ms": "800",
            "classifier.enabled": "true"
        }

        response = authenticated_client.post(
            "/admin/api/settings",
            json=form_data
        )

        assert response.status_code == 200
        data = response.json()
        assert "updated" in data
        assert len(data["updated"]) == 3

        # Verify each setting was updated
        for update in data["updated"]:
            assert update["updated"] is True

    @pytest.mark.regression
    @pytest.mark.asyncio
    async def test_nested_settings_update(self, authenticated_client, seed_settings):
        """Test updating nested settings like routing.weights.cost."""
        form_data = {
            "routing.weights.cost": "0.5",
            "routing.weights.latency": "0.25",
            "routing.weights.error_rate": "0.15",
            "routing.weights.health": "0.1"
        }

        response = authenticated_client.post(
            "/admin/api/settings",
            json=form_data
        )

        assert response.status_code == 200

        # Verify the nested structure is preserved
        get_response = authenticated_client.get("/admin/api/settings")
        settings = get_response.json()["settings"]

        # The routing.weights should be a dict with nested values
        weights_setting = settings["routing.weights"]
        assert "value" in weights_setting
        weights = weights_setting["value"]

        assert weights["cost"] == 0.5
        assert weights["latency"] == 0.25
        assert weights["error_rate"] == 0.15
        assert weights["health"] == 0.1

    @pytest.mark.asyncio
    async def test_settings_type_conversion(self, authenticated_client, seed_settings):
        """Test automatic type conversion in bulk updates."""
        form_data = {
            "classifier.enabled": "true",  # String to bool
            "health.interval_seconds": "2.5",  # String to float
            "classifier.ollama_model": "llama3.2:3b"  # String stays string
        }

        response = authenticated_client.post(
            "/admin/api/settings",
            json=form_data
        )

        assert response.status_code == 200

        # Verify types
        get_response = authenticated_client.get("/admin/api/settings")
        settings = get_response.json()["settings"]

        # Check boolean conversion
        classifier_enabled = settings["classifier.enabled"]["value"]
        assert classifier_enabled is True
        assert isinstance(classifier_enabled, bool)

        # Check float conversion
        interval = settings["health.interval_seconds"]["value"]
        assert isinstance(interval, float)
        assert interval == 2.5

        # Check string stays string
        model = settings["classifier.ollama_model"]["value"]
        assert isinstance(model, str)
        assert model == "llama3.2:3b"

    @pytest.mark.asyncio
    async def test_settings_type_conversion_false(self, authenticated_client, seed_settings):
        """Test boolean false conversion."""
        form_data = {
            "classifier.enabled": "false"
        }

        response = authenticated_client.post(
            "/admin/api/settings",
            json=form_data
        )

        assert response.status_code == 200

        get_response = authenticated_client.get("/admin/api/settings")
        settings = get_response.json()["settings"]
        assert settings["classifier.enabled"]["value"] is False

    @pytest.mark.asyncio
    async def test_settings_type_conversion_on(self, authenticated_client, seed_settings):
        """Test 'on' checkbox value conversion to True."""
        form_data = {
            "classifier.enabled": "on"
        }

        response = authenticated_client.post(
            "/admin/api/settings",
            json=form_data
        )

        assert response.status_code == 200

        get_response = authenticated_client.get("/admin/api/settings")
        settings = get_response.json()["settings"]
        assert settings["classifier.enabled"]["value"] is True

    @pytest.mark.asyncio
    async def test_update_nonexistent_setting(self, authenticated_client):
        """Test updating setting that doesn't exist creates it."""
        update_data = {
            "value": "test_value"
        }

        response = authenticated_client.put(
            "/admin/api/settings/new.setting.key",
            json=update_data
        )

        assert response.status_code == 200

        # Verify it was created
        get_response = authenticated_client.get("/admin/api/settings")
        settings = get_response.json()["settings"]
        assert "new.setting.key" in settings

    @pytest.mark.asyncio
    async def test_bulk_update_partial_nested(self, authenticated_client, seed_settings):
        """Test bulk update of partial nested settings."""
        # Update only some nested keys
        form_data = {
            "routing.weights.cost": "0.6"
        }

        response = authenticated_client.post(
            "/admin/api/settings",
            json=form_data
        )

        assert response.status_code == 200

        # Verify other nested keys remain unchanged
        get_response = authenticated_client.get("/admin/api/settings")
        settings = get_response.json()["settings"]
        weights = settings["routing.weights"]["value"]

        assert weights["cost"] == 0.6
        assert weights["latency"] == 0.3  # Unchanged from seed
        assert weights["error_rate"] == 0.2  # Unchanged
        assert weights["health"] == 0.1  # Unchanged

    @pytest.mark.asyncio
    async def test_settings_with_description(self, authenticated_client):
        """Test updating setting with description."""
        update_data = {
            "value": 3.0,
            "description": "Test description for health interval"
        }

        response = authenticated_client.put(
            "/admin/api/settings/health.interval_seconds",
            json=update_data
        )

        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_bulk_update_empty(self, authenticated_client, seed_settings):
        """Test bulk update with empty dict."""
        form_data = {}

        response = authenticated_client.post(
            "/admin/api/settings",
            json=form_data
        )

        assert response.status_code == 200
        data = response.json()
        assert len(data["updated"]) == 0

    @pytest.mark.regression
    @pytest.mark.asyncio
    async def test_nested_dict_preserves_structure(self, authenticated_client, seed_settings):
        """Test that nested dict settings preserve their structure after updates."""
        # Get original structure
        get_response1 = authenticated_client.get("/admin/api/settings")
        original_weights = get_response1.json()["settings"]["routing.weights"]["value"]

        # Update one key
        form_data = {
            "routing.weights.latency": "0.35"
        }

        response = authenticated_client.post(
            "/admin/api/settings",
            json=form_data
        )

        assert response.status_code == 200

        # Get updated structure
        get_response2 = authenticated_client.get("/admin/api/settings")
        updated_weights = get_response2.json()["settings"]["routing.weights"]["value"]

        # Verify structure is still a dict
        assert isinstance(updated_weights, dict)
        assert "cost" in updated_weights
        assert "latency" in updated_weights
        assert "error_rate" in updated_weights
        assert "health" in updated_weights
