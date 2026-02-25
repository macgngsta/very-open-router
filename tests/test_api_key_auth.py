import pytest
import hashlib
import time
import aiosqlite
import app.config
from app.api.auth import generate_api_key

@pytest.fixture
async def test_api_key(test_db):
    """Create a test API key in the database."""
    raw_key, hashed_key = generate_api_key("Test User")
    now = int(time.time() * 1000)
    
    async with aiosqlite.connect(app.config.settings.database_path) as db:
        await db.execute("""
            INSERT INTO api_keys (key_prefix, hashed_key, name, enabled, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, ("test", hashed_key, "Test User", 1, now, now))
        await db.commit()
    
    return raw_key

@pytest.mark.asyncio
async def test_api_key_auth_success(test_client, test_api_key, seed_v02_candidates):
    """Test successful authentication with a valid API key."""
    payload = {
        "model": "auto",
        "messages": [{"role": "user", "content": "Hello"}]
    }
    
    # We need to mock the routing/execution to avoid real provider calls
    # but the authentication happens before that in the route handler.
    # We'll mock execute_with_v02_routing
    from unittest.mock import patch, AsyncMock
    with patch("app.api.openai_routes.execute_with_v02_routing", new_callable=AsyncMock) as mock_execute:
        from app.models.canonical import CanonicalResponse
        mock_execute.return_value = CanonicalResponse(
            request_id="test", content="Hi", model="auto", provider_id="test", tier="mid"
        )
        
        response = test_client.post(
            "/v1/chat/completions",
            json=payload,
            headers={"Authorization": f"Bearer {test_api_key}"}
        )
        
        assert response.status_code == 200
        assert response.json()["choices"][0]["message"]["content"] == "Hi"

@pytest.mark.asyncio
async def test_api_key_auth_missing(test_client):
    """Test authentication failure when key is missing."""
    payload = {
        "model": "auto",
        "messages": [{"role": "user", "content": "Hello"}]
    }
    
    response = test_client.post(
        "/v1/chat/completions",
        json=payload
    )
    
    # 403 is standard FastAPI for missing Bearer, but we might be getting 401
    # if it passes through empty. 401 is semantically correct for missing auth.
    assert response.status_code in (401, 403)

@pytest.mark.asyncio
async def test_api_key_auth_invalid(test_client):
    """Test authentication failure with an invalid key."""
    payload = {
        "model": "auto",
        "messages": [{"role": "user", "content": "Hello"}]
    }
    
    response = test_client.post(
        "/v1/chat/completions",
        json=payload,
        headers={"Authorization": "Bearer vor_invalid_key"}
    )
    
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid API key"

@pytest.mark.asyncio
async def test_api_key_quota_exceeded(test_client, test_db, seed_v02_candidates):
    """Test authentication failure when quota is exceeded."""
    raw_key, hashed_key = generate_api_key("Quota User")
    now = int(time.time() * 1000)
    
    async with aiosqlite.connect(app.config.settings.database_path) as db:
        await db.execute("""
            INSERT INTO api_keys (key_prefix, hashed_key, name, enabled, quota_usd, used_usd, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, ("quota", hashed_key, "Quota User", 1, 10.0, 10.1, now, now))
        await db.commit()
    
    payload = {
        "model": "auto",
        "messages": [{"role": "user", "content": "Hello"}]
    }
    
    response = test_client.post(
        "/v1/chat/completions",
        json=payload,
        headers={"Authorization": f"Bearer {raw_key}"}
    )
    
    assert response.status_code == 403
    assert response.json()["detail"] == "Quota exceeded"
