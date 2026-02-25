# Provider Setup Checklist

## Current Status (2026-02-24)

✅ Configuration complete
✅ Server running on port 8080
⚠️ Need API keys and services

## Required Actions

### 1. Create Test API Key (Required for Testing)

The gateway now requires API key authentication:

```bash
# Create a test API key
python create_test_api_key.py

# This creates .env.test with your key
# The key is also displayed (save it - shown only once)
```

**Important:** Without this API key, all requests will return 401 Unauthorized.

### 2. Start Ollama (Required)

```bash
# Start Ollama server
ollama serve

# In another terminal, pull required models:
ollama pull qwen3:0.6b
ollama pull gemma3:270m
ollama pull gemma3:1b
ollama pull llama3.2:1b
```

### 3. Get Gemini API Key (Required)

1. Visit: https://aistudio.google.com/app/apikey
2. Click "Create API key"
3. Copy the key (starts with `AIza...`)
4. Edit `.env` and replace:
   ```
   GEMINI_API_KEY=your-gemini-api-key-here
   ```
   with:
   ```
   GEMINI_API_KEY=AIzaSyC...your-actual-key...
   ```

### 4. Verify/Update OpenAI API Key (Required for Codex)

Your current OpenAI key is returning HTTP 401. Either:

**Option A: Update the key**
1. Go to: https://platform.openai.com/api-keys
2. Create a new API key
3. Update `.env`:
   ```
   OPENAI_API_KEY=sk-proj-...new-key...
   ```

**Option B: Use Codex separately**
If you have a separate Codex API key, add it to `.env`.

### 5. Fix AWS Bedrock Credentials (Required for Claude)

Your AWS token is invalid. Update `.env` with fresh credentials:

```bash
# Get temporary credentials from AWS Console or AWS CLI
aws sts get-session-token

# Then update .env with the new credentials:
AWS_ACCESS_KEY_ID=ASIA...
AWS_SECRET_ACCESS_KEY=...
AWS_SESSION_TOKEN=...  # Add this if using temporary credentials
```

**OR** use permanent IAM user credentials:
```bash
AWS_ACCESS_KEY_ID=AKIA...
AWS_SECRET_ACCESS_KEY=...
```

## Quick Test

After completing the setup:

### 1. Restart the server
```bash
# Stop current server
pkill -f "uvicorn app.main:app"

# Start server
uvicorn app.main:app --host 0.0.0.0 --port 8080
```

### 2. Check provider health
```bash
curl http://localhost:8080/health/strategies | jq
```

You should see:
```json
{
  "openai": { "ok": true, ... },
  "gemini": { "ok": true, ... },
  "bedrock": { "ok": true, ... },
  "ollama": { "ok": true, ... }
}
```

### 3. Run E2E tests
```bash
python test_all_providers.py
```

## Minimal Working Configuration

If you want to test with just 1-2 providers to start:

### Option 1: Ollama Only (Fastest)
```bash
# 1. Start Ollama
ollama serve

# 2. Pull models
ollama pull qwen3:0.6b

# 3. Test
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "qwen3:0.6b",
    "messages": [{"role": "user", "content": "Hello"}],
    "max_tokens": 20
  }'
```

### Option 2: Gemini + Ollama
```bash
# 1. Get Gemini API key and add to .env
# 2. Start Ollama: ollama serve
# 3. Restart server
# 4. Test both providers
```

## Troubleshooting

### Issue: "gemini" not in health check

The Gemini provider was just added. If it doesn't appear in health checks:

1. Check database:
   ```bash
   sqlite3 data/router.sqlite "SELECT * FROM providers WHERE provider_id='gemini';"
   ```

2. Restart server:
   ```bash
   pkill -f uvicorn
   uvicorn app.main:app --host 0.0.0.0 --port 8080
   ```

### Issue: Ollama connection refused

```bash
# Check if Ollama is running
pgrep -f ollama

# If not, start it:
ollama serve
```

### Issue: Bedrock 403/401

- Check your AWS credentials are fresh (temp credentials expire)
- Verify you have Bedrock access in us-west-2 region
- Check model access: https://console.aws.amazon.com/bedrock/

### Issue: OpenAI 401

- Generate a new API key at https://platform.openai.com/api-keys
- Make sure your account has credits
- Update `.env` and restart server

## Next Steps

Once all providers are healthy:

1. ✅ Run full E2E test suite: `python test_all_providers.py`
2. ✅ Test via admin console: http://localhost:8080/admin
3. ✅ Monitor requests in real-time
4. ✅ Adjust model priorities based on your preferences
5. ✅ Set up cost tracking and quotas

## Summary

**Minimum to get started:**
- [ ] Start Ollama + pull one model → Test with Ollama
- [ ] Get Gemini API key → Test with Gemini
- [ ] Fix OpenAI key → Test with Codex
- [ ] Fix AWS credentials → Test with Bedrock

**Then:**
- [ ] Run `python test_all_providers.py`
- [ ] View results in admin console
- [ ] Celebrate! 🎉

---

**Current files created:**
- ✅ `setup_providers.py` - Database configuration
- ✅ `test_all_providers.py` - Comprehensive E2E tests
- ✅ `E2E_TESTING_GUIDE.md` - Full testing documentation
- ✅ `SETUP_CHECKLIST.md` - This checklist

**Server status:**
- ✅ Running on http://localhost:8080
- ✅ Admin console: http://localhost:8080/admin
