#!/usr/bin/env python3
"""Comprehensive feature test for Very Open Router v0.2.1"""

import requests
import time
import json
import os
from typing import Dict, Any

# Configuration
BASE_URL = "http://localhost:8080"
ADMIN_TOKEN = os.getenv("ROUTER_ADMIN_TOKEN", "test-token")

# Test results tracking
test_results = []


def test(name: str):
    """Decorator for test functions"""
    def decorator(func):
        def wrapper(*args, **kwargs):
            print(f"\n{'='*60}")
            print(f"TEST: {name}")
            print('='*60)
            try:
                result = func(*args, **kwargs)
                test_results.append({"name": name, "status": "PASS", "result": result})
                print(f"✅ PASS: {name}")
                return result
            except Exception as e:
                test_results.append({"name": name, "status": "FAIL", "error": str(e)})
                print(f"❌ FAIL: {name}")
                print(f"   Error: {e}")
                return None
        return wrapper
    return decorator


class TestSession:
    """Test session manager with authentication"""

    def __init__(self):
        self.session = requests.Session()
        self.cookies = None

    def login(self):
        """Login and get session cookie"""
        print(f"Logging in with token: {ADMIN_TOKEN[:10]}...")

        # Login via web form
        response = self.session.post(
            f"{BASE_URL}/admin/login",
            data={"token": ADMIN_TOKEN},
            allow_redirects=False
        )

        if response.status_code in [302, 303]:
            self.cookies = self.session.cookies
            print("✓ Login successful")
            return True
        else:
            raise Exception(f"Login failed: {response.status_code}")

    def get(self, path: str) -> requests.Response:
        """Make authenticated GET request"""
        return self.session.get(f"{BASE_URL}{path}")

    def post(self, path: str, **kwargs) -> requests.Response:
        """Make authenticated POST request"""
        return self.session.post(f"{BASE_URL}{path}", **kwargs)


# Initialize test session
session = TestSession()


@test("Gateway Health Check")
def test_gateway_health():
    """Test basic gateway health endpoint"""
    response = requests.get(f"{BASE_URL}/healthz")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    return data


@test("Provider Health Status")
def test_provider_health():
    """Test provider health endpoint"""
    response = requests.get(f"{BASE_URL}/health/strategies")
    assert response.status_code == 200
    data = response.json()
    print(f"   Found {len(data)} providers")
    for provider_id, health in data.items():
        status = "✓" if health["ok"] else "✗"
        print(f"   {status} {provider_id}: {health.get('latency_ms', 0):.0f}ms")
    return data


@test("Admin Login")
def test_admin_login():
    """Test admin console authentication"""
    session.login()
    return True


@test("Dashboard Access")
def test_dashboard_access():
    """Test dashboard page loads"""
    response = session.get("/admin")
    assert response.status_code == 200
    assert b"Dashboard" in response.content or b"dashboard" in response.content
    print("   Dashboard loaded successfully")
    return True


@test("Dashboard Time Window (Bug Fix)")
def test_dashboard_time_window():
    """Test dashboard time window parameter fix"""
    # Test with different time windows
    windows = [3600000, 21600000, 86400000]

    for window_ms in windows:
        response = session.get(f"/admin/dashboard?window={window_ms}")
        assert response.status_code == 200
        # Check that the response contains the time window value
        assert str(window_ms) in response.text
        print(f"   ✓ Time window {window_ms} works correctly")

    return True


@test("Providers Page")
def test_providers_page():
    """Test providers management page"""
    response = session.get("/admin/providers")
    assert response.status_code == 200
    print("   Providers page loaded")
    return True


@test("Models Page")
def test_models_page():
    """Test models management page"""
    response = session.get("/admin/models")
    assert response.status_code == 200
    print("   Models page loaded")
    return True


@test("Routing Page")
def test_routing_page():
    """Test routing configuration page"""
    response = session.get("/admin/routing")
    assert response.status_code == 200
    assert b"Routing Configuration" in response.content or b"routing" in response.content
    print("   Routing page loaded")
    return True


@test("Settings Page")
def test_settings_page():
    """Test settings page"""
    response = session.get("/admin/settings")
    assert response.status_code == 200
    print("   Settings page loaded")
    return True


@test("Requests Log Page")
def test_requests_page():
    """Test requests log page"""
    response = session.get("/admin/requests")
    assert response.status_code == 200
    print("   Requests page loaded")
    return True


@test("Health Page")
def test_health_page():
    """Test health monitoring page"""
    response = session.get("/admin/health")
    assert response.status_code == 200
    print("   Health page loaded")
    return True


@test("Maintenance Page (New in v0.2.1)")
def test_maintenance_page():
    """Test new maintenance page"""
    response = session.get("/admin/maintenance")
    assert response.status_code == 200
    assert b"Maintenance" in response.content or b"maintenance" in response.content
    print("   ✓ Maintenance page loaded")
    return True


@test("Log Statistics API")
def test_log_stats_api():
    """Test log statistics API endpoint"""
    response = session.get("/admin/api/maintenance/log-stats")
    assert response.status_code == 200
    data = response.json()

    print(f"   Request Logs: {data['request_logs']['total']:,}")
    print(f"   Health Checks: {data['health_checks']['total']:,}")
    print(f"   Database Size: {data['database']['size_mb']:.2f} MB")

    return data


@test("Retention Settings API (Get)")
def test_retention_settings_get():
    """Test getting retention settings"""
    response = session.get("/admin/api/maintenance/retention-settings")
    assert response.status_code == 200
    data = response.json()

    print(f"   Retention Days: {data['retention_days']}")
    print(f"   Last Cleanup: {data['last_cleanup_at']}")

    return data


@test("Retention Settings API (Update)")
def test_retention_settings_update():
    """Test updating retention settings"""
    # Save current value
    current = session.get("/admin/api/maintenance/retention-settings").json()
    original_days = current['retention_days']

    # Update to new value
    new_days = 60
    response = session.post(
        "/admin/api/maintenance/retention-settings",
        json={"retention_days": new_days}
    )
    assert response.status_code == 200
    data = response.json()
    assert data['retention_days'] == new_days
    print(f"   ✓ Updated retention period: {original_days} → {new_days} days")

    # Restore original value
    response = session.post(
        "/admin/api/maintenance/retention-settings",
        json={"retention_days": original_days}
    )
    assert response.status_code == 200
    print(f"   ✓ Restored original value: {original_days} days")

    return data


@test("Routing Mode Widget")
def test_routing_mode_widget():
    """Test routing mode widget in navigation"""
    response = session.get("/admin/api/routing/current-mode")
    assert response.status_code == 200

    # Check if response contains mode information
    content = response.text
    assert any(mode in content.lower() for mode in ['smart', 'failover', 'passthrough'])
    print(f"   Current routing mode widget loaded")

    return True


@test("Dashboard Metrics")
def test_dashboard_metrics():
    """Test dashboard metrics API"""
    response = session.get("/admin/api/metrics")
    assert response.status_code == 200
    data = response.json()

    print(f"   Total Requests: {data.get('total_requests', 0)}")
    print(f"   Success Rate: {data.get('success_rate', 0)}%")

    return data


@test("Database Schema - Migration Table")
def test_migration_table():
    """Verify migration system is working"""
    import sqlite3

    conn = sqlite3.connect('data/router.sqlite')
    cursor = conn.cursor()

    # Check if schema_migrations table exists
    cursor.execute("""
        SELECT name FROM sqlite_master
        WHERE type='table' AND name='schema_migrations'
    """)
    assert cursor.fetchone() is not None
    print("   ✓ Migration table exists")

    # Check if migration was applied
    cursor.execute("SELECT version, name FROM schema_migrations")
    migrations = cursor.fetchall()

    for version, name in migrations:
        print(f"   ✓ Migration {version}: {name}")

    assert len(migrations) >= 1
    assert any('log_retention' in name for version, name in migrations)

    conn.close()
    return migrations


@test("Database Schema - Retention Settings")
def test_retention_settings_db():
    """Verify retention settings in database"""
    import sqlite3

    conn = sqlite3.connect('data/router.sqlite')
    cursor = conn.cursor()

    cursor.execute("""
        SELECT key, value FROM app_settings
        WHERE key LIKE 'log%'
    """)
    settings = cursor.fetchall()

    for key, value in settings:
        print(f"   {key}: {value}")

    assert len(settings) >= 1
    assert any('log_retention_days' in key for key, value in settings)

    conn.close()
    return settings


def print_summary():
    """Print test results summary"""
    print("\n" + "="*60)
    print("TEST SUMMARY")
    print("="*60)

    passed = sum(1 for r in test_results if r["status"] == "PASS")
    failed = sum(1 for r in test_results if r["status"] == "FAIL")
    total = len(test_results)

    print(f"\nTotal Tests: {total}")
    print(f"✅ Passed: {passed}")
    print(f"❌ Failed: {failed}")
    print(f"Success Rate: {(passed/total*100):.1f}%")

    if failed > 0:
        print("\n" + "-"*60)
        print("FAILED TESTS:")
        print("-"*60)
        for result in test_results:
            if result["status"] == "FAIL":
                print(f"❌ {result['name']}")
                print(f"   Error: {result['error']}")

    print("\n" + "="*60)

    return passed == total


if __name__ == "__main__":
    print("="*60)
    print("VERY OPEN ROUTER - FEATURE TEST SUITE")
    print("v0.2.1 - Complete Feature Validation")
    print("="*60)

    # Run all tests
    test_gateway_health()
    test_provider_health()
    test_admin_login()
    test_dashboard_access()
    test_dashboard_time_window()
    test_providers_page()
    test_models_page()
    test_routing_page()
    test_settings_page()
    test_requests_page()
    test_health_page()
    test_maintenance_page()
    test_log_stats_api()
    test_retention_settings_get()
    test_retention_settings_update()
    test_routing_mode_widget()
    test_dashboard_metrics()
    test_migration_table()
    test_retention_settings_db()

    # Print summary
    all_passed = print_summary()

    # Exit with appropriate code
    exit(0 if all_passed else 1)
