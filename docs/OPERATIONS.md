# Operations Guide

This guide covers production deployment, configuration, monitoring, and maintenance of Very Open Router.

---

## Table of Contents

1. [Deployment Options](#deployment-options)
2. [Environment Configuration](#environment-configuration)
3. [Monitoring](#monitoring)
4. [Backup & Recovery](#backup--recovery)
5. [Maintenance](#maintenance)
6. [Performance Tuning](#performance-tuning)
7. [Security Hardening](#security-hardening)

---

## Deployment Options

### Option 1: Docker Deployment (Recommended)

Create a `Dockerfile`:

```dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
# Install uv for faster package installation (optional, or use pip)
RUN pip install uv && uv pip install --no-cache-dir -r requirements.txt
# Alternative: RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Create data directory
RUN mkdir -p /data

# Expose port
EXPOSE 8080

# Run application
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
```

Create `docker-compose.yml`:

```yaml
version: '3.8'

services:
  router:
    build: .
    ports:
      - "8080:8080"
    volumes:
      - ./data:/data
      - ./.env:/app/.env
    environment:
      - DATABASE_PATH=/data/router.sqlite
      - METRICS_DATABASE_PATH=/data/metrics.sqlite
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8080/healthz"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 40s
```

Deploy:
```bash
docker-compose up -d
docker-compose logs -f
```

---

### Option 2: Bare Metal Deployment

#### Prerequisites
- Python 3.9+
- SQLite3
- systemd (for service management)

#### Installation

```bash
# Clone repository
git clone <repository-url>
cd very-open-router

# Create virtual environment (using uv - faster)
curl -LsSf https://astral.sh/uv/install.sh | sh
uv venv
source .venv/bin/activate

# Install dependencies
uv pip install -r requirements.txt
# Or: pip install -r requirements.txt  # Traditional method

# Create data directory
mkdir -p data

# Configure environment
cp .env.example .env
nano .env  # Configure your settings
```

#### Create systemd service

Create `/etc/systemd/system/very-open-router.service`:

```ini
[Unit]
Description=Very Open Router LLM Gateway
After=network.target

[Service]
Type=simple
User=www-data
Group=www-data
WorkingDirectory=/opt/very-open-router
Environment="PATH=/opt/very-open-router/venv/bin"
ExecStart=/opt/very-open-router/venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8080
Restart=always
RestartSec=10

# Security
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/opt/very-open-router/data

[Install]
WantedBy=multi-user.target
```

Enable and start:
```bash
sudo systemctl daemon-reload
sudo systemctl enable very-open-router
sudo systemctl start very-open-router
sudo systemctl status very-open-router
```

---

### Option 3: Reverse Proxy Setup

#### Nginx Configuration

Create `/etc/nginx/sites-available/very-open-router`:

```nginx
upstream router_backend {
    server 127.0.0.1:8080;
    keepalive 32;
}

server {
    listen 80;
    server_name router.example.com;

    # Redirect to HTTPS
    return 301 https://$server_name$request_uri;
}

server {
    listen 443 ssl http2;
    server_name router.example.com;

    # SSL Configuration
    ssl_certificate /etc/letsencrypt/live/router.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/router.example.com/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers HIGH:!aNULL:!MD5;
    ssl_prefer_server_ciphers on;

    # Security headers
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    add_header X-Frame-Options "SAMEORIGIN" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-XSS-Protection "1; mode=block" always;

    # Client body size (for large requests)
    client_max_body_size 10M;

    # Timeouts
    proxy_connect_timeout 60s;
    proxy_send_timeout 300s;
    proxy_read_timeout 300s;

    # Restrict admin access to trusted IPs
    location /admin {
        allow 10.0.0.0/8;      # Internal network
        allow 203.0.113.0/24;  # Office IP range
        deny all;

        proxy_pass http://router_backend;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # Public API endpoints
    location / {
        proxy_pass http://router_backend;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # Connection pooling
        proxy_http_version 1.1;
        proxy_set_header Connection "";
    }

    # Health check endpoint (no auth required)
    location /healthz {
        access_log off;
        proxy_pass http://router_backend;
    }

    # Access logging
    access_log /var/log/nginx/router-access.log;
    error_log /var/log/nginx/router-error.log;
}
```

Enable and reload:
```bash
sudo ln -s /etc/nginx/sites-available/very-open-router /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
```

#### Caddy Configuration (Alternative)

Create `Caddyfile`:

```
router.example.com {
    reverse_proxy localhost:8080

    # Restrict admin endpoints
    @admin path /admin/*
    handle @admin {
        @allowed {
            remote_ip 10.0.0.0/8 203.0.113.0/24
        }
        handle @allowed {
            reverse_proxy localhost:8080
        }
        handle {
            respond "Access denied" 403
        }
    }

    # Automatic HTTPS
    tls {
        protocols tls1.2 tls1.3
    }
}
```

Start Caddy:
```bash
caddy run --config Caddyfile
```

---

## Environment Configuration

### Production Environment Variables

Create a `.env` file with the following variables:

```bash
# === Admin Console (Required) ===
ROUTER_ADMIN_TOKEN=<generate-secure-token-32-chars>
ROUTER_COOKIE_SECRET=<generate-secure-secret-64-chars>

# === Database ===
DATABASE_PATH=/data/router.sqlite
METRICS_DATABASE_PATH=/data/metrics.sqlite  # Optional: Separate DB for logs/metrics

# === Provider Credentials ===
# OpenAI
OPENAI_API_KEY=sk-proj-...
OPENAI_BASE_URL=https://api.openai.com/v1  # Optional override

# Anthropic
ANTHROPIC_API_KEY=sk-ant-...

# AWS Bedrock
AWS_REGION=us-east-1
AWS_ACCESS_KEY_ID=AKIA...
AWS_SECRET_ACCESS_KEY=...

# Ollama (local)
OLLAMA_BASE_URL=http://localhost:11434

# === Health Checks ===
HEALTH_CHECK_INTERVAL=1.0        # Seconds between health checks
HEALTH_CHECK_TIMEOUT=600         # Milliseconds

# === Routing ===
CLASSIFIER_ENABLED=true
CLASSIFIER_MODEL=llama3.2:3b
CLASSIFIER_TIMEOUT=5000          # Milliseconds
CLASSIFIER_FALLBACK_TIER=mid

# === Logging ===
LOG_LEVEL=INFO                   # DEBUG, INFO, WARNING, ERROR
LOG_FORMAT=json                  # json or text

# === Performance ===
UVICORN_WORKERS=4                # Number of worker processes
UVICORN_TIMEOUT=300              # Request timeout in seconds
```

### Generating Secure Tokens

```bash
# Generate ROUTER_ADMIN_TOKEN (32 characters)
python3 -c "import secrets; print(secrets.token_urlsafe(32))"

# Generate ROUTER_COOKIE_SECRET (64 hex characters)
python3 -c "import secrets; print(secrets.token_hex(32))"
```

### Secret Management Best Practices

1. **Automatic Detection**: On first startup, Very Open Router scans for common environment variables (e.g., `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`). If found, corresponding providers are automatically created and enabled in the database.

2. **Never commit `.env` to version control**
   ```bash
   echo ".env" >> .gitignore
   ```

2. **Use environment-specific files**
   - `.env.development`
   - `.env.staging`
   - `.env.production`

3. **Use secret management tools**
   - AWS Secrets Manager
   - HashiCorp Vault
   - Kubernetes Secrets
   - Docker Secrets

4. **Rotate credentials regularly**
   - Provider API keys: Every 90 days
   - Admin tokens: Every 30-60 days
   - Cookie secrets: Every 180 days

---

## Monitoring

### Health Check Endpoints

```bash
# Gateway health
curl http://localhost:8080/healthz

# Provider health
curl http://localhost:8080/health/strategies

# Admin API health (requires authentication)
curl -H "Cookie: session=<token>" http://localhost:8080/admin/api/health/latest
```

### Dashboard Monitoring

The admin console dashboard (http://localhost:8080/admin) provides:

- **Summary metrics** - Total requests, success rate, error count, latency (P50/P95)
- **Provider health** - Real-time status of all providers
- **Top models** - Most-used models and their performance
- **Recent errors** - Last 10 errors with details

Dashboard auto-refreshes every 10 seconds.

### Log Monitoring

#### View logs (systemd)
```bash
sudo journalctl -u very-open-router -f
```

#### View logs (Docker)
```bash
docker-compose logs -f router
```

#### Key log messages to monitor

**Startup:**
```
INFO: Starting LLM Gateway
INFO: Database initialized
INFO: Configuration loaded (version X)
INFO: Application startup complete
```

**Configuration changes:**
```
INFO: Configuration changed (version X → Y)
INFO: Configuration reloaded successfully
```

**Health issues:**
```
WARNING: Provider openai health check failed: <error>
ERROR: All providers unhealthy for tier 'mid'
```

**Request errors:**
```
ERROR: Request failed - provider=openai, model=gpt-4, error=<details>
```

### Metrics Collection

#### Prometheus Integration (Optional)

Add to `app/main.py`:
```python
from prometheus_client import Counter, Histogram, generate_latest

request_counter = Counter('router_requests_total', 'Total requests', ['provider', 'model', 'status'])
latency_histogram = Histogram('router_request_duration_seconds', 'Request latency', ['provider'])
```

Expose metrics endpoint:
```python
@app.get("/metrics")
async def metrics():
    return Response(generate_latest(), media_type="text/plain")
```

#### Grafana Dashboard

Create a Grafana dashboard with:
- Request rate (requests/second)
- Error rate (errors/total)
- Latency percentiles (P50, P95, P99)
- Provider health status
- Active providers
- Cost tracking

### Alerting

Set up alerts for:

1. **High error rate** - >5% errors in 5 minutes
2. **Provider down** - Provider unhealthy for >5 minutes
3. **High latency** - P95 latency >10 seconds
4. **Database errors** - Any SQLite errors
5. **Low disk space** - <10% free space on data volume

Example alert script:
```bash
#!/bin/bash
# check-router-health.sh

ERROR_RATE=$(curl -s http://localhost:8080/admin/api/metrics/summary?window=1h | jq '.error_rate')

if (( $(echo "$ERROR_RATE > 5.0" | bc -l) )); then
    echo "ALERT: High error rate: ${ERROR_RATE}%"
    # Send alert (email, Slack, PagerDuty, etc.)
fi
```

Run via cron:
```cron
*/5 * * * * /opt/scripts/check-router-health.sh
```

---

## Backup & Recovery

### Database Backup

The SQLite database contains all configuration and request logs. Regular backups are critical.

#### Automated Backup Script

Create `/opt/scripts/backup-router-db.sh`:

```bash
#!/bin/bash
set -e

# Configuration
DB_PATH="/opt/very-open-router/data/router.sqlite"
BACKUP_DIR="/opt/backups/router"
RETENTION_DAYS=30

# Create backup directory
mkdir -p "$BACKUP_DIR"

# Generate backup filename with timestamp
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="$BACKUP_DIR/router_${TIMESTAMP}.sqlite"

# Create backup (safely using SQLite's backup API)
sqlite3 "$DB_PATH" ".backup '$BACKUP_FILE'"

# Compress backup
gzip "$BACKUP_FILE"

# Clean up old backups
find "$BACKUP_DIR" -name "router_*.sqlite.gz" -mtime +$RETENTION_DAYS -delete

echo "Backup completed: ${BACKUP_FILE}.gz"
```

Make executable:
```bash
chmod +x /opt/scripts/backup-router-db.sh
```

#### Schedule Backups

Add to crontab:
```cron
# Daily backup at 2 AM
0 2 * * * /opt/scripts/backup-router-db.sh

# Hourly backup during business hours (9 AM - 5 PM)
0 9-17 * * * /opt/scripts/backup-router-db.sh
```

#### Manual Backup

```bash
# Online backup (safe while server is running)
sqlite3 /data/router.sqlite ".backup '/backup/router_$(date +%Y%m%d).sqlite'"

# Or simple copy when server is stopped
cp /data/router.sqlite /backup/router_$(date +%Y%m%d).sqlite
```

### Restore from Backup

```bash
# 1. Stop the application
sudo systemctl stop very-open-router

# 2. Backup current database (just in case)
mv /data/router.sqlite /data/router.sqlite.old

# 3. Restore from backup
cp /backup/router_20260220.sqlite /data/router.sqlite

# 4. Verify database integrity
sqlite3 /data/router.sqlite "PRAGMA integrity_check;"

# 5. Restart application
sudo systemctl start very-open-router

# 6. Verify application started successfully
sudo systemctl status very-open-router
curl http://localhost:8080/healthz
```

### Disaster Recovery

#### Full System Backup

Include in backups:
1. Database: `/data/router.sqlite`
2. Environment: `.env` file
3. Configuration: Any custom configuration files
4. Application code: Git repository reference

#### Recovery Steps

1. **Provision new server** - Same OS and dependencies
2. **Install application** - Clone repository, install dependencies
3. **Restore database** - Copy backup database file
4. **Restore environment** - Recreate `.env` file (from secure storage)
5. **Start application** - Verify health checks pass
6. **Update DNS/Load balancer** - Point to new server

#### Recovery Time Objective (RTO)

- Target RTO: < 15 minutes for critical failure
- Automated recovery with Docker: < 5 minutes

#### Backup Testing

Test restore procedure monthly:
```bash
# 1. Restore to test environment
# 2. Verify all providers load correctly
# 3. Verify models configured correctly
# 4. Make test API request
# 5. Verify request appears in dashboard
```

---

## Maintenance

### Automated Database Maintenance (v0.2.1+)

Very Open Router includes an automatic database maintenance system to prevent unbounded growth.

**Features:**
- Automatic daily cleanup of old logs
- Configurable retention period (default: 90 days)
- Real-time database statistics
- Manual cleanup trigger via UI or API
- Automatic VACUUM to reclaim disk space

**Access Maintenance Dashboard:**

Navigate to http://localhost:8080/admin/maintenance in the admin console.

**Configuration:**

Set retention period via:
1. **Admin UI**: Admin → Maintenance → Set retention period
2. **API**:
   ```bash
   curl -X POST \
     -H "Cookie: session=<token>" \
     -H "Content-Type: application/json" \
     -d '{"retention_days": 60}' \
     http://localhost:8080/admin/api/maintenance/retention-settings
   ```

**Manual Cleanup:**
```bash
curl -X POST -H "Cookie: session=<token>" \
  http://localhost:8080/admin/api/maintenance/cleanup?force=true
```

**Background Task:**
- Runs every hour
- Executes cleanup once per day
- Deletes logs older than retention period
- Runs VACUUM to reclaim space

**Disable automatic cleanup:**
```bash
# Set retention to 0 (keep forever - not recommended)
sqlite3 data/router.sqlite \
  "UPDATE app_settings SET value = '0' WHERE key = 'log_retention_days'"
```

⚠️ **Warning:** Disabling cleanup will cause unbounded database growth.

---

### Routine Maintenance Tasks

#### Daily
- [ ] Check dashboard for errors
- [ ] Verify all providers healthy
- [ ] Review error logs

#### Weekly
- [ ] Review request patterns
- [ ] Check disk space
- [ ] Verify backups completed successfully
- [ ] Review provider costs

#### Monthly
- [ ] Review automatic cleanup logs
- [ ] Check database size trends
- [ ] Update dependencies (security patches)
- [ ] Review and rotate credentials
- [ ] Test backup restoration

**Note:** With v0.2.1+, database vacuuming and log cleanup are handled automatically. Manual intervention is only needed for retention policy adjustments.

### Database Maintenance (Legacy)

**Note:** As of v0.2.1, database maintenance is handled automatically by the built-in maintenance system. The following manual procedures are only needed for pre-v0.2.1 deployments or custom maintenance scenarios.

#### Manual Vacuum (Legacy)

If automatic cleanup is disabled:
```bash
sqlite3 /data/router.sqlite "VACUUM;"
```

#### Manual Log Pruning (Legacy)

If you need custom retention logic:
```sql
-- Delete requests older than 90 days
DELETE FROM request_log WHERE started_at < datetime('now', '-90 days');
DELETE FROM health_checks WHERE checked_at < datetime('now', '-90 days');
VACUUM;
```

#### Database Statistics

Check database size and statistics:
```bash
# Database file size
ls -lh /data/router.sqlite

# Table sizes
sqlite3 /data/router.sqlite "
SELECT
    name,
    SUM(pgsize) / 1024 / 1024 as size_mb
FROM dbstat
GROUP BY name
ORDER BY size_mb DESC;
"

# Row counts
sqlite3 /data/router.sqlite "
SELECT 'request_log' as table_name, COUNT(*) as row_count FROM request_log
UNION ALL
SELECT 'providers', COUNT(*) FROM providers
UNION ALL
SELECT 'model_candidates', COUNT(*) FROM model_candidates;
"
```

### Log Rotation

#### Configure logrotate

Create `/etc/logrotate.d/very-open-router`:

```
/var/log/very-open-router/*.log {
    daily
    rotate 14
    compress
    delaycompress
    notifempty
    create 0644 www-data www-data
    sharedscripts
    postrotate
        systemctl reload very-open-router > /dev/null 2>&1 || true
    endscript
}
```

### Dependency Updates

#### Security Updates

```bash
# Update Python packages (using uv)
uv pip install --upgrade <package>
# Or: pip install --upgrade <package>

# List outdated packages
uv pip list --outdated
# Or: pip list --outdated

# Test after updates
./run_tests.sh
```

#### Check for vulnerabilities

```bash
# Install safety
uv pip install safety
# Or: pip install safety

# Scan for known vulnerabilities
safety check
```

---

## Performance Tuning

### Uvicorn Workers

Adjust worker count based on CPU cores:

```bash
# Single worker (development)
uvicorn app.main:app --workers 1

# Multiple workers (production)
# Rule of thumb: (2 x CPU cores) + 1
uvicorn app.main:app --workers 9  # For 4-core CPU
```

### Database Performance

#### Enable WAL mode

Write-Ahead Logging improves concurrency:
```bash
sqlite3 /data/router.sqlite "PRAGMA journal_mode=WAL;"
```

#### Add to app startup
```python
# In app/database.py or app/main.py
db.execute("PRAGMA journal_mode=WAL")
db.execute("PRAGMA synchronous=NORMAL")
db.execute("PRAGMA cache_size=-64000")  # 64MB cache
```

### Connection Pooling

Use connection pooling for provider APIs:
```python
# httpx client with connection pooling
limits = httpx.Limits(max_connections=100, max_keepalive_connections=20)
client = httpx.AsyncClient(limits=limits)
```

### Caching

Consider caching for:
- Health check results (10 seconds)
- Provider configurations (until reload)
- Model candidate lists (until reload)

### Resource Limits

Set limits in systemd service:
```ini
[Service]
MemoryMax=2G
MemoryHigh=1.5G
TasksMax=200
```

Monitor resource usage:
```bash
# CPU and memory
top -p $(pgrep -f "uvicorn app.main:app")

# Detailed stats
systemd-cgtop
```

---

## Security Hardening

### Application Security

1. **Strong tokens** - Use 32+ character random tokens
2. **HTTPS only** - Enforce HTTPS in production
3. **Restrict admin access** - IP whitelist for `/admin/*`
4. **Secure cookies** - Set `Secure` and `HttpOnly` flags
5. **CSRF protection** - Built into forms
6. **Input validation** - All API inputs validated
7. **Rate limiting** - Consider adding rate limits to API endpoints

### System Security

1. **Run as non-root user** - Use `www-data` or dedicated user
2. **Minimize permissions** - Read-only filesystem except `/data`
3. **Firewall rules** - Only expose necessary ports
4. **Regular updates** - Keep OS and dependencies updated
5. **Audit logs** - Enable and monitor audit logging

### Network Security

1. **Reverse proxy** - Always use nginx/Caddy in production
2. **SSL/TLS** - Use Let's Encrypt for free certificates
3. **Security headers** - Set HSTS, CSP, X-Frame-Options
4. **DDoS protection** - Use Cloudflare or AWS Shield
5. **VPN/Bastion** - Restrict admin access to VPN

### Compliance

Consider compliance requirements:
- **GDPR** - Don't log PII, implement data retention
- **SOC 2** - Audit logging, access controls
- **HIPAA** - Encrypt data at rest and in transit

---

## Troubleshooting Operations

See [TROUBLESHOOTING.md](TROUBLESHOOTING.md) for detailed troubleshooting guide.

Quick operational checks:

```bash
# Check if service is running
systemctl status very-open-router

# Check health
curl http://localhost:8080/healthz

# Check logs for errors
journalctl -u very-open-router -n 100 --no-pager | grep ERROR

# Check disk space
df -h /data

# Check database
sqlite3 /data/router.sqlite "PRAGMA integrity_check;"

# Check open connections
lsof -i :8080
```

---

## Support

- **Documentation**: [README.md](../README.md)
- **Getting Started**: [GETTING_STARTED.md](../GETTING_STARTED.md)
- **Troubleshooting**: [TROUBLESHOOTING.md](TROUBLESHOOTING.md)
- **Knowledge Base**: [KNOWLEDGE_BASE.md](../KNOWLEDGE_BASE.md)
