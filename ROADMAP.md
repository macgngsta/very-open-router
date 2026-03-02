# Very Open Router — Roadmap

Self-hosted LLM router. No markup on API calls, data stays in your VPC, works with local and cloud models.

## Current (v0.2)

- [x] OpenAI and Anthropic ingress protocols
- [x] Provider adapters: OpenAI, Anthropic, Gemini, Bedrock, Ollama, Internal/Custom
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
- [x] Makefile for dev workflow (`make test`, `make lint`, `make smoke`, etc.)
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
- [ ] Streaming-aware (cache assembled response, replay as stream)
- [ ] Per-model/provider TTL configuration via admin UI

### Token-Aware Rate Limiting
Pool multiple API keys per provider to multiply effective rate limits.

- [ ] Per-provider key pool (round-robin or least-loaded)
- [ ] Track TPM/RPM per key from provider response headers
- [ ] Backpressure: queue requests when all keys are near limit
- [ ] Admin UI to manage key pools

### Latency-Aware Failover
Polish existing failover with real-time latency signals from health checks.

- [ ] Track rolling p50/p95 latency per provider
- [ ] Auto-deprioritize providers with degraded latency
- [ ] Configurable latency threshold for failover trigger
- [ ] Expose latency stats in admin health dashboard

### One-Command Setup
Reduce time-to-running to under 60 seconds.

- [x] `make setup` bootstraps env + deps in one command
- [ ] `docker compose up` with sensible defaults
- [ ] First-run setup wizard in admin UI (enter keys, pick default provider)
- [ ] Pre-built Docker images on GHCR
- [ ] Helm chart for Kubernetes

### OpenTelemetry Integration
Export traces and metrics for teams with existing observability stacks.

- [ ] OTLP trace export (per-request spans with routing decisions)
- [ ] Prometheus metrics endpoint (`/metrics`)
- [ ] Configurable via env vars (`OTEL_EXPORTER_OTLP_ENDPOINT`)
- [ ] Trace context propagation to upstream providers

## Future

### Shadow Mode / A/B Testing
Send requests to multiple models, compare outputs without affecting production traffic.

- [ ] Shadow routing: primary response returned, shadow logged
- [ ] Side-by-side comparison UI in admin console
- [ ] Configurable sample rate
- [ ] Export comparison data for offline evaluation
