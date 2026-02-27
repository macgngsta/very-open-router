"""Integration tests for complete admin workflows."""

import pytest


@pytest.mark.integration
class TestAdminIntegrationFlows:
    """Test complete user workflows end-to-end."""

    @pytest.mark.asyncio
    async def test_complete_provider_workflow(self, test_client, test_db):
        """Test complete provider CRUD workflow."""
        # 1. Login
        login_response = test_client.post(
            "/admin/api/auth/login", json={"token": "test-admin-token-secure-123"}
        )
        assert login_response.status_code == 200

        # Set cookie manually
        session_cookie = login_response.cookies.get("admin_session")
        assert session_cookie is not None
        test_client.cookies.set("admin_session", session_cookie)

        # 2. List providers (should contain auto-initialized providers)
        list_response = test_client.get("/admin/api/providers")
        assert list_response.status_code == 200
        # Now we have auto-initialization, so it might not be empty
        initial_count = len(list_response.json()["providers"])

        # 3. Create provider
        provider_data = {
            "provider_id": "test-workflow-provider",
            "provider_type": "openai",
            "display_name": "Test Workflow Provider",
            "enabled": True,
            "priority": 100,
        }
        create_response = test_client.post("/admin/api/providers", json=provider_data)
        assert create_response.status_code == 200

        # 4. Verify provider appears in list
        list_response2 = test_client.get("/admin/api/providers")
        providers = list_response2.json()["providers"]
        assert len(providers) == initial_count + 1
        assert any(p["provider_id"] == "test-workflow-provider" for p in providers)

        # 5. Get single provider
        get_response = test_client.get("/admin/api/providers/test-workflow-provider")
        assert get_response.status_code == 200
        provider = get_response.json()
        assert provider["display_name"] == "Test Workflow Provider"

        # 6. Update provider
        update_response = test_client.put(
            "/admin/api/providers/test-workflow-provider",
            json={"display_name": "Updated Name", "priority": 150},
        )
        assert update_response.status_code == 200

        # 7. Verify update
        get_response2 = test_client.get("/admin/api/providers/test-workflow-provider")
        updated_provider = get_response2.json()
        assert updated_provider["display_name"] == "Updated Name"
        assert updated_provider["priority"] == 150

        # 8. Toggle provider (disable)
        toggle_response = test_client.post("/admin/api/providers/test-workflow-provider/toggle")
        assert toggle_response.status_code == 200
        assert toggle_response.json()["enabled"] is False

        # 9. Verify disabled status
        get_response3 = test_client.get("/admin/api/providers/test-workflow-provider")
        assert get_response3.json()["enabled"] is False

        # 10. Toggle provider (enable)
        toggle_response2 = test_client.post("/admin/api/providers/test-workflow-provider/toggle")
        assert toggle_response2.json()["enabled"] is True

        # 11. Delete provider
        delete_response = test_client.delete("/admin/api/providers/test-workflow-provider")
        assert delete_response.status_code == 204

        # 12. Verify deletion
        get_response4 = test_client.get("/admin/api/providers/test-workflow-provider")
        assert get_response4.status_code == 404

        # 13. Verify empty list (relative to initial)
        list_response3 = test_client.get("/admin/api/providers")
        assert len(list_response3.json()["providers"]) == initial_count

    @pytest.mark.asyncio
    async def test_provider_and_candidate_workflow(self, authenticated_client, seed_logical_models):
        """Test creating provider then adding model candidates."""
        # 1. Create provider
        provider_data = {
            "provider_id": "workflow-openai",
            "provider_type": "openai",
            "display_name": "Workflow OpenAI",
            "enabled": True,
            "priority": 100,
        }
        provider_response = authenticated_client.post("/admin/api/providers", json=provider_data)
        assert provider_response.status_code == 200

        # 2. Verify provider exists
        get_provider = authenticated_client.get("/admin/api/providers/workflow-openai")
        assert get_provider.status_code == 200

        # 3. Add first candidate
        candidate1_data = {
            "logical_model": "gpt-4",
            "provider_id": "workflow-openai",
            "provider_model_id": "gpt-4-turbo",
            "tier": "high",
            "priority": 100,
            "enabled": True,
        }
        candidate1_response = authenticated_client.post(
            "/admin/api/candidates", json=candidate1_data
        )
        assert candidate1_response.status_code == 200
        candidate1_id = candidate1_response.json()["candidate_id"]

        # 4. Add second candidate
        candidate2_data = {
            "logical_model": "gpt-3.5-turbo",
            "provider_id": "workflow-openai",
            "provider_model_id": "gpt-3.5-turbo-0125",
            "tier": "mid",
            "priority": 80,
            "enabled": True,
        }
        candidate2_response = authenticated_client.post(
            "/admin/api/candidates", json=candidate2_data
        )
        assert candidate2_response.status_code == 200

        # 5. List all candidates for this provider
        list_response = authenticated_client.get(
            "/admin/api/candidates?provider_id=workflow-openai"
        )
        candidates = list_response.json()["candidates"]
        assert len(candidates) == 2

        # 6. Filter candidates by logical model
        filter_response = authenticated_client.get("/admin/api/candidates?logical_model=gpt-4")
        filtered = filter_response.json()["candidates"]
        assert len(filtered) == 1
        assert filtered[0]["provider_model_id"] == "gpt-4-turbo"

        # 7. Update candidate priority
        update_response = authenticated_client.put(
            f"/admin/api/candidates/{candidate1_id}", json={"priority": 120}
        )
        assert update_response.status_code == 200

        # 8. Delete one candidate
        delete_response = authenticated_client.delete(f"/admin/api/candidates/{candidate1_id}")
        assert delete_response.status_code == 200

        # 9. Verify only one candidate remains
        list_response2 = authenticated_client.get(
            "/admin/api/candidates?provider_id=workflow-openai"
        )
        remaining = list_response2.json()["candidates"]
        assert len(remaining) == 1
        assert remaining[0]["logical_model"] == "gpt-3.5-turbo"

    @pytest.mark.asyncio
    async def test_settings_configuration_workflow(self, authenticated_client):
        """Test configuring application settings."""
        # 1. Set initial settings
        settings_data = {
            "health.interval_seconds": "2.0",
            "health.timeout_ms": "500",
            "classifier.enabled": "true",
            "classifier.ollama_model": "llama3.2:3b",
        }
        bulk_response = authenticated_client.post("/admin/api/settings", json=settings_data)
        assert bulk_response.status_code == 200

        # 2. Verify settings were saved
        get_response = authenticated_client.get("/admin/api/settings")
        settings = get_response.json()["settings"]

        assert settings["health.interval_seconds"]["value"] == 2.0
        assert settings["health.timeout_ms"]["value"] == 500
        assert settings["classifier.enabled"]["value"] is True
        assert settings["classifier.ollama_model"]["value"] == "llama3.2:3b"

        # 3. Update a single setting
        single_update = {"value": 3.0, "description": "Updated health check interval"}
        single_response = authenticated_client.put(
            "/admin/api/settings/health.interval_seconds", json=single_update
        )
        assert single_response.status_code == 200

        # 4. Verify single update
        get_response2 = authenticated_client.get("/admin/api/settings")
        updated_value = get_response2.json()["settings"]["health.interval_seconds"]["value"]
        assert updated_value == 3.0

        # 5. Configure nested settings (routing weights)
        nested_data = {
            "routing.weights.cost": "0.5",
            "routing.weights.latency": "0.3",
            "routing.weights.error_rate": "0.15",
            "routing.weights.health": "0.05",
        }
        nested_response = authenticated_client.post("/admin/api/settings", json=nested_data)
        assert nested_response.status_code == 200

        # 6. Verify nested settings structure
        get_response3 = authenticated_client.get("/admin/api/settings")
        weights = get_response3.json()["settings"]["routing.weights"]["value"]
        assert isinstance(weights, dict)
        assert weights["cost"] == 0.5
        assert weights["latency"] == 0.3

    @pytest.mark.asyncio
    async def test_multi_provider_candidate_scenario(
        self, authenticated_client, seed_logical_models
    ):
        """Test scenario with multiple providers and their candidates."""
        # 1. Create OpenAI provider
        openai_provider = {
            "provider_id": "multi-openai",
            "provider_type": "openai",
            "display_name": "Multi OpenAI",
            "enabled": True,
            "priority": 100,
        }
        authenticated_client.post("/admin/api/providers", json=openai_provider)

        # 2. Create Anthropic provider
        anthropic_provider = {
            "provider_id": "multi-anthropic",
            "provider_type": "anthropic",
            "display_name": "Multi Anthropic",
            "enabled": True,
            "priority": 90,
        }
        authenticated_client.post("/admin/api/providers", json=anthropic_provider)

        # 3. Add GPT-4 candidate to OpenAI
        gpt4_candidate = {
            "logical_model": "gpt-4",
            "provider_id": "multi-openai",
            "provider_model_id": "gpt-4-turbo",
            "tier": "high",
            "priority": 100,
        }
        authenticated_client.post("/admin/api/candidates", json=gpt4_candidate)

        # 4. Add Claude candidate to Anthropic
        claude_candidate = {
            "logical_model": "claude-3-opus",
            "provider_id": "multi-anthropic",
            "provider_model_id": "claude-3-opus-20240229",
            "tier": "high",
            "priority": 95,
        }
        authenticated_client.post("/admin/api/candidates", json=claude_candidate)

        # 5. Verify both providers exist
        providers_response = authenticated_client.get("/admin/api/providers")
        providers = providers_response.json()["providers"]
        assert len(providers) == 2

        # 6. Verify candidates are distributed correctly
        openai_candidates = authenticated_client.get(
            "/admin/api/candidates?provider_id=multi-openai"
        )
        assert len(openai_candidates.json()["candidates"]) == 1

        anthropic_candidates = authenticated_client.get(
            "/admin/api/candidates?provider_id=multi-anthropic"
        )
        assert len(anthropic_candidates.json()["candidates"]) == 1

        # 7. Filter by tier (should get both)
        high_tier = authenticated_client.get("/admin/api/candidates?tier=high")
        assert len(high_tier.json()["candidates"]) == 2

    @pytest.mark.asyncio
    async def test_authentication_and_navigation_flow(self, test_client):
        """Test user authentication and navigation flow."""
        # 1. Try to access dashboard without auth (should redirect)
        dashboard_response = test_client.get("/admin", follow_redirects=False)
        assert dashboard_response.status_code == 303
        assert "/admin/login" in dashboard_response.headers.get("location", "")

        # 2. Visit login page
        login_page = test_client.get("/admin/login")
        assert login_page.status_code == 200

        # 3. Submit login form
        login_submit = test_client.post(
            "/admin/login", data={"token": "test-admin-token-secure-123"}, follow_redirects=False
        )
        assert login_submit.status_code == 303
        assert "/admin" in login_submit.headers.get("location", "")

        # 4. Access dashboard (should work now)
        dashboard_response2 = test_client.get("/admin")
        assert dashboard_response2.status_code == 200

        # 5. Navigate to providers page
        providers_response = test_client.get("/admin/providers")
        assert providers_response.status_code == 200

        # 6. Navigate to models page
        models_response = test_client.get("/admin/models")
        assert models_response.status_code == 200

        # 7. Navigate to settings page
        settings_response = test_client.get("/admin/settings")
        assert settings_response.status_code == 200

        # 8. Logout
        logout_response = test_client.post("/admin/logout", follow_redirects=False)
        assert logout_response.status_code == 303
        assert "/admin/login" in logout_response.headers.get("location", "")

    @pytest.mark.asyncio
    async def test_error_handling_workflow(self, authenticated_client):
        """Test error handling in various scenarios."""
        # 1. Try to create provider with duplicate ID
        provider_data = {
            "provider_id": "duplicate-test",
            "provider_type": "openai",
            "display_name": "First",
            "enabled": True,
            "priority": 100,
        }
        first_create = authenticated_client.post("/admin/api/providers", json=provider_data)
        assert first_create.status_code == 200

        # Second create should fail
        second_create = authenticated_client.post("/admin/api/providers", json=provider_data)
        assert second_create.status_code in [400, 500]

        # 2. Try to update nonexistent provider
        update_response = authenticated_client.put(
            "/admin/api/providers/nonexistent", json={"priority": 100}
        )
        assert update_response.status_code == 404

        # 3. Try to delete nonexistent provider
        delete_response = authenticated_client.delete("/admin/api/providers/nonexistent")
        assert delete_response.status_code == 404

        # 4. Try to get nonexistent provider
        get_response = authenticated_client.get("/admin/api/providers/nonexistent")
        assert get_response.status_code == 404

        # 5. Try to create candidate with invalid provider
        candidate_data = {
            "logical_model": "gpt-4",
            "provider_id": "nonexistent-provider",
            "provider_model_id": "gpt-4",
            "tier": "high",
        }
        candidate_response = authenticated_client.post("/admin/api/candidates", json=candidate_data)
        # Should fail with foreign key constraint or similar
        assert candidate_response.status_code in [400, 500]
