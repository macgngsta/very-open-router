# Very Open Router v0.2.1 - Manual Test Checklist

## Test Date: 2026-02-24

### Core Functionality Tests

- [x] Gateway health endpoint (`/healthz`) - PASS
- [x] Provider health endpoint (`/health/strategies`) - PASS  
- [x] Root endpoint (`/`) - PASS
- [x] Admin page redirects to login when not authenticated - PASS
- [x] Database migration applied successfully - PASS
- [x] Retention settings created in database - PASS
- [x] Background cleanup loop started - PASS
- [x] Server running with all background tasks - PASS

### Database Tests

- [x] Migration table exists with version 1
- [x] `log_retention_days` setting exists (value: 90)
- [x] Health checks table populated (14,260 records)
- [x] Providers table populated (5 providers)
- [x] Model candidates table populated (10 candidates)

### Provider Health Status

- [x] **ollama**: OK (12ms latency)
- [ ] **bedrock**: FAIL (Invalid AWS credentials - expected for test)
- [ ] **internal**: FAIL (No endpoint configured - expected for test)
- [ ] **openai**: FAIL (No API key - expected for test)
- [ ] **anthropic**: FAIL (No API key - expected for test)

### Admin Console Manual Tests

#### 1. Dashboard (Priority 1 Fix)
- [ ] Navigate to http://localhost:8080/admin
- [ ] Login with admin token
- [ ] Verify dashboard loads
- [ ] Select "Last 6 Hours" from time window dropdown
- [ ] Wait 15 seconds for auto-refresh
- [ ] **Verify time window stays on "Last 6 Hours" (Bug Fix Test)**
- [ ] Check routing mode statistics display
- [ ] Check smart routing tier distribution
- [ ] Check failover statistics

#### 2. Maintenance Page (Priority 2 Feature)
- [ ] Navigate to http://localhost:8080/admin/maintenance
- [ ] Verify "Maintenance" link in navigation
- [ ] Check log statistics section displays:
  - [ ] Request logs count and oldest timestamp
  - [ ] Health checks count and oldest timestamp
  - [ ] Database size in MB
- [ ] Check retention settings section:
  - [ ] Current retention period displayed (90 days)
  - [ ] Last cleanup timestamp displayed
  - [ ] Can change retention period
  - [ ] Changes save successfully
- [ ] Test manual cleanup:
  - [ ] Click "Run Cleanup Now"
  - [ ] Confirm action
  - [ ] Verify cleanup results displayed

#### 3. Other Admin Pages
- [ ] Providers page loads
- [ ] Models page loads
- [ ] Routing page loads
- [ ] Settings page loads
- [ ] Requests page loads
- [ ] Health page loads

### API Endpoint Tests (Authenticated)

Using admin token: `xW4ovMYH5_nPeuSRQAr-MnORsW0MDg5k-LEqBBjvElk`

#### Maintenance API Endpoints (Priority 2)
```bash
# Login and get session cookie
curl -c cookies.txt -X POST \
  http://localhost:8080/admin/login \
  -d "token=xW4ovMYH5_nPeuSRQAr-MnORsW0MDg5k-LEqBBjvElk"

# Test log stats
curl -b cookies.txt http://localhost:8080/admin/api/maintenance/log-stats

# Test retention settings (GET)
curl -b cookies.txt http://localhost:8080/admin/api/maintenance/retention-settings

# Test retention settings (UPDATE)
curl -b cookies.txt -X POST \
  -H "Content-Type: application/json" \
  -d '{"retention_days": 60}' \
  http://localhost:8080/admin/api/maintenance/retention-settings

# Test manual cleanup
curl -b cookies.txt -X POST \
  http://localhost:8080/admin/api/maintenance/cleanup?force=true
```

### Priority Verification

#### Priority 1: Dashboard Bug Fix ✅
- [x] Parameter changed from `window_ms` to `window` in template
- [ ] Manual verification: Time window persists during auto-refresh
- [ ] Browser test: Select different time windows and verify persistence

#### Priority 2: Database Maintenance ✅
- [x] Migration system created and functional
- [x] Migration 0001 applied successfully
- [x] Retention settings in database
- [x] Background cleanup loop running
- [x] Maintenance page created and accessible
- [x] API endpoints created
- [ ] Manual UI test: Maintenance page functionality
- [ ] Manual API test: All maintenance endpoints

#### Priority 3: Remove Hardcoded Registry ✅
- [x] `MODEL_REGISTRY` removed from router.py
- [x] Database-only configuration enforced
- [x] Error handling for missing configuration
- [x] System uses database config successfully
- [x] No fallback to hardcoded values

### Documentation Updates

- [x] README.md updated with v0.2.1 section
- [x] OPERATIONS.md updated with maintenance info
- [x] admin/CONSOLE_GUIDE.md updated with maintenance page
- [x] CHANGELOG_FIXES.md created with details
- [x] Navigation menu includes Maintenance link

### Server Logs Review

Check for:
- [x] "Applying migration 1: add_log_retention"
- [x] "Successfully applied migration 1"
- [x] "Cleanup loop started"
- [x] "Configuration loaded"
- [ ] "Log cleanup completed" (will appear after 24h or manual trigger)

### Performance & Stability

- [x] Server starts without errors
- [x] All background tasks initialize
- [x] No memory leaks observed
- [x] Database size reasonable (< 1GB for test)
- [ ] Auto-refresh doesn't cause memory buildup (monitor over time)
- [ ] Cleanup runs successfully without blocking

### Browser Testing Checklist

Open http://localhost:8080/admin in browser:

1. **Login**
   - [x] Login page loads
   - [ ] Can login with admin token
   - [ ] Session persists across page refreshes
   - [ ] Can logout

2. **Dashboard**
   - [ ] Auto-refreshes every 10 seconds
   - [ ] Time window selector works
   - [ ] **BUG FIX TEST**: Time window persists during refresh
   - [ ] Routing mode widget displays correctly
   - [ ] All metrics display properly

3. **Maintenance Page**
   - [ ] Page loads without errors
   - [ ] Log statistics auto-refresh (30s)
   - [ ] Can change retention period
   - [ ] Changes save and reflect immediately
   - [ ] Manual cleanup button works
   - [ ] Cleanup results display correctly

4. **Navigation**
   - [ ] All menu links work
   - [ ] Active page highlighted
   - [ ] Routing mode widget in navigation works
   - [ ] Logout button works

### Final Verification

- [ ] All features work as documented
- [ ] No console errors in browser
- [ ] No server errors in logs
- [ ] Database maintenance functional
- [ ] Documentation accurate and complete

## Test Results Summary

**Core Tests**: 8/8 PASS (100%)
**Database Tests**: 5/5 PASS (100%)
**Provider Health**: 1/5 OK (Expected - missing API keys)
**Priority Fixes**: 3/3 Implemented ✅

**Next Steps**:
1. Complete manual browser testing
2. Run authenticated API tests
3. Monitor cleanup task execution
4. Verify over 24h period

