---
title: "feat: Dogfood + Ship — Validate and Distribute Very Open Router"
type: feat
status: completed
date: 2026-03-31
origin: docs/brainstorms/2026-03-31-dogfood-ship-requirements.md
---

# feat: Dogfood + Ship — Validate and Distribute Very Open Router

## Overview

Validate Very Open Router by dogfooding it for 2 weeks as a daily LLM gateway, then ship Docker images to GHCR. The plan adds: startup credential checks, version discipline, Dockerfile hardening, CI smoke test, release automation, dogfood tooling scripts (metrics snapshot, latency benchmark, chaos test), community docs, and a README update with real usage data.

## Problem Frame

Very Open Router has 14 providers, 490+ tests, and a full admin console — but zero real-world usage. This plan establishes the validated foundation required before any differentiation claims (cost savings, Replay Lab) can be made. (see origin: docs/brainstorms/2026-03-31-dogfood-ship-requirements.md)

## Requirements Trace

- R1. Dogfood locally via `make dev` (week 1) and `docker compose up` (week 2)
- R2. Daily metrics snapshot script with admin API auth
- R3. Latency overhead benchmark script
- R4. Chaos test script for failover validation
- R5. Startup credential check (admin-only scope, graceful cookie secret fallback)
- R6. Unit tests for R5
- R7. GitHub Actions release workflow (GHCR + GitHub Release)
- R8. Pin uv version in Dockerfile
- R9. Version discipline (single source of truth in pyproject.toml)
- R10. CI smoke test job
- R11. CONTRIBUTING.md
- R12. GitHub issue templates
- R13. README update with real dogfood data

## Scope Boundaries

- No Helm chart — SQLite + process-local state is single-replica only (see origin)
- No PostgreSQL support
- No Replay Lab / cost tracking
- No multi-arch Docker builds
- No community outreach during dogfood
- Shadow mode `redact()` remains a no-op

## Context & Research

### Relevant Code and Patterns

- `app/main.py:234-249` — Existing admin-optional startup logic. Admin routes conditionally registered when `ROUTER_ADMIN_TOKEN` is set. R5 must preserve this pattern.
- `app/admin/auth.py:62-93` — Admin auth: `require_auth` dependency on all admin API endpoints. Uses `TimestampSigner` with `ROUTER_COOKIE_SECRET`. Scripts (R2) must authenticate via `POST /admin/api/auth/login`.
- `app/admin/api_routes.py:188` — Login endpoint accepts admin token, sets session cookie.
- `app/admin/api_routes.py:276+` — Metrics endpoints: `/metrics/summary`, `/metrics/providers`, `/metrics/models`, `/metrics/errors`. All require auth.
- `app/admin/api_routes.py:1033` — Health endpoint: `/health/latest`.
- `app/config.py` — Settings dataclass with `router_admin_token` and `router_cookie_secret` fields.
- `app/providers/registry.py` — Plugin self-registration via `@register_provider`. CONTRIBUTING.md (R11) should reference this pattern.
- `app/routing/failover.py` — Failover strategy. R4 chaos test targets this codepath.
- `tests/conftest.py` — Test fixtures with isolated databases, auth env vars. R6 tests follow this pattern.
- `.github/workflows/ci.yml` — Existing lint + test jobs. R10 smoke test extends this file.
- `Dockerfile` — Current issue: `COPY app/` happens after `uv sync --no-editable`. R9 requires restructure.
- `pyproject.toml:3` and `app/__init__.py:3` — Both have `version = "0.2.1"`. R9 eliminates the duplication.

### Institutional Learnings

No prior `docs/solutions/` entries. This is the first planned release.

## Key Technical Decisions

- **R5 scope: admin-only, not universal:** The startup credential check only applies when `ROUTER_ADMIN_TOKEN` is set (admin mode). Proxy-only mode (token unset) continues to work. This preserves backward compatibility. (see origin)
- **R9 approach: importlib.metadata with Dockerfile restructure:** `importlib.metadata.version("very-open-router")` works in the current environment. The Dockerfile must be restructured to copy app source before `uv sync --no-editable` so the package metadata is available at build time.
- **R9 fallback:** If `importlib.metadata` raises `PackageNotFoundError` (e.g., dev environment without install), fall back to reading `pyproject.toml` directly via `tomllib`.
- **R2 auth: session cookie via login endpoint:** Scripts authenticate by POSTing the admin token to `/admin/api/auth/login`, then use the returned session cookie for subsequent requests. No new bearer token auth path needed.
- **R5 placeholder values:** Reject tokens matching (case-insensitive, stripped): `"change-me-to-a-secure-token"` (from `.env.example`), `"change-me"`, `"your-token-here"`, and any token shorter than 16 characters. Cookie secret placeholder: `"change-me-to-another-secret"`.
- **R10 mock provider: respx:** Already a dev dependency (`>=0.21.0`). Mock a single provider endpoint, register it in the provider registry, and route through it.
- **R8 uv pin: 0.10.4:** Current stable version. Pin via `COPY --from=ghcr.io/astral-sh/uv:0.10.4`.
- **Claude Code routing:** Claude Code uses Anthropic's API directly and does not support custom OpenAI-compatible base_url. Dogfooding uses custom Python scripts with OpenAI SDK + Ollama.

## Open Questions

### Resolved During Planning

- **importlib.metadata in Docker:** Works when app source is present before `uv sync`. Dockerfile restructure resolves this.
- **uv version to pin:** 0.10.4.
- **Mock provider for smoke test:** respx, already available.
- **Claude Code base_url:** Not supported. Dogfood via custom scripts and Ollama.

### Deferred to Implementation

- Whether the R7 workflow should validate GITHUB_TOKEN permissions before building. Try the simple approach first; add validation if it fails with a cryptic error.

## Implementation Units

### Dependency Graph

```mermaid
graph TB
    U1[Unit 1: Dockerfile + Version]
    U2[Unit 2: Startup Credential Check]
    U3[Unit 3: CI Smoke Test]
    U4[Unit 4: Release Workflow]
    U5[Unit 5: Dogfood Scripts]
    U6[Unit 6: Community Docs]

    U1 --> U4
    U2 --> U3
    U3 --> U4
    U1 -.-> U5
    U4 -.-> U6
```

Units 1-3 can be developed in parallel. Unit 4 depends on 1 and 3. Units 5-6 are independent.

---

- [ ] **Unit 1: Dockerfile Hardening + Version Discipline (R8, R9)**

**Goal:** Pin uv version for reproducible builds, restructure Dockerfile for importlib.metadata, eliminate version duplication.

**Requirements:** R8, R9

**Dependencies:** None

**Files:**
- Modify: `Dockerfile`
- Modify: `app/__init__.py`
- Modify: `pyproject.toml` (no content change, but verify build metadata)
- Test: `tests/unit/test_version.py`

**Approach:**
- Replace `ghcr.io/astral-sh/uv:latest` with `ghcr.io/astral-sh/uv:0.10.4` in both COPY lines
- Restructure layer ordering: copy `app/` before `uv sync --no-editable` so hatchling can build the package and metadata is installed
- In `app/__init__.py`, replace hardcoded `__version__ = "0.2.1"` with:
  - Try `importlib.metadata.version("very-open-router")`
  - Fallback: read from `pyproject.toml` via `tomllib` if metadata unavailable
- Verify Docker image builds and `python -c "from app import __version__; print(__version__)"` returns correct version

**Patterns to follow:**
- Existing `Dockerfile` structure (single-stage, uv-based)
- Python packaging conventions for `importlib.metadata` usage

**Test scenarios:**
- Happy path: `__version__` returns the correct version string matching pyproject.toml
- Edge case: When package metadata is unavailable (e.g., uninstalled dev env), fallback reads from pyproject.toml
- Integration: Docker image builds successfully and version is correct inside the container

**Verification:**
- `docker build .` succeeds
- `docker run --rm <image> python -c "from app import __version__; print(__version__)"` prints the pyproject.toml version
- No hardcoded version string in `app/__init__.py`

---

- [ ] **Unit 2: Startup Credential Check (R5, R6)**

**Goal:** Refuse to start with placeholder admin token when admin is enabled. Generate ephemeral cookie secret with warning when missing.

**Requirements:** R5, R6

**Dependencies:** None

**Files:**
- Modify: `app/main.py` (lifespan function, around line 234)
- Test: `tests/unit/test_startup_credentials.py`

**Approach:**
- In the existing `if settings.router_admin_token:` block (line 234), add a check: if the token value matches known placeholders (check `.env.example` for the actual strings), raise a startup error with a clear message
- Below the token check, check `settings.router_cookie_secret`. If empty/None: log a warning ("ROUTER_COOKIE_SECRET not set; generating ephemeral secret. Sessions will not persist across restarts."), generate via `secrets.token_urlsafe(32)`, and set it on the settings object
- Proxy-only mode (admin token unset) is not affected — the entire block is inside `if settings.router_admin_token:`

**Patterns to follow:**
- Existing startup logging pattern in `app/main.py` lifespan function
- `app/admin/auth.py` for how cookie secret is consumed

**Test scenarios:**
- Happy path: App starts normally with a non-placeholder admin token and a set cookie secret
- Error path: App refuses to start when admin token is set to "change-me-to-a-secure-token" (the .env.example placeholder)
- Error path: App refuses to start when admin token is set to "change-me" or any token shorter than 16 characters
- Happy path: App starts in proxy-only mode (no admin token set) without any credential checks
- Edge case: App starts with admin token set but no cookie secret — logs warning, generates ephemeral secret, admin routes work
- Integration: After ephemeral secret generation, session cookie signing/verification works for at least one request

**Verification:**
- `ROUTER_ADMIN_TOKEN=change-me make dev` fails with a clear error message
- `make dev` (no token) starts in proxy-only mode
- `ROUTER_ADMIN_TOKEN=real-token make dev` starts normally (with or without cookie secret)

---

- [ ] **Unit 3: CI Smoke Test (R10)**

**Goal:** Add a smoke test job to CI that verifies the router starts, accepts requests, and returns expected headers.

**Requirements:** R10

**Dependencies:** Unit 2 (credential check must be in place so smoke test uses a real token)

**Files:**
- Modify: `.github/workflows/ci.yml`
- Create: `tests/smoke/test_smoke.py`
- Create: `tests/smoke/__init__.py`
- Create: `tests/smoke/conftest.py`

**Approach:**
- New `smoke` job in ci.yml, after lint and test jobs
- The smoke test uses respx to mock a single OpenAI-compatible provider endpoint
- Starts the router in-process via `TestClient` (httpx async client with the FastAPI app)
- Sends one non-streaming and one streaming chat completion request
- Asserts: response status 200, `X-Router-Provider` header present, response body has expected structure
- Place in `tests/smoke/` (not `tests/e2e/`) to avoid confusion with existing test categories

**Patterns to follow:**
- Existing `tests/integration/test_core_flows.py` for how to mock providers with respx
- Existing `tests/conftest.py` for test database setup

**Test scenarios:**
- Happy path: Non-streaming request returns 200 with `X-Router-Provider` header and valid response body
- Happy path: Streaming request returns 200 with SSE chunks and `X-Router-Provider` header
- Error path: Request to an unconfigured model returns 404 or appropriate error

**Verification:**
- `uv run pytest tests/smoke/ -x -q` passes locally
- CI smoke job passes on a PR

---

- [ ] **Unit 4: Release Workflow (R7)**

**Goal:** Automate Docker image build and GitHub Release creation on semver tag push.

**Requirements:** R7

**Dependencies:** Unit 1 (Dockerfile must be hardened), Unit 3 (smoke test should be in CI)

**Files:**
- Create: `.github/workflows/release.yml`

**Approach:**
- Trigger: `on: push: tags: ['v*']`
- Steps: checkout, setup Docker buildx, login to GHCR via `GITHUB_TOKEN`, build and push image tagged with both the semver tag and `latest`, create GitHub Release via `softprops/action-gh-release` with auto-generated changelog from git log
- Use `actions/checkout@v4`, `docker/setup-buildx-action@v3`, `docker/login-action@v3`, `docker/build-push-action@v5`, `softprops/action-gh-release@v2`
- Pin all action versions (no `@latest`)
- Single-arch (linux/amd64) build only per scope boundaries

**Patterns to follow:**
- Existing `.github/workflows/ci.yml` for job structure and uv setup

**Test scenarios:**

Test expectation: none — this is CI/CD configuration. Verified by tagging and observing the workflow run.

**Verification:**
- Push a test tag (e.g., `v0.3.0-rc.1`), observe the workflow succeeds
- `docker pull ghcr.io/macgngsta/very-open-router:v0.3.0-rc.1` works
- GitHub Release is created with changelog content

---

- [ ] **Unit 5: Dogfood Scripts (R2, R3, R4)**

**Goal:** Create the three dogfood tooling scripts: daily metrics snapshot, latency benchmark, and chaos test.

**Requirements:** R2, R3, R4

**Dependencies:** None (can be developed in parallel with other units, but requires a running router to test)

**Files:**
- Create: `scripts/dogfood_snapshot.py`
- Create: `scripts/benchmark_overhead.py`
- Create: `scripts/test_failover_chaos.py`

**Approach:**

*dogfood_snapshot.py (R2):*
- Accept router URL and admin token as CLI args or env vars
- Login via `POST /admin/api/auth/login` with admin token, store session cookie
- Hit `/admin/api/health/latest` and `/admin/api/metrics/summary`
- Append one JSONL line to `data/dogfood-metrics.jsonl` with timestamp, request count, cache stats, error count, provider distribution
- Print human-readable summary to stdout
- Exit 1 with clear message on connection refused or auth failure

*benchmark_overhead.py (R3):*
- Accept provider API key, model name, router URL as args
- Send N identical requests (default 20) directly to provider and through router
- Calculate p50, p95, avg for both paths
- Report delta as human-readable table and append JSONL summary
- Use `httpx` (already a dependency) for requests

*test_failover_chaos.py (R4):*
- Accept router URL and admin token as args
- Via admin API: create a failover chain with 2 providers, misconfigure the first (wrong API key)
- Send 5 requests through the router
- Assert: all succeed via second provider, all return 200, p95 latency <5s
- Clean up: restore original provider config
- Use `httpx` for requests

**Patterns to follow:**
- Existing `scripts/` directory for script placement
- Existing `test_api_endpoints.sh` for CLI testing patterns
- `app/admin/api_routes.py` for available admin API endpoints

**Test scenarios:**
- R2 happy path: Snapshot script connects, authenticates, collects metrics, appends JSONL
- R2 error path: Script exits 1 with message when router is not running
- R2 error path: Script exits 1 with hint when auth fails (wrong token)
- R3 happy path: Benchmark produces p50/p95 comparison table with measurable overhead
- R3 error path: Script reports which provider failed if direct call errors
- R4 happy path: All requests succeed via fallback provider after primary is misconfigured
- R4 edge case: Verify request log shows the primary attempt failed and secondary succeeded

**Verification:**
- Each script runs successfully against a locally running router
- `data/dogfood-metrics.jsonl` is created and parseable
- Benchmark produces numeric p50/p95 values
- Chaos test passes with all 5 requests returning 200

---

- [ ] **Unit 6: Community Docs + README Prep (R11, R12, R13)**

**Goal:** Add CONTRIBUTING.md, issue templates, and prepare README structure for post-dogfood data.

**Requirements:** R11, R12, R13

**Dependencies:** None (can be done at any time)

**Files:**
- Create: `CONTRIBUTING.md`
- Create: `.github/ISSUE_TEMPLATE/bug_report.md`
- Create: `.github/ISSUE_TEMPLATE/feature_request.md`
- Modify: `README.md` (add placeholder section for dogfood data, to be filled after 2 weeks)

**Approach:**

*CONTRIBUTING.md (R11):*
- Development setup: `make setup && make dev`
- Running tests: `make test`, `make lint`, `make smoke`
- Code style: ruff (format + lint), configured in pyproject.toml
- PR process: fork, branch, test, PR against main
- Adding a provider: create file in `app/providers/`, implement `ProviderAdapter` interface, use `@register_provider` decorator, add test. Reference `app/providers/openai.py` as example.
- Note about shadow mode redact() being a no-op for personal use

*Issue templates (R12):*
- Bug report: provider name, routing mode, steps to reproduce, expected vs actual, logs
- Feature request: use case, proposed solution, alternatives considered

*README prep (R13):*
- Add a "Validation" section with placeholder text: "This section will be updated with real usage data after the dogfood period."
- Structure for: request count, cache hit rate, latency overhead, uptime

**Patterns to follow:**
- Existing `README.md` structure and tone
- Existing `QUICKSTART.md` for setup instructions

**Test scenarios:**

Test expectation: none — these are documentation files with no behavioral changes.

**Verification:**
- CONTRIBUTING.md renders correctly on GitHub
- Issue templates appear in the "New Issue" dropdown on GitHub
- README placeholder section is present

## System-Wide Impact

- **Interaction graph:** R5 modifies the startup path in `app/main.py` lifespan, which affects all subsequent route registration. The credential check must run before admin route registration. R9 changes how `__version__` is resolved, which may affect any code importing it (check for `from app import __version__` usage).
- **Error propagation:** R5 startup failure should raise a clear exception that prevents `uvicorn` from starting. It should NOT be a silent warning that allows the app to run with a compromised admin token.
- **State lifecycle risks:** Ephemeral cookie secret (R5) means admin sessions are invalidated on every container restart during week 2 Docker dogfood. This is acceptable and documented.
- **API surface parity:** No new API endpoints. Existing endpoints unchanged. Scripts (R2-R4) are consumers, not producers.
- **Integration coverage:** The CI smoke test (R10) validates the request-to-response path through the router but does NOT test failover, caching, or shadow mode. Those are covered by existing integration tests and the chaos test (R4).
- **Unchanged invariants:** All 14 provider adapters, the routing engine, cache, rate limiter, shadow mode, and admin UI are unchanged. This plan adds tooling around them, not modifications to them.

## Risks & Dependencies

| Risk | Mitigation |
|------|------------|
| Dockerfile restructure breaks layer caching | Accept the tradeoff: app source changes invalidate the dependency layer. Alternative: multi-stage build (more complexity, defer if layer caching is not a bottleneck) |
| importlib.metadata fails in some edge case | Fallback to tomllib pyproject.toml reading |
| GHCR push fails due to token permissions | Document required permissions in release workflow comments. Try simple approach first. |
| Dogfood produces <500 requests in 2 weeks | Run synthetic workload via benchmark script to exercise caching and failover |
| R4 chaos test only covers 401 failure mode | Acceptable for v0.3.0. Document that 429/503/timeout chaos testing is future work. |

## Sources & References

- **Origin document:** [docs/brainstorms/2026-03-31-dogfood-ship-requirements.md](docs/brainstorms/2026-03-31-dogfood-ship-requirements.md)
- **CEO plan:** ~/.gstack/projects/macgngsta-very-open-router/ceo-plans/2026-03-31-dogfood-ship.md
- **Design doc:** ~/.gstack/projects/macgngsta-very-open-router/gregtam-main-design-20260331-131847.md
- Related code: `app/main.py`, `app/admin/auth.py`, `app/admin/api_routes.py`, `Dockerfile`, `.github/workflows/ci.yml`
