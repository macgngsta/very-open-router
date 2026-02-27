# Very Open Router

An intelligent HTTP gateway that routes LLM requests across multiple providers (OpenAI, Anthropic, AWS Bedrock, Ollama, and internal endpoints) with automatic complexity classification, health monitoring, cost optimization, and a web-based admin console.

## Features

- **Multi-Provider Support**: OpenAI, Anthropic, AWS Bedrock, Ollama, and internal OpenAI-compatible endpoints
- **Admin Console**: Web-based UI for configuration, monitoring, and management (v0.1+)
- **Hot-Reload Configuration**: Database-driven config with 2-second reload (no restarts needed)
- **Dual Ingress**: Accepts both OpenAI Chat Completions and Anthropic Messages API formats
- **v0.2 Advanced Routing**: Three routing modes with per-request/per-ingress/global configuration
  - **Smart Mode**: Intelligent tier-based routing with optional complexity classification
  - **Failover Mode**: Priority-ordered provider chains with automatic retry
  - **Passthrough Mode**: Direct provider routing for specific use cases
- **Health Monitoring**: Continuous health checks (1s interval) with SQLite persistence
- **Cost Optimization**: Score-based provider selection considering cost, latency, error rate, and health
- **Streaming Support**: Full streaming for both OpenAI (SSE) and Anthropic (SSE with typed events) formats
- **Request Logging**: Comprehensive SQLite logging with v0.2 routing metadata
- **Comprehensive Testing**: 280+ unit/integration tests + end-to-end validation

## Quick Start

**For detailed setup instructions, see [GETTING_STARTED.md](GETTING_STARTED.md)**

### Prerequisites

- Docker (recommended) or Python 3.9+
- API keys for desired providers (OpenAI, Anthropic, AWS)
- Optional: Ollama for enhanced complexity classification

### Using Docker

1. Clone the repository:
```bash
git clone <repo-url>
cd very-open-router
```

2. Create `.env` file from example:
```bash
cp .env.example .env
```

3. Edit `.env` with your API keys:
```bash
# Admin Console (Required for v0.1+)
ROUTER_ADMIN_TOKEN=<generate-secure-token>
ROUTER_COOKIE_SECRET=<generate-secure-secret>

# Required for OpenAI provider
OPENAI_API_KEY=sk-...

# Required for Anthropic provider
ANTHROPIC_API_KEY=sk-ant-...

# Optional: AWS Bedrock
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...

# Optional: Ollama (for complexity classification)
OLLAMA_BASE_URL=http://host.docker.internal:11434
```

Generate secure tokens:
```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"  # For ROUTER_ADMIN_TOKEN
python3 -c "import secrets; print(secrets.token_hex(32))"      # For ROUTER_COOKIE_SECRET
```

4. Build and run:
```bash
docker compose up -d
```

Or manually:
```bash
docker build -t very-open-router .
docker run -d \
  --name very-open-router \
  -p 5001:5001 \
  -v $(pwd)/data:/data \
  --env-file .env \
  very-open-router
```

5. Verify it's running:
```bash
curl http://localhost:5001/healthz
```

6. Access the admin console:
   - Open **http://localhost:5001/admin** in your browser
   - Login with your `ROUTER_ADMIN_TOKEN`
   - Explore the dashboard, configure providers, and monitor requests
   - Visit **http://localhost:5001/admin/maintenance** to manage database retention

### Local Development

1. Install dependencies:

**Option A: Using uv (faster, recommended)**
```bash
# Install uv if you haven't already
curl -LsSf https://astral.sh/uv/install.sh | sh
# Or: pip install uv

# Create virtual environment and install dependencies
uv venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
uv pip install -r requirements.txt
```

**Option B: Using pip (traditional)**
```bash
pip install -r requirements.txt
```

2. Create `.env` file (see above)

3. Run the server:
```bash
uvicorn app.main:app --host 0.0.0.0 --port 5001 --reload
```

## Documentation

### Getting Started
- **[QUICKSTART.md](QUICKSTART.md)** - Get running in 5 minutes
- **[GETTING_STARTED.md](GETTING_STARTED.md)** - Complete setup guide (10 minutes)
- **[QUICK_REFERENCE.md](QUICK_REFERENCE.md)** - One-page cheat sheet
- **[CHANGELOG.md](CHANGELOG.md)** - Version history and release notes

### Admin Console
- **[docs/admin/CONSOLE_GUIDE.md](docs/admin/CONSOLE_GUIDE.md)** - Using the admin console
- **[docs/admin/AUTHENTICATION.md](docs/admin/AUTHENTICATION.md)** - Authentication module details
- **[docs/admin/TEMPLATES.md](docs/admin/TEMPLATES.md)** - Template reference

### Operations & Guides
- **[docs/PROVIDERS.md](docs/PROVIDERS.md)** - Provider setup, configuration, and testing guide
- **[docs/OPERATIONS.md](docs/OPERATIONS.md)** - Production deployment and maintenance
- **[docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)** - Common issues and solutions
- **[docs/MIGRATION.md](docs/MIGRATION.md)** - Migrating from v0 to v0.1
- **[docs/API_REFERENCE.md](docs/API_REFERENCE.md)** - Complete API documentation

### Testing
- **[docs/TESTING.md](docs/TESTING.md)** - Testing overview and quick start
- **[docs/TESTING_GUIDE.md](docs/TESTING_GUIDE.md)** - Comprehensive testing procedures

### Reference
- **[KNOWLEDGE_BASE.md](KNOWLEDGE_BASE.md)** - Complete system architecture and reference
- **[docs/IMPLEMENTATION.md](docs/IMPLEMENTATION.md)** - v0.1 implementation details

### Scripts & Tools
- **[scripts/README.md](scripts/README.md)** - Operational utility scripts
- **[tests/e2e/README.md](tests/e2e/README.md)** - End-to-end test suite

### Archive
- **[docs/archive/](docs/archive/)** - Historical implementation docs and release summaries

## Usage

### OpenAI Client Compatibility

The gateway is compatible with the OpenAI Python SDK:

```python
import openai

client = openai.OpenAI(
    base_url="http://localhost:5001/v1",
    api_key="dummy"  # API key is forwarded to upstream providers
)

# Non-streaming
response = client.chat.completions.create(
    model="auto",  # Let the gateway route automatically
    messages=[{"role": "user", "content": "Hello!"}]
)
print(response.choices[0].message.content)

# Streaming
stream = client.chat.completions.create(
    model="auto",
    messages=[{"role": "user", "content": "Count to 5"}],
    stream=True
)
for chunk in stream:
    if chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="")
```

### Anthropic Client Compatibility

The gateway is compatible with the Anthropic Python SDK:

```python
import anthropic

client = anthropic.Anthropic(
    base_url="http://localhost:5001",
    api_key="dummy"
)

# Non-streaming
response = client.messages.create(
    model="auto",
    max_tokens=1024,
    messages=[{"role": "user", "content": "Hello!"}]
)
print(response.content[0].text)

# Streaming
with client.messages.stream(
    model="auto",
    max_tokens=1024,
    messages=[{"role": "user", "content": "Count to 5"}]
) as stream:
    for text in stream.text_stream:
        print(text, end="")
```

### Model Selection (v0.2)

You can use tier names, logical models, or let the gateway auto-select:

```python
# Explicit tier routing (v0.2) - recommended for predictable costs
model="low"   # Routes to smallest/cheapest models (e.g., gemma3:270m)
model="mid"   # Routes to medium models (e.g., gemma3:1b, qwen3:0.6b)
model="high"  # Routes to largest models (e.g., llama3.2, gpt-4, claude-3-opus)

# Auto-select (uses default logical model for ingress protocol)
model="auto"

# Specific model names fall back to default logical model
model="gpt-4o"
model="claude-3-5-sonnet-20241022"
```

**Routing behavior:**
- **Smart mode**: Tier → scored candidate selection
- **Failover mode**: Tier → priority-ordered chain
- **Passthrough mode**: Direct provider (ignores tier)

### Token Counting (Anthropic)

```bash
curl -X POST http://localhost:5001/v1/messages/count_tokens \
  -H "Content-Type: application/json" \
  -H "anthropic-version: 2023-06-01" \
  -d '{
    "model": "auto",
    "messages": [{"role": "user", "content": "Hello, world!"}]
  }'
```

## Architecture

### Request Flow (v0.2)

```
Client (OpenAI/Anthropic)
  → Gateway Ingress (normalize to canonical format)
  → Mode Selector (per-request → per-ingress → global)
  → Routing Mode:
     ├─ Smart: Classifier → Tier Selection → Scored Candidates
     ├─ Failover: Logical Model → Priority-Ordered Chain
     └─ Passthrough: Direct Provider Selection
  → Provider Adapter (OpenAI/Anthropic/Bedrock/Internal/Ollama)
  → Upstream LLM
  → Response + Logging (with v0.2 metadata)
```

### v0.2 Routing Modes

**Smart Mode** (default)
- Automatic complexity classification (explicit tier or classifier)
- Tier-based candidate selection (low/mid/high)
- Score-based provider selection (cost, latency, error rate, health)
- Intelligent fallback when classifier unavailable

**Failover Mode**
- Priority-ordered provider chains
- Automatic retry on retryable errors (429, 5xx, network issues)
- Configurable per-attempt timeouts and max attempts
- Health-aware chain building

**Passthrough Mode**
- Direct provider routing (bypass intelligence)
- Optional model name mapping
- Per-ingress provider configuration
- Useful for dedicated deployments

**Mode Precedence:** Per-request override → Per-ingress setting → Global default

### Complexity Classification (Smart Mode)

**Explicit Tier Requests:**
- Client sends model="low", "mid", or "high"
- Classifier skipped, direct tier mapping
- Fast path for known complexity

**Auto Classification:**
- **Stage A: Heuristics** (fast, always runs)
  - Token count estimation
  - Message count and history length
  - Tool usage detection
  - Keyword analysis
- **Stage B: Ollama Classifier** (optional, if confidence < 0.7)
  - Uses local Ollama model for classification
  - Fallback: defaults to "mid" tier

**Tiers:**
- **Low**: Simple tasks (summaries, lists, basic questions) → small models
- **Mid**: Standard tasks (explanations, code writing) → medium models
- **High**: Complex tasks (research, detailed analysis) → large models

### Provider Scoring (Smart Mode)

Lower score = better candidate

**Components:**
- Cost (50%): Cost per 1k tokens
- Latency (30%): Recent average latency
- Error Rate (20%): Failure rate in last hour
- Health penalty: 1000 added if unhealthy

### Health Checks

- **Interval**: 1 second
- **Timeout**: 600ms per probe
- **Storage**: SQLite (WAL mode) with historical data
- **Providers checked**:
  - OpenAI: `GET /models`
  - Anthropic: `GET /v1/models`
  - Bedrock: `ListFoundationModels()` control plane
  - Ollama: `GET /api/tags`
  - Internal: `GET /health`

## Database Schema

### `health_checks` (historical)
- provider_id, checked_at, ok, latency_ms, error_message

### `strategy_state` (latest snapshot)
- provider_id, ok, latency_ms, checked_at, error_message

### `request_log` (all requests)
**v0.1 fields:**
- request_id, started_at, ended_at, ingress_protocol
- requested_model, routed_provider_id, routed_model_id, tier
- stream, prompt_tokens_est, completion_tokens_est
- provider_prompt_tokens, provider_completion_tokens
- status, error_type, error_message

**v0.2 fields (routing metadata):**
- routing_mode (smart/failover/passthrough)
- logical_model (resolved logical model name)
- final_provider_id, final_provider_model_id (actual endpoint used)
- attempt_count (number of provider attempts)
- attempts_json (detailed attempt history for failover)
- classification_json (classifier metadata: tier, confidence, used_classifier, explicit_tier)

## API Endpoints

### Gateway Status
- `GET /` - API information
- `GET /healthz` - Gateway health check
- `GET /health/strategies` - Provider health status

### OpenAI Compatible
- `POST /v1/chat/completions` - Chat completions (streaming and non-streaming)
- `GET /v1/models` - List available models

### Anthropic Compatible
- `POST /v1/messages` - Create message (streaming and non-streaming)
- `POST /v1/messages/count_tokens` - Count tokens
- `GET /v1/models` - List available models

### Admin Console (v0.1+)
- `GET /admin` - Admin dashboard (requires authentication)
- `GET /admin/login` - Login page
- `POST /admin/login` - Authenticate
- `POST /admin/logout` - Logout
- `GET /admin/maintenance` - Database maintenance page (v0.2.1+)
- `GET /admin/api/*` - Admin API endpoints (metrics, providers, models, settings)
- `GET /admin/api/maintenance/*` - Maintenance API endpoints (stats, cleanup) (v0.2.1+)

For complete API documentation, see [docs/API_REFERENCE.md](docs/API_REFERENCE.md).

## Configuration

### v0.1: Database-Driven Configuration

Very Open Router v0.1 uses database-driven configuration with hot-reload (no restarts needed). Configure the system via:

1. **Admin Console** (Recommended) - Web-based UI at `/admin`
2. **Admin API** - Programmatic configuration via REST API
3. **Environment Variables** - Provider credentials and system settings

### Environment Variables

See `.env.example` for all available options.

**Required:**
- `ROUTER_ADMIN_TOKEN` - Admin console authentication token
- `ROUTER_COOKIE_SECRET` - Session cookie signing secret
- At least one provider API key:
  - `OPENAI_API_KEY`
  - `ANTHROPIC_API_KEY`
  - `AWS_ACCESS_KEY_ID` + `AWS_SECRET_ACCESS_KEY`

**Optional:**
- `DATABASE_PATH` (default: `/data/router.sqlite`) - Configuration database
- `METRICS_DATABASE_PATH` (optional) - Separate database for request logs and health checks
- `HEALTH_CHECK_INTERVAL` (default: `1.0`)
- `CLASSIFIER_ENABLED` (default: `true`)
- `CLASSIFIER_MODEL` (default: `llama3.2:3b`)
- `LOG_LEVEL` (default: `INFO`)

For detailed configuration options, see [docs/OPERATIONS.md](docs/OPERATIONS.md).

## Monitoring

### Admin Console Dashboard (Recommended)

Access the web-based dashboard at **http://localhost:5001/admin**

Features:
- Real-time metrics (request count, success rate, latency P50/P95)
- Provider health status (auto-refreshes every 10 seconds)
- Top models usage statistics
- Recent errors with details
- Request logs with filtering
- Configuration management

### Command-Line Monitoring

**View Health Status:**
```bash
curl http://localhost:5001/health/strategies
```

**Query Request Logs:**
```bash
sqlite3 data/router.sqlite

-- Recent requests
SELECT
  requested_model, routed_provider_id, tier,
  prompt_tokens_est, completion_tokens_est,
  status, ended_at - started_at as latency_ms
FROM request_log
ORDER BY started_at DESC
LIMIT 10;

-- Provider error rates
SELECT
  routed_provider_id,
  COUNT(*) as total,
  SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) as errors,
  ROUND(100.0 * SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) / COUNT(*), 2) as error_rate
FROM request_log
WHERE started_at > (strftime('%s', 'now') - 3600) * 1000
GROUP BY routed_provider_id;
```

For detailed monitoring setup, see [docs/OPERATIONS.md](docs/OPERATIONS.md).

## Troubleshooting

**For comprehensive troubleshooting, see [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)**

### Quick Diagnostics

Run the pre-flight check script:
```bash
python3 quick_test.py
```

### Gateway won't start

Check logs:
```bash
docker logs llm-gateway
# or for local development:
# Check console output
```

Common issues:
- Missing `ROUTER_ADMIN_TOKEN` or `ROUTER_COOKIE_SECRET` (v0.1+)
- Missing provider API keys
- Port 5001 already in use
- Database permissions

### Requests failing

1. Check provider health in admin console: **http://localhost:5001/admin**

2. Or check via API:
```bash
curl http://localhost:5001/health/strategies
```

3. Check request logs in admin console or database:
```bash
sqlite3 data/router.sqlite "SELECT * FROM request_log ORDER BY started_at DESC LIMIT 5;"
```

### Admin console not accessible

**Symptom:** `/admin` returns 404

**Solution:**
```bash
# Ensure ROUTER_ADMIN_TOKEN is set in .env
cat .env | grep ROUTER_ADMIN_TOKEN

# Restart server
```

For more issues and solutions, see [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

## Development

### Run Tests

**All Tests (280+):**
```bash
# Run all tests (excluding live E2E)
pytest tests/ --ignore=tests/e2e -q

# Specific test suites
pytest tests/test_routing*.py -v             # Routing tests
pytest tests/unit/ -v                        # Unit tests
pytest tests/test_admin*.py -v               # Admin console tests
pytest tests/test_e2e_lifecycle.py -v        # E2E lifecycle (mocked providers)

# With coverage
pytest tests/ --ignore=tests/e2e --cov=app --cov-report=html
```

**Live E2E Tests (requires running server + API keys):**
```bash
# Start server first
uvicorn app.main:app --host 0.0.0.0 --port 5001

# Run E2E test suites
python tests/e2e/test_routing_e2e.py
python tests/e2e/test_all_providers.py
python tests/e2e/test_all_features.py
python tests/e2e/test_admin_auth.py
```

See [docs/TESTING_GUIDE.md](docs/TESTING_GUIDE.md) for comprehensive testing procedures.

### Code Structure

```
app/                    # Application code
├── admin/             # Admin console (web routes, API routes, templates)
├── api/               # API route handlers (OpenAI, Anthropic ingress)
├── migrations/        # Database migrations
├── models/            # Pydantic models (canonical, OpenAI, Anthropic)
├── providers/         # Provider adapters (OpenAI, Anthropic, Bedrock, Ollama, Gemini, Internal)
├── routing/           # v0.2 routing system
│   ├── modes.py       # Mode detection and defaults
│   ├── smart_routing.py    # Smart mode implementation
│   ├── failover.py    # Failover mode implementation
│   ├── passthrough.py # Passthrough mode implementation
│   ├── router.py      # Main routing orchestration
│   └── executor.py    # Request execution with retry logic
├── main.py            # FastAPI application
├── config.py          # Configuration management
├── config_manager.py  # Configuration snapshot system
├── db.py              # Database operations
└── health.py          # Health check probes

docs/                   # Documentation
├── admin/             # Admin console docs
├── archive/           # Historical documentation
│   ├── v0.2/          # v0.2 implementation docs
│   ├── bugfixes/      # Bug fix summaries
│   └── test-results/  # Test execution results
├── API_REFERENCE.md   # Complete API documentation
├── IMPLEMENTATION.md  # Implementation details
├── MIGRATION.md       # Migration guides
├── OPERATIONS.md      # Production deployment
├── PROVIDERS.md       # Provider setup guide
├── TESTING.md         # Testing overview
├── TESTING_GUIDE.md   # Comprehensive testing
└── TROUBLESHOOTING.md # Common issues

scripts/               # Operational utilities
├── create_test_api_key.py
├── setup_providers.py
└── quick_test.py

tests/                 # Test suite (280+ tests)
├── e2e/              # Live E2E tests (require running server)
│   ├── test_routing_e2e.py
│   ├── test_all_providers.py
│   ├── test_all_features.py
│   └── test_admin_auth.py
├── unit/             # Unit tests (circuit breaker, client manager, etc.)
├── test_e2e_lifecycle.py  # E2E with mocked providers (no API keys needed)
└── test_*.py         # Integration tests
```

## Roadmap

### v0.1 (Completed)
- ✅ Multi-provider support (OpenAI, Anthropic, Bedrock, Ollama)
- ✅ Dual ingress (OpenAI + Anthropic APIs)
- ✅ Complexity classification with tier-based routing
- ✅ Health monitoring with SQLite persistence
- ✅ Request logging and analytics
- ✅ **Admin Console** - Web-based management UI
- ✅ **Hot-Reload Configuration** - Database-driven, no restarts
- ✅ **Provider Management** - Add, edit, toggle providers dynamically
- ✅ **Real-Time Dashboard** - Metrics, health, errors
- ✅ **Token-Based Authentication** - Secure admin access

### v0.2 (Completed - 2026-02-23)
- ✅ **Three Routing Modes** - Smart, Failover, Passthrough
- ✅ **Mode Configuration** - Per-request, per-ingress, global levels
- ✅ **Smart Routing** - Tier-based with classifier integration
- ✅ **Failover Routing** - Priority chains with automatic retry
- ✅ **Passthrough Routing** - Direct provider selection
- ✅ **Enhanced Database Schema** - v0.2 routing metadata fields
- ✅ **Streaming Support** - Full streaming for all routing modes
- ✅ **End-to-End Validation** - Live request testing
- ✅ **Admin Routing UI** - Routing configuration page
- ✅ **Dashboard Metrics** - v0.2 routing mode statistics

### v0.2.1 (Completed - 2026-02-24)
- ✅ **Database Migration System** - Automatic schema migrations with version tracking
- ✅ **Log Retention Management** - Configurable retention period with automatic cleanup
- ✅ **Maintenance Dashboard** - Real-time database statistics and cleanup controls
- ✅ **Background Cleanup Task** - Automatic daily log cleanup to prevent disk space issues
- ✅ **Database Configuration Only** - Removed hardcoded model fallbacks
- ✅ **UI Bug Fixes** - Fixed dashboard time window selector persistence
- ✅ **Fixed Streaming** - OpenAI and Anthropic streaming was unreachable dead code
- ✅ **Fixed Adapter Init Race** - Async adapter initialization prevents intermittent errors
- ✅ **Circuit Breaker Recovery** - TTL-based half-open state prevents permanent blacklisting
- ✅ **Config Deletion Detection** - Hot-reload now detects row deletions
- ✅ **Consolidated DB Connections** - All connections use optimized PRAGMAs
- ✅ **CI Pipeline** - GitHub Actions for lint + test on every PR
- ✅ **280+ Tests** - Comprehensive unit, integration, and E2E coverage
- ✅ **Quick Start Guide** - 5-minute getting started documentation

### v0.3 (Planned)
- Token counting improvements (tiktoken)
- Rate limiting per client/API key
- API key authentication for gateway
- Custom routing rules engine
- Prometheus metrics export
- Cost tracking dashboard with historical analysis

### v0.4 (Future)
- A/B testing support
- Multi-tenancy support
- Advanced alerting
- Performance optimizations
- Load balancing across regions

## License

MIT

## Contributing

Contributions welcome! Please open an issue first to discuss proposed changes.
