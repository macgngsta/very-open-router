# Contributing to Very Open Router

Thanks for your interest in contributing! This guide covers how to set up your development environment, run tests, and submit changes.

## Development Setup

1. **Clone the repo and install dependencies:**

   ```bash
   git clone https://github.com/macgngsta/very-open-router.git
   cd very-open-router
   make setup && make dev
   ```

   This installs all dependencies via [uv](https://docs.astral.sh/uv/), creates a `.env` file with secure tokens, and starts the dev server with hot-reload on `http://localhost:6001`.

2. **Edit `.env`** to add at least one provider API key (see README for the full list).

## Running Tests

```bash
make test            # run the full suite (490+ tests, no API keys needed)
make lint            # ruff linter
make typecheck       # pyright type checking
make check           # lint + typecheck + tests (run this before pushing)
```

For a fast feedback loop during development, the smoke tests are useful:

```bash
uv run pytest tests/smoke/ -x -q
```

Integration tests use `respx` to mock provider HTTP calls, so they run entirely offline.

## Code Style

- **Linter / formatter:** [ruff](https://docs.astral.sh/ruff/), configured in `pyproject.toml` (rules: E, F, I, UP, B, SIM, RUF).
- **Type checking:** pyright.
- **Auto-format:** `make fmt` to format in place.

Please run `make check` before opening a PR. CI will run the same checks.

## PR Process

1. **Fork** the repository and create a feature branch from `main`.
2. **Make your changes** with clear, incremental commits.
3. **Add or update tests** for any new behavior.
4. **Run the full check suite:** `make check`
5. **Open a PR against `main`** with a description of what changed and why.

We use conventional commit prefixes (`feat:`, `fix:`, `refactor:`, `docs:`, `test:`, `chore:`) in commit messages.

## Adding a New Provider Adapter

Very Open Router uses a plugin architecture for providers. To add a new one:

1. **Create a file** in `app/providers/` (e.g., `app/providers/myprovider.py`).

2. **Implement the `ProviderAdapter` interface** from `app/providers/base.py`. You must implement:
   - `execute(request: CanonicalRequest) -> CanonicalResponse` (non-streaming)
   - `execute_stream(request: CanonicalRequest) -> AsyncGenerator[CanonicalStreamChunk, None]` (streaming)
   - `get_config_schema()` (class method returning a `ProviderConfigSchema`)

3. **Register with the decorator** from `app/providers/registry.py`:

   ```python
   from app.providers.base import ProviderAdapter
   from app.providers.registry import (
       ConfigField,
       ProviderConfigSchema,
       register_provider,
   )

   @register_provider("myprovider")
   class MyProviderAdapter(ProviderAdapter):
       def __init__(self, provider_id: str, model_id: str, api_key: str, base_url: str):
           super().__init__(provider_id, model_id)
           self.api_key = api_key
           self.base_url = base_url.rstrip("/")

       @classmethod
       def get_config_schema(cls) -> ProviderConfigSchema:
           return ProviderConfigSchema(
               provider_type="myprovider",
               display_name="My Provider",
               description="Description of the provider",
               auth_method="bearer",
               supports_streaming=True,
               config_fields=[
                   ConfigField(
                       name="api_key",
                       type="password",
                       label="API Key",
                       required=True,
                       sensitive=True,
                   ),
                   ConfigField(
                       name="base_url",
                       type="url",
                       label="Base URL",
                       required=False,
                       default="https://api.myprovider.com/v1",
                   ),
               ],
           )

       async def execute(self, request):
           ...

       async def execute_stream(self, request):
           ...
   ```

4. **Add a test** in `tests/` covering at least the basic request/response flow.

5. **Reference `app/providers/openai.py`** as a complete working example.

See also: [docs/ADDING_PROVIDERS.md](docs/ADDING_PROVIDERS.md) for the full provider guide.

## Security Note

> Shadow mode `redact()` is currently a no-op. This is acceptable for personal use but must be implemented before multi-user deployments.

## Questions?

Open an issue to discuss your idea before starting work on large changes. We're happy to help!
