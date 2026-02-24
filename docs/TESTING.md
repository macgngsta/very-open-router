# Testing Documentation

This is the main testing documentation for Very Open Router. Use this guide for quick testing, then see [TESTING_GUIDE.md](TESTING_GUIDE.md) for comprehensive manual testing procedures.

---

## 🚀 Quick Start (5 Minutes)

### Step 1: Run Pre-flight Checks

```bash
# Run the quick test script
python3 quick_test.py
```

This will verify:
- ✓ Python version (3.9+)
- ✓ Environment variables set
- ✓ Directory structure correct
- ✓ All files present
- ✓ Dependencies installed
- ✓ Database structure (if exists)

If any checks fail, the script will tell you what to fix.

### Step 2: Setup Environment (if needed)

If you don't have a `.env` file yet:

```bash
# Generate one
python3 quick_test.py
# Answer 'y' when prompted to generate .env

# Then edit it to add your API keys
nano .env  # or vim, code, etc.
```

Add at least one provider API key:
```bash
OPENAI_API_KEY=sk-proj-your-key-here
# or
ANTHROPIC_API_KEY=sk-ant-your-key-here
# or just use Ollama (free, local)
OLLAMA_BASE_URL=http://localhost:11434
```

### Step 3: Start the Server

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

**Watch the logs for:**
```
INFO:     Starting LLM Gateway
INFO:     Database initialized
INFO:     Seeding default settings...
INFO:     Configuration loaded (version 1)
INFO:     Configuration watch loop started
INFO:     Health check loop started
INFO:     Admin routes registered
```

If you see all these messages, you're good! ✨

### Step 4: Run Automated Tests

Open a new terminal and run:

```bash
./run_tests.sh
```

This tests:
- Gateway health
- Provider health
- Admin login page
- Admin authentication
- Dashboard access
- API endpoints
- Static files
- Database integrity

**Expected output:**
```
✓ Server is running
✓ Gateway health check passed
✓ Provider health check passed
✓ Admin login page accessible
✓ Admin authentication successful
✓ Admin dashboard accessible
✓ Metrics API endpoint working
✓ OpenAI endpoint working
✓ Static files accessible
✓ Database file exists

Basic tests completed successfully!
```

### Step 5: Open Admin Console

Navigate to: **http://localhost:8080/admin**

1. Enter your `ROUTER_ADMIN_TOKEN` (check your `.env` file)
2. Click "Login"
3. You're in! 🎉

Explore:
- **Dashboard** - See metrics, provider health, recent errors
- **Providers** - Add, edit, toggle providers
- **Models** - Configure model candidates
- **Settings** - Adjust routing weights
- **Requests** - View request logs
- **Health** - Check health history

---

## 📋 Test Levels

### Level 1: Smoke Tests (5 minutes)
✓ Server starts without errors
✓ Admin console accessible
✓ Can login
✓ Dashboard displays
✓ Can make an API request

**Use:** `./run_tests.sh`

### Level 2: Feature Tests (15 minutes)
✓ Add a provider
✓ Toggle provider on/off
✓ Add a model candidate
✓ Change routing weights
✓ View request logs
✓ Check hot-reload (wait 2 seconds)

**Use:** [TESTING_GUIDE.md](TESTING_GUIDE.md) Phases 6-10

### Level 3: Integration Tests (30 minutes)
✓ Make 100+ API requests
✓ Monitor dashboard updates
✓ Test all API endpoints
✓ Verify metrics accuracy
✓ Check error handling
✓ Test session management

**Use:** [TESTING_GUIDE.md](TESTING_GUIDE.md) Phases 11-16

### Level 4: Stress Tests (1 hour)
✓ Load test with 1000+ requests
✓ Rapid config changes
✓ Multiple browsers
✓ Mobile responsive testing
✓ Database verification

**Use:** [TESTING_GUIDE.md](TESTING_GUIDE.md) Phases 17-20

---

## 🛠️ Testing Tools

### 1. Quick Test Script (`quick_test.py`)
**Purpose:** Pre-flight checks before starting server

**Usage:**
```bash
python3 quick_test.py
```

**Tests:**
- Environment setup
- Dependencies
- File structure
- Database structure (if exists)

**Outputs:** Colored pass/fail for each check

---

### 2. Automated Test Runner (`run_tests.sh`)
**Purpose:** Test running server

**Usage:**
```bash
./run_tests.sh
```

**Tests:**
- Health endpoints
- Admin authentication
- API endpoints
- Static files
- Database integrity

**Requires:** Server must be running

---

### 3. Comprehensive Guide ([TESTING_GUIDE.md](TESTING_GUIDE.md))
**Purpose:** Complete manual testing walkthrough

**Covers:**
- 20 testing phases
- Step-by-step instructions
- Expected results for each test
- Troubleshooting tips
- Browser compatibility
- Performance testing

**Use when:** You want to test everything thoroughly

---

## 🎯 Common Test Scenarios

### Scenario 1: First Time Setup

```bash
# 1. Run pre-flight
python3 quick_test.py

# 2. Fix any issues it reports

# 3. Start server
uvicorn app.main:app --reload

# 4. Run smoke tests
./run_tests.sh

# 5. Open browser
open http://localhost:8080/admin
```

---

### Scenario 2: After Code Changes

```bash
# 1. Restart server (if not in --reload mode)

# 2. Quick smoke test
./run_tests.sh

# 3. Test specific feature you changed in browser
```

---

### Scenario 3: Before Deploying

```bash
# 1. Run all automated tests
./run_tests.sh

# 2. Manual testing checklist (see TESTING_GUIDE.md Phase 20)

# 3. Load test
ab -n 1000 -c 10 -p request.json -T application/json \
   http://localhost:8080/v1/chat/completions

# 4. Check logs for errors

# 5. Backup database
cp ./data/router.sqlite ./data/router.sqlite.backup
```

---

### Scenario 4: Debugging Issues

```bash
# 1. Check server logs
tail -f server.log  # or wherever your logs go

# 2. Check database
sqlite3 ./data/router.sqlite
> .tables
> SELECT * FROM app_settings;
> SELECT * FROM providers WHERE enabled = 1;
> SELECT COUNT(*) FROM request_log;

# 3. Test specific endpoint
curl -v http://localhost:8080/healthz
curl -v http://localhost:8080/admin/api/providers

# 4. Check browser console (F12) for JS errors

# 5. Re-run pre-flight
python3 quick_test.py
```

---

## ⚡ Quick Command Reference

```bash
# Setup
cp .env.example .env           # Create env file
python3 quick_test.py          # Check setup
uv pip install -r requirements.txt # Install deps (or: pip install -r requirements.txt)

# Run
uvicorn app.main:app --reload  # Start server
./run_tests.sh                 # Test server

# Test API
curl http://localhost:8080/healthz
curl http://localhost:8080/health/strategies

# Test OpenAI endpoint
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"auto","messages":[{"role":"user","content":"hi"}]}'

# Check database
sqlite3 ./data/router.sqlite "SELECT * FROM providers;"

# Generate secure token
python3 -c "import secrets; print(secrets.token_urlsafe(32))"

# Monitor logs
tail -f <log-file>  # or check console output
```

---

## 🐛 Troubleshooting Quick Fixes

### "Server won't start"
```bash
# Check if port is already in use
lsof -i :8080
# Kill existing process or use different port
uvicorn app.main:app --port 8081
```

### "Admin console shows 404"
```bash
# Check if ROUTER_ADMIN_TOKEN is set
echo $ROUTER_ADMIN_TOKEN
# If not set, add to .env and restart server
```

### "Configuration not loading"
```bash
# Check database path exists
mkdir -p ./data
# Restart server to recreate database
```

### "Static files not loading"
```bash
# Verify files exist
ls -la app/admin/static/
# Check browser console (F12) for 404s
# Verify mount in logs
```

### "Health checks failing"
```bash
# Check provider credentials
cat .env | grep API_KEY
# Check provider base URLs
# Check network connectivity
curl https://api.openai.com/v1/models
```

---

## 📚 Documentation Map

- **docs/TESTING.md** (this file) - Quick testing overview
- **[docs/TESTING_GUIDE.md](TESTING_GUIDE.md)** - Comprehensive manual testing (20 phases)
- **[GETTING_STARTED.md](../GETTING_STARTED.md)** - Quick start guide for first-time setup
- **[docs/IMPLEMENTATION.md](IMPLEMENTATION.md)** - v0.1 implementation details
- **[docs/admin/CONSOLE_GUIDE.md](admin/CONSOLE_GUIDE.md)** - Admin console user guide
- **[docs/TROUBLESHOOTING.md](TROUBLESHOOTING.md)** - Common issues and solutions

---

## ✅ Testing Checklist

### Before You Start
- [ ] Python 3.9+ installed
- [ ] Dependencies installed (`uv pip install -r requirements.txt` or `pip install -r requirements.txt`)
- [ ] `.env` file configured with tokens
- [ ] At least one provider API key set
- [ ] `data/` directory exists

### Basic Testing (Must Do)
- [ ] Run `python3 quick_test.py` - all checks pass
- [ ] Start server - no errors in logs
- [ ] Run `./run_tests.sh` - all tests pass
- [ ] Login to admin console
- [ ] Make at least one API request
- [ ] Verify request appears in dashboard

### Feature Testing (Should Do)
- [ ] Add a provider via UI
- [ ] Toggle provider on/off
- [ ] Adjust routing weights
- [ ] View request logs
- [ ] Check health history
- [ ] Verify hot-reload (2 seconds)

### Production Ready (Must Do Before Deploy)
- [ ] All smoke tests pass
- [ ] Load test completed (100+ requests)
- [ ] No errors in logs under load
- [ ] Dashboard responsive and accurate
- [ ] Database backed up
- [ ] Secure tokens set (32+ characters)
- [ ] HTTPS configured (for production)

---

## 🎓 Next Steps After Testing

Once all tests pass:

1. **Read the docs:**
   - Admin console guide: [docs/admin/CONSOLE_GUIDE.md](admin/CONSOLE_GUIDE.md)
   - Implementation details: [docs/IMPLEMENTATION.md](IMPLEMENTATION.md)
   - Operations guide: [docs/OPERATIONS.md](OPERATIONS.md)
   - Complete reference: [KNOWLEDGE_BASE.md](../KNOWLEDGE_BASE.md)

2. **Configure for your use case:**
   - Add your production providers
   - Set appropriate routing weights
   - Configure health check intervals

3. **Monitor in production:**
   - Check dashboard regularly
   - Review error logs
   - Monitor provider health
   - Track cost metrics

4. **Plan next steps:**
   - See "Future Enhancements" in [docs/IMPLEMENTATION.md](IMPLEMENTATION.md)
   - Consider v0.2 features
   - Gather user feedback

---

## 💡 Tips

- **Use `--reload`** during development for auto-restart on code changes
- **Check logs first** when something doesn't work
- **Wait 2 seconds** after config changes for hot-reload
- **Use browser dev tools** (F12) to debug UI issues
- **Test with Ollama first** if you don't have API keys (it's free and local)
- **Backup your database** before major changes
- **Monitor the dashboard** to understand request patterns

---

## 🆘 Getting Help

If you're stuck:

1. Check the troubleshooting section above
2. Review relevant documentation
3. Check application logs for errors
4. Run `python3 quick_test.py` to verify setup
5. Try the specific test scenario from TESTING_GUIDE.md
6. Check browser console for frontend issues

---

**Happy Testing! 🚀**

The v0.1 implementation is solid and ready for use. These tools make it easy to verify everything works correctly.
