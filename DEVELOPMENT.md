# Development Guide

Developer workflow for Very Open Router.

## Prerequisites

- [mise](https://mise.jdx.dev/) — manages Python and uv automatically via `.mise.toml`

Or manually:

- Python 3.11+ (3.12 recommended)
- [uv](https://docs.astral.sh/uv/) — package manager (replaces pip/venv)

## Setup

```bash
git clone https://github.com/macgngsta/very-open-router.git
cd very-open-router
mise install          # installs Python 3.12 + uv (skip if already installed)
make setup            # uv sync + create .env
```

`make setup` runs `uv sync` (which installs all deps from `uv.lock` into a managed `.venv`) and creates a `.env` with auto-generated admin credentials.

## Running the Server

```bash
make dev              # dev mode with hot reload (port 6001)
```

For production:

```bash
uv run uvicorn app.main:app --host 0.0.0.0 --port 6001 --workers 2
```

Admin console: **http://localhost:6001/admin**

## Testing

All tests run offline using mocked HTTP responses — no API keys required.

```bash
make test             # all tests (490+), stop on first failure
make test-parallel    # parallel execution with pytest-xdist (~2x faster)
make test-cov         # tests with coverage report
```

### Smoke Testing a Live Router

After starting the server, run the smoke test to verify connectivity, provider health, chat completions, and the admin API:

```bash
# Basic (connectivity + health only)
bash scripts/smoke_test.sh

# Full (requires API key and admin token)
API_KEY=vor_xxx ADMIN_TOKEN=yyy bash scripts/smoke_test.sh

# Custom URL
ROUTER_URL=http://myhost:9000 bash scripts/smoke_test.sh
```

### Test Structure

```
tests/
├── integration/                  # Full request lifecycle (HTTP -> routing -> adapter -> response)
│   ├── conftest.py              # Fixtures: seeded DB, mocked providers, test client
│   ├── test_core_flows.py       # Passthrough, streaming, error handling, admin CRUD
│   ├── test_failover_and_headers.py  # X-Router headers, failover behavior
│   ├── test_cache_integration.py     # Cache hit/miss/bypass at HTTP level
│   └── test_key_pool_rotation.py     # API key pool integration
├── unit/                        # Isolated component tests
│   ├── test_client_manager.py   # Provider HTTP client pool
│   ├── test_constants.py        # Configuration constants
│   ├── test_exceptions.py       # Error handling
│   └── ...
├── test_cache.py                # Cache unit tests (LRU, TTL, eviction, stats)
├── test_routing_*.py            # Routing mode tests (smart, failover, passthrough)
├── test_admin_*.py              # Admin API and web route tests
├── test_key_pool.py             # API key pool tests
├── test_shadow.py               # Shadow mode / A/B testing
├── test_streaming_v02.py        # Streaming routing tests
└── e2e/                         # Live E2E tests (require running server + API keys)
```

### Writing Integration Tests

Integration tests use `respx` to mock upstream provider HTTP calls. The `integration_client` fixture provides a fully-configured FastAPI `TestClient` backed by a seeded SQLite database:

```python
import respx
from tests.integration.conftest import OPENAI_BASE_URL, OPENAI_CHAT_RESPONSE

class TestMyFeature:
    @respx.mock
    def test_something(self, integration_client, auth_header):
        respx.post(f"{OPENAI_BASE_URL}/chat/completions").respond(
            json=OPENAI_CHAT_RESPONSE
        )

        resp = integration_client.post(
            "/v1/chat/completions",
            json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "Hi"}]},
            headers=auth_header,
        )

        assert resp.status_code == 200
```

## Code Quality

```bash
make lint       # ruff linter (E, F, I, UP, B, SIM, RUF rules)
make fmt        # auto-format with ruff
make typecheck  # pyright type checking (0 errors)
make check      # lint + typecheck + tests (full CI)
```

CI runs `make check` equivalent on every PR via GitHub Actions.

## Adding a New Provider

The provider system is plugin-based. Create a new file in `app/providers/` and it's auto-discovered on startup.

For OpenAI-compatible providers, it's a few lines:

```python
# app/providers/my_provider.py
from app.providers.openai import OpenAIAdapter
from app.providers.registry import register_provider, ProviderConfigSchema, ConfigField

@register_provider("my_provider")
class MyProviderAdapter(OpenAIAdapter):
    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
        return ProviderConfigSchema(
            provider_type="my_provider",
            display_name="My Provider",
            description="My custom provider",
            auth_method="bearer",
            config_fields=[
                ConfigField(
                    name="api_key", type="password", label="API Key",
                    required=True, env_var_name="MY_PROVIDER_API_KEY", sensitive=True,
                ),
                ConfigField(
                    name="base_url", type="url", label="Base URL",
                    default="https://api.myprovider.com/v1",
                ),
            ],
        )

    def _build_url(self, model_id: str) -> str:
        return f"{self.base_url}/chat/completions"

    def _auth_headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}"}
```

Restart the server and the provider appears in the admin console automatically.

See [docs/ADDING_PROVIDERS.md](docs/ADDING_PROVIDERS.md) for a detailed walkthrough.

## Database

SQLite databases are created on first run in `data/`:

- `router.sqlite` — config, providers, models, settings, audit log
- `metrics.sqlite` — request logs, health checks, shadow experiments

```bash
make reset-db       # delete both databases (recreated on next run)
```

Browse the database:

```bash
sqlite3 data/router.sqlite ".tables"
sqlite3 data/router.sqlite "SELECT * FROM providers;"
```

## Environment Variables

All configuration is in `.env`. Key variables:

| Variable | Default | Description |
|---|---|---|
| `ROUTER_ADMIN_TOKEN` | — | Admin console login token |
| `ROUTER_COOKIE_SECRET` | — | Session cookie signing secret |
| `DATABASE_PATH` | `./data/router.sqlite` | Config database path |
| `LOG_LEVEL` | `INFO` | Logging level |
| `LOG_FORMAT` | `console` | `console` (coloured) or `json` (structured) |
| `HEALTH_CHECK_INTERVAL` | `5.0` | Seconds between health probes |
| `OPENAI_API_KEY` | — | OpenAI API key |
| `ANTHROPIC_API_KEY` | — | Anthropic API key |
| `GEMINI_API_KEY` | — | Google Gemini API key |
| `AWS_PROFILE` | — | AWS SSO profile for Bedrock |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server URL |
| `OPENAI_ENABLED` | `true` | Enable/disable provider |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | — | Enable OpenTelemetry traces |
| `PROMETHEUS_ENABLED` | `false` | Enable Prometheus `/metrics` |

See `app/config.py` for the full list.

## Make Targets Reference

```
make help             Show all commands
make setup            Install deps + create .env
make install          uv sync
make dev              Dev server (hot reload)
make test             All tests (490+)
make test-parallel    Parallel tests (pytest-xdist)
make test-cov         Tests with coverage
make lint             Run ruff linter
make fmt              Auto-format code
make typecheck        Pyright type checking
make check            Lint + typecheck + tests
make sync             Regenerate lockfile + install
make lock             Regenerate lockfile
make docker           Build Docker image
make clean            Remove caches
make reset-db         Delete databases
```
