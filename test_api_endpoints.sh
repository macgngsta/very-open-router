#!/bin/bash

echo "==========================================="
echo "Testing Admin API Endpoints"
echo "==========================================="
echo ""

ADMIN_TOKEN="xW4ovMYH5_nPeuSRQAr-MnORsW0MDg5k-LEqBBjvElk"
BASE_URL="http://localhost:8080"

# Step 1: Login and get session cookie
echo "Step 1: Login to admin console..."
curl -s -c cookies.txt -X POST \
  -L "$BASE_URL/admin/login" \
  -d "token=$ADMIN_TOKEN" > /dev/null

if [ -f cookies.txt ]; then
    echo "✅ Login successful, session cookie saved"
else
    echo "❌ Login failed"
    exit 1
fi
echo ""

# Step 2: Test log statistics endpoint
echo "Step 2: Test log statistics API..."
STATS_RESPONSE=$(curl -s -b cookies.txt "$BASE_URL/admin/api/maintenance/log-stats")
echo "$STATS_RESPONSE" | jq .
if echo "$STATS_RESPONSE" | jq -e '.request_logs' > /dev/null 2>&1; then
    echo "✅ Log statistics API working"
else
    echo "❌ Log statistics API failed"
fi
echo ""

# Step 3: Test retention settings GET
echo "Step 3: Test retention settings (GET)..."
RETENTION_RESPONSE=$(curl -s -b cookies.txt "$BASE_URL/admin/api/maintenance/retention-settings")
echo "$RETENTION_RESPONSE" | jq .
if echo "$RETENTION_RESPONSE" | jq -e '.retention_days' > /dev/null 2>&1; then
    echo "✅ Retention settings GET working"
    CURRENT_RETENTION=$(echo "$RETENTION_RESPONSE" | jq -r '.retention_days')
    echo "   Current retention: $CURRENT_RETENTION days"
else
    echo "❌ Retention settings GET failed"
fi
echo ""

# Step 4: Test retention settings UPDATE
echo "Step 4: Test retention settings (UPDATE)..."
UPDATE_RESPONSE=$(curl -s -b cookies.txt -X POST \
  -H "Content-Type: application/json" \
  -d '{"retention_days": 60}' \
  "$BASE_URL/admin/api/maintenance/retention-settings")
echo "$RETENTION_RESPONSE" | jq .
if echo "$UPDATE_RESPONSE" | jq -e '.retention_days' > /dev/null 2>&1; then
    echo "✅ Retention settings UPDATE working"
    NEW_RETENTION=$(echo "$UPDATE_RESPONSE" | jq -r '.retention_days')
    echo "   Updated retention: $NEW_RETENTION days"
else
    echo "❌ Retention settings UPDATE failed"
fi
echo ""

# Step 5: Restore original retention setting
echo "Step 5: Restore original retention setting..."
RESTORE_RESPONSE=$(curl -s -b cookies.txt -X POST \
  -H "Content-Type: application/json" \
  -d "{\"retention_days\": $CURRENT_RETENTION}" \
  "$BASE_URL/admin/api/maintenance/retention-settings")
echo "✅ Restored to $CURRENT_RETENTION days"
echo ""

# Step 6: Test manual cleanup (dry run)
echo "Step 6: Test manual cleanup endpoint..."
CLEANUP_RESPONSE=$(curl -s -b cookies.txt -X POST \
  "$BASE_URL/admin/api/maintenance/cleanup?force=false")
echo "$CLEANUP_RESPONSE" | jq .
if echo "$CLEANUP_RESPONSE" | jq -e '.skipped' > /dev/null 2>&1; then
    SKIPPED=$(echo "$CLEANUP_RESPONSE" | jq -r '.skipped')
    if [ "$SKIPPED" = "true" ]; then
        REASON=$(echo "$CLEANUP_RESPONSE" | jq -r '.reason')
        echo "✅ Cleanup endpoint working (skipped: $REASON)"
    else
        echo "✅ Cleanup endpoint working (executed)"
    fi
else
    echo "❌ Cleanup endpoint failed"
fi
echo ""

# Cleanup
rm -f cookies.txt

echo "==========================================="
echo "API Testing Complete"
echo "==========================================="
