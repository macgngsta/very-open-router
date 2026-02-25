# End-to-End Testing Guide

## Overview

This guide helps you test all your LLM providers: **Gemini, Codex (OpenAI), Claude (Bedrock), and Ollama**.

## Prerequisites

### 1. API Keys Required

Make sure you have these API keys:

- **OpenAI API Key** (for Codex) - Already in `.env`
- **Gemini API Key** - Need to add
- **AWS Credentials** (for Bedrock) - Already in `.env`
- **Ollama** - Running locally (no key needed)

### 2. Get Your Gemini API Key

1. Go to https://aistudio.google.com/app/apikey
2. Create a new API key
3. Copy the key

### 3. Update Your `.env` File

Add your Gemini API key to `.env`:

```bash
# Add this line to your .env file
GEMINI_API_KEY=your-actual-gemini-api-key-here
```

## Setup Steps

### Step 1: Run Provider Setup

This will configure all providers in the database:

```bash
python setup_providers.py
```

This script will:
- ✅ Enable OpenAI provider (for Codex)
- ✅ Add Gemini provider
- ✅ Configure Gemini models (flash-8b, flash, pro)
- ✅ Verify all configurations

### Step 2: Restart the Server

The server needs to reload configuration:

```bash
# Stop current server (Ctrl+C if running)

# Start server
uvicorn app.main:app --host 0.0.0.0 --port 8080
```

Or using Docker:

```bash
docker restart llm-gateway
```

### Step 3: Run E2E Tests

```bash
python test_all_providers.py
```

## What the Tests Cover

### Phase 1: Gateway Health
- ✓ Gateway is responding
- ✓ All endpoints accessible

### Phase 2: Provider Health
- ✓ OpenAI (Codex) - health check
- ✓ Gemini - health check
- ✓ Bedrock (Claude) - health check
- ✓ Ollama - health check

### Phase 3: OpenAI Format (Non-Streaming)
- ✓ Codex (gpt-4o-mini)
- ✓ Claude via Bedrock
- ✓ Ollama (qwen3:0.6b)

### Phase 4: Streaming
- ✓ Ollama streaming
- ✓ Bedrock streaming
- ✓ OpenAI streaming

### Phase 5: Anthropic Format
- ✓ Bedrock with Anthropic Messages API

### Phase 6: Tier Routing
- ✓ Low tier (small/cheap models)
- ✓ Mid tier (medium models)
- ✓ High tier (large/expensive models)

### Phase 7: Auto Classification
- ✓ Simple prompts → low/mid tier
- ✓ Complex prompts → high tier

### Phase 8: Request Logs
- ✓ All requests logged correctly
- ✓ Routing metadata captured

## Provider Configuration

### Current Model Mapping

#### Low Tier (Fast & Cheap)
- Gemini: `gemini-1.5-flash-8b`
- OpenAI: `gpt-3.5-turbo`
- Ollama: `gemma3:270m`
- Bedrock: `claude-3-haiku-20240307`

#### Mid Tier (Balanced)
- Gemini: `gemini-1.5-flash`
- OpenAI: `gpt-4o-mini`
- Ollama: `qwen3:0.6b`, `gemma3:1b`
- Bedrock: `claude-3-5-sonnet-20241022`

#### High Tier (Most Capable)
- Gemini: `gemini-1.5-pro`
- OpenAI: `gpt-4o`
- Ollama: `llama3.2:latest`
- Bedrock: `claude-3-opus-20240229`

## Troubleshooting

### Gemini Not Working

**Error:** `Invalid API key`

**Solution:**
1. Verify your API key is correct in `.env`
2. Make sure you didn't include any quotes or spaces
3. Restart the server after updating `.env`

**Error:** `Provider unhealthy`

**Solution:**
1. Check Gemini API status: https://status.cloud.google.com/
2. Verify your API key has the Generative Language API enabled
3. Check your request quota

### Bedrock Not Working

**Error:** `ResourceNotFoundException`

**Solution:**
1. Ensure you have access to Claude models in your AWS region
2. Check your AWS region is set correctly (default: us-west-2)
3. Verify your AWS credentials have the required permissions

**Error:** `ThrottlingException`

**Solution:**
- You've hit your quota. Either wait or request a quota increase

### Ollama Not Working

**Error:** `Connection refused`

**Solution:**
1. Make sure Ollama is running: `ollama serve`
2. Verify the models are pulled:
   ```bash
   ollama pull qwen3:0.6b
   ollama pull gemma3:270m
   ollama pull llama3.2
   ```

### OpenAI Not Working

**Error:** `Incorrect API key`

**Solution:**
1. Verify your OpenAI API key in `.env`
2. Make sure it starts with `sk-`
3. Check your API key has credits

## Manual Testing

### Test Individual Provider

```bash
# Test Gemini
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "gemini-1.5-flash",
    "messages": [{"role": "user", "content": "Say hello"}],
    "max_tokens": 20
  }'

# Test Codex (OpenAI)
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "gpt-4o-mini",
    "messages": [{"role": "user", "content": "Say hello"}],
    "max_tokens": 20
  }'

# Test Bedrock
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "claude-3-5-sonnet-20241022",
    "messages": [{"role": "user", "content": "Say hello"}],
    "max_tokens": 20
  }'

# Test Ollama
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "qwen3:0.6b",
    "messages": [{"role": "user", "content": "Say hello"}],
    "max_tokens": 20
  }'
```

### Check Provider Health

```bash
curl http://localhost:8080/health/strategies | jq
```

### View Logs

```bash
sqlite3 data/router.sqlite "
  SELECT
    requested_model,
    final_provider_id,
    final_provider_model_id,
    status,
    routing_mode
  FROM request_log
  ORDER BY started_at DESC
  LIMIT 10
"
```

## Expected Test Output

```
================================================================================
Very Open Router - Comprehensive E2E Test Suite
================================================================================
Testing against: http://localhost:8080
Providers: Gemini, Codex (OpenAI), Claude (Bedrock), Ollama

================================================================================
Phase 1: Gateway Health
================================================================================

[TEST] Gateway Health Check
✓ Gateway is healthy: {'status': 'ok'}

================================================================================
Phase 2: Provider Health
================================================================================

[TEST] Provider Health Status
  openai          ✓ Healthy    (45ms)
  gemini          ✓ Healthy    (120ms)
  bedrock         ✓ Healthy    (230ms)
  ollama          ✓ Healthy    (12ms)

[... more tests ...]

================================================================================
Test Summary
================================================================================
Total Tests: 15
✓ Passed: 15
✗ Failed: 0
⚠ Skipped: 0

✓ All tests passed! 🎉
```

## Cost Optimization Tips

1. **Use explicit tiers** for predictable costs:
   - `model: "low"` - Cheapest models
   - `model: "mid"` - Balanced cost/performance
   - `model: "high"` - Most capable

2. **Let auto-classification route** for you:
   - `model: "auto"` - Automatically selects tier based on complexity

3. **Monitor costs in admin console**:
   - Visit http://localhost:8080/admin
   - Check "Top Models" to see usage patterns

## Next Steps

After successful testing:

1. **Review routing behavior** in admin dashboard
2. **Adjust model priorities** based on your preferences
3. **Set up cost alerts** (coming in v0.3)
4. **Configure rate limits** (coming in v0.3)
5. **Add custom routing rules** (coming in v0.3)

## Support

If you encounter issues:

1. Check the logs: `docker logs llm-gateway` or server console
2. Review the troubleshooting section above
3. Check provider status pages
4. Verify your API keys and quotas

Happy testing! 🚀
