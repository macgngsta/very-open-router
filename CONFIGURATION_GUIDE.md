# Configuration Guide - Very Open Router

## Overview

Very Open Router uses a **two-tier configuration system**:

1. **Application Config** - Startup settings from environment variables
2. **Runtime Settings** - Dynamic settings stored in database

## Tier 1: Application Config (Environment Variables)

### What It's For
Settings that are loaded at **startup** and require an **app restart** to change:
- Secrets (API keys, tokens)
- Infrastructure (database paths, service URLs)
- Rarely-changed settings

### How It Works

**Development**:
```bash
# .env file (automatically loaded)
ROUTER_ADMIN_TOKEN=dev-admin-token-123
ROUTER_COOKIE_SECRET=dev-cookie-secret-456
DATABASE_PATH=./data/router.sqlite

# Provider API Keys
OPENAI_API_KEY=sk-your-key-here
ANTHROPIC_API_KEY=sk-ant-your-key
AWS_ACCESS_KEY_ID=your-aws-key
AWS_SECRET_ACCESS_KEY=your-aws-secret

# Service URLs
OLLAMA_BASE_URL=http://localhost:11434
INTERNAL_BASE_URL=http://localhost:8001
```

**Production**:
```bash
# Set as real environment variables (NO .env file!)
export ROUTER_ADMIN_TOKEN="production-secret-xyz"
export ROUTER_COOKIE_SECRET="production-cookie-abc"
export DATABASE_PATH="/var/lib/router/router.sqlite"
export OPENAI_API_KEY="sk-prod-key"
```

### Configuration Options

#### Security (Required)
```bash
ROUTER_ADMIN_TOKEN=<strong-secret-token>      # Admin dashboard login
ROUTER_COOKIE_SECRET=<strong-cookie-secret>   # Session cookie encryption
```

#### Database
```bash
DATABASE_PATH=./data/router.sqlite            # SQLite database location
```

#### Provider API Keys
```bash
# OpenAI
OPENAI_API_KEY=sk-...
OPENAI_BASE_URL=https://api.openai.com/v1    # Optional override

# Anthropic
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_BASE_URL=https://api.anthropic.com  # Optional override

# AWS Bedrock
AWS_REGION=us-east-1
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...

# Ollama
OLLAMA_BASE_URL=http://localhost:11434

# Custom/Internal
INTERNAL_BASE_URL=http://your-service:8000
INTERNAL_API_KEY=...
```

#### Application
```bash
LOG_LEVEL=INFO                                # DEBUG, INFO, WARNING, ERROR
CLASSIFIER_MODEL=llama3.2:3b                  # Default classifier model
CLASSIFIER_ENABLED=true                       # Enable complexity classifier
```

### File: `app/config.py`
```python
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # Loaded from environment variables or .env file
    router_admin_token: Optional[str] = None
    openai_api_key: Optional[str] = None
    database_path: str = "./data/router.sqlite"

    class Config:
        env_file = ".env"  # Only used in development
```

---

## Tier 2: Runtime Settings (Database)

### What It's For
Settings that can be **changed while the app is running** via the Admin UI:
- Routing weights
- Health check intervals
- Classifier configuration
- Feature flags

### How It Works

**Managed via Admin UI**:
1. Navigate to: `http://localhost:5001/admin/settings`
2. Change settings in the web form
3. Click "Save Settings"
4. **No restart required!**

**Stored in Database**:
```sql
-- Table: app_settings
CREATE TABLE app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    value_type TEXT NOT NULL,     -- bool, int, float, string, json
    description TEXT,
    updated_at INTEGER NOT NULL,
    updated_by TEXT
);
```

### Available Runtime Settings

#### Routing Configuration
```json
{
  "routing.weights": {
    "cost": 0.4,        // Weight for cost optimization (0-1)
    "latency": 0.3,     // Weight for latency optimization (0-1)
    "error_rate": 0.2,  // Weight for error rate consideration (0-1)
    "health": 0.1       // Weight for health status (0-1)
  }
}
```

#### Health Checks
```
health.interval_seconds: 1.0      // How often to check provider health
health.timeout_ms: 600            // Max time to wait for health check
```

#### Complexity Classifier
```
classifier.enabled: true                 // Enable Ollama-based classifier
classifier.ollama_model: llama3.2:3b     // Which Ollama model to use
classifier.timeout_ms: 5000              // Classifier request timeout
classifier.fallback_tier: mid            // Fallback when classifier fails
```

### Accessing Runtime Settings in Code

```python
from app.db import get_setting

# Get a single setting
classifier_enabled = await get_setting("classifier.enabled")
# Returns: {"key": "classifier.enabled", "value": True, "value_type": "bool"}

# Get nested setting
weights = await get_setting("routing.weights")
# Returns: {"key": "routing.weights", "value": {...}, "value_type": "json"}

# Update a setting
await set_setting(
    key="health.interval_seconds",
    value=2.0,
    description="Updated health check interval",
    updated_by="admin"
)
```

---

## When to Use Which Tier?

### Use Environment Variables (Tier 1) For:

✅ **Secrets**
- API keys
- Admin tokens
- Database credentials
- Cookie secrets

✅ **Infrastructure**
- Database paths
- Service URLs
- Port numbers
- File system paths

✅ **Deployment-specific**
- Different per environment (dev/staging/prod)
- Set by DevOps/platform
- Rarely changed

**Example**: OpenAI API key
- Different key per environment
- Should never be in version control
- Requires restart to change
- ➡️ Use environment variable

### Use Database Settings (Tier 2) For:

✅ **Operational Tuning**
- Routing weights
- Timeout values
- Check intervals

✅ **Feature Flags**
- Enable/disable features
- A/B testing toggles

✅ **Business Logic**
- Model selection
- Tier priorities
- Cost thresholds

✅ **Frequently Changed**
- Needs hot-reload
- Changed by operators
- A/B testing

**Example**: Routing cost weight
- Operators tune based on performance
- Changes frequently
- No restart needed
- ➡️ Use database setting

---

## Deployment Patterns

### Local Development
```bash
# Create .env file
cat > .env << EOF
ROUTER_ADMIN_TOKEN=dev-token-123
ROUTER_COOKIE_SECRET=dev-secret-456
DATABASE_PATH=./data/router.sqlite
OPENAI_API_KEY=sk-your-dev-key
EOF

# Start app (loads .env automatically)
uvicorn app.main:app --reload
```

### Docker
```dockerfile
# Dockerfile
FROM python:3.14
WORKDIR /app
COPY . .
# Install uv for faster package installation (optional, or use pip)
RUN pip install uv && uv pip install -r requirements.txt
# Alternative: RUN pip install -r requirements.txt

# Don't copy .env file!
# Use environment variables from docker-compose

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0"]
```

```yaml
# docker-compose.yml
version: '3.8'
services:
  router:
    build: .
    environment:
      # Load from .env file (git-ignored)
      ROUTER_ADMIN_TOKEN: ${ROUTER_ADMIN_TOKEN}
      ROUTER_COOKIE_SECRET: ${ROUTER_COOKIE_SECRET}
      OPENAI_API_KEY: ${OPENAI_API_KEY}
      DATABASE_PATH: /data/router.sqlite
    volumes:
      - ./data:/data
    ports:
      - "8000:8000"
```

```bash
# .env file for docker-compose (git-ignored)
ROUTER_ADMIN_TOKEN=prod-token-xyz
ROUTER_COOKIE_SECRET=prod-secret-abc
OPENAI_API_KEY=sk-prod-key
```

### Kubernetes
```yaml
# config-map.yaml (non-sensitive settings)
apiVersion: v1
kind: ConfigMap
metadata:
  name: router-config
data:
  DATABASE_PATH: "/data/router.sqlite"
  OLLAMA_BASE_URL: "http://ollama-service:11434"
  LOG_LEVEL: "INFO"

---
# secrets.yaml (sensitive settings)
apiVersion: v1
kind: Secret
metadata:
  name: router-secrets
type: Opaque
stringData:
  ROUTER_ADMIN_TOKEN: "prod-token-xyz"
  ROUTER_COOKIE_SECRET: "prod-secret-abc"
  OPENAI_API_KEY: "sk-prod-key"

---
# deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: router
spec:
  template:
    spec:
      containers:
      - name: router
        image: very-open-router:latest
        envFrom:
        - configMapRef:
            name: router-config
        - secretRef:
            name: router-secrets
        volumeMounts:
        - name: data
          mountPath: /data
```

### Cloud Platforms (Heroku, Render, Fly.io)
```bash
# Set via platform CLI
heroku config:set ROUTER_ADMIN_TOKEN=prod-token
heroku config:set OPENAI_API_KEY=sk-prod-key

# Or via web dashboard
# Platform → Settings → Environment Variables
```

---

## Security Best Practices

### ✅ DO

1. **Use environment variables for secrets in production**
   ```bash
   export ROUTER_ADMIN_TOKEN="$(openssl rand -hex 32)"
   ```

2. **Git-ignore .env files**
   ```gitignore
   .env
   .env.*
   !.env.example
   ```

3. **Provide .env.example template**
   ```bash
   # .env.example (commit this)
   ROUTER_ADMIN_TOKEN=your-secret-token-here
   OPENAI_API_KEY=sk-your-key-here
   ```

4. **Use strong secrets**
   ```bash
   # Generate strong tokens
   ROUTER_ADMIN_TOKEN=$(openssl rand -hex 32)
   ROUTER_COOKIE_SECRET=$(openssl rand -hex 32)
   ```

5. **Different secrets per environment**
   - Dev: `dev-token-123`
   - Staging: `staging-token-xyz`
   - Production: `prod-token-abc-strong-random`

### ❌ DON'T

1. **Don't commit .env files**
   ```bash
   # BAD - secrets exposed in git history!
   git add .env
   git commit -m "Add config"
   ```

2. **Don't use .env in production**
   ```bash
   # BAD - deploy .env file to server
   scp .env server:/app/
   ```

3. **Don't hardcode secrets**
   ```python
   # BAD!
   ADMIN_TOKEN = "my-secret-123"
   ```

4. **Don't use weak secrets**
   ```bash
   # BAD - too simple!
   ROUTER_ADMIN_TOKEN=admin123
   ```

---

## Migration Guide

### If You Have Settings in Environment Variables That Should Be in Database

Some settings like `HEALTH_CHECK_INTERVAL` are in `app/config.py` but should probably be in the database for runtime changes.

**Move them**:

1. Remove from `app/config.py`
2. Seed as default in `app/admin/seed.py`
3. Access via `await get_setting()` instead of `settings.health_check_interval`

**Example**:
```python
# Before: app/config.py
class Settings(BaseSettings):
    health_check_interval: float = 1.0  # ❌ Static

# After: Use database setting
interval = await get_setting("health.interval_seconds")  # ✅ Dynamic
```

---

## Quick Reference

| Setting Type | Storage | Change Method | Restart Required? | Examples |
|-------------|---------|--------------|-------------------|----------|
| **Secrets** | Environment Variables | DevOps tools | Yes | API keys, tokens |
| **Infrastructure** | Environment Variables | DevOps tools | Yes | URLs, paths |
| **Operational** | Database | Admin UI | No | Weights, intervals |
| **Feature Flags** | Database | Admin UI | No | Enable/disable |

## Summary

**For Development**:
- ✅ Use `.env` file
- ✅ Git-ignore it
- ✅ Provide `.env.example`

**For Production**:
- ✅ Use real environment variables
- ❌ No `.env` file
- ✅ Use secrets management (Kubernetes Secrets, AWS Secrets Manager, etc.)

**Runtime Settings**:
- ✅ Use database (`app_settings`)
- ✅ Change via Admin UI
- ✅ No restart needed

The `.env` file is a **development convenience** - in production, you set real environment variables through your deployment platform! 🚀
