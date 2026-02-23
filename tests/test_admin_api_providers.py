"""Provider management API tests for admin console."""

import pytest


@pytest.mark.providers
class TestProviderAPI:
    """Test suite for provider CRUD operations."""

    def test_list_providers_empty(self, authenticated_client):
        """Test listing providers when none exist."""
        response = authenticated_client.get("/admin/api/providers")

        assert response.status_code == 200
        data = response.json()
        assert "providers" in data
        assert isinstance(data["providers"], list)
        assert len(data["providers"]) == 0

    @pytest.mark.asyncio
    async def test_list_providers_with_data(self, authenticated_client, seed_providers):
        """Test listing providers with seeded data."""
        response = authenticated_client.get("/admin/api/providers")

        assert response.status_code == 200
        data = response.json()
        assert len(data["providers"]) == 2

        # Verify provider data
        provider_ids = [p["provider_id"] for p in data["providers"]]
        assert "openai-test" in provider_ids
        assert "anthropic-test" in provider_ids

    def test_create_provider_openai(self, authenticated_client):
        """Test creating OpenAI provider."""
        provider_data = {
            "provider_id": "openai-new",
            "provider_type": "openai",
            "display_name": "OpenAI New",
            "base_url": "https://api.openai.com/v1",
            "api_key_env": "OPENAI_API_KEY",
            "enabled": True,
            "priority": 100
        }

        response = authenticated_client.post(
            "/admin/api/providers",
            json=provider_data
        )

        assert response.status_code == 200
        data = response.json()
        assert data["provider_id"] == "openai-new"
        assert "message" in data

    def test_create_provider_anthropic(self, authenticated_client):
        """Test creating Anthropic provider."""
        provider_data = {
            "provider_id": "anthropic-new",
            "provider_type": "anthropic",
            "display_name": "Anthropic New",
            "api_key_env": "ANTHROPIC_API_KEY",
            "enabled": True,
            "priority": 95
        }

        response = authenticated_client.post(
            "/admin/api/providers",
            json=provider_data
        )

        assert response.status_code == 200
        data = response.json()
        assert data["provider_id"] == "anthropic-new"

    def test_create_provider_with_rate_limits(self, authenticated_client):
        """Test creating provider with rate limit configuration."""
        provider_data = {
            "provider_id": "rate-limited-provider",
            "provider_type": "openai",
            "display_name": "Rate Limited Provider",
            "enabled": True,
            "priority": 50,
            "rate_limit_rpm": 1000,
            "rate_limit_tpm": 100000
        }

        response = authenticated_client.post(
            "/admin/api/providers",
            json=provider_data
        )

        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_get_provider(self, authenticated_client, seed_providers):
        """Test getting single provider."""
        response = authenticated_client.get("/admin/api/providers/openai-test")

        assert response.status_code == 200
        data = response.json()
        assert data["provider_id"] == "openai-test"
        assert data["provider_type"] == "openai"
        assert data["display_name"] == "OpenAI Test"

    def test_get_nonexistent_provider(self, authenticated_client):
        """Test getting provider that doesn't exist."""
        response = authenticated_client.get("/admin/api/providers/nonexistent")

        assert response.status_code == 404
        assert "not found" in response.json().get("detail", "").lower()

    @pytest.mark.asyncio
    async def test_update_provider(self, authenticated_client, seed_providers):
        """Test updating provider fields."""
        update_data = {
            "display_name": "OpenAI Updated",
            "priority": 150
        }

        response = authenticated_client.put(
            "/admin/api/providers/openai-test",
            json=update_data
        )

        assert response.status_code == 200
        data = response.json()
        assert data["provider_id"] == "openai-test"
        assert "message" in data

        # Verify update persisted
        get_response = authenticated_client.get("/admin/api/providers/openai-test")
        provider = get_response.json()
        assert provider["display_name"] == "OpenAI Updated"
        assert provider["priority"] == 150

    @pytest.mark.asyncio
    async def test_update_provider_partial(self, authenticated_client, seed_providers):
        """Test partial provider update (only some fields)."""
        update_data = {
            "priority": 200
        }

        response = authenticated_client.put(
            "/admin/api/providers/openai-test",
            json=update_data
        )

        assert response.status_code == 200

        # Verify only priority changed
        get_response = authenticated_client.get("/admin/api/providers/openai-test")
        provider = get_response.json()
        assert provider["priority"] == 200
        assert provider["display_name"] == "OpenAI Test"  # Unchanged

    @pytest.mark.asyncio
    async def test_delete_provider(self, authenticated_client, seed_providers):
        """Test deleting provider."""
        response = authenticated_client.delete("/admin/api/providers/openai-test")

        assert response.status_code == 204  # No Content

        # Verify deletion
        get_response = authenticated_client.get("/admin/api/providers/openai-test")
        assert get_response.status_code == 404

    def test_delete_nonexistent_provider(self, authenticated_client):
        """Test deleting provider that doesn't exist."""
        response = authenticated_client.delete("/admin/api/providers/nonexistent")

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_toggle_provider(self, authenticated_client, seed_providers):
        """Test toggling provider enabled/disabled."""
        response = authenticated_client.post("/admin/api/providers/openai-test/toggle")

        assert response.status_code == 200
        data = response.json()
        assert data["provider_id"] == "openai-test"
        assert data["enabled"] is False  # Should be toggled off
        assert "message" in data

        # Toggle again
        response2 = authenticated_client.post("/admin/api/providers/openai-test/toggle")
        data2 = response2.json()
        assert data2["enabled"] is True  # Should be back on

    @pytest.mark.asyncio
    async def test_list_providers_filter_enabled_only(self, authenticated_client, seed_providers):
        """Test filtering providers by enabled status."""
        # Disable one provider first
        authenticated_client.post("/admin/api/providers/openai-test/toggle")

        response = authenticated_client.get("/admin/api/providers?enabled_only=true")

        assert response.status_code == 200
        data = response.json()
        assert len(data["providers"]) == 1
        assert data["providers"][0]["provider_id"] == "anthropic-test"

    @pytest.mark.asyncio
    async def test_create_duplicate_provider_id(self, authenticated_client, seed_providers):
        """Test creating provider with duplicate ID."""
        provider_data = {
            "provider_id": "openai-test",  # Already exists
            "provider_type": "openai",
            "display_name": "Duplicate",
            "enabled": True,
            "priority": 100
        }

        response = authenticated_client.post(
            "/admin/api/providers",
            json=provider_data
        )

        # Should fail with 500 or 400 (constraint violation)
        assert response.status_code in [400, 500]

    def test_create_provider_missing_required_fields(self, authenticated_client):
        """Test creating provider without required fields."""
        provider_data = {
            "provider_id": "incomplete-provider"
            # Missing provider_type, display_name
        }

        response = authenticated_client.post(
            "/admin/api/providers",
            json=provider_data
        )

        assert response.status_code == 422  # Validation error

    @pytest.mark.asyncio
    async def test_update_provider_empty_update(self, authenticated_client, seed_providers):
        """Test updating provider with no fields."""
        update_data = {}

        response = authenticated_client.put(
            "/admin/api/providers/openai-test",
            json=update_data
        )

        assert response.status_code == 400
        assert "no fields" in response.json().get("detail", "").lower()
