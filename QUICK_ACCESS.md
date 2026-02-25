# Quick Access Guide - Very Open Router v0.2.1

## 🌐 URLs

### Main Application
- **Gateway**: http://localhost:8080
- **Health Check**: http://localhost:8080/healthz
- **Provider Health**: http://localhost:8080/health/strategies

### Admin Console
- **Login**: http://localhost:8080/admin/login
- **Dashboard**: http://localhost:8080/admin
- **Providers**: http://localhost:8080/admin/providers
- **Models**: http://localhost:8080/admin/models
- **Routing**: http://localhost:8080/admin/routing
- **Settings**: http://localhost:8080/admin/settings
- **Requests**: http://localhost:8080/admin/requests
- **Health**: http://localhost:8080/admin/health
- **Maintenance**: http://localhost:8080/admin/maintenance ⭐ NEW

## 🔐 Authentication

**Admin Token** (from .env):
```
xW4ovMYH5_nPeuSRQAr-MnORsW0MDg5k-LEqBBjvElk
```

## 📊 Key Metrics

**Database**:
- Location: `data/router.sqlite`
- Size: 1.87 MB
- Providers: 5
- Model Candidates: 10
- Health Checks: 15,235

**Retention Settings**:
- Default: 90 days
- Configurable: Yes
- Auto-cleanup: Daily

## 🧪 Quick Tests

### Health Check
```bash
curl http://localhost:8080/healthz
```

### Provider Status
```bash
curl http://localhost:8080/health/strategies | jq .
```

### Database Stats
```bash
sqlite3 data/router.sqlite "
SELECT name, COUNT(*) as count
FROM (
  SELECT 'request_log' as name FROM request_log
  UNION ALL
  SELECT 'health_checks' FROM health_checks
  UNION ALL
  SELECT 'providers' FROM providers
) GROUP BY name;"
```

### Migration Status
```bash
sqlite3 data/router.sqlite \
  "SELECT version, name FROM schema_migrations"
```

### Server Logs
```bash
tail -f /private/tmp/claude-501/-Users-gtam-Documents-personal-very-open-router/tasks/b44f64a.output
```

## 🔌 API Examples

### Login
```bash
curl -c cookies.txt -X POST \
  http://localhost:8080/admin/login \
  -d "token=xW4ovMYH5_nPeuSRQAr-MnORsW0MDg5k-LEqBBjvElk"
```

### Get Log Statistics
```bash
curl -b cookies.txt \
  http://localhost:8080/admin/api/maintenance/log-stats | jq .
```

### Get Retention Settings
```bash
curl -b cookies.txt \
  http://localhost:8080/admin/api/maintenance/retention-settings | jq .
```

### Update Retention Period
```bash
curl -b cookies.txt -X POST \
  -H "Content-Type: application/json" \
  -d '{"retention_days": 60}' \
  http://localhost:8080/admin/api/maintenance/retention-settings | jq .
```

### Trigger Manual Cleanup
```bash
curl -b cookies.txt -X POST \
  http://localhost:8080/admin/api/maintenance/cleanup?force=true | jq .
```

## 📁 Key Files

### Application Code
- `app/main.py` - Main application entry point
- `app/db.py` - Database operations
- `app/routing/router.py` - Routing logic
- `app/cleanup.py` - Log cleanup utilities
- `app/migrations/migration_manager.py` - Migration system

### Configuration
- `.env` - Environment variables (secrets)
- `data/router.sqlite` - Main database

### Documentation
- `README.md` - Project overview
- `CHANGELOG_FIXES.md` - Detailed fixes (v0.2.1)
- `V0.2.1_RELEASE_SUMMARY.md` - Release notes
- `TEST_SUMMARY.md` - Test results
- `docs/OPERATIONS.md` - Operations guide
- `docs/admin/CONSOLE_GUIDE.md` - Admin console guide

### Tests
- `test_all_features.py` - Automated test suite
- `test_features_simple.sh` - Simple shell tests
- `test_api_endpoints.sh` - API endpoint tests
- `manual_test_checklist.md` - Manual test checklist

## 🛠️ Common Commands

### Start Server
```bash
source .venv/bin/activate
uvicorn app.main:app --host 0.0.0.0 --port 8080
```

### Run Tests
```bash
source .venv/bin/activate
python test_all_features.py
```

### Check Server Status
```bash
ps aux | grep uvicorn
```

### Stop Server
```bash
pkill -f "uvicorn app.main:app"
```

### View Database
```bash
sqlite3 data/router.sqlite
```

### Backup Database
```bash
cp data/router.sqlite data/router.sqlite.backup
```

## 📈 Monitoring

### Check Background Tasks
```bash
ps aux | grep -E "uvicorn|python.*main" | grep -v grep
```

### Check Migration Status
```bash
sqlite3 data/router.sqlite \
  "SELECT version, name, applied_at FROM schema_migrations"
```

### Check Last Cleanup
```bash
sqlite3 data/router.sqlite \
  "SELECT value FROM app_settings WHERE key='last_log_cleanup_at'"
```

### Database Size
```bash
ls -lh data/router.sqlite
```

## 🎯 Testing Checklist

- [ ] Gateway health endpoint works
- [ ] Admin login successful
- [ ] Dashboard loads and auto-refreshes
- [ ] Time window selector persists (bug fix test)
- [ ] Maintenance page accessible
- [ ] Log statistics display correctly
- [ ] Retention settings can be changed
- [ ] Manual cleanup works
- [ ] All navigation links functional
- [ ] Background tasks running

## 🚀 Deployment

**Current Status**: ✅ Production Ready

**Pre-Deployment Checklist**:
- [x] All tests passing
- [x] Documentation updated
- [x] Migration system functional
- [x] Background tasks running
- [x] API endpoints operational
- [x] Zero breaking changes
- [x] Backward compatible

**Deployment Steps**:
1. Pull latest code
2. Run migrations (automatic on startup)
3. Verify health checks
4. Test admin console
5. Monitor logs for 24h

## 📞 Support

**Issues**: Check `docs/TROUBLESHOOTING.md`

**Documentation**:
- Main: `README.md`
- Operations: `docs/OPERATIONS.md`
- Admin Guide: `docs/admin/CONSOLE_GUIDE.md`
- API Reference: `docs/API_REFERENCE.md`

**Logs Location**:
- Development: Console output
- Docker: `docker logs llm-gateway`
- Systemd: `journalctl -u very-open-router`

---

**Last Updated**: 2026-02-24
**Version**: v0.2.1
**Status**: ✅ Production Ready
