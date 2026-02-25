# End-to-End Test Suite

Comprehensive E2E tests for Very Open Router functionality.

## Test Files

### test_routing_e2e.py
Tests v0.2 routing system with live requests.

**Coverage:**
- Explicit tier requests (low/mid/high)
- Auto classification
- Database logging
- Response validation
- All three routing modes

```bash
# Run routing E2E tests
python tests/e2e/test_routing_e2e.py
```

### test_all_providers.py
Tests all configured providers (Gemini, OpenAI, Bedrock, Ollama).

**Coverage:**
- Provider health checks
- OpenAI format (non-streaming and streaming)
- Anthropic format requests
- Tier routing (low/mid/high)
- Auto classification
- Request logs validation
- 14 comprehensive test scenarios

```bash
# Run provider tests
python tests/e2e/test_all_providers.py
```

### test_all_features.py
Comprehensive feature test for v0.2.1.

**Coverage:**
- Gateway health endpoints
- Admin authentication
- Database migrations
- Retention settings management
- Background cleanup loop
- API endpoints
- Database integrity

```bash
# Run feature tests
python tests/e2e/test_all_features.py
```

### test_admin_auth.py
Tests admin authentication system.

**Coverage:**
- Token verification
- Session cookie creation and validation
- Configuration checks
- Security token generation

```bash
# Run admin auth tests
python tests/e2e/test_admin_auth.py
```

## Prerequisites

### 1. Start the Server
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8080
```

### 2. Create Test API Key
```bash
python scripts/create_test_api_key.py
```

Update test files with the generated API key.

### 3. Setup Providers (Optional)
```bash
python scripts/setup_providers.py
```

Configures all providers in the database.

## Running All E2E Tests

```bash
# Run each test suite
python tests/e2e/test_routing_e2e.py
python tests/e2e/test_all_providers.py
python tests/e2e/test_all_features.py
python tests/e2e/test_admin_auth.py
```

## Integration with pytest

These tests can also be run with pytest:

```bash
# Run all E2E tests
pytest tests/e2e/ -v

# Run specific test file
pytest tests/e2e/test_routing_e2e.py -v

# Run with output
pytest tests/e2e/ -v -s
```

## Expected Results

With all providers configured:
- **test_routing_e2e.py**: 5/5 tests passing
- **test_all_providers.py**: 14/14 tests passing (with all API keys)
- **test_all_features.py**: 8/8 tests passing
- **test_admin_auth.py**: All checks passing

## Test Configuration

### Environment Variables Required
```bash
# Admin authentication
ROUTER_ADMIN_TOKEN=your-admin-token-here
ROUTER_COOKIE_SECRET=your-cookie-secret

# Provider API keys (for full test coverage)
OPENAI_API_KEY=sk-...
GEMINI_API_KEY=AIza...
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...

# Provider enable flags
OPENAI_ENABLED=true
BEDROCK_ENABLED=true
OLLAMA_ENABLED=true
GEMINI_ENABLED=true
```

### Test API Key
Generated via `scripts/create_test_api_key.py`. Update the `TEST_API_KEY` variable in test files.

## Troubleshooting

### Tests Fail with "Connection Refused"
- Ensure server is running: `curl http://localhost:8080/healthz`
- Check port 8080 is not blocked by firewall

### Provider Tests Skipped
- Provider disabled via environment variable (`{PROVIDER}_ENABLED=false`)
- Provider credentials not configured
- Provider not enabled in database

### Authentication Failures
- Verify `ROUTER_ADMIN_TOKEN` is set in `.env`
- Check token matches between `.env` and test files
- Ensure cookies.txt is being used correctly

### Database Errors
- Check database exists: `ls -la data/router.sqlite`
- Verify database permissions
- Run migrations: Server startup runs migrations automatically

## Test Development

### Adding New E2E Tests

1. Create test file in `tests/e2e/`
2. Import required modules:
   ```python
   import httpx
   import asyncio
   from app.config import settings
   ```
3. Add test functions with descriptive names
4. Update this README with test coverage

### Best Practices

- Test one feature per test function
- Use descriptive assertion messages
- Clean up test data after each test
- Handle expected failures gracefully
- Log test progress for debugging

## See Also

- [docs/TESTING.md](../../docs/TESTING.md) - Testing overview
- [docs/TESTING_GUIDE.md](../../docs/TESTING_GUIDE.md) - Comprehensive testing procedures
- [scripts/README.md](../../scripts/README.md) - Operational utility scripts
- [docs/PROVIDERS.md](../../docs/PROVIDERS.md) - Provider setup and configuration
