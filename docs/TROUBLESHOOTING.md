# Troubleshooting Guide

This guide helps you diagnose and resolve common issues with Very Open Router.

---

## Table of Contents

1. [Quick Diagnostics](#quick-diagnostics)
2. [Setup Issues](#setup-issues)
3. [Runtime Issues](#runtime-issues)
4. [Performance Issues](#performance-issues)
5. [Admin Console Issues](#admin-console-issues)
6. [Provider Issues](#provider-issues)
7. [Database Issues](#database-issues)
8. [Debugging Tools](#debugging-tools)

---

## Quick Diagnostics

### Pre-Flight Check

Run the quick test script before troubleshooting:

```bash
python3 quick_test.py
```

This verifies:
- Python version (3.9+)
- Environment variables
- Directory structure
- File presence
- Dependencies
- Database structure

### Basic Health Checks

```bash
# Check if server is running
curl http://localhost:8080/healthz

# Expected response:
# {"status": "healthy"}

# Check provider health
curl http://localhost:8080/health/strategies

# Check logs
tail -f <log-file>  # or check console output
```

### Common Error Messages

| Error | Likely Cause | Quick Fix |
|-------|--------------|-----------|
| `Port already in use` | Another process on port 8080 | Use different port or kill process |
| `Admin console disabled` | Missing `ROUTER_ADMIN_TOKEN` | Set token in `.env` |
| `Database locked` | Multiple processes accessing DB | Check for duplicate processes |
| `Module not found` | Missing dependency | Run `uv pip install -r requirements.txt` (or `pip install -r requirements.txt`) |
| `Invalid token` | Wrong admin token | Check token in `.env` matches input |
| `No healthy providers` | All providers failing | Check credentials and network |

---

## Setup Issues

### Server Won't Start

#### Symptom
Server crashes immediately or won't start.

#### Diagnosis
```bash
# Check for errors
uvicorn app.main:app --reload

# Common errors:
# - ModuleNotFoundError
# - ImportError
# - SyntaxError
```

#### Solutions

**1. Port already in use:**
```bash
# Find process using port 8080
lsof -i :8080

# Kill the process
kill <PID>

# Or use a different port
uvicorn app.main:app --port 8081
```

**2. Missing dependencies:**
```bash
# Install dependencies (using uv - faster)
uv pip install -r requirements.txt
# Or: pip install -r requirements.txt

# Verify installation
uv pip list | grep fastapi
uv pip list | grep uvicorn
# Or: pip list | grep fastapi
```

**3. Python version:**
```bash
# Check Python version (need 3.9+)
python3 --version

# If too old, install newer version
# (method depends on your OS)
```

**4. Permission errors:**
```bash
# Check file permissions
ls -la app/

# Ensure data directory is writable
mkdir -p data
chmod 755 data
```

---

### Admin Console Shows 404

#### Symptom
Navigating to `/admin` returns 404 Not Found.

#### Diagnosis
```bash
# Check if ROUTER_ADMIN_TOKEN is set
echo $ROUTER_ADMIN_TOKEN

# Check startup logs for:
# "Admin routes registered"
```

#### Solutions

**1. Missing admin token:**
```bash
# Set token in .env
ROUTER_ADMIN_TOKEN=your-secure-token-here

# Or export in shell
export ROUTER_ADMIN_TOKEN="your-secure-token-here"

# Restart server
```

**2. Routes not registered:**
- Check `app/main.py` includes admin routes
- Verify `app/admin/web_routes.py` exists
- Check logs for "Admin routes registered"

**3. Static files missing:**
```bash
# Verify static files exist
ls -la app/admin/static/

# Should see: style.css, script.js
```

---

### Environment Variables Not Loading

#### Symptom
Application doesn't see environment variables from `.env` file.

#### Diagnosis
```bash
# Check if .env file exists
ls -la .env

# Check file contents
cat .env

# Test loading
python3 -c "from dotenv import load_dotenv; load_dotenv(); import os; print(os.getenv('ROUTER_ADMIN_TOKEN'))"
```

#### Solutions

**1. Install python-dotenv:**
```bash
uv pip install python-dotenv
# Or: pip install python-dotenv
```

**2. Check .env file location:**
- Must be in project root directory
- Same directory as `app/` folder

**3. Manual export:**
```bash
# Source .env file
export $(cat .env | xargs)

# Or export individually
export ROUTER_ADMIN_TOKEN="your-token"
```

---

### Database Initialization Fails

#### Symptom
Error creating or accessing database.

#### Diagnosis
```bash
# Check if data directory exists
ls -la data/

# Check database file
ls -la data/router.sqlite

# Check database integrity
sqlite3 data/router.sqlite "PRAGMA integrity_check;"
```

#### Solutions

**1. Create data directory:**
```bash
mkdir -p data
chmod 755 data
```

**2. Remove corrupted database:**
```bash
# Backup first (if it exists)
cp data/router.sqlite data/router.sqlite.backup

# Remove and let it recreate
rm data/router.sqlite

# Restart server
```

**3. Permission issues:**
```bash
# Ensure write permissions
chmod 666 data/router.sqlite
chmod 755 data/
```

---

## Runtime Issues

### Configuration Not Reloading

#### Symptom
Changes in admin console don't take effect.

#### Diagnosis
```bash
# Check logs for configuration reload messages
# Should see: "Configuration changed (version X → Y)"

# Check watch loop is running
# Should see at startup: "Configuration watch loop started"
```

#### Solutions

**1. Wait for reload:**
- Configuration reloads every 2 seconds
- Wait at least 2 seconds after making changes

**2. Check watch loop:**
- Look for "Configuration watch loop started" in logs
- If missing, watch loop didn't start

**3. Check database:**
```bash
sqlite3 data/router.sqlite "SELECT * FROM config_version;"
# Version should increment after each change
```

**4. Manual restart:**
```bash
# If auto-reload is stuck, restart server
# (Ctrl+C and restart, or systemctl restart)
```

---

### Health Checks Failing

#### Symptom
Dashboard shows providers as unhealthy.

#### Diagnosis
```bash
# Check provider health endpoint
curl http://localhost:8080/health/strategies

# Check specific provider manually
# OpenAI:
curl https://api.openai.com/v1/models \
  -H "Authorization: Bearer $OPENAI_API_KEY"

# Anthropic:
curl https://api.anthropic.com/v1/messages \
  -H "x-api-key: $ANTHROPIC_API_KEY" \
  -H "anthropic-version: 2023-06-01" \
  -d '{"model":"claude-3-haiku-20240307","messages":[{"role":"user","content":"hi"}],"max_tokens":10}'
```

#### Solutions

**1. Check API keys:**
```bash
# Verify keys are set
cat .env | grep API_KEY

# Test key validity (see curl commands above)
```

**2. Check network connectivity:**
```bash
# Test external connectivity
ping api.openai.com
curl -I https://api.openai.com

# Check DNS resolution
nslookup api.openai.com
```

**3. Check rate limits:**
- Verify you're not hitting provider rate limits
- Check provider dashboard for quota

**4. Adjust health check settings:**
```bash
# In .env, increase timeout
HEALTH_CHECK_TIMEOUT=1000  # milliseconds

# Or increase interval
HEALTH_CHECK_INTERVAL=5.0  # seconds
```

**5. Check provider base URLs:**
```bash
# Verify base URLs in .env
OPENAI_BASE_URL=https://api.openai.com/v1
ANTHROPIC_BASE_URL=https://api.anthropic.com

# For Ollama
OLLAMA_BASE_URL=http://localhost:11434
```

---

### API Requests Failing

#### Symptom
Requests to `/v1/chat/completions` or `/v1/messages` return errors.

#### Diagnosis
```bash
# Test OpenAI endpoint
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "auto",
    "messages": [{"role": "user", "content": "Hello"}]
  }' | jq .

# Check logs for error details
tail -f <log-file> | grep ERROR
```

#### Solutions

**1. No healthy providers:**
```bash
# Check provider health
curl http://localhost:8080/health/strategies

# If all unhealthy, fix provider issues (see above)
```

**2. Invalid model name:**
```bash
# List available models
sqlite3 data/router.sqlite "SELECT logical_model FROM logical_models;"

# Use valid model name (auto, low, mid, high)
```

**3. Missing required fields:**
```bash
# OpenAI format requires:
# - model
# - messages (array)

# Anthropic format requires:
# - model
# - messages (array)
# - max_tokens
```

**4. Check request logs:**
```bash
# View recent requests in admin console
# Navigate to: http://localhost:8080/admin/requests

# Or query database
sqlite3 data/router.sqlite "SELECT * FROM request_log ORDER BY started_at DESC LIMIT 10;"
```

---

### Session Expired / Authentication Issues

#### Symptom
"Session expired" or kicked out of admin console.

#### Diagnosis
```bash
# Check cookie expiration (24 hours from login)
# Check if ROUTER_COOKIE_SECRET changed

# Check logs for authentication errors
```

#### Solutions

**1. Re-login:**
- Navigate to http://localhost:8080/admin/login
- Enter `ROUTER_ADMIN_TOKEN`
- New session created

**2. Clear browser cookies:**
```javascript
// In browser console (F12)
document.cookie.split(";").forEach(c => {
  document.cookie = c.replace(/^ +/, "").replace(/=.*/, "=;expires=Thu, 01 Jan 1970 00:00:00 GMT;path=/");
});
```

**3. Check token hasn't changed:**
```bash
# Verify token in .env matches what you're entering
cat .env | grep ROUTER_ADMIN_TOKEN
```

---

## Performance Issues

### High Memory Usage

#### Symptom
Application consuming excessive memory.

#### Diagnosis
```bash
# Check memory usage
ps aux | grep uvicorn

# Detailed memory analysis
top -p $(pgrep -f "uvicorn app.main:app")
```

#### Solutions

**1. Reduce worker count:**
```bash
# Use fewer workers
uvicorn app.main:app --workers 2
```

**2. Prune old logs:**
```bash
# Delete old request logs
sqlite3 data/router.sqlite "DELETE FROM request_log WHERE started_at < datetime('now', '-30 days');"
sqlite3 data/router.sqlite "VACUUM;"
```

**3. Increase system memory:**
- Upgrade server resources
- Use swap space

**4. Set memory limits:**
```bash
# In systemd service
MemoryMax=2G
```

---

### Slow Dashboard Loading

#### Symptom
Admin dashboard takes long to load or update.

#### Diagnosis
```bash
# Check metrics API response time
time curl http://localhost:8080/admin/api/metrics/summary?window=24h

# Check database size
ls -lh data/router.sqlite

# Check query performance
sqlite3 data/router.sqlite "EXPLAIN QUERY PLAN SELECT * FROM request_log LIMIT 100;"
```

#### Solutions

**1. Reduce time window:**
- Use 1h instead of 7d window
- Aggregated data loads faster

**2. Prune old data:**
```bash
# Keep only recent history
sqlite3 data/router.sqlite "DELETE FROM request_log WHERE started_at < datetime('now', '-90 days');"
sqlite3 data/router.sqlite "VACUUM;"
```

**3. Add database indexes:**
```sql
CREATE INDEX IF NOT EXISTS idx_request_log_started_at ON request_log(started_at);
CREATE INDEX IF NOT EXISTS idx_request_log_provider ON request_log(provider_id);
CREATE INDEX IF NOT EXISTS idx_request_log_status ON request_log(status);
```

**4. Enable WAL mode:**
```bash
sqlite3 data/router.sqlite "PRAGMA journal_mode=WAL;"
```

---

### High Latency / Slow Responses

#### Symptom
API requests take too long to complete.

#### Diagnosis
```bash
# Check latency in dashboard
# View P95 latency metrics

# Test specific provider
time curl https://api.openai.com/v1/chat/completions \
  -H "Authorization: Bearer $OPENAI_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"gpt-3.5-turbo","messages":[{"role":"user","content":"hi"}]}'

# Check if classifier is slow
# Classifier timeout default: 5000ms
```

#### Solutions

**1. Adjust routing weights:**
- Increase latency weight to prefer faster providers
- Settings → Adjust latency weight to 0.5+

**2. Disable slow providers:**
- Toggle off providers with high latency
- Providers → Toggle switch

**3. Increase classifier timeout:**
```bash
# In .env
CLASSIFIER_TIMEOUT=10000  # 10 seconds
```

**4. Use faster models:**
- Prefer gpt-3.5-turbo over gpt-4
- Use Claude Haiku over Opus

---

## Admin Console Issues

### CSS/JavaScript Not Loading

#### Symptom
Admin console displays without styling or functionality.

#### Diagnosis
```bash
# Check browser console (F12) for 404 errors

# Verify static files exist
ls -la app/admin/static/
# Should see: style.css, script.js

# Check static file mount
# Look in logs for static file mounting
```

#### Solutions

**1. Verify static files exist:**
```bash
ls -la app/admin/static/style.css
ls -la app/admin/static/script.js
```

**2. Check static file mount in app/main.py:**
```python
from fastapi.staticfiles import StaticFiles

app.mount("/admin/static", StaticFiles(directory="app/admin/static"), name="admin-static")
```

**3. Clear browser cache:**
- Hard reload: Ctrl+Shift+R (Windows/Linux) or Cmd+Shift+R (Mac)
- Or clear cache in browser settings

**4. Check file permissions:**
```bash
chmod 644 app/admin/static/*.css
chmod 644 app/admin/static/*.js
```

---

### Dashboard Not Auto-Refreshing

#### Symptom
Dashboard doesn't update automatically.

#### Diagnosis
```bash
# Check browser console (F12) for JavaScript errors
# Check network tab for failed API requests
```

#### Solutions

**1. Check JavaScript console:**
- Look for errors in browser console (F12)
- Common issue: CORS errors or 401 unauthorized

**2. Verify session is valid:**
- If session expired, re-login
- Check cookie is present

**3. Check API endpoints:**
```bash
# Test metrics endpoint
curl -H "Cookie: session=<your-session-cookie>" \
  http://localhost:8080/admin/api/metrics/summary?window=1h
```

**4. Disable browser extensions:**
- Ad blockers may interfere
- Try incognito/private mode

---

## Provider Issues

### OpenAI Errors

#### Common Errors

**"Invalid API key":**
```bash
# Verify key is set correctly
echo $OPENAI_API_KEY

# Test key manually
curl https://api.openai.com/v1/models \
  -H "Authorization: Bearer $OPENAI_API_KEY"
```

**"Rate limit exceeded":**
- Hitting OpenAI rate limits
- Upgrade OpenAI plan or reduce request rate
- Add delays between requests

**"Model not found":**
- Using wrong model name
- Check available models: https://platform.openai.com/docs/models

---

### Anthropic Errors

#### Common Errors

**"Authentication error":**
```bash
# Verify API key format (starts with sk-ant-)
echo $ANTHROPIC_API_KEY

# Test key
curl https://api.anthropic.com/v1/messages \
  -H "x-api-key: $ANTHROPIC_API_KEY" \
  -H "anthropic-version: 2023-06-01" \
  -d '{"model":"claude-3-haiku-20240307","messages":[{"role":"user","content":"hi"}],"max_tokens":10}'
```

**"Overloaded":**
- Anthropic servers temporarily overloaded
- Retry with exponential backoff
- Add other providers as fallback

---

### Ollama Issues

#### "Connection refused"

```bash
# Check if Ollama is running
curl http://localhost:11434/api/tags

# Start Ollama if not running
ollama serve

# Check Ollama base URL in .env
OLLAMA_BASE_URL=http://localhost:11434
```

#### "Model not found"

```bash
# List available models
ollama list

# Pull missing model
ollama pull llama3.2:3b
```

---

## Database Issues

### Database Locked Error

#### Symptom
`database is locked` error.

#### Diagnosis
```bash
# Check for multiple processes
ps aux | grep uvicorn

# Check database mode
sqlite3 data/router.sqlite "PRAGMA journal_mode;"
```

#### Solutions

**1. Enable WAL mode:**
```bash
sqlite3 data/router.sqlite "PRAGMA journal_mode=WAL;"
# Allows multiple readers, one writer
```

**2. Kill duplicate processes:**
```bash
# Find all uvicorn processes
ps aux | grep uvicorn

# Kill duplicates (keep one)
kill <PID>
```

**3. Close database connections:**
```bash
# Restart application
systemctl restart very-open-router
```

---

### Database Corruption

#### Symptom
Errors reading/writing database, integrity check fails.

#### Diagnosis
```bash
# Check integrity
sqlite3 data/router.sqlite "PRAGMA integrity_check;"

# Should return: ok
# If not, database is corrupted
```

#### Solutions

**1. Restore from backup:**
```bash
# Stop application
systemctl stop very-open-router

# Restore backup
cp /backup/router_20260220.sqlite data/router.sqlite

# Start application
systemctl start very-open-router
```

**2. Attempt repair:**
```bash
# Export to SQL
sqlite3 data/router.sqlite ".dump" > backup.sql

# Create new database
rm data/router.sqlite
sqlite3 data/router.sqlite < backup.sql

# Check integrity
sqlite3 data/router.sqlite "PRAGMA integrity_check;"
```

**3. Start fresh (last resort):**
```bash
# CAUTION: This deletes all data

# Backup old database
mv data/router.sqlite data/router.sqlite.corrupted

# Restart application (will create new database)
systemctl restart very-open-router
```

---

## Debugging Tools

### Enable Debug Logging

```bash
# In .env file
LOG_LEVEL=DEBUG

# Restart application
```

Debug logs include:
- Detailed request/response information
- Provider selection logic
- Health check details
- Configuration changes

### Database Inspection

```bash
# Open database
sqlite3 data/router.sqlite

# Common queries
.tables                                # List tables
.schema providers                      # Show table schema
SELECT * FROM providers;               # List providers
SELECT * FROM logical_models;          # List logical models
SELECT * FROM model_candidates;        # List candidates
SELECT * FROM app_settings;            # Show settings
SELECT * FROM config_version;          # Check version

# Recent requests
SELECT * FROM request_log ORDER BY started_at DESC LIMIT 10;

# Errors only
SELECT * FROM request_log WHERE status = 'error' ORDER BY started_at DESC LIMIT 10;

# Requests by provider
SELECT provider_id, COUNT(*) FROM request_log GROUP BY provider_id;

# Exit
.quit
```

### Network Debugging

```bash
# Test connectivity
ping api.openai.com
curl -I https://api.openai.com

# DNS resolution
nslookup api.openai.com

# Trace route
traceroute api.openai.com

# Check open ports
netstat -tuln | grep 8080
lsof -i :8080
```

### Request Tracing

Add request ID tracking:
```python
import uuid

@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id

    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id

    return response
```

Check response headers:
```bash
curl -v http://localhost:8080/v1/chat/completions
# Look for X-Request-ID header
```

### Performance Profiling

```bash
# Install py-spy
uv pip install py-spy
# Or: pip install py-spy

# Profile running process
py-spy top --pid $(pgrep -f "uvicorn app.main:app")

# Generate flamegraph
py-spy record -o profile.svg --pid $(pgrep -f "uvicorn app.main:app")
```

---

## Getting More Help

If you're still stuck after trying these solutions:

1. **Check logs carefully** - Most issues have clear error messages
2. **Run diagnostics** - `python3 quick_test.py` and `./run_tests.sh`
3. **Verify environment** - Double-check all environment variables
4. **Test components individually** - Isolate the problem (database, providers, network)
5. **Review documentation**:
   - [Getting Started](../GETTING_STARTED.md)
   - [Operations Guide](OPERATIONS.md)
   - [Knowledge Base](../KNOWLEDGE_BASE.md)

### Debug Checklist

- [ ] Run `python3 quick_test.py` - all checks pass?
- [ ] Run `./run_tests.sh` - all tests pass?
- [ ] Check server logs - any ERROR messages?
- [ ] Check database - `PRAGMA integrity_check` returns ok?
- [ ] Check disk space - sufficient free space?
- [ ] Check providers - at least one healthy?
- [ ] Check network - can reach provider APIs?
- [ ] Check environment - all required variables set?

---

## Common Workflows

### Fresh Start (Reset Everything)

```bash
# 1. Stop server
systemctl stop very-open-router  # or Ctrl+C

# 2. Backup current database
cp data/router.sqlite data/router.sqlite.backup

# 3. Remove database
rm data/router.sqlite

# 4. Verify environment
cat .env

# 5. Start server
uvicorn app.main:app --reload

# 6. Test
curl http://localhost:8080/healthz
open http://localhost:8080/admin
```

### Provider Testing

```bash
# 1. Test provider API directly
curl https://api.openai.com/v1/models \
  -H "Authorization: Bearer $OPENAI_API_KEY"

# 2. Check provider in database
sqlite3 data/router.sqlite "SELECT * FROM providers WHERE provider_id = 'openai';"

# 3. Check health
curl http://localhost:8080/health/strategies

# 4. Make test request
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"auto","messages":[{"role":"user","content":"test"}]}'

# 5. Check request logs
sqlite3 data/router.sqlite "SELECT * FROM request_log ORDER BY started_at DESC LIMIT 1;"
```
