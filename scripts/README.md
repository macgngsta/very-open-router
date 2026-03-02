# Operational Scripts

Utility scripts for managing and testing Very Open Router.

## Database Setup

### create_test_api_key.py
Creates a test API key for E2E testing.

```bash
python scripts/create_test_api_key.py
```

Generates a test API key and saves it to the database. The generated key can be used for running E2E tests.

### setup_providers.py
Configures all providers in the database for E2E testing.

```bash
python scripts/setup_providers.py
```

Sets up providers and model candidates:
- Enables OpenAI with gpt-4o and gpt-4o-mini
- Adds Gemini provider with gemini-2.0-flash-exp
- Configures Bedrock with Claude models
- Sets up Ollama with local models

## Diagnostics

### quick_test.py
Quick diagnostic script for testing basic functionality.

```bash
python scripts/quick_test.py
```

Tests:
- Environment variables configuration
- Database connectivity
- Provider configuration
- Basic API health checks
- Admin authentication

## Usage from Root

All scripts expect to be run from the repository root directory:

```bash
# Create test API key
uv run python scripts/create_test_api_key.py

# Setup providers
uv run python scripts/setup_providers.py

# Run diagnostics
uv run python scripts/quick_test.py
```

## Prerequisites

- Dependencies installed (`uv sync`)
- Database initialized (`data/router.sqlite`)
- Environment variables configured (`.env`)
- Server running for E2E tests

## See Also

- [E2E Test Suite](../tests/e2e/README.md) - End-to-end testing
- [GETTING_STARTED.md](../GETTING_STARTED.md) - Setup guide
- [docs/TESTING_GUIDE.md](../docs/TESTING_GUIDE.md) - Comprehensive testing procedures
