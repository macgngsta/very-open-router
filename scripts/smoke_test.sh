#!/usr/bin/env bash
# smoke_test.sh — Quick health check against a running Very Open Router.
#
# Usage:
#   bash scripts/smoke_test.sh                  # defaults: localhost:5001
#   ROUTER_URL=http://host:9000 bash scripts/smoke_test.sh
#   API_KEY=vor_xxx ADMIN_TOKEN=yyy bash scripts/smoke_test.sh
#
# Exit codes:
#   0  All checks passed
#   1  One or more checks failed

set -euo pipefail

ROUTER_URL="${ROUTER_URL:-http://localhost:5001}"
API_KEY="${API_KEY:-}"
ADMIN_TOKEN="${ADMIN_TOKEN:-}"

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

PASS=0
FAIL=0
SKIP=0

pass() { ((PASS++)); echo -e "  ${GREEN}✓${NC} $1"; }
fail() { ((FAIL++)); echo -e "  ${RED}✗${NC} $1"; }
skip() { ((SKIP++)); echo -e "  ${YELLOW}—${NC} $1 (skipped)"; }

section() { echo -e "\n${CYAN}── $1 ──${NC}"; }

# --------------------------------------------------------------------------
# 1. Basic connectivity
# --------------------------------------------------------------------------
section "Connectivity"

HTTP_CODE=$(curl -s -o /dev/null -w '%{http_code}' "${ROUTER_URL}/healthz" 2>/dev/null || echo "000")
if [ "$HTTP_CODE" = "200" ]; then
    pass "GET /healthz → 200"
else
    fail "GET /healthz → ${HTTP_CODE} (expected 200)"
    echo -e "  ${RED}Router not reachable at ${ROUTER_URL}. Is it running?${NC}"
    echo -e "\n${RED}Cannot continue — router unreachable.${NC}"
    exit 1
fi

HTTP_CODE=$(curl -s -o /dev/null -w '%{http_code}' "${ROUTER_URL}/" 2>/dev/null)
if [ "$HTTP_CODE" = "200" ]; then
    pass "GET / → 200 (info endpoint)"
else
    fail "GET / → ${HTTP_CODE}"
fi

# --------------------------------------------------------------------------
# 2. Provider health
# --------------------------------------------------------------------------
section "Provider Health"

HEALTH_BODY=$(curl -s "${ROUTER_URL}/health/strategies" 2>/dev/null)
HEALTH_COUNT=$(echo "$HEALTH_BODY" | python3 -c "import sys,json; d=json.load(sys.stdin); print(len(d))" 2>/dev/null || echo "0")

if [ "$HEALTH_COUNT" -gt 0 ]; then
    pass "Provider health endpoint returns ${HEALTH_COUNT} provider(s)"
    # Show per-provider status
    echo "$HEALTH_BODY" | python3 -c "
import sys, json
data = json.load(sys.stdin)
for pid, info in data.items():
    ok = info.get('ok', False)
    sym = '✓' if ok else '✗'
    lat = info.get('latency_ms')
    lat_str = f'{lat:.0f}ms' if lat else 'n/a'
    print(f'    {sym} {pid}: {\"healthy\" if ok else \"unhealthy\"} ({lat_str})')
" 2>/dev/null || true
else
    skip "No providers in health response"
fi

# --------------------------------------------------------------------------
# 3. Chat completion (requires API_KEY)
# --------------------------------------------------------------------------
section "Chat Completions"

if [ -z "$API_KEY" ]; then
    skip "Non-streaming chat completion (set API_KEY to test)"
    skip "Streaming chat completion (set API_KEY to test)"
    skip "X-Router headers (set API_KEY to test)"
else
    # Non-streaming
    RESP=$(curl -s -w '\n%{http_code}' "${ROUTER_URL}/v1/chat/completions" \
        -H "Authorization: Bearer ${API_KEY}" \
        -H "Content-Type: application/json" \
        -d '{"model":"gpt-4o-mini","messages":[{"role":"user","content":"Say hi in 3 words"}],"max_tokens":20}' 2>/dev/null)
    BODY=$(echo "$RESP" | head -n -1)
    CODE=$(echo "$RESP" | tail -1)

    if [ "$CODE" = "200" ]; then
        CONTENT=$(echo "$BODY" | python3 -c "import sys,json; print(json.load(sys.stdin)['choices'][0]['message']['content'][:60])" 2>/dev/null || echo "(parse error)")
        pass "Non-streaming → 200: ${CONTENT}"
    else
        fail "Non-streaming → ${CODE}"
    fi

    # Streaming
    STREAM_RESP=$(curl -s -w '\n%{http_code}' "${ROUTER_URL}/v1/chat/completions" \
        -H "Authorization: Bearer ${API_KEY}" \
        -H "Content-Type: application/json" \
        -d '{"model":"gpt-4o-mini","messages":[{"role":"user","content":"Count to 3"}],"max_tokens":20,"stream":true}' 2>/dev/null)
    STREAM_CODE=$(echo "$STREAM_RESP" | tail -1)

    if [ "$STREAM_CODE" = "200" ]; then
        CHUNK_COUNT=$(echo "$STREAM_RESP" | grep -c '^data: {' || true)
        pass "Streaming → 200 (${CHUNK_COUNT} chunks)"
    else
        fail "Streaming → ${STREAM_CODE}"
    fi

    # X-Router headers
    HEADER_RESP=$(curl -s -D - -o /dev/null "${ROUTER_URL}/v1/chat/completions" \
        -H "Authorization: Bearer ${API_KEY}" \
        -H "Content-Type: application/json" \
        -d '{"model":"gpt-4o-mini","messages":[{"role":"user","content":"hi"}],"max_tokens":5}' 2>/dev/null)

    if echo "$HEADER_RESP" | grep -qi "x-router-provider"; then
        PROVIDER=$(echo "$HEADER_RESP" | grep -i "x-router-provider" | awk '{print $2}' | tr -d '\r')
        pass "X-Router-Provider header present: ${PROVIDER}"
    else
        fail "X-Router-Provider header missing"
    fi
fi

# --------------------------------------------------------------------------
# 4. Admin console (requires ADMIN_TOKEN)
# --------------------------------------------------------------------------
section "Admin Console"

if [ -z "$ADMIN_TOKEN" ]; then
    skip "Admin login (set ADMIN_TOKEN to test)"
    skip "Admin providers list (set ADMIN_TOKEN to test)"
    skip "Admin settings (set ADMIN_TOKEN to test)"
else
    # Login and capture cookie
    LOGIN_RESP=$(curl -s -c - "${ROUTER_URL}/admin/api/auth/login" \
        -H "Content-Type: application/json" \
        -d "{\"token\":\"${ADMIN_TOKEN}\"}" 2>/dev/null)
    COOKIE=$(echo "$LOGIN_RESP" | grep "admin_session" | awk '{print $NF}' || echo "")

    if [ -n "$COOKIE" ]; then
        pass "Admin login succeeded"

        # List providers
        PROV_CODE=$(curl -s -o /dev/null -w '%{http_code}' \
            -b "admin_session=${COOKIE}" \
            "${ROUTER_URL}/admin/api/providers" 2>/dev/null)
        if [ "$PROV_CODE" = "200" ]; then
            pass "GET /admin/api/providers → 200"
        else
            fail "GET /admin/api/providers → ${PROV_CODE}"
        fi

        # List settings
        SETT_CODE=$(curl -s -o /dev/null -w '%{http_code}' \
            -b "admin_session=${COOKIE}" \
            "${ROUTER_URL}/admin/api/settings" 2>/dev/null)
        if [ "$SETT_CODE" = "200" ]; then
            pass "GET /admin/api/settings → 200"
        else
            fail "GET /admin/api/settings → ${SETT_CODE}"
        fi
    else
        fail "Admin login failed"
        skip "Admin providers list"
        skip "Admin settings"
    fi
fi

# --------------------------------------------------------------------------
# Summary
# --------------------------------------------------------------------------
echo ""
echo -e "${CYAN}════════════════════════════════════════${NC}"
TOTAL=$((PASS + FAIL + SKIP))
echo -e "  Passed:  ${GREEN}${PASS}${NC}"
echo -e "  Failed:  ${RED}${FAIL}${NC}"
echo -e "  Skipped: ${YELLOW}${SKIP}${NC}"
echo -e "  Total:   ${TOTAL}"
echo -e "${CYAN}════════════════════════════════════════${NC}"

if [ "$FAIL" -gt 0 ]; then
    exit 1
fi
