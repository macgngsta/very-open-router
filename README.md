# Very Open Router

A self-hosted LLM gateway that routes requests across multiple providers with intelligent failover, response caching, and a built-in admin console. Your API keys, your infrastructure, your data.

## Why Very Open Router?

| | Very Open Router | OpenRouter | Portkey |
|---|---|---|---|
| **Hosting** | Self-hosted (your VPC) | SaaS (their servers) | SaaS / self-hosted enterprise |
| **Data privacy** | Requests never leave your infra | All traffic proxied through third party | All traffic proxied through third party |
| **Cost** | Free, no per-request markup | Per-token markup on every call | Free tier (10k req/mo), then paid |
| **Local models** | Ollama, any OpenAI-compatible server | Cloud models only | Cloud models only |
| **Vendor lock-in** | None — standard OpenAI/Anthropic SDKs | Proprietary SDK recommended | Proprietary SDK required |
| **Response caching** | Built-in LRU cache with TTL | Not available | Available on paid plans |
| **Observability** | Built-in dashboard + request logs | Dashboard (SaaS) | Dashboard (SaaS) |
| **Setup** | `make setup && make dev` | Create account, get API key | Create account, get API key |

**In short:** Very Open Router gives you the routing, caching, and observability of a managed service while keeping everything on your own machines. No signup, no per-request fees, no data leaving your network.

## Features

- **14 providers**: OpenAI, Anthropic, Google Gemini, AWS Bedrock, Ollama, Azure OpenAI, Groq, Together, Fireworks, Mistral, DeepSeek, xAI, OpenRouter, and any OpenAI-compatible endpoint
- **Dual ingress**: Drop-in replacement for both the OpenAI and Anthropic SDKs
- **3 routing modes**: Passthrough, failover with automatic retry, and smart tier-based routing
- **Response caching**: LRU cache with TTL and per-model/provider TTL overrides, bypass header, streaming replay
- **Latency-aware failover**: Rolling p50/p95 latency tracking, auto-deprioritize slow providers
- **Rate limiting**: Per-provider RPM/TPM sliding-window counters with automatic 429 + Retry-After
- **API key pool**: Round-robin multiple API keys per provider with weighted selection, 429 cooldowns, and auto-disable on auth errors
- **Shadow mode / A/B testing**: Run experiments comparing models side-by-side without affecting production traffic
- **Admin console**: Web UI for providers, models, routing, settings, health, shadow experiments, and request logs
- **First-run setup wizard**: Guided onboarding when no providers are configured
- **Hot-reload config**: Change settings in the admin UI — no restarts needed
- **Health monitoring**: Continuous provider health checks with latency tracking
- **Observability**: Optional OpenTelemetry traces (OTLP export) and Prometheus metrics endpoint; built-in internal metrics always active
- **Request logging**: Every request logged with routing metadata, latency, and token counts
- **Multi-tenant**: API key management with per-key quotas
- **Streaming**: Full SSE streaming for both OpenAI and Anthropic formats, cached stream replay
- **X-Router headers**: Every response includes `X-Router-Provider`, `X-Router-Cache`, `X-Router-Latency-Ms`, etc.
- **490+ tests**: Unit, integration, and smoke tests — CI-friendly, no API keys needed

## Quick Start

```bash
git clone https://github.com/macgngsta/very-open-router.git
cd very-open-router
./start.sh         # installs deps, creates .env, starts server
```

Or step by step:

```bash
make setup         # uv sync + create .env with secure tokens
# Edit .env — add at least one provider API key
make dev           # start on http://localhost:6001 with hot-reload
```

Then point any OpenAI SDK at the router:

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://localhost:6001/v1",
    api_key="your-api-key"
)

response = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Hello!"}]
)
print(response.choices[0].message.content)
```

Open **http://localhost:6001/admin** to access the dashboard.

## Route AI Coding Tools Through the Gateway

Very Open Router works as a drop-in proxy for any tool that supports custom API base URLs. Route your daily development tools through the gateway to get caching, failover, rate limiting, and request logging for free.

### Claude Code

```bash
ANTHROPIC_BASE_URL=http://localhost:6001 claude
```

Or make it permanent in `~/.claude/settings.json`:

```json
{
  "env": {
    "ANTHROPIC_BASE_URL": "http://localhost:6001"
  }
}
```

Every Claude Code API call routes through Very Open Router. Check the admin dashboard to see requests, cache hits, and latency.

> **Note:** When using a non-first-party host, Claude Code disables MCP tool search by default. Set `ENABLE_TOOL_SEARCH=true` to re-enable it.

### Cursor / Windsurf / Continue

Most AI-powered IDEs support custom OpenAI-compatible endpoints:

**Cursor:** Settings > Models > OpenAI API Base URL > `http://localhost:6001/v1`

**Continue (VS Code):** In `~/.continue/config.json`:

```json
{
  "models": [{
    "provider": "openai",
    "model": "gpt-4o",
    "apiBase": "http://localhost:6001/v1",
    "apiKey": "your-api-key"
  }]
}
```

### aider

```bash
OPENAI_API_BASE=http://localhost:6001/v1 aider
```

### OpenAI Python/Node SDK

```bash
export OPENAI_BASE_URL=http://localhost:6001/v1
# Any script using the OpenAI SDK will now route through the gateway
python my_script.py
```

### Anthropic Python SDK

```bash
export ANTHROPIC_BASE_URL=http://localhost:6001
# Any script using the Anthropic SDK will now route through the gateway
python my_script.py
```

### Any OpenAI-compatible CLI tool

Most tools that call the OpenAI API respect `OPENAI_BASE_URL`:

```bash
export OPENAI_BASE_URL=http://localhost:6001/v1
export OPENAI_API_KEY=your-api-key
# Now use your tool normally
```

## Using Docker

```bash
docker compose up -d
```

Or build manually:

```bash
docker build -t very-open-router .
docker run -d -p 6001:6001 -v $(pwd)/data:/data --env-file .env very-open-router
```

## Configuration

### Environment Variables

Edit `.env` with your provider keys. Only configure the providers you need:

```bash
# Required
ROUTER_ADMIN_TOKEN=<secure-token>      # Admin console login
ROUTER_COOKIE_SECRET=<secure-secret>   # Session signing

# Providers (enable what you have keys for)
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
GEMINI_API_KEY=AIza...
GROQ_API_KEY=gsk_...
TOGETHER_API_KEY=...
DEEPSEEK_API_KEY=sk-...

# AWS Bedrock (uses boto3 credential chain)
AWS_PROFILE=my-profile          # or explicit keys:
# AWS_ACCESS_KEY_ID=...
# AWS_SECRET_ACCESS_KEY=...
AWS_REGION=us-east-1

# Local models
OLLAMA_BASE_URL=http://localhost:11434

# Disable providers you don't use
ANTHROPIC_ENABLED=false
BEDROCK_ENABLED=false
```

Generate secure tokens:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

### Routing Modes

| Mode | Behavior | Best for |
|---|---|---|
| **passthrough** (default) | Routes directly to the configured provider | Simple setups, dedicated providers |
| **failover** | Tries providers in priority order, retries on 429/5xx | High availability |
| **smart** | Classifies complexity, scores candidates by cost/latency/errors | Cost optimization |

Set the mode globally in the admin console, or per-ingress, or per-request.

### Response Caching

Both streaming and non-streaming responses are cached in-memory (LRU, default 5-minute TTL). Identical requests return instantly from cache; streamed responses are reassembled and replayed as SSE.

Per-model or per-provider TTL overrides can be configured in the admin Settings page (e.g., `model:gpt-4o` = 60s, `provider:openai` = 120s).

```bash
# Bypass cache for a specific request
curl ... -H "X-Router-No-Cache: true"
```

Response headers show cache status:

```
X-Router-Cache: hit
X-Router-Cache-Age-Ms: 2340
```

Admin API for cache management:

```bash
# View cache stats
curl -b "admin_session=..." http://localhost:6001/admin/api/cache/stats

# Clear cache
curl -X POST -b "admin_session=..." http://localhost:6001/admin/api/cache/clear

# Get/set TTL overrides
curl -b "admin_session=..." http://localhost:6001/admin/api/cache/ttl-overrides
curl -X PUT -b "admin_session=..." http://localhost:6001/admin/api/cache/ttl-overrides \
  -H "Content-Type: application/json" \
  -d '{"model:gpt-4o": 60, "provider:openai": 120}'
```

## Client Compatibility

### OpenAI SDK

```python
from openai import OpenAI

client = OpenAI(base_url="http://localhost:6001/v1", api_key="your-key")

# Non-streaming
response = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Hello!"}]
)

# Streaming
for chunk in client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Count to 5"}],
    stream=True
):
    if chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="")
```

### Anthropic SDK

```python
import anthropic

client = anthropic.Anthropic(base_url="http://localhost:6001", api_key="your-key")

response = client.messages.create(
    model="claude-sonnet-4-20250514",
    max_tokens=1024,
    messages=[{"role": "user", "content": "Hello!"}]
)
```

### curl

```bash
curl http://localhost:6001/v1/chat/completions \
  -H "Authorization: Bearer your-key" \
  -H "Content-Type: application/json" \
  -d '{"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "Hello"}]}'
```

## Development

### Setup

Requires [uv](https://docs.astral.sh/uv/) (the project's package manager):

```bash
uv sync             # install all deps from lockfile
make dev            # start dev server with hot-reload
```

### Testing

```bash
make test           # run all tests (490+, no API keys needed)
make test-parallel  # run tests in parallel (pytest-xdist)
make test-cov       # tests with coverage report
```

The integration tests use `respx` to mock provider HTTP calls, so they run entirely offline. CI runs on every PR via GitHub Actions.

### Code Quality

```bash
make lint           # ruff linter (E, F, I, UP, B, SIM, RUF rules)
make fmt            # auto-format with ruff
make typecheck      # pyright type checking
make check          # lint + typecheck + tests
```

### All Make Targets

```
make help           # show all commands
make install        # uv sync (install deps)
make sync           # uv lock + sync
make lock           # regenerate lockfile
make dev            # dev server (with reload)
make test           # all tests
make test-parallel  # parallel tests (pytest-xdist)
make test-cov       # tests with coverage
make lint           # run linter
make fmt            # auto-format code
make typecheck      # pyright type checking
make check          # lint + typecheck + tests
make docker         # build Docker image
```

### Smoke Testing a Live Router

The smoke test script validates a running router with curl:

```bash
# Basic (just connectivity + health)
bash scripts/smoke_test.sh

# Full (with chat completions and admin checks)
API_KEY=vor_xxx ADMIN_TOKEN=yyy bash scripts/smoke_test.sh

# Custom URL
ROUTER_URL=http://myhost:9000 bash scripts/smoke_test.sh
```

## Production Deployment

### With Docker

```bash
docker compose up -d
```

The `docker-compose.yml` mounts a persistent volume for the SQLite databases. Configure provider keys in `.env`.

### Without Docker

```bash
uv sync --no-dev
uv run uvicorn app.main:app --host 0.0.0.0 --port 6001 --workers 2
```

For higher concurrency, adjust workers:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 6001 --workers 4
```

### Behind a Reverse Proxy (nginx)

```nginx
upstream router {
    server 127.0.0.1:6001;
}

server {
    listen 443 ssl;
    server_name llm.example.com;

    location / {
        proxy_pass http://router;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_buffering off;           # required for SSE streaming
        proxy_cache off;
        proxy_read_timeout 300s;       # LLM responses can be slow
    }
}
```

### Health Checks

```bash
# Liveness probe
curl http://localhost:6001/healthz

# Provider health
curl http://localhost:6001/health/strategies
```

### Monitoring

- **Admin dashboard**: `http://localhost:6001/admin` — real-time metrics, request logs, provider health, latency tracking
- **Request logs**: Stored in SQLite with full routing metadata
- **Cache stats**: `GET /admin/api/cache/stats` — hit rate, entry count, evictions
- **Prometheus** (optional): Set `PROMETHEUS_ENABLED=true` to expose `/metrics` with standard counters, histograms, and gauges
- **OpenTelemetry** (optional): Set `OTEL_EXPORTER_OTLP_ENDPOINT` to export per-request traces via OTLP; `traceparent` headers propagated to upstream providers
- **Internal metrics**: Always-on SQLite counters with Prometheus-compatible naming, viewable in admin dashboard

## API Endpoints

| Endpoint | Description |
|---|---|
| `GET /healthz` | Liveness check |
| `GET /health/strategies` | Provider health status |
| `POST /v1/chat/completions` | OpenAI chat completions |
| `GET /v1/models` | List available models |
| `POST /v1/messages` | Anthropic messages |
| `POST /v1/messages/count_tokens` | Anthropic token counting |
| `GET /admin` | Admin dashboard |
| `GET /admin/shadow` | Shadow mode experiments and results |
| `GET /admin/setup` | First-run setup wizard |
| `GET /admin/api/cache/stats` | Cache statistics |
| `POST /admin/api/cache/clear` | Clear response cache |
| `GET/PUT /admin/api/cache/ttl-overrides` | Per-model/provider cache TTL |
| `GET /admin/api/providers` | List providers |
| `GET /admin/api/settings` | List settings |
| `GET /admin/api/metrics/dashboard` | Dashboard metrics |
| `GET /admin/api/latency/stats` | Per-provider latency (p50/p95/avg) |
| `GET /admin/api/ratelimit/stats` | Rate limit usage per provider |
| `GET/POST/PUT/DELETE /admin/api/shadow/experiments` | Shadow experiment CRUD |
| `GET /admin/api/shadow/results` | Shadow comparison results |
| `GET /admin/api/shadow/export` | Export results (JSON/CSV) |
| `GET/POST/DELETE /admin/api/keypool` | API key pool management |
| `GET /admin/api/keypool/stats` | Key pool status |
| `GET /metrics` | Prometheus metrics (when enabled) |

See [docs/API_REFERENCE.md](docs/API_REFERENCE.md) for the complete API.

## Project Structure

```
app/
├── api/               # Ingress routes (OpenAI, Anthropic)
├── admin/             # Admin console (web UI + API)
├── routing/           # Routing engine (smart, failover, passthrough)
├── providers/         # Provider adapters (14 providers, plugin architecture)
├── models/            # Pydantic models (canonical, OpenAI, Anthropic)
├── migrations/        # Database schema migrations
├── cache.py           # Response cache (LRU + TTL + per-model overrides)
├── config.py          # Environment settings
├── config_manager.py  # Hot-reload config from DB
├── db.py              # SQLite setup and queries
├── health.py          # Provider health probes
├── key_pool.py        # API key pool (round-robin, weighted, cooldowns)
├── latency_tracker.py # Rolling p50/p95/avg latency per provider
├── shadow.py          # Shadow mode / A/B testing engine
├── logging_config.py  # Structured logging (structlog)
├── telemetry.py       # OpenTelemetry + Prometheus (optional)
└── main.py            # FastAPI application

tests/
├── integration/       # Full HTTP flow tests (mocked providers)
├── unit/              # Isolated unit tests
├── e2e/               # Live E2E tests (require running server)
└── test_*.py          # Feature-level tests

scripts/
├── smoke_test.sh      # curl-based live router validation
├── provider_switch_test.py  # Provider hot-swap test harness
└── create_test_api_key.py   # Generate test API keys
```

## Documentation

| Doc | Description |
|---|---|
| [QUICKSTART.md](QUICKSTART.md) | Get running in 5 minutes |
| [DEVELOPMENT.md](DEVELOPMENT.md) | Developer workflow guide |
| [ROADMAP.md](ROADMAP.md) | Feature roadmap |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System architecture |
| [docs/PROVIDERS.md](docs/PROVIDERS.md) | Provider setup guide |
| [docs/ADDING_PROVIDERS.md](docs/ADDING_PROVIDERS.md) | How to add a new provider |
| [docs/API_REFERENCE.md](docs/API_REFERENCE.md) | Complete API docs |
| [docs/OPERATIONS.md](docs/OPERATIONS.md) | Production deployment |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Common issues |

## License

MIT

## Validation

> This section will be updated with real usage data after the dogfood validation period.

Very Open Router is being validated through daily use as a development LLM gateway. Metrics tracked:
- Total requests routed
- Cache hit rate
- Latency overhead (p50/p95 vs direct provider calls)
- Failover success rate

## Contributing

Contributions welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup, testing, code style, and how to add a new provider adapter.
