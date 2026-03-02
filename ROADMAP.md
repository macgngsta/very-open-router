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

- [ ] HTTP-level integration tests using mock provider backends (respx)
- [ ] Test passthrough mode: non-streaming and streaming
- [ ] Test failover chains: retry on 429/500, skip on 400/401
- [ ] Test health check lifecycle
- [ ] Test admin CRUD: providers, models, settings
- [ ] CI-friendly (no secrets needed)

### Response Caching
Cache identical requests to avoid redundant API calls. High impact for dev workflows where prompts are retried frequently.

- [ ] Exact-match cache keyed on (model, messages, temperature, tools)
- [ ] Configurable TTL per model/provider
- [ ] Cache hit/miss metrics in admin dashboard
- [ ] Bypass header (`X-Router-No-Cache: true`)
- [ ] Streaming-aware (cache assembled response, replay as stream)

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
