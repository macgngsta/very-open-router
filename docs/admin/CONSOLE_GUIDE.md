# Admin Console Documentation

## Overview

The Very Open Router admin console provides a web-based interface for managing your router configuration, monitoring health, and analyzing request metrics. It offers a comprehensive dashboard for configuring providers, managing models, and viewing system health.

## Table of Contents

- [Setup](#setup)
- [Authentication](#authentication)
- [Accessing the Dashboard](#accessing-the-dashboard)
- [Features](#features)
  - [Dashboard](#dashboard)
  - [Providers Management](#providers-management)
  - [Models Management](#models-management)
  - [Health Monitoring](#health-monitoring)
  - [Request Logs](#request-logs)
  - [Maintenance](#maintenance-v021)
  - [Settings](#settings)
- [API Endpoints](#api-endpoints)
- [Security Best Practices](#security-best-practices)
- [Troubleshooting](#troubleshooting)

## Setup

### 1. Environment Variables

Add the following required environment variables to your `.env` file:

```bash
# Admin authentication token (required)
ROUTER_ADMIN_TOKEN=your-secure-admin-token-here

# Cookie secret for session management (required)
ROUTER_COOKIE_SECRET=your-secure-cookie-secret-here
```

**Important:**
- `ROUTER_ADMIN_TOKEN`: This is the password you'll use to log into the admin console. Use a strong, randomly generated token (minimum 32 characters recommended).
- `ROUTER_COOKIE_SECRET`: Used to sign session cookies. Generate a secure random string (32+ characters). This should never be shared.

Example of generating secure tokens:
```bash
# Using Python
python -c "import secrets; print(secrets.token_urlsafe(32))"

# Using OpenSSL
openssl rand -base64 32
```

### 2. Install Dependencies

The admin console requires Jinja2 for templating:

**Using uv (faster, recommended):**
```bash
uv pip install -r requirements.txt
```

**Using pip (traditional):**
```bash
pip install -r requirements.txt
```

### 3. Start the Application

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8080
```

### 4. Access the Admin Console

Open your browser and navigate to:
```
http://localhost:8080/admin/
```

## Authentication

The admin console uses token-based authentication with session cookies:

1. Navigate to `/admin/` - you'll be redirected to the login page
2. Enter your `ROUTER_ADMIN_TOKEN` value
3. After successful login, a secure session cookie is created
4. Sessions are valid for 24 hours by default

### Login Security Features

- CSRF protection using signed cookies
- HTTPOnly cookies to prevent XSS attacks
- Secure cookie flag in production (HTTPS)
- SameSite=Lax to prevent CSRF
- Session expiration after 24 hours

## Accessing the Dashboard

After logging in, you'll see the main dashboard with:
- Quick stats (total providers, models, requests)
- Recent activity
- System health overview
- Navigation to all admin features

### Navigation Menu

- **Dashboard** - Overview and quick stats
- **Providers** - Manage AI provider configurations
- **Models** - Configure model routing rules
- **Routing** - Configure v0.2 routing modes
- **Settings** - Router configuration
- **Requests** - View request logs and metrics
- **Health** - Monitor provider and model health
- **Maintenance** - Database maintenance and log retention (v0.2.1+)

## Features

### Dashboard

**Location:** `/admin/`

The dashboard provides:
- Total provider count
- Total model count
- Total request count
- Quick navigation cards to all admin features
- System status overview

### Providers Management

**Location:** `/admin/providers`

#### View All Providers

See all configured providers with:
- Provider name and type
- Priority level
- Status (enabled/disabled)
- Quick actions (edit, delete)

#### Add a New Provider

1. Click "Add Provider" button
2. Select provider type (OpenAI, Anthropic, AWS Bedrock, Ollama, Internal)
3. Fill in provider-specific fields:

**OpenAI:**
- Name (e.g., "openai-prod")
- API Key
- Base URL (default: https://api.openai.com/v1)
- Priority (1-10, lower = higher priority)

**Anthropic:**
- Name (e.g., "anthropic-prod")
- API Key
- Base URL (default: https://api.anthropic.com)
- Priority

**AWS Bedrock:**
- Name (e.g., "bedrock-us-east")
- AWS Region (e.g., us-east-1)
- AWS Access Key ID
- AWS Secret Access Key
- Priority

**Ollama:**
- Name (e.g., "ollama-local")
- Base URL (default: http://localhost:11434)
- Priority

**Internal:**
- Name (e.g., "internal-endpoint")
- Base URL
- API Key
- Priority

4. Click "Save Provider"

#### Edit a Provider

1. Click "Edit" on the provider card
2. Modify any fields
3. Click "Update Provider"

#### Delete a Provider

1. Click "Delete" on the provider card
2. Confirm deletion
3. Note: Models using this provider will need to be reconfigured

### Models Management

**Location:** `/admin/models`

#### View All Models

See all configured models with:
- Model name
- Provider
- Status (enabled/disabled)
- Model-specific parameters

#### Add a New Model

1. Click "Add Model" button
2. Fill in model details:
   - **Name:** Model identifier (e.g., "gpt-4", "claude-opus-4")
   - **Provider:** Select from dropdown of configured providers
   - **Max Tokens:** Maximum response length
   - **Priority:** Routing priority (1-10)
   - **Tags:** Comma-separated tags for classification (e.g., "code,analysis")
   - **Is Classifier:** Check if this model should be used as a classifier
   - **Status:** Enable/disable the model

3. Click "Add Model"

#### Edit a Model

1. Click "Edit" on the model row
2. Modify any fields
3. Click "Update Model"

#### Delete a Model

1. Click "Delete" on the model row
2. Confirm deletion

#### Model Classification Tags

Tags are used by the classifier to route requests:
- Common tags: `code`, `analysis`, `creative`, `chat`, `translation`, `summarization`
- Use comma-separated values
- Models with matching tags get higher priority for relevant requests

### Health Monitoring

**Location:** `/admin/health`

Real-time health monitoring for:
- All configured providers
- All configured models
- Last health check timestamp
- Response times
- Error rates

#### Health Status Indicators

- **Green (Healthy):** Provider/model responding normally
- **Yellow (Degraded):** Some issues detected
- **Red (Unhealthy):** Provider/model unavailable

#### Health Check Configuration

Configure health checks in Settings:
- Check interval (seconds)
- Timeout (seconds)
- Retry attempts

### Request Logs

**Location:** `/admin/requests`

View and analyze all requests:
- Request timestamp
- Model used
- Status (success/failure)
- Latency (ms)
- Token usage (prompt + completion)
- Cost (if applicable)

#### Filter and Search

- Filter by date range
- Filter by model
- Filter by status (success/error)
- Search by request ID

#### Request Details

Click on any request to view:
- Full request parameters
- Response details
- Error messages (if failed)
- Routing decision log
- Provider used

### Maintenance (v0.2.1+)

**Location:** `/admin/maintenance`

The Maintenance page provides database management tools to prevent unbounded growth and monitor storage usage.

#### Features

**1. Log Statistics (Auto-refreshes every 30s)**

View real-time database statistics:
- **Request Logs:** Total count and oldest log timestamp
- **Health Checks:** Total count and oldest check timestamp
- **Database Size:** Current database file size in MB

**2. Log Retention Policy**

Configure how long to keep historical data:
- **Retention Period:** Number of days to keep logs (default: 90)
- **Set to 0:** Keep logs forever (not recommended for production)
- **Last Cleanup:** Timestamp of last automatic cleanup

Changes take effect immediately - no restart required.

**3. Manual Cleanup**

Trigger immediate log cleanup:
1. Click "Run Cleanup Now" button
2. Confirm the action
3. View cleanup results:
   - Number of request logs deleted
   - Number of health checks deleted
   - Retention period used

Cleanup performs:
- Deletes logs older than retention period
- Removes old health check records
- Runs VACUUM to reclaim disk space
- Updates last cleanup timestamp

#### Automatic Cleanup

Background task runs automatically:
- **Frequency:** Once per day
- **Schedule:** Checks hourly, executes if 24h+ since last run
- **Actions:**
  - Delete request logs older than retention period
  - Delete health checks older than retention period
  - VACUUM database to reclaim space
  - Log cleanup statistics

**Monitoring Cleanup:**

Check application logs for:
```
INFO: Log cleanup completed: deleted 1523 request logs, 45892 health checks
```

#### Best Practices

1. **Retention Period:**
   - Development: 7-30 days
   - Staging: 30-60 days
   - Production: 60-90 days
   - Compliance/Audit: 180-365 days (monitor disk space)

2. **Disk Space Monitoring:**
   - Set alerts for 80% disk usage
   - Review database size trends monthly
   - Consider archiving old logs to S3/GCS before deletion

3. **Manual Cleanup:**
   - Use sparingly - automatic cleanup is preferred
   - Useful after changing retention policy
   - Run during off-peak hours for large databases

4. **Database Size:**
   - < 1 GB: Excellent
   - 1-5 GB: Normal for high-traffic deployments
   - 5-10 GB: Review retention policy
   - > 10 GB: Consider aggressive cleanup or archiving

#### Troubleshooting

**Cleanup not running:**
```bash
# Check if background task is active
ps aux | grep uvicorn

# Check application logs
docker logs llm-gateway | grep cleanup

# Verify settings
sqlite3 data/router.sqlite \
  "SELECT key, value FROM app_settings WHERE key LIKE 'log%'"
```

**Database still growing:**
```bash
# Check table sizes
sqlite3 data/router.sqlite "
SELECT name, COUNT(*) as rows
FROM (
  SELECT 'request_log' as name FROM request_log
  UNION ALL
  SELECT 'health_checks' FROM health_checks
)
GROUP BY name;
"

# Force cleanup
curl -X POST -H "Cookie: session=<token>" \
  http://localhost:8080/admin/api/maintenance/cleanup?force=true
```

**VACUUM taking too long:**
- VACUUM locks the database during operation
- For databases > 5GB, run during maintenance window
- Consider incremental_vacuum pragma for large databases

---

### Settings

**Location:** `/admin/settings`

#### Router Configuration

- **Classifier Model:** Model used for request classification
- **Classifier Enabled:** Toggle classification on/off
- **Default Model:** Fallback model if classification fails
- **Max Retries:** Number of retry attempts for failed requests
- **Request Timeout:** Global timeout for requests (seconds)

#### Health Check Settings

- **Interval:** How often to check provider health (seconds)
- **Timeout:** Health check timeout (seconds)
- **Failure Threshold:** Failures before marking unhealthy

#### Database Settings

- **Database Path:** SQLite database location
- **Backup Frequency:** Automatic backup interval
- **Retention Days:** How long to keep request logs

## API Endpoints

All admin API endpoints require authentication via session cookie or bearer token.

### Authentication

```bash
# Login
POST /admin/api/login
Content-Type: application/x-www-form-urlencoded

token=your-admin-token
```

### Providers

```bash
# List providers
GET /admin/api/providers

# Get provider by ID
GET /admin/api/providers/{id}

# Create provider
POST /admin/api/providers
Content-Type: application/json

{
  "name": "openai-prod",
  "type": "openai",
  "priority": 1,
  "config": {
    "api_key": "sk-...",
    "base_url": "https://api.openai.com/v1"
  }
}

# Update provider
PUT /admin/api/providers/{id}
Content-Type: application/json

# Delete provider
DELETE /admin/api/providers/{id}
```

### Models

```bash
# List models
GET /admin/api/models

# Get model by ID
GET /admin/api/models/{id}

# Create model
POST /admin/api/models
Content-Type: application/json

{
  "name": "gpt-4",
  "provider_id": 1,
  "max_tokens": 4096,
  "priority": 1,
  "tags": "code,analysis",
  "is_classifier": false,
  "enabled": true
}

# Update model
PUT /admin/api/models/{id}
Content-Type: application/json

# Delete model
DELETE /admin/api/models/{id}
```

### Health

```bash
# Get health status
GET /admin/api/health

# Trigger health check
POST /admin/api/health/check
```

### Metrics

```bash
# Get request metrics
GET /admin/api/metrics?start_date=2024-01-01&end_date=2024-12-31

# Get model metrics
GET /admin/api/metrics/models/{model_id}
```

## Security Best Practices

### 1. Secure Your Admin Token

- Use a strong, randomly generated token (32+ characters)
- Never commit tokens to version control
- Rotate tokens regularly (every 90 days recommended)
- Use different tokens for different environments

### 2. Use HTTPS in Production

The admin console should always be served over HTTPS in production:

```bash
# Use a reverse proxy like nginx
server {
    listen 443 ssl;
    server_name your-domain.com;

    ssl_certificate /path/to/cert.pem;
    ssl_certificate_key /path/to/key.pem;

    location / {
        proxy_pass http://localhost:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

### 3. Network Security

- Restrict admin console access to trusted networks
- Use firewall rules to limit access
- Consider VPN for remote access
- Enable IP whitelisting if possible

### 4. Regular Backups

- Backup your SQLite database regularly
- Store backups securely
- Test restore procedures

### 5. Audit Logs

- Monitor admin console access
- Review request logs regularly
- Set up alerts for suspicious activity

## Troubleshooting

### Cannot Access Admin Console

**Problem:** 404 error when accessing `/admin/`

**Solutions:**
1. Verify the application is running: `curl http://localhost:8080/health`
2. Check that admin routes are registered in `app/main.py`
3. Ensure all dependencies are installed: `uv pip install -r requirements.txt` (or `pip install -r requirements.txt`)

### Login Fails

**Problem:** "Invalid token" error on login

**Solutions:**
1. Verify `ROUTER_ADMIN_TOKEN` is set in `.env`
2. Check token matches exactly (no extra spaces/newlines)
3. Restart the application after changing `.env`
4. Clear browser cookies and try again

### Session Expires Immediately

**Problem:** Redirected to login after successful authentication

**Solutions:**
1. Verify `ROUTER_COOKIE_SECRET` is set in `.env`
2. Ensure cookies are enabled in browser
3. Check browser console for cookie errors
4. If using HTTPS, verify SSL certificates are valid

### Cannot Add Provider

**Problem:** Error when submitting provider form

**Solutions:**
1. Check all required fields are filled
2. Verify API keys are valid
3. Test provider connectivity manually
4. Check application logs for detailed error messages

### Models Not Showing

**Problem:** Model list is empty

**Solutions:**
1. Add providers first (models require providers)
2. Check database connectivity
3. Verify models table exists: `sqlite3 /data/router.sqlite ".tables"`
4. Check application logs for database errors

### Health Checks Failing

**Problem:** All providers showing as unhealthy

**Solutions:**
1. Verify provider API keys are valid
2. Check network connectivity to provider APIs
3. Increase health check timeout in settings
4. Check firewall/proxy settings
5. Review provider-specific logs

### Static Assets Not Loading

**Problem:** CSS/JS files not loading (broken styling)

**Solutions:**
1. Verify `/app/admin/static/` directory exists
2. Check file permissions
3. Clear browser cache
4. Check application logs for 404 errors
5. Ensure Dockerfile copies `app/` directory

## Advanced Configuration

### Custom Health Check Intervals

Edit in Settings or via environment variables:

```bash
HEALTH_CHECK_INTERVAL=300  # 5 minutes
HEALTH_CHECK_TIMEOUT=10    # 10 seconds
```

### Custom Session Duration

Modify in `app/admin/auth.py`:

```python
SESSION_DURATION = timedelta(hours=24)  # Change as needed
```

### Custom Database Path

```bash
DATABASE_PATH=/custom/path/router.sqlite
```

### Rate Limiting (Optional)

For production, consider adding rate limiting:

```python
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

@app.get("/admin/api/providers")
@limiter.limit("100/minute")
async def list_providers(request: Request):
    ...
```

## Support

For issues, questions, or contributions:
- Open an issue on GitHub
- Check existing documentation in `/app/admin/`
- Review application logs for detailed error messages

## Version History

- **v1.0.0:** Initial release with provider/model management
- **v1.1.0:** Added health monitoring and request logs
- **v1.2.0:** Enhanced security with CSRF protection
- **v1.3.0:** Added metrics and analytics dashboard
