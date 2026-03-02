# Development Guide

Developer workflow for Very Open Router.

## Prerequisites

- Python 3.9+ (3.12 recommended)
- pip (or uv for faster installs)

## Setup

```bash
git clone https://github.com/macgngsta/very-open-router.git
cd very-open-router
make setup
```

This runs `pip install -e ".[dev]"` and creates a `.env` file if one doesn't exist.

If you prefer uv:

```bash
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
```

## Running the Server

```bash
make run            # dev mode with hot reload (port 5001)
make run-prod       # production mode (2 workers)
```

Admin console: **http://localhost:5001/admin**

## Testing

All tests run offline using mocked HTTP responses — no API keys required.

```bash
make test              # all tests (340+)
make test-unit         # unit tests only
make test-integration  # integration tests (full HTTP flow with mocked providers)
make test-cov          # tests with coverage report
```

### Smoke Testing a Live Router

After starting the server, run the smoke test to verify connectivity, provider health, chat completions, and the admin API:

```bash
# Basic (connectivity + health only)
make smoke

# Full (requires API key and admin token)
API_KEY=vor_xxx ADMIN_TOKEN=yyy make smoke

# Custom URL
ROUTER_URL=http://myhost:9000 make smoke
```

### Test Structure

```
tests/
├── integration/                  # Full request lifecycle (HTTP → routing → adapter → response)
│   ├── conftest.py              # Fixtures: seeded DB, mocked providers, test client
│   ├── test_core_flows.py       # Passthrough, streaming, error handling, admin CRUD
│   ├── test_failover_and_headers.py  # X-Router headers, failover behavior, streaming edge cases
│   └── test_cache_integration.py     # Cache hit/miss/bypass at HTTP level
├── unit/                        # Isolated component tests
│   ├── test_client_manager.py   # Provider HTTP client pool
│   ├── test_constants.py        # Configuration constants
│   ├── test_exceptions.py       # Error handling
│   └── ...
├── test_cache.py                # Cache unit tests (LRU, TTL, eviction, stats)
├── test_routing_*.py            # Routing mode tests (smart, failover, passthrough)
├── test_admin_*.py              # Admin API and web route tests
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
make lint       # run ruff linter
make format     # auto-format with ruff
make check      # lint + format check (same as CI)
```

CI runs `make check` and `make test` on every PR via GitHub Actions.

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
- `metrics.sqlite` — request logs, health checks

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
| `HEALTH_CHECK_INTERVAL` | `5.0` | Seconds between health probes |
| `OPENAI_API_KEY` | — | OpenAI API key |
| `ANTHROPIC_API_KEY` | — | Anthropic API key |
| `GEMINI_API_KEY` | — | Google Gemini API key |
| `AWS_PROFILE` | — | AWS SSO profile for Bedrock |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server URL |
| `OPENAI_ENABLED` | `true` | Enable/disable provider |

See `app/config.py` for the full list.

## Make Targets Reference

```
make help             Show all commands
make setup            Install deps + create .env
make install          Install dependencies
make lint             Run ruff linter
make format           Auto-format code
make check            Lint + format check (CI mode)
make test             All tests (340+)
make test-unit        Unit tests only
make test-integration Integration tests
make test-cov         Tests with coverage
make smoke            Smoke test (live router)
make run              Dev server (hot reload)
make run-prod         Production server
make clean            Remove caches
make reset-db         Delete databases
```
