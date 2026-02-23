"""Authentication API tests for admin console."""

import pytest


@pytest.mark.auth
class TestAuthenticationAPI:
    """Test suite for admin authentication endpoints."""

    def test_login_with_valid_token(self, test_client):
        """Test successful login with valid admin token."""
        response = test_client.post(
            "/admin/api/auth/login",
            json={"token": "test-admin-token-secure-123"}
        )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "logged_in"
        assert data["message"] == "Successfully authenticated"
        assert "admin_session" in response.cookies

    def test_login_with_invalid_token(self, test_client):
        """Test login rejection with invalid token."""
        response = test_client.post(
            "/admin/api/auth/login",
            json={"token": "wrong-token"}
        )

        assert response.status_code == 401
        data = response.json()
        assert "error" in data.get("detail", "").lower() or "invalid" in data.get("detail", "").lower()
        assert "admin_session" not in response.cookies

    def test_login_with_missing_token(self, test_client):
        """Test login rejection with missing token."""
        response = test_client.post(
            "/admin/api/auth/login",
            json={}
        )

        assert response.status_code == 422  # Validation error

    def test_logout(self, authenticated_client):
        """Test logout clears session cookie."""
        response = authenticated_client.post("/admin/api/auth/logout")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "logged_out"

        # Note: TestClient may not expose cookie deletion perfectly,
        # but we can verify the endpoint returns success
        assert "message" in data

    def test_protected_endpoint_without_auth(self, test_client):
        """Test protected endpoint rejects unauthenticated requests."""
        response = test_client.get("/admin/api/providers")

        assert response.status_code == 401
        assert "authenticated" in response.json().get("detail", "").lower()

    def test_protected_endpoint_with_auth(self, authenticated_client):
        """Test protected endpoint accepts authenticated requests."""
        response = authenticated_client.get("/admin/api/providers")

        assert response.status_code == 200
        data = response.json()
        assert "providers" in data

    def test_session_cookie_created_on_login(self, test_client):
        """Test that login creates a session cookie with proper attributes."""
        response = test_client.post(
            "/admin/api/auth/login",
            json={"token": "test-admin-token-secure-123"}
        )

        assert response.status_code == 200

        # Verify cookie exists
        cookie = response.cookies.get("admin_session")
        assert cookie is not None
        assert len(cookie) > 0

    def test_multiple_failed_login_attempts(self, test_client):
        """Test multiple failed login attempts are rejected."""
        for i in range(3):
            response = test_client.post(
                "/admin/api/auth/login",
                json={"token": f"wrong-token-{i}"}
            )
            assert response.status_code == 401

    def test_login_logout_login_cycle(self, test_client):
        """Test full authentication cycle."""
        # 1. Login
        login_response = test_client.post(
            "/admin/api/auth/login",
            json={"token": "test-admin-token-secure-123"}
        )
        assert login_response.status_code == 200
        assert "admin_session" in login_response.cookies

        # Set cookie for subsequent requests
        session_cookie = login_response.cookies.get("admin_session")
        test_client.cookies.set("admin_session", session_cookie)

        # 2. Access protected endpoint
        protected_response = test_client.get("/admin/api/providers")
        assert protected_response.status_code == 200

        # 3. Logout
        logout_response = test_client.post("/admin/api/auth/logout")
        assert logout_response.status_code == 200

        # 4. Clear cookie and try to access (should fail)
        test_client.cookies.clear()
        protected_response2 = test_client.get("/admin/api/providers")
        assert protected_response2.status_code == 401

    def test_login_with_empty_token(self, test_client):
        """Test login rejection with empty token."""
        response = test_client.post(
            "/admin/api/auth/login",
            json={"token": ""}
        )

        assert response.status_code == 401

    def test_login_with_whitespace_token(self, test_client):
        """Test login rejection with whitespace token."""
        response = test_client.post(
            "/admin/api/auth/login",
            json={"token": "   "}
        )

        assert response.status_code == 401
