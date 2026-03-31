---
date: 2026-03-31
topic: dogfood-ship
---

# Dogfood + Ship: Validate and Distribute Very Open Router

## Problem Frame

Very Open Router has 14 LLM providers, 490+ tests, caching, failover, rate limiting, shadow mode, and an admin console. None of it has been validated against real traffic. The builder has never used it as a daily tool. The remaining roadmap items (Docker distribution) would package something unproven.

The goal is to validate the gateway works under real conditions by dogfooding it for 2 weeks, then ship Docker images to GHCR so others can try it. The secondary goal is to produce structured evidence (metrics, benchmarks) that can back up claims in the README.

LiteLLM (41.7k stars) covers the same commodity gateway layer. Competing on features is not the path. The long-term differentiation opportunity is proving the gateway saves money (via Replay Lab, cost tracking), but that requires a working, validated foundation first. This plan establishes that foundation. Cost savings claims are deferred until measurement tooling exists.

## Requirements

**Dogfood Infrastructure**

- R1. Run Very Open Router locally via `make dev` (week 1) and `docker compose up` (week 2) as the daily LLM gateway for development work, routing real OpenAI/Anthropic SDK calls through `http://localhost:6001/v1`
- R2. Daily metrics snapshot script (`scripts/dogfood_snapshot.py`) that authenticates against the admin API (login via `POST /admin/api/login` with admin token, then use session cookie) and hits `/admin/api/health/latest`, `/admin/api/metrics/summary`, and cache stats endpoints. Appends a JSON line to a local file. Output must be both human-readable and machine-parseable (JSONL)
- R3. Latency overhead benchmark script (`scripts/benchmark_overhead.py`) that sends identical requests directly to a provider AND through the router, compares p50/p95 latency, and reports in both human-readable and JSONL formats
- R4. Chaos test script (`scripts/test_failover_chaos.py`) that misconfigures one provider in a failover chain (wrong API key), sends requests, and verifies: (a) request succeeds via fallback provider, (b) latency <5s, (c) no 500 errors returned

**Security**

- R5. Startup credential check in `app/main.py`: when admin routes are enabled (i.e., `ROUTER_ADMIN_TOKEN` is set), refuse to start if the token matches a known placeholder value (e.g., "change-me"). Proxy-only mode (token unset, admin disabled) continues to work as before. Check `ROUTER_COOKIE_SECRET` when admin is enabled; if missing, log a warning and generate an ephemeral secret so existing deployments upgrade gracefully. Note: ephemeral secret means sessions won't persist across container restarts.
- R6. Unit test for R5: verify app refuses to start with placeholder token, verify ephemeral secret generation when cookie secret is missing

**Release Automation**

- R7. GitHub Actions workflow triggered on semver git tag (e.g., `v0.3.0`): build Docker image, push to GHCR (`ghcr.io/macgngsta/very-open-router`), create GitHub Release with changelog notes derived from git log since last tag
- R8. Pin `uv` version in Dockerfile to a specific stable release (replace `ghcr.io/astral-sh/uv:latest` with a pinned version) for reproducible builds
- R9. Version discipline: single source of truth in `pyproject.toml`. `app/__init__.py` reads version from package metadata at import time instead of duplicating the string. Note: Dockerfile layer ordering must be restructured (app source must be present before `uv sync --no-editable`) or a fallback version string must be used if `importlib.metadata` is unavailable

**CI Improvements**

- R10. CI smoke test job in `.github/workflows/ci.yml`: spin up the router with a mock provider, send one streaming and one non-streaming request, verify response headers (`X-Router-Provider`, `X-Router-Cache`). Label as "smoke" not "e2e" to avoid confusion with existing test categories

**Community Readiness**

- R11. `CONTRIBUTING.md` covering: development setup, running tests, code style (ruff), PR process, and how to add a new provider adapter
- R12. GitHub issue templates (`.github/ISSUE_TEMPLATE/`): bug report template (with fields for provider, routing mode, expected vs actual behavior) and feature request template

**README Update**

- R13. After 2 weeks of dogfooding, update README with: real request count, cache hit rate, latency overhead numbers from benchmark, and a "validated through daily use" credibility section

## Success Criteria

- 2 weeks of daily usage without critical failures (critical = data loss, crashes requiring restart, incorrect routing causing API errors, or >30s latency spikes)
- At least 500 real requests routed (or 2 weeks of daily usage). If natural usage falls short, run synthetic workload to exercise failover and caching
- At least one failover chain exercised via chaos test (synthetic failure injection, not organic provider failure)
- Cache hit rate measured and documented
- GHCR images published and pullable via `docker pull ghcr.io/macgngsta/very-open-router:v0.3.0`
- Latency overhead benchmark produces concrete p50/p95 numbers

## Scope Boundaries

- No Helm chart (SQLite + process-local state is single-replica only; docker-compose is sufficient)
- No PostgreSQL support (deferred until horizontal scaling is needed)
- No Replay Lab / cost tracking (deferred until 2 weeks of dogfood data exists)
- No multi-arch Docker builds (optimize in a later iteration)
- No community outreach (HN, r/selfhosted) during dogfood phase
- Shadow mode `redact()` remains a no-op (acceptable for personal dogfooding; flag for multi-user deployments in docs)

## Key Decisions

- **Dogfood the real artifact**: Week 2 switches to `docker compose up` to validate the same image that gets published, not just the dev server (surfaced by independent Codex AI review during CEO plan validation)
- **Drop Helm chart**: Single-replica SQLite architecture makes Helm premature. Docker Compose is the deployment target. (surfaced by independent Codex AI review)
- **Chaos test over hoping for real failures**: Real traffic won't reliably generate 429/5xx/timeout. Synthetic failure injection is the only way to validate failover. (surfaced by independent Codex AI review)
- **Graceful credential upgrade**: Missing `ROUTER_COOKIE_SECRET` logs a warning + generates ephemeral secret rather than blocking startup, so existing deployments don't break on upgrade
- **Version single source of truth**: `pyproject.toml` owns the version string. `app/__init__.py` derives it via `importlib.metadata`

## Dependencies / Assumptions

- At least one active LLM provider API key (OpenAI, Anthropic, or similar) for real dogfooding
- GitHub repo has GHCR access enabled (default for public repos)
- `GITHUB_TOKEN` in Actions has `packages: write` permission for GHCR push

## Outstanding Questions

### Resolve Before Planning

(none)

### Deferred to Planning

- [Affects R1][Needs research] Does Claude Code support custom OpenAI-compatible base_url? If not, dogfood via custom scripts and Ollama only
- [Affects R7][Technical] What is the current stable uv version to pin in the Dockerfile?
- [Affects R10][Technical] Best approach for mock provider in CI smoke test: use respx (already a dev dependency) or a lightweight HTTP stub?
- [Affects R9][Technical] Confirm `importlib.metadata.version("very-open-router")` works correctly when running via `uv run` in the Docker container

## Next Steps

→ `/ce:plan` for structured implementation planning
