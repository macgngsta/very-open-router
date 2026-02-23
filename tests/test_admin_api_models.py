"""Model and candidate management API tests for admin console."""

import pytest


@pytest.mark.models
class TestModelCandidateAPI:
    """Test suite for model candidate CRUD operations."""

    @pytest.mark.asyncio
    async def test_list_candidates(self, authenticated_client, seed_candidates):
        """Test listing all model candidates."""
        response = authenticated_client.get("/admin/api/candidates")

        assert response.status_code == 200
        data = response.json()
        assert "candidates" in data
        assert len(data["candidates"]) == 3

    @pytest.mark.asyncio
    async def test_filter_candidates_by_logical_model(self, authenticated_client, seed_candidates):
        """Test filtering candidates by logical model."""
        response = authenticated_client.get("/admin/api/candidates?logical_model=gpt-4")

        assert response.status_code == 200
        data = response.json()
        assert len(data["candidates"]) == 1
        assert data["candidates"][0]["logical_model"] == "gpt-4"

    @pytest.mark.asyncio
    async def test_filter_candidates_by_tier(self, authenticated_client, seed_candidates):
        """Test filtering candidates by tier."""
        response = authenticated_client.get("/admin/api/candidates?tier=high")

        assert response.status_code == 200
        data = response.json()
        assert len(data["candidates"]) == 2  # gpt-4 and claude-3-opus

    @pytest.mark.asyncio
    async def test_filter_candidates_by_provider(self, authenticated_client, seed_candidates):
        """Test filtering candidates by provider."""
        response = authenticated_client.get("/admin/api/candidates?provider_id=openai-test")

        assert response.status_code == 200
        data = response.json()
        assert len(data["candidates"]) == 2  # gpt-4 and gpt-3.5-turbo
        for candidate in data["candidates"]:
            assert candidate["provider_id"] == "openai-test"

    @pytest.mark.asyncio
    async def test_filter_candidates_enabled_only(self, authenticated_client, seed_candidates):
        """Test filtering candidates by enabled status."""
        response = authenticated_client.get("/admin/api/candidates?enabled_only=true")

        assert response.status_code == 200
        data = response.json()
        assert len(data["candidates"]) == 3  # All are enabled by default

    @pytest.mark.asyncio
    async def test_create_candidate(self, authenticated_client, seed_providers, seed_logical_models):
        """Test creating new model candidate."""
        candidate_data = {
            "logical_model": "gpt-3.5-turbo",
            "provider_id": "openai-test",
            "provider_model_id": "gpt-3.5-turbo-0125",
            "tier": "mid",
            "priority": 80,
            "enabled": True,
            "cost_per_1k_prompt_tokens": 0.0005,
            "cost_per_1k_completion_tokens": 0.0015
        }

        response = authenticated_client.post(
            "/admin/api/candidates",
            json=candidate_data
        )

        assert response.status_code == 200
        data = response.json()
        assert "candidate_id" in data
        assert "message" in data

    @pytest.mark.asyncio
    async def test_create_candidate_with_features(self, authenticated_client, seed_providers, seed_logical_models):
        """Test creating candidate with feature flags."""
        candidate_data = {
            "logical_model": "gpt-4",
            "provider_id": "openai-test",
            "provider_model_id": "gpt-4-vision",
            "tier": "high",
            "priority": 90,
            "enabled": True,
            "supports_streaming": True,
            "supports_tools": True,
            "supports_vision": True
        }

        response = authenticated_client.post(
            "/admin/api/candidates",
            json=candidate_data
        )

        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_update_candidate(self, authenticated_client, seed_candidates):
        """Test updating candidate fields."""
        # Get a candidate ID from the seeded data
        list_response = authenticated_client.get("/admin/api/candidates?logical_model=gpt-4")
        candidates = list_response.json()["candidates"]
        candidate_id = candidates[0]["id"]

        update_data = {
            "priority": 120,
            "cost_per_1k_prompt_tokens": 0.012
        }

        response = authenticated_client.put(
            f"/admin/api/candidates/{candidate_id}",
            json=update_data
        )

        assert response.status_code == 200
        data = response.json()
        assert data["candidate_id"] == candidate_id

    @pytest.mark.asyncio
    async def test_update_candidate_tier(self, authenticated_client, seed_candidates):
        """Test updating candidate tier."""
        # Get a candidate ID
        list_response = authenticated_client.get("/admin/api/candidates?logical_model=gpt-4")
        candidates = list_response.json()["candidates"]
        candidate_id = candidates[0]["id"]

        update_data = {
            "tier": "ultra"
        }

        response = authenticated_client.put(
            f"/admin/api/candidates/{candidate_id}",
            json=update_data
        )

        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_delete_candidate(self, authenticated_client, seed_candidates):
        """Test deleting candidate."""
        # Get candidate ID
        list_response = authenticated_client.get("/admin/api/candidates?logical_model=gpt-3.5-turbo")
        candidates = list_response.json()["candidates"]
        candidate_id = candidates[0]["id"]

        response = authenticated_client.delete(f"/admin/api/candidates/{candidate_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["candidate_id"] == candidate_id

        # Verify deletion
        list_response2 = authenticated_client.get("/admin/api/candidates?logical_model=gpt-3.5-turbo")
        assert len(list_response2.json()["candidates"]) == 0

    def test_delete_nonexistent_candidate(self, authenticated_client):
        """Test deleting candidate that doesn't exist."""
        response = authenticated_client.delete("/admin/api/candidates/999999")

        assert response.status_code == 404

    def test_create_candidate_missing_fields(self, authenticated_client):
        """Test creating candidate without required fields."""
        candidate_data = {
            "logical_model": "gpt-4"
            # Missing provider_id, provider_model_id, tier
        }

        response = authenticated_client.post(
            "/admin/api/candidates",
            json=candidate_data
        )

        assert response.status_code == 422  # Validation error

    @pytest.mark.asyncio
    async def test_list_logical_models(self, authenticated_client, seed_logical_models):
        """Test listing logical models."""
        response = authenticated_client.get("/admin/api/logical-models")

        assert response.status_code == 200
        data = response.json()
        assert "models" in data
        assert len(data["models"]) == 3

        model_names = [m["model_name"] for m in data["models"]]
        assert "gpt-4" in model_names
        assert "claude-3-opus" in model_names
        assert "gpt-3.5-turbo" in model_names


@pytest.mark.regression
class TestCandidateTableRows:
    """Regression tests for HTMX table rows endpoint."""

    @pytest.mark.asyncio
    async def test_table_rows_returns_html(self, authenticated_client, seed_candidates):
        """Test that table-rows endpoint returns HTML, not JSON."""
        response = authenticated_client.get("/admin/api/candidates/table-rows")

        assert response.status_code == 200
        assert "text/html" in response.headers.get("content-type", "")

        # Should contain HTML table row tags
        html = response.text
        assert "<tr" in html or "<td" in html

    @pytest.mark.asyncio
    async def test_table_rows_contains_model_data(self, authenticated_client, seed_candidates):
        """Test table rows contain actual model data."""
        response = authenticated_client.get("/admin/api/candidates/table-rows")

        assert response.status_code == 200
        html = response.text

        # Should contain model names from seeded data
        assert "gpt-4" in html
        assert "claude-3-opus" in html

    @pytest.mark.asyncio
    async def test_table_rows_with_tier_filter(self, authenticated_client, seed_candidates):
        """Test table rows endpoint respects tier filter."""
        response = authenticated_client.get("/admin/api/candidates/table-rows?tier=high")

        assert response.status_code == 200
        html = response.text
        assert "<tr" in html or "<td" in html

        # Should contain high tier models
        assert "gpt-4" in html or "claude" in html.lower()

    @pytest.mark.asyncio
    async def test_table_rows_with_provider_filter(self, authenticated_client, seed_candidates):
        """Test table rows endpoint respects provider filter."""
        response = authenticated_client.get("/admin/api/candidates/table-rows?provider_id=openai-test")

        assert response.status_code == 200
        html = response.text

        # Should contain OpenAI models
        assert "gpt" in html.lower()

    @pytest.mark.asyncio
    async def test_table_rows_empty_result(self, authenticated_client, seed_candidates):
        """Test table rows with filter that matches no candidates."""
        response = authenticated_client.get("/admin/api/candidates/table-rows?logical_model=nonexistent")

        assert response.status_code == 200
        assert "text/html" in response.headers.get("content-type", "")

    @pytest.mark.regression
    @pytest.mark.asyncio
    async def test_table_rows_no_json_structure(self, authenticated_client, seed_candidates):
        """Test table rows doesn't return JSON structure."""
        response = authenticated_client.get("/admin/api/candidates/table-rows")

        html = response.text

        # Should NOT contain JSON structure
        assert '{"candidates":' not in html
        assert '"provider_id":' not in html
