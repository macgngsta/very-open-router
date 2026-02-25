#!/bin/bash

set -e

echo "========================================"
echo "Very Open Router - Feature Test Suite"
echo "v0.2.1 - Manual Testing"
echo "========================================"
echo ""

BASE_URL="http://localhost:8080"

# Test 1: Gateway Health
echo "TEST 1: Gateway Health"
curl -s "$BASE_URL/healthz" | jq . && echo "✅ PASS" || echo "❌ FAIL"
echo ""

# Test 2: Provider Health
echo "TEST 2: Provider Health"
curl -s "$BASE_URL/health/strategies" | jq . && echo "✅ PASS" || echo "❌ FAIL"
echo ""

# Test 3: Root endpoint
echo "TEST 3: Root Endpoint"
curl -s "$BASE_URL/" | jq . && echo "✅ PASS" || echo "❌ FAIL"
echo ""

# Test 4: Admin page (should redirect to login)
echo "TEST 4: Admin Page Access (should redirect)"
HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" "$BASE_URL/admin")
if [ "$HTTP_CODE" = "303" ] || [ "$HTTP_CODE" = "302" ]; then
    echo "✅ PASS - Redirects to login as expected"
else
    echo "❌ FAIL - Expected redirect, got $HTTP_CODE"
fi
echo ""

# Test 5: Database check
echo "TEST 5: Database Schema"
echo "Checking migration table..."
sqlite3 data/router.sqlite "SELECT version, name FROM schema_migrations;" && echo "✅ PASS" || echo "❌ FAIL"
echo ""

echo "Checking retention settings..."
sqlite3 data/router.sqlite "SELECT key, value FROM app_settings WHERE key LIKE 'log%';" && echo "✅ PASS" || echo "❌ FAIL"
echo ""

# Test 6: Log statistics
echo "TEST 6: Database Statistics"
sqlite3 data/router.sqlite <<SQL
SELECT
    'Request Logs' as table_name,
    COUNT(*) as total_records
FROM request_log
UNION ALL
SELECT
    'Health Checks',
    COUNT(*)
FROM health_checks
UNION ALL
SELECT
    'Providers',
    COUNT(*)
FROM providers
UNION ALL
SELECT
    'Model Candidates',
    COUNT(*)
FROM model_candidates;
SQL
echo "✅ Database statistics retrieved"
echo ""

# Test 7: Check background tasks
echo "TEST 7: Background Tasks"
ps aux | grep -E "uvicorn|python.*main" | grep -v grep && echo "✅ Server running" || echo "❌ Server not found"
echo ""

# Test 8: Check server logs for cleanup task
echo "TEST 8: Cleanup Loop Status"
if grep -q "Cleanup loop started" /private/tmp/claude-501/-Users-gtam-Documents-personal-very-open-router/tasks/b44f64a.output 2>/dev/null; then
    echo "✅ Cleanup loop started"
else
    echo "⚠️  Could not verify cleanup loop from logs"
fi
echo ""

echo "========================================"
echo "Manual Testing Complete"
echo "========================================"
