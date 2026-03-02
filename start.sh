#!/usr/bin/env bash
set -euo pipefail

# Very Open Router — one-command bootstrap and launch
# Usage: ./start.sh

BLUE='\033[0;34m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

info()  { echo -e "${BLUE}==>${NC} $1"; }
ok()    { echo -e "${GREEN}==>${NC} $1"; }
warn()  { echo -e "${YELLOW}==>${NC} $1"; }
fail()  { echo -e "${RED}==>${NC} $1"; exit 1; }

# --- Check prerequisites ---------------------------------------------------

if command -v mise &>/dev/null; then
    info "Installing tools via mise..."
    mise install --yes 2>/dev/null || true
elif ! command -v uv &>/dev/null; then
    fail "Neither mise nor uv found. Install mise (https://mise.jdx.dev) or uv (https://docs.astral.sh/uv)"
fi

if ! command -v uv &>/dev/null; then
    fail "uv not found. Run 'mise install' or install uv: https://docs.astral.sh/uv"
fi

# --- Install dependencies ---------------------------------------------------

info "Syncing dependencies..."
uv sync --quiet

# --- Create .env if missing -------------------------------------------------

if [ ! -f .env ]; then
    warn ".env not found — creating from .env.example with secure tokens"
    if [ -f .env.example ]; then
        cp .env.example .env
    else
        touch .env
    fi

    ADMIN_TOKEN=$(python3 -c "import secrets; print(secrets.token_urlsafe(32))")
    COOKIE_SECRET=$(python3 -c "import secrets; print(secrets.token_urlsafe(32))")

    if grep -q "^ROUTER_ADMIN_TOKEN=change-me" .env 2>/dev/null; then
        sed -i.bak "s|^ROUTER_ADMIN_TOKEN=.*|ROUTER_ADMIN_TOKEN=${ADMIN_TOKEN}|" .env
        sed -i.bak "s|^ROUTER_COOKIE_SECRET=.*|ROUTER_COOKIE_SECRET=${COOKIE_SECRET}|" .env
        rm -f .env.bak
    elif ! grep -q "^ROUTER_ADMIN_TOKEN" .env; then
        echo "ROUTER_ADMIN_TOKEN=${ADMIN_TOKEN}" >> .env
        echo "ROUTER_COOKIE_SECRET=${COOKIE_SECRET}" >> .env
    fi

    ok "Created .env with auto-generated credentials"
    echo ""
    echo "  Admin token:   ${ADMIN_TOKEN}"
    echo "  Cookie secret: ${COOKIE_SECRET}"
    echo ""
    warn "Edit .env to add your provider API keys before using LLM endpoints"
fi

# --- Create data directory --------------------------------------------------

mkdir -p data

# --- Launch -----------------------------------------------------------------

echo ""
ok "Starting Very Open Router on http://localhost:5001"
ok "Admin console: http://localhost:5001/admin"
echo ""

exec uv run uvicorn app.main:app --reload --port 5001
