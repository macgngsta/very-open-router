# Migration Guide: v0 → v0.1

This guide helps you upgrade from Very Open Router v0 (config file based) to v0.1 (admin console with database).

---

## Table of Contents

1. [What's New in v0.1](#whats-new-in-v01)
2. [Breaking Changes](#breaking-changes)
3. [Prerequisites](#prerequisites)
4. [Migration Steps](#migration-steps)
5. [Post-Migration](#post-migration)
6. [Rollback Procedure](#rollback-procedure)
7. [Troubleshooting](#troubleshooting)

---

## What's New in v0.1

### Major Features

1. **Admin Console** - Web-based UI for configuration and monitoring
   - Dashboard with real-time metrics
   - Provider management (add, edit, toggle)
   - Model configuration
   - Settings management
   - Request logs and monitoring

2. **Database-Driven Configuration** - Configuration stored in SQLite
   - Hot-reload without restarts
   - Configuration history
   - Request logging
   - Health history tracking

3. **Enhanced Monitoring** - Better observability
   - Provider health tracking
   - Detailed request logs
   - Error tracking and reporting
   - Latency metrics (P50, P95)

4. **Authentication** - Secure admin access
   - Token-based authentication
   - Session cookies
   - 24-hour sessions

### Improvements

- Configuration changes take effect in 2 seconds (hot-reload)
- Better error messages and logging
- Improved health checking
- Enhanced routing algorithm
- Request/response tracking

### What's Unchanged

- OpenAI-compatible API endpoints
- Anthropic-compatible API endpoints
- Provider support (OpenAI, Anthropic, Bedrock, Ollama)
- Routing logic (tier-based with scoring)
- Health check system

---

## Breaking Changes

### 1. Configuration Format

**v0 (YAML file):**
```yaml
providers:
  openai:
    type: openai
    api_key_env: OPENAI_API_KEY
    enabled: true
```

**v0.1 (Database):**
- Configuration moved to SQLite database
- Managed via admin console or API
- No more YAML config file

### 2. Environment Variables

**New required variables:**
```bash
ROUTER_ADMIN_TOKEN=<secure-token>      # NEW - Required for admin access
ROUTER_COOKIE_SECRET=<secure-secret>   # NEW - Required for sessions
```

**Changed variables:**
```bash
# v0
CONFIG_FILE=config.yaml

# v0.1 (removed - config now in database)
DATABASE_PATH=./data/router.sqlite
```

### 3. Startup Process

**v0:**
- Load config from YAML file
- No database required
- Config changes require restart

**v0.1:**
- Initialize database
- Seed default configuration
- Watch for config changes
- Hot-reload every 2 seconds

### 4. Provider Configuration

Providers now configured via:
- Admin console UI
- Admin API endpoints
- Direct database modification (not recommended)

No longer support:
- YAML config file
- File-based configuration

---

## Prerequisites

### Before You Start

1. **Backup your v0 configuration:**
   ```bash
   cp config.yaml config.yaml.backup
   ```

2. **Document your current setup:**
   - List of configured providers
   - Provider credentials
   - Routing weights
   - Health check settings
   - Any custom configuration

3. **Review new requirements:**
   - Two new environment variables needed
   - Database will be created
   - Admin console will be available

4. **Check dependencies:**
   ```bash
   uv pip install -r requirements.txt
   # Or: pip install -r requirements.txt
   ```

   New dependencies in v0.1:
   - `jinja2>=3.1.0` (templates)
   - `itsdangerous>=2.1.0` (already present)

---

## Migration Steps

### Step 1: Stop v0 Application

```bash
# If running as systemd service
sudo systemctl stop very-open-router

# If running manually
# Press Ctrl+C to stop the server
```

### Step 2: Update Code

```bash
# Pull latest code
git fetch origin
git checkout v0.1

# Or download release
# wget https://github.com/user/very-open-router/archive/v0.1.tar.gz
# tar -xzf v0.1.tar.gz
```

### Step 3: Install New Dependencies

```bash
# Activate virtual environment (if using one)
source .venv/bin/activate

# Install/update dependencies (using uv - faster)
uv pip install -r requirements.txt
# Or: pip install -r requirements.txt

# Verify new packages
uv pip list | grep jinja2
uv pip list | grep fastapi
# Or: pip list | grep jinja2
```

### Step 4: Add New Environment Variables

Edit your `.env` file and add:

```bash
# === Admin Console (NEW - Required) ===
ROUTER_ADMIN_TOKEN=<generate-secure-token>
ROUTER_COOKIE_SECRET=<generate-secure-secret>

# === Database (NEW) ===
DATABASE_PATH=./data/router.sqlite
```

Generate secure tokens:
```bash
# Generate ROUTER_ADMIN_TOKEN
python3 -c "import secrets; print(secrets.token_urlsafe(32))"

# Generate ROUTER_COOKIE_SECRET
python3 -c "import secrets; print(secrets.token_hex(32))"
```

**Keep existing variables:**
```bash
# Provider credentials (keep as-is)
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
OLLAMA_BASE_URL=http://localhost:11434

# Health & routing settings (keep as-is)
HEALTH_CHECK_INTERVAL=1.0
CLASSIFIER_ENABLED=true
```

### Step 5: Start v0.1 Application

```bash
# Create data directory
mkdir -p data

# Start server
uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

**Watch for these startup messages:**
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

### Step 6: Access Admin Console

1. Open browser: **http://localhost:8080/admin**
2. Enter your `ROUTER_ADMIN_TOKEN`
3. Click "Login"
4. You should see the dashboard

### Step 7: Verify Default Configuration

The system automatically seeds default configuration:

**Providers created:**
- `openai` - Uses `OPENAI_API_KEY` env var
- `anthropic` - Uses `ANTHROPIC_API_KEY` env var
- `ollama` - Uses `OLLAMA_BASE_URL` env var

**Logical models created:**
- `auto` - Automatic selection
- `low` - Low-cost models
- `mid` - Mid-tier models
- `high` - High-performance models

**Model candidates created:**
- OpenAI: gpt-3.5-turbo, gpt-4, gpt-4-turbo, o1
- Anthropic: claude-3-haiku, claude-3-sonnet, claude-3-opus
- Ollama: llama3.2:3b

### Step 8: Migrate Your Custom Configuration

#### If you had custom providers in v0:

1. Go to **Providers** in admin console
2. Click "Add Provider"
3. Fill in details from your v0 config.yaml
4. Click "Save"
5. Wait 2 seconds for hot-reload

#### If you had custom models in v0:

1. Go to **Models** in admin console
2. Select logical model
3. Click "Add Candidate"
4. Fill in details from your v0 config.yaml
5. Click "Save"

#### If you had custom routing weights in v0:

1. Go to **Settings** in admin console
2. Adjust weights:
   - Cost weight
   - Latency weight
   - Error rate weight
   - Health weight
3. Ensure weights sum to 1.0
4. Click "Save"

### Step 9: Verify Migration

1. **Check provider health:**
   ```bash
   curl http://localhost:8080/health/strategies
   ```

2. **Make test request:**
   ```bash
   curl -X POST http://localhost:8080/v1/chat/completions \
     -H "Content-Type: application/json" \
     -d '{
       "model": "auto",
       "messages": [{"role": "user", "content": "Hello!"}]
     }'
   ```

3. **Check dashboard:**
   - Navigate to http://localhost:8080/admin
   - Verify request appears in dashboard
   - Check provider health status
   - Review metrics

4. **Check database:**
   ```bash
   sqlite3 data/router.sqlite "SELECT COUNT(*) FROM providers;"
   sqlite3 data/router.sqlite "SELECT COUNT(*) FROM model_candidates;"
   sqlite3 data/router.sqlite "SELECT COUNT(*) FROM request_log;"
   ```

### Step 10: Remove v0 Config File (Optional)

Once migration is verified:
```bash
# Archive v0 config (don't delete yet)
mv config.yaml archive/config.yaml.v0
```

**Note:** Keep the backup until you're confident v0.1 is working correctly.

---

## Post-Migration

### Recommended Next Steps

1. **Update documentation links:**
   - Change references from config.yaml to admin console
   - Update deployment scripts

2. **Configure monitoring:**
   - Set up dashboard bookmarks
   - Configure alerts for provider health
   - Set up log monitoring

3. **Train team:**
   - Share admin console URL
   - Distribute admin token securely
   - Train on new features

4. **Optimize configuration:**
   - Fine-tune routing weights based on usage
   - Add/remove providers as needed
   - Adjust model candidates

5. **Set up backups:**
   ```bash
   # Backup database daily
   0 2 * * * sqlite3 /data/router.sqlite ".backup '/backup/router_$(date +\%Y\%m\%d).sqlite'"
   ```

### New Workflows

**Adding a provider:**
- v0: Edit config.yaml, restart server
- v0.1: Admin console → Providers → Add Provider, auto-reload in 2s

**Changing routing weights:**
- v0: Edit config.yaml, restart server
- v0.1: Admin console → Settings → Adjust weights, auto-reload in 2s

**Viewing request logs:**
- v0: Parse application logs
- v0.1: Admin console → Requests → Filter and view

**Monitoring health:**
- v0: Check `/health/strategies` endpoint
- v0.1: Admin console → Dashboard (auto-updates every 10s)

---

## Rollback Procedure

If you need to rollback to v0:

### Step 1: Stop v0.1

```bash
# Stop server
sudo systemctl stop very-open-router
# or Ctrl+C if running manually
```

### Step 2: Checkout v0 Code

```bash
git checkout v0

# Or restore v0 code from backup
```

### Step 3: Restore v0 Configuration

```bash
# Restore config.yaml
cp archive/config.yaml.v0 config.yaml
```

### Step 4: Remove v0.1 Environment Variables (Optional)

Edit `.env` and remove:
```bash
# Remove these (v0.1 only)
ROUTER_ADMIN_TOKEN=...
ROUTER_COOKIE_SECRET=...
DATABASE_PATH=...
```

### Step 5: Start v0

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

### Step 6: Verify v0 Working

```bash
# Check health
curl http://localhost:8080/healthz

# Make test request
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"auto","messages":[{"role":"user","content":"test"}]}'
```

### Preserving v0.1 Data

If you want to preserve v0.1 database for future use:
```bash
# Backup v0.1 database
cp data/router.sqlite archive/router.sqlite.v0.1
```

---

## Troubleshooting

### Migration Issues

#### "Admin console disabled" in logs

**Cause:** Missing `ROUTER_ADMIN_TOKEN`

**Fix:**
```bash
# Add to .env
ROUTER_ADMIN_TOKEN=<your-secure-token>

# Restart server
```

#### "Database initialization failed"

**Cause:** Cannot create/write to database

**Fix:**
```bash
# Create data directory
mkdir -p data
chmod 755 data

# Ensure write permissions
# Restart server
```

#### "No providers found"

**Cause:** Seeding failed or providers not migrated

**Fix:**
1. Check logs for seeding errors
2. Manually add providers via admin console
3. Or check database:
   ```bash
   sqlite3 data/router.sqlite "SELECT * FROM providers;"
   ```

#### "All health checks failing"

**Cause:** Provider credentials not migrated

**Fix:**
1. Check environment variables:
   ```bash
   cat .env | grep API_KEY
   ```
2. Verify providers configured correctly in admin console
3. Test provider credentials manually

### Performance After Migration

If performance is worse after migration:

1. **Enable WAL mode:**
   ```bash
   sqlite3 data/router.sqlite "PRAGMA journal_mode=WAL;"
   ```

2. **Check worker count:**
   ```bash
   # Adjust based on CPU cores
   uvicorn app.main:app --workers 4
   ```

3. **Prune old request logs:**
   ```bash
   sqlite3 data/router.sqlite "DELETE FROM request_log WHERE started_at < datetime('now', '-30 days');"
   ```

### Configuration Not Hot-Reloading

**Symptoms:**
- Changes in admin console don't take effect
- Must restart server for changes

**Diagnosis:**
```bash
# Check logs for watch loop
# Should see: "Configuration watch loop started"

# Check database version
sqlite3 data/router.sqlite "SELECT * FROM config_version;"
```

**Fix:**
1. Verify watch loop started (check logs)
2. Wait at least 2 seconds after making changes
3. If still not working, restart server

---

## FAQ

### Do I need to migrate?

**If you're using v0 with config.yaml:**
- Yes, to get admin console and hot-reload features
- Migration is straightforward

**If you're happy with v0:**
- No immediate need to migrate
- v0 will continue to work
- v0.1 offers significant improvements

### Will my API endpoints change?

No. All existing API endpoints remain the same:
- `/v1/chat/completions` (OpenAI-compatible)
- `/v1/messages` (Anthropic-compatible)
- `/healthz` (health check)

New endpoints added:
- `/admin/*` (admin console)
- `/admin/api/*` (admin API)

### Can I migrate without downtime?

For zero-downtime migration:
1. Deploy v0.1 to new server
2. Configure same providers
3. Test thoroughly
4. Switch traffic to new server
5. Decommission v0 server

### How long does migration take?

**Typical timeline:**
- Update code: 5 minutes
- Install dependencies: 2 minutes
- Configure environment: 5 minutes
- Start v0.1 and seed data: 2 minutes
- Verify migration: 10 minutes
- Migrate custom config: 10-30 minutes (if applicable)

**Total: 30-60 minutes**

### Can I run v0 and v0.1 side-by-side?

Yes! Run on different ports:
```bash
# v0
uvicorn app.main:app --port 8080

# v0.1
uvicorn app.main:app --port 8081
```

Use different database paths:
```bash
# v0.1 .env
DATABASE_PATH=./data/router_v0.1.sqlite
```

### What if I have custom code changes?

1. Document your changes
2. Migrate code to v0.1
3. Test thoroughly
4. Consider contributing improvements upstream

### Will my logs be preserved?

v0 logs (if file-based) are separate from v0.1 database logs.

To preserve history:
1. Keep v0 log files
2. Start fresh in v0.1
3. Historical analysis from v0 logs, new analysis from v0.1 dashboard

---

## Getting Help

If you encounter issues during migration:

1. **Check logs:** Most issues have clear error messages
2. **Run diagnostics:** `python3 quick_test.py`
3. **Review docs:**
   - [Getting Started](../GETTING_STARTED.md)
   - [Troubleshooting](TROUBLESHOOTING.md)
   - [Operations](OPERATIONS.md)
4. **Test components:** Isolate the issue (database, providers, network)
5. **Rollback if needed:** Follow rollback procedure above

---

## Additional Resources

- [Getting Started Guide](../GETTING_STARTED.md) - Complete v0.1 setup
- [Admin Console Guide](admin/CONSOLE_GUIDE.md) - Using the admin console
- [Operations Guide](OPERATIONS.md) - Production deployment
- [Troubleshooting Guide](TROUBLESHOOTING.md) - Common issues
- [Implementation Details](IMPLEMENTATION.md) - v0.1 technical details
- [Knowledge Base](../KNOWLEDGE_BASE.md) - Complete reference

---

**Ready to migrate?** Follow the steps above and you'll be running v0.1 in under an hour!
