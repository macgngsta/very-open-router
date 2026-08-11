# Very Open Router — Roadmap

Self-hosted LLM router. No markup on API calls, data stays in your VPC, works with local and cloud models.

## Current (v0.2)

- [x] OpenAI and Anthropic ingress protocols
- [x] Provider adapters: OpenAI, Anthropic, Gemini, Bedrock, Ollama, plus OpenAI-compatible (Azure OpenAI, Groq, Together, Fireworks, Mistral, DeepSeek, xAI, OpenRouter) and Internal/Custom
- [x] Passthrough, failover, and smart routing modes
- [x] Admin console with provider/model management
- [x] Health checks with adapter caching
- [x] API key management (multi-tenant)
- [x] Request logging and metrics
- [x] Hot-reload configuration from DB
- [x] Light/dark theme

## Next Up

### Integration Testing Foundation
Before adding features, validate the core product works end-to-end with automated tests that don't require real API keys.

- [x] HTTP-level integration tests using mock provider backends (respx)
- [x] Test passthrough mode: non-streaming and streaming
- [x] Test failover chains: retry on 429/500, skip on 400/401
- [x] Test X-Router-* response headers
- [x] Test admin CRUD: providers, models, settings
- [x] CI-friendly (no secrets needed)
- [x] Makefile for dev workflow (`make test`, `make lint`, `uv run pytest tests/smoke/`, etc.)
- [x] Smoke test script for live router (`scripts/smoke_test.sh`)

### Response Caching
Cache identical requests to avoid redundant API calls. High impact for dev workflows where prompts are retried frequently.

- [x] Exact-match cache keyed on (model, messages, temperature, tools)
- [x] Configurable TTL per entry (default 5 min)
- [x] Cache hit/miss metrics via admin API (`/admin/api/cache/stats`)
- [x] Bypass header (`X-Router-No-Cache: true`)
- [x] `X-Router-Cache: hit|miss` response header
- [x] LRU eviction with configurable max entries
- [x] Admin cache clear endpoint (`/admin/api/cache/clear`)
- [x] Streaming-aware (assemble streamed response, cache, replay as SSE stream)
- [x] Per-model/provider TTL configuration via admin UI

### Token-Aware Rate Limiting
Per-provider RPM/TPM tracking with backpressure.

- [x] Sliding-window RPM and TPM counters per provider
- [x] Configurable limits via provider config (`rate_limit_rpm`, `rate_limit_tpm`)
- [x] Automatic 429 rejection with Retry-After when limits exceeded
- [x] Token recording on every request (streaming + non-streaming)
- [x] Admin API: `GET /admin/api/ratelimit/stats`
- [x] Per-provider key pool (round-robin multiple API keys)
- [x] Admin API for key pool management (`/admin/api/keypool`)

### Latency-Aware Failover
Real-time latency signals from health checks feed into routing decisions.

- [x] Rolling 5-minute window with p50/p95/avg per provider
- [x] Auto-deprioritize providers with degraded p95 latency in failover chains
- [x] Configurable latency threshold (`routing.failover.latency_threshold_ms`, default 5000ms)
- [x] Rolling latency feeds into smart-mode candidate scoring
- [x] Admin API: `GET /admin/api/latency/stats`
- [x] Latency p50/p95 and rate-limit usage in admin dashboard health table

### One-Command Setup
Reduce time-to-running to under 60 seconds.

- [x] `make setup` bootstraps env + deps in one command
- [x] `docker compose up` with healthcheck and sensible defaults
- [x] `.dockerignore` for lean builds
- [x] `.env.example` with all 14 providers documented
- [x] First-run setup wizard in admin UI (enter keys, pick default provider)
- [ ] Pre-built Docker images on GHCR
- [ ] Helm chart for Kubernetes

### OpenTelemetry Integration
Export traces and metrics for teams with existing observability stacks.

- [x] OTLP trace export (per-request spans with routing decisions, provider, model, attempts)
- [x] Prometheus metrics endpoint (`/metrics`)
- [x] Prometheus counters: `router_requests_total`, `router_errors_total`, `router_cache_operations_total`
- [x] Prometheus histograms: `router_request_duration_seconds`, `router_provider_latency_seconds`
- [x] Prometheus gauge: `router_providers_healthy`
- [x] Configurable via env vars (`OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME`)
- [x] Auto-instrumentation of FastAPI routes via `opentelemetry-instrumentation-fastapi`
- [x] Trace context propagation to upstream providers (W3C `traceparent` header)

### Shadow Mode / A/B Testing
Send requests to multiple models, compare outputs without affecting production traffic.

- [x] Shadow routing: primary response returned, shadow logged in background
- [x] Dedicated `shadow_experiments` and `shadow_results` tables with full metadata
- [x] One-row-per-comparison schema (request context + primary + shadow side-by-side)
- [x] Side-by-side comparison UI in admin console (`/admin/shadow`)
- [x] Configurable sample rate, model filter, ingress filter
- [x] Experiment CRUD API (`/admin/api/shadow/experiments`)
- [x] Aggregate stats per experiment (latency, tokens, error rates)
- [x] PII redaction hook (`redact()`) — pass-through by default, drop-in replacement ready
- [x] Export comparison data for offline evaluation (CSV/JSON download via `/admin/api/shadow/export`)

## Future

- [ ] Pre-built Docker images on GHCR (GitHub Actions workflow to build + push on tag)
- [ ] Helm chart for Kubernetes
- [ ] Migrate admin UI to the Starlette 1.0 `TemplateResponse(request, name, context)` API and lift the `starlette<1.0` pin in `pyproject.toml`
