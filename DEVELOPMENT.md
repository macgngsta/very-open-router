# Development Guide

This guide covers the development workflow for Very Open Router using **mise** and **uv**.

## Prerequisites

- [mise](https://mise.jdx.dev/) - Runtime version manager
- [uv](https://github.com/astral-sh/uv) - Fast Python package installer

## Initial Setup

### 1. Install Tools

```bash
# Install mise (if not already installed)
curl https://mise.run | sh

# Install uv (if not already installed)
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### 2. Set Up Project

```bash
# Clone the repository
git clone <repo-url>
cd very-open-router

# mise will automatically install Python 3.11 from .mise.toml
# and create a .venv virtual environment

# Install dependencies with uv
mise run install
# or directly: uv sync
```

### 3. Configure Environment

```bash
# Copy example env file
cp .env.example .env

# Edit .env with your API keys
# At minimum, configure one provider:
vim .env
```

Required environment variables:
```bash
# Admin access
ADMIN_TOKEN=your-secure-token-here

# At least one provider (choose based on your needs)
OPENAI_API_KEY=sk-...
# or
ANTHROPIC_API_KEY=sk-ant-...
# or
GEMINI_API_KEY=AIza...
# or
OLLAMA_BASE_URL=http://localhost:11434
```

## Development Workflow

### Running the Server

```bash
# Development server with hot reload
mise run dev

# Or manually:
uv run uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

The server will be available at:
- API: http://localhost:8080
- Admin UI: http://localhost:8080/admin

### Running Tests

```bash
# All tests
mise run test

# E2E tests only (requires running server)
mise run test-e2e

# Specific test file
uv run pytest tests/test_routing_smart.py

# With verbose output
uv run pytest -v -s
```

### Code Quality

```bash
# Check linting
mise run lint

# Auto-format code
mise run format
```

### Verify Plugin Architecture

```bash
# Run plugin architecture verification
mise run verify-plugins
```

## Available mise Tasks

View all available tasks:
```bash
mise tasks
```

| Task | Description |
|------|-------------|
| `mise run install` | Install/update dependencies |
| `mise run dev` | Start development server |
| `mise run test` | Run all tests |
| `mise run test-e2e` | Run E2E tests |
| `mise run verify-plugins` | Verify plugin architecture |
| `mise run lint` | Check code style |
| `mise run format` | Auto-format code |

## Project Structure

```
very-open-router/
├── app/
│   ├── providers/          # Provider adapters (plugin architecture)
│   │   ├── base.py        # Base provider class
│   │   ├── registry.py    # Provider registry
│   │   ├── factory.py     # Adapter factory
│   │   ├── loader.py      # Auto-discovery
│   │   ├── openai.py      # OpenAI provider
│   │   ├── anthropic.py   # Anthropic provider
│   │   ├── bedrock.py     # AWS Bedrock provider
│   │   ├── gemini.py      # Google Gemini provider
│   │   ├── ollama.py      # Ollama provider
│   │   └── internal.py    # Custom/internal provider
│   ├── routing/           # Request routing logic
│   ├── admin/             # Admin UI and API
│   ├── api/               # API endpoints
│   ├── models/            # Pydantic models
│   └── main.py            # FastAPI application
├── tests/
│   ├── e2e/               # End-to-end tests
│   └── ...                # Unit and integration tests
├── scripts/               # Utility scripts
├── data/                  # SQLite database (created on first run)
├── .mise.toml            # mise configuration
├── pyproject.toml        # Python project config (uv)
├── uv.lock              # Locked dependencies
└── .env                 # Environment variables (not in git)
```

## Adding a New Provider

Thanks to the plugin architecture, adding a new provider is simple:

### 1. Create Provider File

Create `app/providers/your_provider.py`:

```python
from app.providers.base import ProviderAdapter
from app.providers.registry import register_provider, ProviderConfigSchema, ConfigField

@register_provider("your_provider")
class YourProviderAdapter(ProviderAdapter):
    def __init__(self, provider_id: str, model_id: str, api_key: str, base_url: str):
        super().__init__(provider_id, model_id)
        self.api_key = api_key
        self.base_url = base_url

    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
        return ProviderConfigSchema(
            provider_type="your_provider",
            display_name="Your Provider",
            description="Description of your provider",
            auth_method="bearer",
            supports_streaming=True,
            supports_tools=True,
            config_fields=[
                ConfigField(
                    name="api_key",
                    type="password",
                    label="API Key",
                    required=True,
                    env_var_name="YOUR_PROVIDER_API_KEY",
                    sensitive=True
                ),
                ConfigField(
                    name="base_url",
                    type="url",
                    label="Base URL",
                    default="https://api.yourprovider.com/v1",
                    env_var_name="YOUR_PROVIDER_BASE_URL"
                )
            ]
        )

    async def execute(self, request):
        # Implement your provider logic
        pass

    async def execute_stream(self, request):
        # Implement streaming
        pass
```

### 2. Restart Server

```bash
# The provider is automatically discovered on startup
mise run dev
```

### 3. Configure in Admin UI

1. Visit http://localhost:8080/admin
2. Navigate to Providers
3. Your new provider appears automatically
4. Click Edit → fill in API key → Enable

**That's it!** No other files need modification.

See [docs/ADDING_PROVIDERS.md](docs/ADDING_PROVIDERS.md) for a complete example.

## Database Management

The SQLite database is created automatically on first run at `data/router.sqlite`.

### View Database

```bash
sqlite3 data/router.sqlite

# Common queries
sqlite> SELECT * FROM providers;
sqlite> SELECT * FROM models;
sqlite> SELECT * FROM candidates;
sqlite> SELECT * FROM request_log ORDER BY started_at DESC LIMIT 10;
```

### Reset Database

```bash
# Backup first
cp data/router.sqlite data/router.sqlite.backup

# Delete to reset (will be recreated on next startup)
rm data/router.sqlite

# Restart server
mise run dev
```

## Common Issues

### Port Already in Use

```bash
# Find process using port 8080
lsof -i :8080

# Kill it
kill -9 <PID>
```

### Module Not Found

```bash
# Reinstall dependencies
mise run install

# Verify virtual environment
which python  # Should show .venv path
```

### Provider Not Discovered

```bash
# Check logs for discovery
grep "Discovered.*provider types" logs/server.log

# Verify registry
uv run python -c "from app.providers.loader import discover_and_load_providers; \
from app.providers.registry import get_all_provider_types; \
discover_and_load_providers(); \
print(get_all_provider_types())"
```

## Using uv Directly

While `mise run` is recommended, you can use `uv` commands directly:

```bash
# Install dependencies
uv sync

# Add a new dependency
uv add package-name

# Add a dev dependency
uv add --dev package-name

# Run a script
uv run python script.py

# Run the server
uv run uvicorn app.main:app --reload

# Run tests
uv run pytest
```

## Environment Variables

Key environment variables (add to `.env`):

```bash
# Admin
ADMIN_TOKEN=your-secure-token

# Providers (enable at least one)
OPENAI_API_KEY=sk-...
OPENAI_ENABLED=true

ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_ENABLED=true

GEMINI_API_KEY=AIza...
GEMINI_ENABLED=true

OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_ENABLED=true

# AWS Bedrock
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
AWS_REGION=us-east-1
BEDROCK_ENABLED=true

# Routing
DEFAULT_ROUTING_MODE=smart  # smart, failover, or passthrough
HEALTH_CHECK_INTERVAL=30

# Testing
TEST_API_KEY=test-...  # Created via scripts/create_test_api_key.py
```

## Tips

1. **Use mise tasks**: They ensure consistent Python version and virtual environment
2. **Keep .venv local**: Don't commit to git (already in .gitignore)
3. **Lock dependencies**: Run `uv lock` after adding packages
4. **Test locally**: Run E2E tests before committing: `mise run test-e2e`
5. **Check logs**: Server logs go to stdout, also check `data/router.sqlite` for request logs

## Next Steps

- Read [docs/PLUGIN_ARCHITECTURE.md](docs/PLUGIN_ARCHITECTURE.md) for architecture details
- See [docs/ADDING_PROVIDERS.md](docs/ADDING_PROVIDERS.md) for adding providers
- Check [README.md](README.md) for API usage examples
