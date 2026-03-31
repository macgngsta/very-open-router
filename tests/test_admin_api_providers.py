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
            "priority": 100,
        }

        response = authenticated_client.post("/admin/api/providers", json=provider_data)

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
            "priority": 95,
        }

        response = authenticated_client.post("/admin/api/providers", json=provider_data)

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
            "rate_limit_tpm": 100000,
        }

        response = authenticated_client.post("/admin/api/providers", json=provider_data)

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
        update_data = {"display_name": "OpenAI Updated", "priority": 150}

        response = authenticated_client.put("/admin/api/providers/openai-test", json=update_data)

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
        update_data = {"priority": 200}

        response = authenticated_client.put("/admin/api/providers/openai-test", json=update_data)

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
            "priority": 100,
        }

        response = authenticated_client.post("/admin/api/providers", json=provider_data)

        # Should fail with 500 or 400 (constraint violation)
        assert response.status_code in [400, 500]

    def test_create_provider_missing_required_fields(self, authenticated_client):
        """Test creating provider without required fields."""
        provider_data = {
            "provider_id": "incomplete-provider"
            # Missing provider_type, display_name
        }

        response = authenticated_client.post("/admin/api/providers", json=provider_data)

        assert response.status_code == 422  # Validation error

    @pytest.mark.asyncio
    async def test_update_provider_empty_update(self, authenticated_client, seed_providers):
        """Test updating provider with no fields."""
        update_data = {}

        response = authenticated_client.put("/admin/api/providers/openai-test", json=update_data)

        assert response.status_code == 400
        assert "no fields" in response.json().get("detail", "").lower()


@pytest.mark.providers
class TestBedrockProviderConfig:
    """Tests for Bedrock provider config field routing and persistence."""

    def test_create_bedrock_with_region(self, authenticated_client):
        """aws_region maps to DB column 'region' via db_column alias."""
        provider_data = {
            "provider_id": "bedrock-test",
            "provider_type": "bedrock",
            "display_name": "Bedrock Test",
            "aws_region": "us-west-2",
            "enabled": True,
            "priority": 100,
        }

        response = authenticated_client.post("/admin/api/providers", json=provider_data)
        assert response.status_code == 200

        # Read back and verify region was saved
        get_resp = authenticated_client.get("/admin/api/providers/bedrock-test")
        assert get_resp.status_code == 200
        data = get_resp.json()
        assert data["region"] == "us-west-2"

    def test_create_bedrock_with_profile_in_metadata(self, authenticated_client):
        """aws_profile has no DB column and gets stored in metadata.config."""
        provider_data = {
            "provider_id": "bedrock-profile",
            "provider_type": "bedrock",
            "display_name": "Bedrock Profile",
            "aws_region": "eu-west-1",
            "aws_profile": "my-sso-profile",
            "enabled": True,
            "priority": 100,
        }

        response = authenticated_client.post("/admin/api/providers", json=provider_data)
        assert response.status_code == 200

        get_resp = authenticated_client.get("/admin/api/providers/bedrock-profile")
        assert get_resp.status_code == 200
        data = get_resp.json()
        assert data["region"] == "eu-west-1"
        assert data["metadata"]["config"]["aws_profile"] == "my-sso-profile"

    def test_create_bedrock_with_credentials_in_metadata(self, authenticated_client):
        """AWS access key and secret stored in metadata.config."""
        provider_data = {
            "provider_id": "bedrock-creds",
            "provider_type": "bedrock",
            "display_name": "Bedrock Creds",
            "aws_access_key_id": "AKIAIOSFODNN7EXAMPLE",
            "aws_secret_access_key": "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
            "enabled": True,
            "priority": 100,
        }

        response = authenticated_client.post("/admin/api/providers", json=provider_data)
        assert response.status_code == 200

        get_resp = authenticated_client.get("/admin/api/providers/bedrock-creds")
        data = get_resp.json()
        assert data["metadata"]["config"]["aws_access_key_id"] == "AKIAIOSFODNN7EXAMPLE"
        assert (
            data["metadata"]["config"]["aws_secret_access_key"]
            == "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
        )

    @pytest.mark.asyncio
    async def test_update_bedrock_region(self, authenticated_client):
        """Updating aws_region persists as 'region' in DB."""
        # Create first
        authenticated_client.post(
            "/admin/api/providers",
            json={
                "provider_id": "bedrock-update",
                "provider_type": "bedrock",
                "display_name": "Bedrock Update",
                "aws_region": "us-east-1",
                "enabled": True,
                "priority": 100,
            },
        )

        # Update region
        resp = authenticated_client.put(
            "/admin/api/providers/bedrock-update",
            json={"aws_region": "ap-southeast-1"},
        )
        assert resp.status_code == 200

        # Verify
        get_resp = authenticated_client.get("/admin/api/providers/bedrock-update")
        assert get_resp.json()["region"] == "ap-southeast-1"

    @pytest.mark.asyncio
    async def test_update_bedrock_profile_preserves_region(self, authenticated_client):
        """Updating aws_profile in metadata doesn't touch region."""
        # Create with region
        authenticated_client.post(
            "/admin/api/providers",
            json={
                "provider_id": "bedrock-partial",
                "provider_type": "bedrock",
                "display_name": "Bedrock Partial",
                "aws_region": "us-west-2",
                "enabled": True,
                "priority": 100,
            },
        )

        # Update only profile
        resp = authenticated_client.put(
            "/admin/api/providers/bedrock-partial",
            json={"aws_profile": "new-profile"},
        )
        assert resp.status_code == 200

        # Verify region preserved, profile added
        get_resp = authenticated_client.get("/admin/api/providers/bedrock-partial")
        data = get_resp.json()
        assert data["region"] == "us-west-2"
        assert data["metadata"]["config"]["aws_profile"] == "new-profile"

    @pytest.mark.asyncio
    async def test_metadata_merge_preserves_capability_keys(self, authenticated_client):
        """Config update doesn't clobber capability metadata like auto_initialized."""
        # Create with existing metadata
        authenticated_client.post(
            "/admin/api/providers",
            json={
                "provider_id": "bedrock-meta",
                "provider_type": "bedrock",
                "display_name": "Bedrock Meta",
                "enabled": True,
                "priority": 100,
                "metadata": {"auto_initialized": True, "supports_streaming": True},
            },
        )

        # Update with profile (goes to metadata.config)
        resp = authenticated_client.put(
            "/admin/api/providers/bedrock-meta",
            json={"aws_profile": "test-profile"},
        )
        assert resp.status_code == 200

        # Verify capability metadata preserved
        get_resp = authenticated_client.get("/admin/api/providers/bedrock-meta")
        data = get_resp.json()
        assert data["metadata"]["auto_initialized"] is True
        assert data["metadata"]["supports_streaming"] is True
        assert data["metadata"]["config"]["aws_profile"] == "test-profile"

    def test_create_bedrock_with_no_config(self, authenticated_client):
        """Bedrock with no config fields uses defaults."""
        provider_data = {
            "provider_id": "bedrock-default",
            "provider_type": "bedrock",
            "display_name": "Bedrock Default",
            "enabled": True,
            "priority": 100,
        }

        response = authenticated_client.post("/admin/api/providers", json=provider_data)
        assert response.status_code == 200

        get_resp = authenticated_client.get("/admin/api/providers/bedrock-default")
        data = get_resp.json()
        # region should be None (default comes from schema at adapter creation time)
        assert data["region"] is None

    def test_standard_fields_still_work(self, authenticated_client):
        """OpenAI provider with standard fields works unchanged."""
        provider_data = {
            "provider_id": "openai-compat",
            "provider_type": "openai",
            "display_name": "OpenAI Compat",
            "base_url": "https://api.openai.com/v1",
            "api_key_env": "OPENAI_API_KEY",
            "enabled": True,
            "priority": 100,
        }

        response = authenticated_client.post("/admin/api/providers", json=provider_data)
        assert response.status_code == 200

        get_resp = authenticated_client.get("/admin/api/providers/openai-compat")
        data = get_resp.json()
        assert data["base_url"] == "https://api.openai.com/v1"
        assert data["api_key_env"] == "OPENAI_API_KEY"
