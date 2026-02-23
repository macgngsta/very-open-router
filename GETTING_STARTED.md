# Very Open Router v0.1 - Getting Started

This is the official quick start guide for Very Open Router. Follow these steps to get up and running with the admin console in under 10 minutes.

---

## Prerequisites

- Python 3.9+
- SQLite3
- Active provider API keys (OpenAI, Anthropic, etc.)

---

## Step 1: Install Dependencies

**Option A: Using uv (faster, recommended)**

[uv](https://github.com/astral-sh/uv) is a fast Python package installer and resolver that's 10-100x faster than pip.

```bash
# Install uv if you haven't already
curl -LsSf https://astral.sh/uv/install.sh | sh
# Or on Windows: pip install uv

# Create virtual environment and install dependencies
cd /Users/gregtam/Documents/personal/very-open-router
uv venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
uv pip install -r requirements.txt
```

**Option B: Using pip (traditional)**

```bash
cd /Users/gregtam/Documents/personal/very-open-router
pip install -r requirements.txt
```

**New dependencies added:**
- `jinja2>=3.1.0` - Template rendering
- `itsdangerous>=2.1.0` - Cookie signing (already present)

---

## Step 2: Set Environment Variables

Create or update your `.env` file:

```bash
# Admin Console (NEW - Required)
ROUTER_ADMIN_TOKEN=changeme-secure-token-here
ROUTER_COOKIE_SECRET=changeme-secret-key-here

# Database (optional, defaults to /data/router.sqlite)
DATABASE_PATH=./data/router.sqlite

# Provider Credentials (existing)
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
OLLAMA_BASE_URL=http://localhost:11434

# Health & Routing (existing)
HEALTH_CHECK_INTERVAL=1.0
CLASSIFIER_ENABLED=true
```

**Generate secure tokens:**

```bash
# For ROUTER_ADMIN_TOKEN
python3 -c "import secrets; print(secrets.token_urlsafe(32))"

# For ROUTER_COOKIE_SECRET
python3 -c "import secrets; print(secrets.token_hex(32))"
```

---

## Step 3: Start the Application

```bash
uvicorn app.main:app --host 0.0.0.0 --port 5001 --reload
```

**Expected startup logs:**

```
INFO:     Starting LLM Gateway
INFO:     Database initialized
INFO:     Seeding default data...
INFO:     Created 4 logical models
INFO:     Created 3 providers
INFO:     Migrated 8 model candidates
INFO:     Configuration loaded (version 1)
INFO:     Configuration watch loop started
INFO:     Health check loop started
INFO:     Admin routes registered
INFO:     Application startup complete.
```

---

## Step 4: Access the Admin Console

Open your browser and navigate to:

**http://localhost:5001/admin**

You'll be redirected to the login page.

### Login

1. Enter your `ROUTER_ADMIN_TOKEN` value
2. Click "Login"
3. You'll receive a session cookie (valid for 24 hours)
4. Redirected to the dashboard

---

## Step 5: Explore the Dashboard

Once logged in, you'll see:

### Summary Cards
- Total requests in the selected time window (1h, 24h, 7d)
- Success rate percentage
- Error count
- Average/P50/P95 latency

### Provider Health Table (auto-refreshes every 10s)
- Provider name and status (✓ ok or ✗ error)
- Request count
- Error rate percentage
- Average latency
- Last health check time

### Top Models
- Most-used models
- Request counts
- Success rates
- Latency stats

### Recent Errors
- Last 10 errors
- Timestamp, provider, model
- Error type and message

---

## Step 6: Manage Providers

Navigate to **Providers** in the sidebar.

### Add a New Provider

1. Click "Add Provider"
2. Fill in the form:
   - Provider ID (e.g., `openai-backup`)
   - Type (openai, anthropic, bedrock, ollama, internal)
   - Display name
   - Configuration (API key env var, base URL)
3. Click "Save"
4. **Wait 2 seconds** - changes auto-reload!

### Edit a Provider

1. Click "Edit" next to any provider
2. Modify settings
3. Click "Save"
4. Changes take effect in 2 seconds

### Toggle Provider On/Off

Click the toggle switch next to any provider. Takes effect immediately.

---

## Step 7: Configure Models

Navigate to **Models** in the sidebar.

### View Logical Models

Logical models are the names exposed via your API:
- `auto` - Automatic selection
- `low` - Low-cost models
- `mid` - Mid-tier models
- `high` - High-performance models

### View Candidates

Each logical model can have multiple provider candidates. The router scores them based on:
- Cost
- Latency
- Error rate
- Health status

### Add a Candidate

1. Select a logical model
2. Click "Add Candidate"
3. Fill in:
   - Provider
   - Model ID
   - Tier (low/mid/high)
   - Cost per 1k tokens
   - Capabilities (streaming, tools, vision)
4. Click "Save"

---

## Step 8: Monitor Requests

Navigate to **Requests** in the sidebar.

### Filter Requests

Use the filter bar to:
- Filter by status (success/error)
- Filter by provider
- Filter by model
- Filter by tier
- Set time range

### View Request Details

Click on any request to see:
- Request ID
- Start/end timestamps
- Latency
- Provider and model used
- Token counts
- Error details (if failed)

---

## Step 9: Adjust Settings

Navigate to **Settings** in the sidebar.

### Routing Weights

Adjust how the router scores candidates:
- **Cost weight** (default: 0.4)
- **Latency weight** (default: 0.3)
- **Error rate weight** (default: 0.2)
- **Health weight** (default: 0.1)

**Note:** Weights must sum to 1.0

### Health Checks

- **Interval** (seconds between checks, default: 1.0)
- **Timeout** (milliseconds, default: 600)

### Classifier

- **Enabled** (default: true)
- **Model** (default: llama3.2:3b)
- **Timeout** (milliseconds, default: 5000)
- **Fallback tier** (default: mid)

---

## Step 10: Test the API

### OpenAI-compatible endpoint

```bash
curl -X POST http://localhost:5001/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "auto",
    "messages": [{"role": "user", "content": "Hello!"}]
  }'
```

### Anthropic-compatible endpoint

```bash
curl -X POST http://localhost:5001/v1/messages \
  -H "Content-Type: application/json" \
  -H "anthropic-version: 2023-06-01" \
  -d '{
    "model": "auto",
    "messages": [{"role": "user", "content": "Hello!"}],
    "max_tokens": 100
  }'
```

### Check the dashboard

After making requests, refresh the dashboard to see:
- Updated request counts
- Latency statistics
- Which providers/models were selected

---

## Common Operations

### Change Routing Weights

Want to prioritize cost over latency?

1. Go to **Settings**
2. Adjust weights: cost=0.6, latency=0.2, error_rate=0.15, health=0.05
3. Click "Save"
4. Next request uses new weights (within 2 seconds)

### Disable an Unreliable Provider

1. Go to **Providers**
2. Toggle off the provider
3. Router immediately stops using it

### Add a New Model

1. Go to **Models**
2. Click "Add Candidate"
3. Select provider, enter model ID, set tier and cost
4. Click "Save"
5. Model is available for routing within 2 seconds

### View Recent Errors

1. Go to **Dashboard**
2. Scroll to "Recent Errors"
3. Click on an error to see full details
4. Identify problematic providers/models

---

## Troubleshooting

### "Admin console disabled" in logs

**Problem:** `ROUTER_ADMIN_TOKEN` not set.

**Solution:**
```bash
export ROUTER_ADMIN_TOKEN="your-secure-token"
# Restart the application
```

### "Invalid token" on login

**Problem:** Token doesn't match `ROUTER_ADMIN_TOKEN`.

**Solution:** Check your `.env` file and ensure the token is correct.

### Session expired

**Problem:** Cookie expired (24 hours).

**Solution:** Login again at `/admin/login`.

### Static files not loading

**Problem:** CSS/JS not loading.

**Solution:** Check that `/admin/static` is mounted correctly in `app/main.py`.

### Configuration not reloading

**Problem:** Changes not taking effect.

**Solution:**
1. Check logs for "Configuration loaded (version X)"
2. Ensure watch loop is running
3. Wait at least 2 seconds after making changes

### Provider always unhealthy

**Problem:** Health checks failing.

**Solution:**
1. Check provider credentials in `.env`
2. Verify base URL is correct
3. Check network connectivity
4. View health history at `/admin/health`

---

## API Reference

All API endpoints require authentication (session cookie).

### Metrics

- `GET /admin/api/metrics/summary?window=1h|24h|7d`
- `GET /admin/api/metrics/providers?window=...`
- `GET /admin/api/metrics/models?window=...`
- `GET /admin/api/metrics/errors?window=...&limit=50`

### Providers

- `GET /admin/api/providers`
- `POST /admin/api/providers`
- `GET /admin/api/providers/{id}`
- `PUT /admin/api/providers/{id}`
- `DELETE /admin/api/providers/{id}`
- `POST /admin/api/providers/{id}/toggle`

### Models

- `GET /admin/api/logical-models`
- `GET /admin/api/candidates?logical_model=...`
- `POST /admin/api/candidates`
- `PUT /admin/api/candidates/{id}`
- `DELETE /admin/api/candidates/{id}`

### Settings

- `GET /admin/api/settings`
- `PUT /admin/api/settings/{key}`

### Health & Logs

- `GET /admin/api/health/latest`
- `GET /admin/api/requests?limit=100&status=...&provider_id=...`

---

## Security Best Practices

1. **Use strong tokens**
   - At least 32 random characters
   - Never commit to version control

2. **Enable HTTPS in production**
   - Use a reverse proxy (nginx, Caddy)
   - Set `Secure` flag on cookies

3. **Restrict admin access**
   - Firewall `/admin/*` endpoints
   - Only allow from trusted IPs

4. **Regular backups**
   - Backup `router.sqlite` regularly
   - Includes all configuration and logs

5. **Monitor audit logs**
   - Review changes periodically
   - Look for unauthorized modifications

---

## Next Steps

- **Quick Reference**: [QUICK_REFERENCE.md](QUICK_REFERENCE.md) - One-page cheat sheet
- **Admin Console Guide**: [docs/admin/CONSOLE_GUIDE.md](docs/admin/CONSOLE_GUIDE.md) - Detailed admin documentation
- **Admin Templates**: [docs/admin/TEMPLATES.md](docs/admin/TEMPLATES.md) - Template reference
- **Testing Guide**: [docs/TESTING.md](docs/TESTING.md) - How to test the system
- **Operations**: [docs/OPERATIONS.md](docs/OPERATIONS.md) - Production deployment guide
- **Troubleshooting**: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) - Common issues and solutions
- **Knowledge Base**: [KNOWLEDGE_BASE.md](KNOWLEDGE_BASE.md) - Complete system reference
- **Implementation Details**: [docs/IMPLEMENTATION.md](docs/IMPLEMENTATION.md) - v0.1 implementation summary

---

## Support

For issues or questions:
- Check troubleshooting section above
- See [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) for comprehensive troubleshooting
- Review log files for error details
- Consult [KNOWLEDGE_BASE.md](KNOWLEDGE_BASE.md) for complete reference

---

**Congratulations!** You're now running LLM Gateway v0.1 with full admin console. 🎉
