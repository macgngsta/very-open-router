# Very Open Router Test Suite

Comprehensive test suite for Very Open Router, including:
- **v0.2 Routing Tests** (36 tests) - Smart, failover, passthrough routing modes
- **Admin Console Tests** - Authentication, provider management, model configuration, settings, metrics, and web UI rendering

## Setup

### Install Test Dependencies

Using `uv` (recommended):
```bash
uv sync
```

Or using pip:
```bash
pip install -r requirements-dev.txt
```

This installs:
- pytest: Testing framework
- pytest-asyncio: Async test support
- pytest-cov: Code coverage reports

## Running Tests

### Run All Tests

```bash
pytest
```

### Run v0.2 Routing Tests (36 tests)

```bash
# All routing tests
pytest tests/test_routing*.py -v

# Specific routing test suites
pytest tests/test_routing_modes.py -v          # Mode detection (5 tests)
pytest tests/test_routing_smart.py -v          # Smart routing (7 tests)
pytest tests/test_routing_failover.py -v       # Failover routing (10 tests)
pytest tests/test_routing_passthrough.py -v    # Passthrough routing (8 tests)
pytest tests/test_routing_integration.py -v    # Integration tests (6 tests)
```

### Run Admin Console Tests

```bash
pytest tests/test_admin_api_auth.py
pytest tests/test_admin_api_providers.py
pytest tests/test_admin_api_models.py
pytest tests/test_admin_api_settings.py
pytest tests/test_admin_api_metrics.py
pytest tests/test_admin_web_routes.py
pytest tests/test_admin_integration.py
```

### Run End-to-End Tests

Start the server first:
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

In another terminal:
```bash
python test_e2e.py
```

This runs 5 live test scenarios validating complete request flows.

### Run Tests by Marker

```bash
pytest -m auth          # Authentication tests only
pytest -m providers     # Provider management tests
pytest -m models        # Model/candidate tests
pytest -m settings      # Settings management tests
pytest -m metrics       # Metrics and analytics tests
pytest -m integration   # End-to-end integration tests
pytest -m regression    # Regression tests for known issues
```

### Run with Verbose Output

```bash
pytest -v
```

### Run with Coverage Report

```bash
pytest --cov=app.admin --cov-report=html
```

Then open `htmlcov/index.html` in your browser to view the coverage report.

### Run Tests in Parallel

Install pytest-xdist:
```bash
pip install pytest-xdist
```

Then run:
```bash
pytest -n auto
```

## Test Structure

```
tests/
├── conftest.py                       # Shared fixtures and configuration
│
├── v0.2 Routing Tests (36 tests)
├── test_routing_modes.py             # Mode detection (5 tests)
├── test_routing_smart.py             # Smart routing (7 tests)
├── test_routing_failover.py          # Failover routing (10 tests)
├── test_routing_passthrough.py       # Passthrough routing (8 tests)
├── test_routing_integration.py       # Integration tests (6 tests)
│
├── Admin Console Tests
├── test_admin_api_auth.py            # Authentication API tests
├── test_admin_api_providers.py       # Provider CRUD API tests
├── test_admin_api_models.py          # Model/candidate CRUD API tests
├── test_admin_api_settings.py        # Settings API tests
├── test_admin_api_metrics.py         # Metrics API tests
├── test_admin_web_routes.py          # HTML page rendering tests
└── test_admin_integration.py         # End-to-end workflow tests

Root Directory:
└── test_e2e.py                       # Live end-to-end test script
```

## Test Configuration

Configuration is managed in `pytest.ini` at the project root.

### Markers

- `@pytest.mark.auth`: Authentication tests
- `@pytest.mark.providers`: Provider management tests
- `@pytest.mark.models`: Model/candidate tests
- `@pytest.mark.settings`: Settings management tests
- `@pytest.mark.metrics`: Metrics and analytics tests
- `@pytest.mark.integration`: End-to-end integration tests
- `@pytest.mark.regression`: Regression tests for known issues

## Test Coverage

### v0.2 Routing Tests (36/36 passing)

**Mode Detection (5 tests)**
- Global default mode selection
- Per-ingress mode overrides
- Per-request mode overrides
- Mode precedence validation
- Invalid mode fallback

**Smart Routing (7 tests)**
- Explicit tier requests (low/mid/high)
- Classifier disabled fallback
- Disabled provider filtering
- Unhealthy provider penalty
- No candidates error handling
- Tier-based candidate selection
- Score-based provider selection

**Failover Routing (10 tests)**
- Priority-ordered chain building
- Disabled provider filtering
- Unhealthy provider handling
- Logical model determination
- Retryable error detection (network, status codes)
- Non-retryable error handling
- Empty chain error handling
- Default behavior for unconfigured codes

**Passthrough Routing (8 tests)**
- Provider selection by ingress
- Model name preservation
- Model mapping functionality
- Unmapped model fallthrough
- Different ingress protocols
- Direct provider routing

**Integration Tests (6 tests)**
- Smart routing end-to-end with database logging
- Failover routing end-to-end
- Passthrough routing end-to-end
- Mode switching without restart
- Per-ingress mode overrides
- v0.2 database fields validation

## Fixtures

### Available Fixtures (from conftest.py)

**General Fixtures:**
- `test_env`: Sets up test environment variables
- `test_db`: Initializes in-memory SQLite test database
- `test_client`: FastAPI TestClient without authentication
- `authenticated_client`: TestClient with valid session cookie

**v0.2 Routing Fixtures:**
- `mock_config_snapshot`: Mock configuration snapshot for routing tests (no database dependencies)
- `clean_request_log`: Clears request_log table before tests (prevents UNIQUE constraint errors)

**Database Seed Fixtures:**
- `seed_providers`: Seeds database with sample providers
- `seed_logical_models`: Seeds database with logical models
- `seed_candidates`: Seeds database with model candidates
- `seed_settings`: Seeds database with default settings
- `seed_v02_settings`: Seeds database with v0.2 routing settings

### Example Usage

```python
def test_my_feature(authenticated_client, seed_providers):
    """Test with authenticated client and seeded providers."""
    response = authenticated_client.get("/admin/api/providers")
    assert response.status_code == 200
```

## Writing Tests

### Test Naming Convention

- Test files: `test_*.py`
- Test classes: `Test*`
- Test functions: `test_*`

### Test Structure

```python
import pytest

@pytest.mark.providers
class TestProviderFeature:
    """Test suite for provider feature."""

    def test_basic_behavior(self, authenticated_client):
        """Test basic behavior."""
        response = authenticated_client.get("/admin/api/providers")
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_async_behavior(self, test_db):
        """Test async database operations."""
        from app import db
        providers = await db.get_providers()
        assert isinstance(providers, list)
```

## Continuous Integration

These tests are designed to run in CI/CD pipelines:

### GitHub Actions Example

```yaml
name: Tests

on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - uses: actions/setup-python@v4
        with:
          python-version: '3.14'
      - run: pip install -r requirements.txt
      - run: pip install -r requirements-dev.txt
      - run: pytest --cov=app.admin --cov-report=xml
      - uses: codecov/codecov-action@v3
```

## Troubleshooting

### Tests Fail with "Database is locked"

The tests use in-memory SQLite (`:memory:`) which should prevent locking issues. If you encounter this, ensure you're not running multiple test processes simultaneously without the `-n` flag for pytest-xdist.

### Import Errors

Ensure you're running pytest from the project root directory:
```bash
cd /path/to/very-open-router
pytest
```

### Async Tests Not Running

Install pytest-asyncio:
```bash
pip install pytest-asyncio
```

The `pytest.ini` file configures `asyncio_mode = auto` to automatically handle async tests.

## Coverage Goals

- API endpoints: 90%+ coverage
- Web routes: 80%+ coverage
- Authentication: 100% coverage
- Database operations: 85%+ coverage

## Contributing

When adding new features:

1. Write tests first (TDD approach recommended)
2. Ensure all tests pass: `pytest`
3. Add appropriate markers: `@pytest.mark.your_marker`
4. Update this README if adding new test categories
