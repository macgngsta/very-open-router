# LLM Gateway v0.1 - Complete Testing Guide

This guide will walk you through testing every aspect of the v0.1 implementation.

---

## Prerequisites

Before testing, ensure you have:
- Python 3.9+
- SQLite3
- At least one provider API key (OpenAI, Anthropic, or Ollama)

---

## Phase 1: Environment Setup

### 1.1 Create Environment File

```bash
# Copy the example
cp .env.example .env

# Generate secure tokens
python3 -c "import secrets; print('ROUTER_ADMIN_TOKEN=' + secrets.token_urlsafe(32))" >> .env
python3 -c "import secrets; print('ROUTER_COOKIE_SECRET=' + secrets.token_hex(32))" >> .env

# Edit .env and add your provider credentials
```

Your `.env` should look like this:

```bash
DATABASE_PATH=./data/router.sqlite
HEALTH_CHECK_INTERVAL=1
HEALTH_CHECK_TIMEOUT=0.6

# Add your real API keys here
OPENAI_API_KEY=sk-proj-...
ANTHROPIC_API_KEY=sk-ant-...
OLLAMA_BASE_URL=http://localhost:11434

CLASSIFIER_MODEL=llama3.2:3b
CLASSIFIER_ENABLED=true
LOG_LEVEL=INFO

# These were generated above
ROUTER_ADMIN_TOKEN=your-generated-token
ROUTER_COOKIE_SECRET=your-generated-secret
```

### 1.2 Install Dependencies

**Using uv (faster, recommended):**
```bash
uv pip install -r requirements.txt
```

**Using pip (traditional):**
```bash
pip install -r requirements.txt
```

**Expected output:**
```
Successfully installed fastapi uvicorn httpx pydantic aiosqlite jinja2 itsdangerous ...
```

### 1.3 Verify Directory Structure

```bash
ls -la app/admin/
```

**Should show:**
- `__init__.py`
- `auth.py`
- `api_routes.py`
- `web_routes.py`
- `queries.py`
- `seed.py`
- `templates/` (directory)
- `static/` (directory)

---

## Phase 2: Initial Startup

### 2.1 Start the Application

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

### 2.2 Check Startup Logs

**Look for these key messages:**

✅ **Database initialization:**
```
INFO:     Starting LLM Gateway
INFO:     Database initialized
```

✅ **Seed data creation:**
```
INFO:     Seeding default settings...
INFO:     Seeded 7 default settings
INFO:     Created logical model: auto
INFO:     Created logical model: low
INFO:     Created logical model: mid
INFO:     Created logical model: high
INFO:     Created provider: openai
INFO:     Created provider: anthropic
INFO:     Migrated 8 model candidates from hardcoded registry
INFO:     Seed data initialization complete
```

✅ **Configuration loading:**
```
INFO:     Configuration loaded (version 1)
INFO:     Configuration includes 3 providers
INFO:     Configuration includes 8 model candidates
INFO:     Configuration watch loop started
```

✅ **Health checks:**
```
INFO:     Health check loop started
DEBUG:    Health check completed: 2/3 providers healthy
```

✅ **Admin console:**
```
INFO:     Admin routes registered at /admin
INFO:     Static files mounted at /admin/static
```

**If you see errors:**
- Missing dependencies → Run `uv pip install -r requirements.txt` (or `pip install -r requirements.txt`)
- Database errors → Check `DATABASE_PATH` directory exists
- Config errors → Verify `.env` file is correct

---

## Phase 3: Basic Health Check

### 3.1 Test Gateway Health

```bash
curl http://localhost:8080/healthz
```

**Expected response:**
```json
{"status": "ok"}
```

### 3.2 Test Provider Health

```bash
curl http://localhost:8080/health/strategies
```

**Expected response:**
```json
{
  "openai": {
    "ok": true,
    "latency_ms": 123.45,
    "checked_at": 1708642800000,
    "error_message": null
  },
  "anthropic": {
    "ok": true,
    "latency_ms": 234.56,
    "checked_at": 1708642801000,
    "error_message": null
  }
}
```

---

## Phase 4: Admin Console Login

### 4.1 Access Login Page

Open browser: **http://localhost:8080/admin**

**Expected behavior:**
- Redirects to `/admin/login`
- Shows login form
- Styled with Pico.css

### 4.2 Test Invalid Login

1. Enter wrong token: `wrong-token`
2. Click "Login"

**Expected:**
- Error message: "Invalid admin token"
- Remains on login page

### 4.3 Test Valid Login

1. Enter your `ROUTER_ADMIN_TOKEN` from `.env`
2. Click "Login"

**Expected:**
- Redirects to `/admin` (dashboard)
- Cookie set: `admin_session`
- Dashboard loads with metrics

### 4.4 Verify Session Cookie

Open browser dev tools → Application → Cookies

**Should see:**
- Name: `admin_session`
- Value: Long signed string
- HttpOnly: ✓
- Secure: ✓ (if HTTPS)
- SameSite: Lax
- Expires: 24 hours from now

---

## Phase 5: Dashboard Testing

### 5.1 Summary Metrics

**Check the summary cards show:**
- Total Calls (may be 0 initially)
- Success Rate (% or N/A)
- Errors (count)
- Avg Latency (ms)

**Test time window selector:**
1. Click "1h" → Metrics update
2. Click "24h" → Metrics update
3. Click "7d" → Metrics update

### 5.2 Provider Health Table

**Verify table shows:**
- Provider name (OpenAI, Anthropic, etc.)
- Status badge (✓ ok or ✗ error)
- Calls count
- Error rate %
- Avg latency
- Last checked time

**Wait 10 seconds:**
- Table should auto-refresh (HTMX)
- "Last checked" times should update

### 5.3 Top Models Table

Initially might be empty. After making API requests (Phase 7), should show:
- Model names
- Call counts
- Error rates
- Avg latency

### 5.4 Recent Errors

Initially should be empty or show system errors only.

---

## Phase 6: Provider Management

### 6.1 View Providers

Navigate to **Providers** in sidebar.

**Verify table shows:**
- Provider ID
- Type (openai, anthropic, ollama)
- Display name
- Enabled toggle
- Health status
- Actions (Edit, Delete)

### 6.2 Add a New Provider

1. Click "Add Provider"
2. Fill in form:
   ```
   Provider ID: test-openai
   Type: openai
   Display Name: Test OpenAI
   Enabled: ✓
   Base URL: https://api.openai.com/v1
   API Key Env: OPENAI_API_KEY
   ```
3. Click "Save"

**Expected:**
- Success message
- Redirects to provider list
- New provider appears in table
- **Wait 2 seconds** → Check logs for "Configuration loaded (version 2)"

### 6.3 Verify Hot Reload

**Check application logs:**
```
INFO:     Configuration changed (version 2)
INFO:     Configuration loaded (version 2)
INFO:     Configuration includes 4 providers
```

**No restart required!** ✨

### 6.4 Edit Provider

1. Click "Edit" next to test-openai
2. Change display name: "Test OpenAI Updated"
3. Click "Save"

**Expected:**
- Success message
- Updated name in list
- Logs show version 3

### 6.5 Toggle Provider

1. Click toggle switch next to test-openai
2. Switch should animate

**Expected:**
- Provider disabled (grayed out or indicator changes)
- Logs show configuration reload
- Provider won't be used for routing

### 6.6 Delete Provider

1. Click "Delete" next to test-openai
2. Confirm deletion

**Expected:**
- Provider removed from list
- Logs show version 4

---

## Phase 7: API Request Testing

### 7.1 Make OpenAI-Compatible Request

```bash
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "auto",
    "messages": [
      {"role": "user", "content": "Say hello in one word"}
    ]
  }'
```

**Expected response:**
```json
{
  "id": "req_xxx",
  "object": "chat.completion",
  "created": 1708642800,
  "model": "gpt-4o-mini",
  "choices": [{
    "index": 0,
    "message": {
      "role": "assistant",
      "content": "Hello"
    },
    "finish_reason": "stop"
  }],
  "usage": {
    "prompt_tokens": 10,
    "completion_tokens": 1,
    "total_tokens": 11
  }
}
```

**Check logs:**
```
INFO:     Classified request as tier 'low' with confidence 0.85
INFO:     Selected openai/gpt-3.5-turbo (score: 0.32)
```

### 7.2 Make Anthropic-Compatible Request

```bash
curl -X POST http://localhost:8080/v1/messages \
  -H "Content-Type: application/json" \
  -H "anthropic-version: 2023-06-01" \
  -d '{
    "model": "auto",
    "messages": [
      {"role": "user", "content": "Say hello in one word"}
    ],
    "max_tokens": 10
  }'
```

**Expected response:**
```json
{
  "id": "req_xxx",
  "type": "message",
  "role": "assistant",
  "content": [
    {
      "type": "text",
      "text": "Hello"
    }
  ],
  "model": "claude-3-haiku-20240307",
  "usage": {
    "input_tokens": 10,
    "output_tokens": 1
  }
}
```

### 7.3 Test Tier Forcing

```bash
# Force high tier
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "high",
    "messages": [
      {"role": "user", "content": "Explain quantum computing"}
    ]
  }'
```

**Expected:**
- Uses high-tier model (gpt-4o or claude-3-opus)
- Check logs for "Using forced tier: high"

### 7.4 Test Provider Forcing

```bash
# Force anthropic provider
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "X-Force-Provider: anthropic" \
  -d '{
    "model": "auto",
    "messages": [
      {"role": "user", "content": "Hello"}
    ]
  }'
```

**Expected:**
- Uses Anthropic model
- Check logs for "Using forced provider: anthropic"

---

## Phase 8: Dashboard Verification

### 8.1 Refresh Dashboard

Go back to **http://localhost:8080/admin**

**Verify updated metrics:**
- Total Calls: Should be > 0 (from Phase 7 requests)
- Success Rate: Should be 100% (if all succeeded)
- Avg Latency: Should show real latency

### 8.2 Check Top Models

**Should now show:**
- Models you used (gpt-3.5-turbo, claude-3-haiku, etc.)
- Call counts matching your requests
- Success rates
- Average latency

### 8.3 Check Provider Metrics

**Should show:**
- Providers you used
- Request counts
- Error rates
- Latency stats
- Current health status

---

## Phase 9: Model Management

### 9.1 View Models

Navigate to **Models** in sidebar.

**Verify shows:**
- Logical models (auto, low, mid, high)
- Candidates table with provider models
- Filter by logical model

### 9.2 Add Model Candidate

1. Click "Add Candidate"
2. Fill in form:
   ```
   Logical Model: mid
   Provider: openai
   Model ID: gpt-4o-mini
   Tier: mid
   Enabled: ✓
   Streaming: ✓
   Tools: ✓
   Vision: ✗
   Cost In (per 1M tokens): 150
   Cost Out (per 1M tokens): 600
   Priority: 100
   ```
3. Click "Save"

**Expected:**
- Success message
- New candidate appears in table
- Configuration reloads

### 9.3 Test New Candidate

Make a request with tier "mid":

```bash
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "mid",
    "messages": [
      {"role": "user", "content": "Test"}
    ]
  }'
```

**Check logs:**
- Should include your new candidate in scoring
- Might be selected based on cost/latency/health

---

## Phase 10: Settings Management

### 10.1 View Settings

Navigate to **Settings** in sidebar.

**Verify shows:**
- Routing weights (cost, latency, error_rate, health)
- Health check settings (interval, timeout)
- Classifier settings (enabled, model, timeout, fallback)

### 10.2 Adjust Routing Weights

1. Change cost weight: 0.4 → 0.6
2. Change latency weight: 0.3 → 0.2
3. Ensure all weights sum to 1.0
4. Click "Save"

**Expected:**
- Success message
- Settings updated
- Configuration reloads

### 10.3 Verify Weight Change

Make several requests:

```bash
for i in {1..5}; do
  curl -X POST http://localhost:8080/v1/chat/completions \
    -H "Content-Type: application/json" \
    -d '{
      "model": "auto",
      "messages": [{"role": "user", "content": "Test '$i'"}]
    }'
  sleep 1
done
```

**Expected:**
- Router now prioritizes cost more (weight 0.6 vs 0.4)
- Cheaper models should be selected more often

---

## Phase 11: Request Log Viewer

### 11.1 View Requests

Navigate to **Requests** in sidebar.

**Verify shows:**
- List of all requests from Phase 7+
- Request ID, timestamp, model, provider, status, latency

### 11.2 Filter Requests

Test filters:
1. Status: "success" → Shows only successful requests
2. Status: "error" → Shows only errors
3. Provider: "openai" → Shows only OpenAI requests
4. Clear filters → Shows all

### 11.3 View Request Details

Click on any request.

**Modal should show:**
- Request ID
- Full timestamps (started, ended)
- Latency
- Ingress protocol (openai/anthropic)
- Requested model
- Routed provider and model
- Tier
- Token counts (estimated and actual)
- Status
- Error details (if failed)

---

## Phase 12: Health History

### 12.1 View Health History

Navigate to **Health** in sidebar.

**Verify shows:**
- Provider selector dropdown
- Current status summary
- Health check history table
- Uptime statistics

### 12.2 Select Provider

1. Choose "openai" from dropdown
2. Click "Load History"

**Expected:**
- Table shows recent health checks
- Timestamp, status, latency for each check
- Graph/chart if implemented

### 12.3 Verify Health Checks

**Wait 5-10 seconds:**
- New health checks appear
- Auto-refresh updates the table
- Recent checks at top

---

## Phase 13: Error Testing

### 13.1 Cause a Provider Error

Temporarily break a provider:

1. Go to **Providers**
2. Edit "openai"
3. Change Base URL to: `https://invalid-url.example.com/v1`
4. Save

**Wait 2 seconds for reload.**

### 13.2 Make Request to Broken Provider

```bash
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "X-Force-Provider: openai" \
  -d '{
    "model": "auto",
    "messages": [{"role": "user", "content": "Test"}]
  }'
```

**Expected:**
- Request fails
- Error response returned
- Logs show connection error

### 13.3 Check Error Dashboard

Go to **Dashboard** → **Recent Errors**

**Should show:**
- Your failed request
- Error type: "provider_error" or "connection_error"
- Error message with details
- Timestamp

### 13.4 Check Provider Health

Go to **Providers**

**Should show:**
- OpenAI status: ✗ error
- Error message in tooltip or column

### 13.5 Fix Provider

1. Edit "openai"
2. Restore Base URL: `https://api.openai.com/v1`
3. Save
4. Wait 2-5 seconds

**Expected:**
- Health check succeeds
- Status changes to ✓ ok
- Next request succeeds

---

## Phase 14: Audit Log Testing

### 14.1 Check Audit Log (via API)

```bash
# Get session cookie from browser dev tools
# Or login via API first

curl http://localhost:8080/admin/api/audit-log?limit=20 \
  -H "Cookie: admin_session=your-session-cookie"
```

**Expected response:**
```json
[
  {
    "id": 1,
    "ts": "2024-02-22T10:30:00Z",
    "actor": "admin",
    "action": "create",
    "entity_type": "provider",
    "entity_id": "test-openai",
    "diff_json": "{\"provider_id\":\"test-openai\",...}"
  },
  ...
]
```

### 14.2 Verify Audit Entries

Each action from Phase 6-10 should have audit log entry:
- Provider created
- Provider updated
- Provider deleted
- Candidate created
- Setting updated

---

## Phase 15: Performance Testing

### 15.1 Load Test

```bash
# Install apache bench
# brew install httpd (macOS)
# apt install apache2-utils (Linux)

# Test 100 requests, 10 concurrent
ab -n 100 -c 10 -p request.json -T application/json \
  http://localhost:8080/v1/chat/completions
```

**Create `request.json`:**
```json
{
  "model": "auto",
  "messages": [
    {"role": "user", "content": "Hello"}
  ]
}
```

**Expected:**
- All requests succeed
- Avg response time < 2 seconds
- No crashes or errors
- Dashboard updates with new requests

### 15.2 Check Dashboard Under Load

While load test runs:
1. Refresh dashboard
2. Watch Total Calls increase
3. Monitor Success Rate
4. Check Avg Latency

**Should remain responsive** with auto-refresh working.

---

## Phase 16: Hot-Reload Stress Test

### 16.1 Rapid Configuration Changes

Make several quick changes:

```bash
# Via API (faster than UI)
curl -X PUT http://localhost:8080/admin/api/settings/routing.weights \
  -H "Cookie: admin_session=..." \
  -H "Content-Type: application/json" \
  -d '{"cost":0.5,"latency":0.3,"error_rate":0.15,"health":0.05}'

sleep 3

curl -X PUT http://localhost:8080/admin/api/settings/routing.weights \
  -H "Cookie: admin_session=..." \
  -H "Content-Type: application/json" \
  -d '{"cost":0.4,"latency":0.4,"error_rate":0.1,"health":0.1}'

sleep 3

curl -X PUT http://localhost:8080/admin/api/settings/routing.weights \
  -H "Cookie: admin_session=..." \
  -H "Content-Type: application/json" \
  -d '{"cost":0.6,"latency":0.2,"error_rate":0.1,"health":0.1}'
```

**Check logs:**
```
INFO:     Configuration changed (version 2)
INFO:     Configuration loaded (version 2)
INFO:     Configuration changed (version 3)
INFO:     Configuration loaded (version 3)
INFO:     Configuration changed (version 4)
INFO:     Configuration loaded (version 4)
```

**Verify:**
- No crashes
- All reloads successful
- Requests still work during reload

---

## Phase 17: Session Testing

### 17.1 Test Session Expiry

**Manually expire session:**
1. Login to admin console
2. Check browser dev tools for cookie expiry time
3. Manually edit cookie in dev tools (set expiry to past)
4. Try to access admin page

**Expected:**
- Redirects to login
- Shows "Session expired" or similar

### 17.2 Test Logout

1. Login to admin console
2. Click "Logout" (if button exists) or navigate to logout endpoint
3. Try to access dashboard

**Expected:**
- Cookie cleared
- Redirects to login

---

## Phase 18: Browser Compatibility

Test in multiple browsers:

### Chrome/Edge
- ✓ All features work
- ✓ HTMX auto-refresh
- ✓ Responsive design
- ✓ Dark mode (if enabled)

### Firefox
- ✓ All features work
- ✓ HTMX auto-refresh
- ✓ Responsive design

### Safari
- ✓ All features work
- ✓ HTMX auto-refresh
- ✓ Responsive design

### Mobile (Responsive)
1. Open browser dev tools
2. Toggle device toolbar
3. Test at various sizes:
   - iPhone SE (375px)
   - iPad (768px)
   - Desktop (1920px)

**Expected:**
- Layout adapts
- Tables scrollable on mobile
- Buttons remain clickable
- Text readable

---

## Phase 19: Database Verification

### 19.1 Check Database Tables

```bash
sqlite3 ./data/router.sqlite
```

```sql
-- List all tables
.tables

-- Should show:
-- app_settings
-- audit_log
-- health_checks
-- logical_models
-- model_candidates
-- providers
-- request_log
-- strategy_state

-- Check providers
SELECT provider_id, type, enabled FROM providers;

-- Check settings
SELECT key, value_json FROM app_settings;

-- Check logical models
SELECT logical_model, tier FROM logical_models;

-- Check candidates
SELECT logical_model, provider_id, provider_model_id, tier, enabled
FROM model_candidates;

-- Check request log
SELECT COUNT(*) FROM request_log;

-- Check audit log
SELECT COUNT(*) FROM audit_log;

.exit
```

### 19.2 Verify Indexes

```sql
sqlite3 ./data/router.sqlite

-- List all indexes
.schema

-- Should see indexes like:
-- idx_providers_enabled
-- idx_model_candidates_logical
-- idx_request_log_status_started
-- etc.
```

---

## Phase 20: Final Verification Checklist

Run through this checklist:

### Application Startup
- [ ] Application starts without errors
- [ ] Database initializes successfully
- [ ] Seed data created (if first run)
- [ ] Configuration loaded
- [ ] Config watch loop started
- [ ] Health check loop started
- [ ] Admin routes registered

### Authentication
- [ ] Login page accessible
- [ ] Invalid token rejected
- [ ] Valid token accepted
- [ ] Session cookie created
- [ ] Session persists across page loads
- [ ] Protected routes require auth

### Dashboard
- [ ] Summary metrics display
- [ ] Time window selector works
- [ ] Provider health table shows
- [ ] Auto-refresh works (10s)
- [ ] Top models display
- [ ] Recent errors display

### Provider Management
- [ ] View providers works
- [ ] Add provider works
- [ ] Edit provider works
- [ ] Toggle provider works
- [ ] Delete provider works
- [ ] Hot-reload within 2 seconds

### Model Management
- [ ] View logical models works
- [ ] View candidates works
- [ ] Add candidate works
- [ ] Edit candidate works
- [ ] Delete candidate works

### Settings
- [ ] View settings works
- [ ] Update settings works
- [ ] Routing weights update
- [ ] Health check settings update
- [ ] Classifier settings update

### API Requests
- [ ] OpenAI endpoint works
- [ ] Anthropic endpoint works
- [ ] Auto model selection works
- [ ] Tier forcing works
- [ ] Provider forcing works
- [ ] Streaming works (if implemented)

### Monitoring
- [ ] Request logs display
- [ ] Filter requests works
- [ ] Request details modal works
- [ ] Health history displays
- [ ] Audit log tracks changes

### Error Handling
- [ ] Provider errors caught
- [ ] Errors show in dashboard
- [ ] Error details captured
- [ ] Health status updates

### Performance
- [ ] Hot-reload < 2 seconds
- [ ] Dashboard responsive
- [ ] API requests < 2 seconds
- [ ] No memory leaks
- [ ] No crashes under load

---

## Troubleshooting

### "Configuration not loaded"
- Check database path exists
- Verify database file permissions
- Check for init_db() errors in logs

### "Admin routes not registered"
- Verify `ROUTER_ADMIN_TOKEN` is set
- Check .env file loaded
- Restart application

### "Session cookie not set"
- Verify `ROUTER_COOKIE_SECRET` is set
- Check browser allows cookies
- Try different browser

### "HTMX not working"
- Check static files mounted correctly
- Verify HTMX CDN accessible
- Check browser console for errors

### "Health checks failing"
- Verify provider credentials
- Check network connectivity
- Verify base URLs correct
- Check provider status pages

---

## Success Criteria

You've successfully tested v0.1 when:

✅ All 20 testing phases complete
✅ All checklist items checked
✅ No critical errors in logs
✅ Admin console fully functional
✅ Configuration hot-reload works
✅ Provider management works
✅ API requests route correctly
✅ Metrics display accurately

---

## Next Steps

After successful testing:

1. **Deploy to production** (see deployment guide)
2. **Set up monitoring** (logs, alerts)
3. **Configure backups** (database snapshots)
4. **Document for team** (operational procedures)
5. **Plan v0.2 features** (encrypted secrets, multi-user, etc.)

---

## Getting Help

If you encounter issues:

1. Check application logs
2. Review this testing guide
3. Consult troubleshooting section
4. Check documentation in `app/admin/`
5. Review implementation summaries

---

**Happy Testing!** 🚀
