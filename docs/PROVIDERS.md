# Provider Setup and Testing Guide

## Overview

Very Open Router supports six different LLM providers, giving you flexibility in how you route and serve AI requests. Each provider can be independently enabled or disabled through environment variables, and further controlled through the admin console's database configuration.

This guide covers:
- How enable/disable logic works at the environment and database levels
- Setup instructions for each provider
- Testing your configuration
- Troubleshooting common issues

## Enable/Disable Logic

Providers must pass **two levels of checks** to be available for routing:

### 1. Environment-Level Enable Flag (Primary Control)

Set in `.env` file using `{PROVIDER}_ENABLED` variables:
- `OPENAI_ENABLED=true/false`
- `ANTHROPIC_ENABLED=true/false`
- `BEDROCK_ENABLED=true/false`
- `OLLAMA_ENABLED=true/false`
- `GEMINI_ENABLED=true/false`
- `INTERNAL_ENABLED=true/false`

**When a provider is disabled at the environment level:**
- Health checks are skipped (improves performance)
- Provider cannot be used for routing (raises clear error)
- Useful for: testing, maintenance, staging environments, disabling providers without losing credentials

**Default:** All providers default to `true` (enabled) for backward compatibility.

### 2. Database-Level Enable Flag (Fine-Grained Control)

Configured through the admin console at `http://localhost:8080/admin`:
- Each provider has an "enabled" checkbox
- Allows runtime enable/disable without restarting server
- Useful for: A/B testing, temporary provider failover, cost management

**Both levels must be enabled** for a provider to be available for routing.

### Credentials Check

Even if both enable flags are true, providers still need valid credentials:
- API keys (OpenAI, Anthropic, Gemini)
- AWS credentials (Bedrock)
- Reachable endpoints (Ollama, Internal)

The `/health/strategies` endpoint shows the full status including:
- Whether provider is enabled at environment level
- Whether credentials are configured
- Whether the provider is healthy (can make API calls)

---

## Supported Providers

### 1. OpenAI

OpenAI provides GPT models including GPT-4o, GPT-4o-mini, and o1 series.

#### Setup

1. **Get API Key:**
   - Visit https://platform.openai.com/api-keys
   - Create a new API key
   - Copy the key (starts with `sk-proj-...`)

2. **Configure in `.env`:**
   ```bash
   OPENAI_API_KEY=sk-proj-your-key-here
   OPENAI_BASE_URL=https://api.openai.com/v1
   OPENAI_ENABLED=true
   ```

3. **Verify in Admin Console:**
   - Navigate to `http://localhost:8080/admin/providers`
   - Ensure "openai" provider is enabled in the database
   - Add model candidates (e.g., `gpt-4o`, `gpt-4o-mini`)

#### Available Models

Common models to configure:
- `gpt-4o` - Latest GPT-4 Optimized (128K context)
- `gpt-4o-mini` - Fast, cost-effective (128K context)
- `gpt-4-turbo` - Previous generation GPT-4
- `o1-preview` - Advanced reasoning model
- `o1-mini` - Faster reasoning model

#### Testing

```bash
# Check health
curl http://localhost:8080/health/strategies | jq '.openai'

# Test inference with API key
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Authorization: Bearer YOUR_ROUTER_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "smart",
    "messages": [{"role": "user", "content": "Hello!"}],
    "forced_provider": "openai"
  }'
```

---

### 2. Anthropic

Anthropic provides Claude models (Opus, Sonnet, Haiku).

**Note:** If you have AWS Bedrock access, you may prefer using Bedrock for Claude models, as it offers the same models without requiring a separate Anthropic API key. This provider is optional.

#### Setup

1. **Get API Key:**
   - Visit https://console.anthropic.com/settings/keys
   - Create a new API key
   - Copy the key (starts with `sk-ant-...`)

2. **Configure in `.env`:**
   ```bash
   ANTHROPIC_API_KEY=sk-ant-your-key-here
   ANTHROPIC_BASE_URL=https://api.anthropic.com
   ANTHROPIC_ENABLED=true
   ```

3. **Verify in Admin Console:**
   - Navigate to `http://localhost:8080/admin/providers`
   - Ensure "anthropic" provider is enabled
   - Add model candidates (e.g., `claude-3-5-sonnet-20241022`)

#### Available Models

- `claude-3-5-sonnet-20241022` - Latest Claude Sonnet (200K context)
- `claude-3-5-haiku-20241022` - Fast, cost-effective Claude
- `claude-3-opus-20240229` - Most capable Claude model

#### Testing

```bash
# Check health
curl http://localhost:8080/health/strategies | jq '.anthropic'

# Test inference
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Authorization: Bearer YOUR_ROUTER_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "smart",
    "messages": [{"role": "user", "content": "Hello!"}],
    "forced_provider": "anthropic"
  }'
```

---

### 3. AWS Bedrock (Claude)

AWS Bedrock provides Claude models through Amazon's infrastructure. This is the recommended way to access Claude models if you have AWS access.

#### Prerequisites

- AWS account with Bedrock access
- IAM permissions for `bedrock-runtime:InvokeModel`
- AWS CLI installed (optional, but recommended)

#### IAM Policy Requirements

Your IAM user or role needs this policy:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "bedrock-runtime:InvokeModel",
        "bedrock-runtime:InvokeModelWithResponseStream"
      ],
      "Resource": "arn:aws:bedrock:*::foundation-model/*"
    }
  ]
}
```

#### Setup Option 1: AWS Profile (Recommended for Development)

1. **Configure AWS Profile:**
   ```bash
   aws configure --profile your-profile-name
   # Enter your AWS Access Key ID, Secret Key, and region
   ```

2. **Use Profile in `.env`:**
   ```bash
   AWS_REGION=us-east-1
   # Leave credentials blank - will use AWS profile
   AWS_ACCESS_KEY_ID=
   AWS_SECRET_ACCESS_KEY=
   BEDROCK_ENABLED=true
   ```

3. **Run server with profile:**
   ```bash
   AWS_PROFILE=your-profile-name uvicorn app.main:app --host 0.0.0.0 --port 8080
   ```

#### Setup Option 2: Direct Credentials

1. **Get AWS Credentials:**
   - From AWS Console → IAM → Users → Security Credentials
   - Create access key
   - Note: For security, prefer IAM roles or temporary credentials in production

2. **Configure in `.env`:**
   ```bash
   AWS_REGION=us-east-1
   AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE
   AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY
   BEDROCK_ENABLED=true
   ```

#### Setup Option 3: Temporary Credentials (SSO/MFA)

For AWS SSO or temporary credentials with session tokens:

```bash
AWS_REGION=us-east-1
AWS_ACCESS_KEY_ID=ASIAIOSFODNN7EXAMPLE
AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY
AWS_SESSION_TOKEN=IQoJb3JpZ2luX2VjED...
BEDROCK_ENABLED=true
```

**Note:** Session tokens expire (usually in 1-12 hours). The repository includes a helper script `update_aws_credentials.sh` to refresh credentials automatically.

#### Available Models

Common Bedrock model IDs:
- `anthropic.claude-3-5-sonnet-20241022-v2:0` - Latest Claude Sonnet
- `anthropic.claude-3-5-haiku-20241022-v1:0` - Fast Claude Haiku
- `anthropic.claude-3-opus-20240229-v1:0` - Most capable Claude

#### Verify Access

```bash
# Check if you can list Bedrock models
aws bedrock list-foundation-models --region us-east-1

# Test inference directly
aws bedrock-runtime invoke-model \
  --model-id anthropic.claude-3-haiku-20240307-v1:0 \
  --region us-east-1 \
  --body '{"anthropic_version":"bedrock-2023-05-31","messages":[{"role":"user","content":"hi"}],"max_tokens":10}' \
  output.json
```

#### Testing

```bash
# Check health
curl http://localhost:8080/health/strategies | jq '.bedrock'

# Test inference through router
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Authorization: Bearer YOUR_ROUTER_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "smart",
    "messages": [{"role": "user", "content": "Hello!"}],
    "forced_provider": "bedrock"
  }'
```

---

### 4. Google Gemini

Google's Gemini models including Gemini 2.0 Flash and Pro variants.

#### Setup

1. **Get API Key:**
   - Visit https://aistudio.google.com/apikey
   - Create a new API key
   - Copy the key

2. **Configure in `.env`:**
   ```bash
   GEMINI_API_KEY=AIzaSyYourKeyHere
   GEMINI_BASE_URL=https://generativelanguage.googleapis.com/v1beta
   GEMINI_ENABLED=true
   ```

3. **Verify in Admin Console:**
   - Navigate to `http://localhost:8080/admin/providers`
   - Ensure "gemini" provider is enabled
   - Add model candidates (e.g., `gemini-2.0-flash-exp`)

#### Available Models

- `gemini-2.0-flash-exp` - Fast, experimental Gemini 2.0
- `gemini-1.5-pro` - Production Gemini 1.5 Pro
- `gemini-1.5-flash` - Fast Gemini 1.5

**Note:** Gemini uses API key as a query parameter (not header) - the router handles this automatically.

#### Testing

```bash
# Check health
curl http://localhost:8080/health/strategies | jq '.gemini'

# Test inference
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Authorization: Bearer YOUR_ROUTER_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "smart",
    "messages": [{"role": "user", "content": "Hello!"}],
    "forced_provider": "gemini"
  }'
```

---

### 5. Ollama (Local Models)

Ollama runs open-source LLMs locally on your machine. Perfect for development, testing, or privacy-sensitive workloads.

#### Installation

**macOS:**
```bash
brew install ollama
ollama serve
```

**Linux:**
```bash
curl -fsSL https://ollama.com/install.sh | sh
```

**Windows:**
Download from https://ollama.com/download

#### Setup

1. **Start Ollama Service:**
   ```bash
   ollama serve
   ```

2. **Pull Models:**
   ```bash
   # Lightweight models for testing
   ollama pull llama3.2:3b
   ollama pull qwen3:0.6b

   # Larger models for production
   ollama pull llama3.2:70b
   ollama pull mistral
   ```

3. **Configure in `.env`:**
   ```bash
   OLLAMA_BASE_URL=http://localhost:11434
   OLLAMA_ENABLED=true
   ```

4. **Verify in Admin Console:**
   - Navigate to `http://localhost:8080/admin/providers`
   - Ensure "ollama" provider is enabled
   - Add model candidates matching your pulled models

#### Popular Models

- `llama3.2:3b` - Small, fast Llama (4GB RAM)
- `llama3.2:70b` - Large, capable Llama (48GB RAM)
- `qwen3:0.6b` - Extremely lightweight classifier
- `mistral` - Balanced performance/quality
- `codellama` - Code-specialized model

#### Testing

```bash
# Check health
curl http://localhost:8080/health/strategies | jq '.ollama'

# List available models
curl http://localhost:11434/api/tags

# Test inference through router
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Authorization: Bearer YOUR_ROUTER_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "smart",
    "messages": [{"role": "user", "content": "Hello!"}],
    "forced_provider": "ollama"
  }'
```

---

### 6. Internal/Custom Endpoints

Connect to any OpenAI-compatible API endpoint (self-hosted models, proxy services, etc.).

#### Use Cases

- Self-hosted models (vLLM, text-generation-inference)
- Alternative OpenAI-compatible providers
- Internal company AI endpoints
- Proxy services with modified behavior

#### Setup

1. **Configure in `.env`:**
   ```bash
   INTERNAL_BASE_URL=http://your-endpoint:8000
   INTERNAL_API_KEY=your-api-key-if-needed
   INTERNAL_ENABLED=true
   ```

2. **Verify in Admin Console:**
   - Navigate to `http://localhost:8080/admin/providers`
   - Ensure "internal" provider is enabled
   - Add model candidates matching your endpoint's models

#### Requirements

Your endpoint must support OpenAI-compatible:
- `/v1/chat/completions` endpoint
- Request/response format matching OpenAI API
- Optional: Bearer token authentication

#### Testing

```bash
# Check health (expects /health endpoint)
curl http://localhost:8080/health/strategies | jq '.internal'

# Test inference
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Authorization: Bearer YOUR_ROUTER_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "smart",
    "messages": [{"role": "user", "content": "Hello!"}],
    "forced_provider": "internal"
  }'
```

---

## Testing Your Setup

### Method 1: Comprehensive Test Suite

The repository includes `test_all_providers.py` which runs 14+ test scenarios across all configured providers.

#### Create Test API Key

```bash
python create_test_api_key.py

# Output:
# Created API key: vr-test-abc123...
# Add this to test_all_providers.py TEST_API_KEY variable
```

#### Run Tests

```bash
# Update test_all_providers.py with your API key
export TEST_API_KEY="vr-test-abc123..."

# Run all tests
python test_all_providers.py

# Expected output:
# ✓ OpenAI: Chat completion
# ✓ OpenAI: Streaming
# ✓ Bedrock: Chat completion
# ✓ Bedrock: Streaming
# ✓ Gemini: Chat completion
# ✓ Gemini: Streaming
# ✓ Ollama: Chat completion
# ✓ Ollama: Streaming
# ... (14 total tests)
```

#### Test Scenarios Covered

1. **Provider-specific tests** (chat + streaming for each)
2. **Smart routing** (automatic tier classification)
3. **Forced tier routing** (low/mid/high)
4. **Provider failover** (when primary provider is down)
5. **Health check validation**

### Method 2: Manual Testing with curl

#### Test Individual Providers

```bash
# OpenAI
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "smart",
    "messages": [{"role": "user", "content": "Hello!"}],
    "forced_provider": "openai"
  }'

# Bedrock
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "smart",
    "messages": [{"role": "user", "content": "Hello!"}],
    "forced_provider": "bedrock"
  }'

# Ollama
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "smart",
    "messages": [{"role": "user", "content": "Hello!"}],
    "forced_provider": "ollama"
  }'
```

#### Test Smart Routing

```bash
# Let router choose provider based on request complexity
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "smart",
    "messages": [{"role": "user", "content": "Explain quantum computing"}]
  }'
```

### Method 3: Health Check Endpoint

```bash
# Check all providers
curl http://localhost:8080/health/strategies | jq

# Expected output:
{
  "openai": {
    "ok": true,
    "latency_ms": 234.5,
    "error_message": null,
    "checked_at": 1708819200000
  },
  "bedrock": {
    "ok": true,
    "latency_ms": 456.2,
    "error_message": null,
    "checked_at": 1708819200000
  },
  "ollama": {
    "ok": false,
    "latency_ms": null,
    "error_message": "Provider disabled via environment variable",
    "checked_at": 1708819200000
  }
}
```

---

## Troubleshooting

### Provider Shows as Disabled

**Symptom:** Health check shows `"error_message": "Provider disabled via environment variable"`

**Solutions:**
1. Check `.env` file: Ensure `{PROVIDER}_ENABLED=true`
2. Restart server after changing `.env`
3. Verify no typos in environment variable name

```bash
# Verify environment variables are loaded
printenv | grep ENABLED
```

### Provider Shows "API key not configured"

**Symptom:** Health check shows `"error_message": "API key not configured"`

**Solutions:**
1. Check `.env` file has API key set
2. Verify API key format (e.g., OpenAI starts with `sk-proj-`)
3. Ensure no extra spaces or quotes in `.env`
4. Restart server after adding credentials

```bash
# Debug: Check if environment variable is set
echo $OPENAI_API_KEY
```

### Provider Shows "AWS credentials not configured"

**Symptom:** Bedrock health check fails with credential error

**Solutions:**
1. Verify AWS credentials in `.env` or AWS profile
2. Check IAM permissions include `bedrock-runtime:InvokeModel`
3. Try direct AWS CLI test:
   ```bash
   aws bedrock list-foundation-models --region us-east-1
   ```
4. For temporary credentials, check if session token expired
5. Use `update_aws_credentials.sh` script to refresh credentials

### Provider Healthy but Tests Fail

**Symptom:** `/health/strategies` shows `"ok": true`, but inference requests fail

**Solutions:**
1. Check admin console: Provider may be disabled in database
   - Navigate to `http://localhost:8080/admin/providers`
   - Enable provider checkbox
2. Verify model candidates are configured in database
3. Check router logs for detailed error messages
4. Ensure model IDs match provider's actual models

```bash
# Check router logs
tail -f server.log
```

### Ollama Connection Refused

**Symptom:** `"error_message": "Connection refused"`

**Solutions:**
1. Verify Ollama is running:
   ```bash
   curl http://localhost:11434/api/tags
   ```
2. Start Ollama service:
   ```bash
   ollama serve
   ```
3. Check Ollama logs for errors
4. Verify port 11434 is not blocked by firewall

### Gemini "Invalid API Key"

**Symptom:** Authentication fails with Gemini

**Solutions:**
1. Verify API key from https://aistudio.google.com/apikey
2. Check for extra spaces or newlines in `.env`
3. Ensure GEMINI_BASE_URL includes `/v1beta` path
4. Try testing API key directly:
   ```bash
   curl "https://generativelanguage.googleapis.com/v1beta/models?key=YOUR_KEY"
   ```

### Tests Skipped

**Symptom:** `test_all_providers.py` skips provider tests

**Explanation:** Tests are skipped when:
- Provider is disabled via environment variable
- Provider credentials not configured
- Provider not enabled in database

**Solutions:**
1. Enable provider in `.env`: `{PROVIDER}_ENABLED=true`
2. Add credentials to `.env`
3. Enable provider in admin console
4. Restart server and re-run tests

### Performance Issues

**Symptom:** Slow response times or timeouts

**Solutions:**
1. Increase health check timeout:
   ```bash
   HEALTH_CHECK_TIMEOUT=5.0  # Default: 0.6 seconds
   ```
2. For Ollama: Use lighter models (qwen3:0.6b, llama3.2:3b)
3. Check network connectivity to API providers
4. Review router logs for bottlenecks
5. Consider disabling unused providers to reduce health check overhead

---

## Best Practices

### Development Environment

```bash
# Enable all providers for comprehensive testing
OPENAI_ENABLED=true
ANTHROPIC_ENABLED=true
BEDROCK_ENABLED=true
OLLAMA_ENABLED=true
GEMINI_ENABLED=true
INTERNAL_ENABLED=false  # Only if you have internal endpoints
```

### Production Environment

```bash
# Enable only providers you're actively using
OPENAI_ENABLED=true
BEDROCK_ENABLED=true
OLLAMA_ENABLED=false  # Disable local models in production
GEMINI_ENABLED=false
INTERNAL_ENABLED=false
```

### Cost Optimization

1. Disable expensive providers for low-priority workloads
2. Use database-level enable/disable for runtime cost control
3. Configure appropriate tiers (low/mid/high) for each model
4. Monitor usage through request logs and admin console

### Security

1. **Never commit `.env` to version control**
2. Use AWS IAM roles instead of access keys in production
3. Rotate API keys regularly
4. Use separate API keys for dev/staging/prod
5. Set up AWS session token refresh for temporary credentials

---

## Additional Resources

- [API Reference](API_REFERENCE.md) - Complete API documentation
- [Testing Guide](TESTING_GUIDE.md) - Comprehensive testing instructions
- [Operations Guide](OPERATIONS.md) - Deployment and monitoring
- [Troubleshooting](TROUBLESHOOTING.md) - Common issues and solutions

---

## Getting Help

If you encounter issues not covered in this guide:

1. Check server logs: `tail -f server.log`
2. Verify configuration: `curl http://localhost:8080/health/strategies`
3. Review admin console: `http://localhost:8080/admin`
4. Consult troubleshooting docs: `docs/TROUBLESHOOTING.md`
5. Check GitHub issues: https://github.com/yourusername/very-open-router/issues
