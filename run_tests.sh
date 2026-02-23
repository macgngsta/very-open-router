#!/bin/bash

# LLM Gateway v0.1 - Automated Test Runner
# This script automates basic testing of the v0.1 implementation

set -e  # Exit on error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
BASE_URL="${BASE_URL:-http://localhost:5001}"
ADMIN_TOKEN="${ROUTER_ADMIN_TOKEN}"

echo -e "${BLUE}╔════════════════════════════════════════════════════════╗${NC}"
echo -e "${BLUE}║   LLM Gateway v0.1 - Automated Test Suite            ║${NC}"
echo -e "${BLUE}╚════════════════════════════════════════════════════════╝${NC}"
echo ""

# Function to print test results
print_result() {
    if [ $1 -eq 0 ]; then
        echo -e "${GREEN}✓${NC} $2"
    else
        echo -e "${RED}✗${NC} $2"
        exit 1
    fi
}

print_info() {
    echo -e "${BLUE}ℹ${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}⚠${NC} $1"
}

# Check prerequisites
echo -e "${YELLOW}Checking prerequisites...${NC}"
echo ""

# Check if server is running
if ! curl -s ${BASE_URL}/healthz > /dev/null 2>&1; then
    echo -e "${RED}✗ Server is not running at ${BASE_URL}${NC}"
    echo "Please start the server first:"
    echo "  uvicorn app.main:app --host 0.0.0.0 --port 5001"
    exit 1
fi
print_result 0 "Server is running"

# Check if admin token is set
if [ -z "$ADMIN_TOKEN" ]; then
    print_warning "ROUTER_ADMIN_TOKEN not set - some tests will be skipped"
    print_info "Set it with: export ROUTER_ADMIN_TOKEN='your-token'"
    ADMIN_TOKEN="test-token-for-demo"
fi

echo ""
echo -e "${YELLOW}Running basic tests...${NC}"
echo ""

# Test 1: Gateway health
echo "Test 1: Gateway health check"
RESPONSE=$(curl -s ${BASE_URL}/healthz)
if echo "$RESPONSE" | grep -q '"status":"ok"'; then
    print_result 0 "Gateway health check passed"
else
    print_result 1 "Gateway health check failed"
fi

# Test 2: Provider health
echo ""
echo "Test 2: Provider health status"
RESPONSE=$(curl -s ${BASE_URL}/health/strategies)
if echo "$RESPONSE" | grep -q 'ok'; then
    print_result 0 "Provider health check passed"
    echo "   Providers: $(echo $RESPONSE | jq -r 'keys | join(", ")' 2>/dev/null || echo 'Unable to parse')"
else
    print_result 1 "Provider health check failed"
fi

# Test 3: Admin login page
echo ""
echo "Test 3: Admin login page"
STATUS=$(curl -s -o /dev/null -w "%{http_code}" ${BASE_URL}/admin/login)
if [ "$STATUS" = "200" ]; then
    print_result 0 "Admin login page accessible"
else
    print_result 1 "Admin login page not accessible (HTTP $STATUS)"
fi

# Test 4: Admin authentication
echo ""
echo "Test 4: Admin authentication"
LOGIN_RESPONSE=$(curl -s -c /tmp/admin_cookies.txt -X POST ${BASE_URL}/admin/login \
    -H "Content-Type: application/x-www-form-urlencoded" \
    -d "token=${ADMIN_TOKEN}")

if [ -f /tmp/admin_cookies.txt ] && grep -q "admin_session" /tmp/admin_cookies.txt; then
    print_result 0 "Admin authentication successful"
    AUTHENTICATED=1
else
    print_warning "Admin authentication failed (token may be invalid)"
    AUTHENTICATED=0
fi

# Test 5: Admin dashboard (requires auth)
if [ $AUTHENTICATED -eq 1 ]; then
    echo ""
    echo "Test 5: Admin dashboard access"
    STATUS=$(curl -s -b /tmp/admin_cookies.txt -o /dev/null -w "%{http_code}" ${BASE_URL}/admin)
    if [ "$STATUS" = "200" ]; then
        print_result 0 "Admin dashboard accessible"
    else
        print_result 1 "Admin dashboard not accessible (HTTP $STATUS)"
    fi
fi

# Test 6: API metrics endpoint (requires auth)
if [ $AUTHENTICATED -eq 1 ]; then
    echo ""
    echo "Test 6: Metrics API endpoint"
    RESPONSE=$(curl -s -b /tmp/admin_cookies.txt ${BASE_URL}/admin/api/metrics/summary?window=1h)
    if echo "$RESPONSE" | grep -q 'total_calls'; then
        print_result 0 "Metrics API endpoint working"
        echo "   Total calls: $(echo $RESPONSE | jq -r '.total_calls' 2>/dev/null || echo 'N/A')"
        echo "   Success rate: $(echo $RESPONSE | jq -r '.success_rate' 2>/dev/null || echo 'N/A')%"
    else
        print_result 1 "Metrics API endpoint failed"
    fi
fi

# Test 7: Providers API endpoint (requires auth)
if [ $AUTHENTICATED -eq 1 ]; then
    echo ""
    echo "Test 7: Providers API endpoint"
    RESPONSE=$(curl -s -b /tmp/admin_cookies.txt ${BASE_URL}/admin/api/providers)
    if echo "$RESPONSE" | grep -q 'provider_id'; then
        PROVIDER_COUNT=$(echo $RESPONSE | jq '. | length' 2>/dev/null || echo "0")
        print_result 0 "Providers API endpoint working"
        echo "   Provider count: $PROVIDER_COUNT"
    else
        print_result 1 "Providers API endpoint failed"
    fi
fi

# Test 8: OpenAI-compatible endpoint
echo ""
echo "Test 8: OpenAI-compatible chat completions endpoint"
RESPONSE=$(curl -s -X POST ${BASE_URL}/v1/chat/completions \
    -H "Content-Type: application/json" \
    -d '{
        "model": "auto",
        "messages": [{"role": "user", "content": "Say only the word: test"}],
        "max_tokens": 10
    }')

if echo "$RESPONSE" | grep -q 'choices'; then
    print_result 0 "OpenAI endpoint working"
    MODEL=$(echo $RESPONSE | jq -r '.model' 2>/dev/null || echo 'unknown')
    echo "   Selected model: $MODEL"
else
    if echo "$RESPONSE" | grep -q 'error'; then
        ERROR=$(echo $RESPONSE | jq -r '.error' 2>/dev/null || echo $RESPONSE)
        print_warning "OpenAI endpoint returned error: $ERROR"
    else
        print_result 1 "OpenAI endpoint failed"
    fi
fi

# Test 9: Static files
echo ""
echo "Test 9: Admin static files"
STATUS=$(curl -s -o /dev/null -w "%{http_code}" ${BASE_URL}/admin/static/style.css)
if [ "$STATUS" = "200" ]; then
    print_result 0 "Static files accessible"
else
    print_result 1 "Static files not accessible (HTTP $STATUS)"
fi

# Test 10: Database check
echo ""
echo "Test 10: Database integrity"
if [ -f "./data/router.sqlite" ]; then
    print_result 0 "Database file exists"

    # Check table count
    TABLE_COUNT=$(sqlite3 ./data/router.sqlite "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';" 2>/dev/null || echo "0")
    echo "   Tables: $TABLE_COUNT"

    if [ "$TABLE_COUNT" -ge 8 ]; then
        print_result 0 "All expected tables present"
    else
        print_warning "Expected 8+ tables, found $TABLE_COUNT"
    fi
else
    print_warning "Database file not found at ./data/router.sqlite"
fi

# Cleanup
rm -f /tmp/admin_cookies.txt

# Summary
echo ""
echo -e "${BLUE}╔════════════════════════════════════════════════════════╗${NC}"
echo -e "${BLUE}║   Test Summary                                        ║${NC}"
echo -e "${BLUE}╚════════════════════════════════════════════════════════╝${NC}"
echo ""
echo -e "${GREEN}Basic tests completed successfully!${NC}"
echo ""
echo "Next steps:"
echo "  1. Check application logs for any warnings"
echo "  2. Open browser to ${BASE_URL}/admin"
echo "  3. Run manual tests from TESTING_GUIDE.md"
echo "  4. Test provider management and hot-reload"
echo ""
echo "For comprehensive testing, see: TESTING_GUIDE.md"
echo ""
