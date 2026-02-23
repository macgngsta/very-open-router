# LLM Gateway

An intelligent HTTP gateway that routes LLM requests across multiple providers (OpenAI, Anthropic, AWS Bedrock, Ollama, and internal endpoints) with automatic complexity classification, health monitoring, and cost optimization.

## Features

- **Multi-Provider Support**: OpenAI, Anthropic, AWS Bedrock, Ollama, and internal OpenAI-compatible endpoints
- **Dual Ingress**: Accepts both OpenAI Chat Completions and Anthropic Messages API formats
- **Intelligent Routing**: Automatic complexity classification (heuristics + optional Ollama) with tier-based routing
- **Health Monitoring**: Continuous health checks (1s interval) with SQLite persistence
- **Cost Optimization**: Score-based provider selection considering cost, latency, error rate, and health
- **Streaming Support**: Full streaming for both OpenAI (SSE) and Anthropic (SSE with typed events) formats
- **Request Logging**: Comprehensive SQLite logging for analytics and debugging

## Quick Start

### Prerequisites

- Docker (recommended) or Python 3.12+
- API keys for desired providers (OpenAI, Anthropic, AWS)
- Optional: Ollama for enhanced complexity classification

### Using Docker

1. Clone the repository:
```bash
git clone <repo-url>
cd very-open-router
```

2. Create `.env` file from example:
```bash
cp .env.example .env
```

3. Edit `.env` with your API keys:
```bash
# Required for OpenAI provider
OPENAI_API_KEY=sk-...

# Required for Anthropic provider
ANTHROPIC_API_KEY=sk-ant-...

# Optional: AWS Bedrock
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...

# Optional: Ollama (for complexity classification)
OLLAMA_BASE_URL=http://host.docker.internal:11434
```

4. Build and run:
```bash
docker build -t llm-gateway .
docker run -d \
  --name llm-gateway \
  -p 8080:8080 \
  -v $(pwd)/data:/data \
  --env-file .env \
  llm-gateway
```

5. Verify it's running:
```bash
curl http://localhost:8080/healthz
```

### Local Development

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Create `.env` file (see above)

3. Run the server:
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

## Usage

### OpenAI Client Compatibility

The gateway is compatible with the OpenAI Python SDK:

```python
import openai

client = openai.OpenAI(
    base_url="http://localhost:8080/v1",
    api_key="dummy"  # API key is forwarded to upstream providers
)

# Non-streaming
response = client.chat.completions.create(
    model="auto",  # Let the gateway route automatically
    messages=[{"role": "user", "content": "Hello!"}]
)
print(response.choices[0].message.content)

# Streaming
stream = client.chat.completions.create(
    model="auto",
    messages=[{"role": "user", "content": "Count to 5"}],
    stream=True
)
for chunk in stream:
    if chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="")
```

### Anthropic Client Compatibility

The gateway is compatible with the Anthropic Python SDK:

```python
import anthropic

client = anthropic.Anthropic(
    base_url="http://localhost:8080",
    api_key="dummy"
)

# Non-streaming
response = client.messages.create(
    model="auto",
    max_tokens=1024,
    messages=[{"role": "user", "content": "Hello!"}]
)
print(response.content[0].text)

# Streaming
with client.messages.stream(
    model="auto",
    max_tokens=1024,
    messages=[{"role": "user", "content": "Count to 5"}]
) as stream:
    for text in stream.text_stream:
        print(text, end="")
```

### Model Selection

You can use `"auto"` to let the gateway automatically select the best provider, or specify a model:

```python
# Auto-select (recommended)
model="auto"

# Force a specific model
model="gpt-4o"
model="claude-3-5-sonnet-20241022"

# Force a tier (header override - not yet implemented in v0)
# Will route to best provider in that tier
```

### Token Counting (Anthropic)

```bash
curl -X POST http://localhost:8080/v1/messages/count_tokens \
  -H "Content-Type: application/json" \
  -H "anthropic-version: 2023-06-01" \
  -d '{
    "model": "auto",
    "messages": [{"role": "user", "content": "Hello, world!"}]
  }'
```

## Architecture

### Request Flow

```
Client (OpenAI/Anthropic)
  → Gateway Ingress (normalize to canonical format)
  → Complexity Classifier (heuristics + optional Ollama)
  → Router (tier selection + candidate scoring)
  → Provider Adapter (OpenAI/Anthropic/Bedrock/Internal/Ollama)
  → Upstream LLM
```

### Complexity Classification

**Stage A: Heuristics (always runs)**
- Token count estimation
- Message count
- Tool usage detection
- Keyword analysis

**Stage B: Ollama (runs if confidence < 0.7)**
- Uses local Ollama model for classification
- Fallback: defaults to "mid" tier

**Tiers:**
- **Low**: Simple tasks (summaries, lists, basic questions)
- **Mid**: Standard tasks (explanations, code writing)
- **High**: Complex tasks (research, detailed analysis, architecture)

### Provider Scoring

Lower score = better candidate

**Components:**
- Cost (40%): Cost per 1k tokens
- Latency (30%): Recent average latency
- Error Rate (20%): Failure rate in last hour
- Health (10%): Current health status

### Health Checks

- **Interval**: 1 second
- **Timeout**: 600ms per probe
- **Storage**: SQLite (WAL mode) with historical data
- **Providers checked**:
  - OpenAI: `GET /models`
  - Anthropic: `GET /v1/models`
  - Bedrock: `ListFoundationModels()` control plane
  - Ollama: `GET /api/tags`
  - Internal: `GET /health`

## Database Schema

### `health_checks` (historical)
- provider_id, checked_at, ok, latency_ms, error_message

### `strategy_state` (latest snapshot)
- provider_id, ok, latency_ms, checked_at, error_message

### `request_log` (all requests)
- request_id, started_at, ended_at, ingress_protocol
- requested_model, routed_provider_id, routed_model_id, tier
- stream, prompt_tokens_est, completion_tokens_est
- provider_prompt_tokens, provider_completion_tokens
- status, error_type, error_message

## API Endpoints

### Gateway Status
- `GET /` - API information
- `GET /healthz` - Gateway health check
- `GET /health/strategies` - Provider health status

### OpenAI Compatible
- `POST /v1/chat/completions` - Chat completions (streaming and non-streaming)
- `GET /v1/models` - List available models

### Anthropic Compatible
- `POST /v1/messages` - Create message (streaming and non-streaming)
- `POST /v1/messages/count_tokens` - Count tokens
- `GET /v1/models` - List available models

## Configuration

### Environment Variables

See `.env.example` for all available options.

**Required (at least one provider):**
- `OPENAI_API_KEY`
- `ANTHROPIC_API_KEY`
- `AWS_ACCESS_KEY_ID` + `AWS_SECRET_ACCESS_KEY`

**Optional:**
- `DATABASE_PATH` (default: `/data/router.sqlite`)
- `HEALTH_CHECK_INTERVAL` (default: `1.0`)
- `CLASSIFIER_ENABLED` (default: `true`)
- `CLASSIFIER_MODEL` (default: `llama3.2:3b`)
- `LOG_LEVEL` (default: `INFO`)

### Future: YAML Configuration

See `config.example.yaml` for the planned YAML-based configuration structure (not yet implemented in v0).

## Monitoring

### View Health Status

```bash
curl http://localhost:8080/health/strategies
```

### Query Request Logs

```bash
sqlite3 data/router.sqlite

-- Recent requests
SELECT
  requested_model, routed_provider_id, tier,
  prompt_tokens_est, completion_tokens_est,
  status, ended_at - started_at as latency_ms
FROM request_log
ORDER BY started_at DESC
LIMIT 10;

-- Provider error rates
SELECT
  routed_provider_id,
  COUNT(*) as total,
  SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) as errors,
  ROUND(100.0 * SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) / COUNT(*), 2) as error_rate
FROM request_log
WHERE started_at > (strftime('%s', 'now') - 3600) * 1000
GROUP BY routed_provider_id;
```

## Troubleshooting

### Gateway won't start

Check logs:
```bash
docker logs llm-gateway
```

Common issues:
- Missing API keys
- Port 8080 already in use
- Database permissions

### Requests failing

1. Check provider health:
```bash
curl http://localhost:8080/health/strategies
```

2. Check request logs:
```bash
sqlite3 data/router.sqlite "SELECT * FROM request_log ORDER BY started_at DESC LIMIT 5;"
```

3. Check detailed logs:
```bash
docker logs llm-gateway -f
```

### Ollama classifier not working

This is expected and graceful. The gateway will:
1. Log a warning
2. Fall back to heuristics only
3. Default to "mid" tier when uncertain

To fix, ensure Ollama is running and accessible:
```bash
# Test Ollama connectivity
curl http://localhost:11434/api/tags

# If using Docker, use host.docker.internal
OLLAMA_BASE_URL=http://host.docker.internal:11434
```

## Development

### Run Tests (future)

```bash
pytest
```

### Code Structure

- `app/main.py` - FastAPI application
- `app/config.py` - Configuration management
- `app/db.py` - Database operations
- `app/health.py` - Health check probes
- `app/models/` - Pydantic models (canonical, OpenAI, Anthropic)
- `app/providers/` - Provider adapters
- `app/routing/` - Classification and routing logic
- `app/api/` - API route handlers

## Roadmap

### v0.1 (Current)
- ✅ Multi-provider support
- ✅ Dual ingress (OpenAI + Anthropic)
- ✅ Complexity classification
- ✅ Health monitoring
- ✅ Request logging

### v0.2 (Planned)
- YAML-based configuration
- Token counting improvements (tiktoken)
- Enhanced fallback logic
- Rate limiting
- API key authentication

### v0.3 (Future)
- Prometheus metrics
- Admin UI
- Cost tracking dashboard
- Custom routing rules
- A/B testing support

## License

MIT

## Contributing

Contributions welcome! Please open an issue first to discuss proposed changes.
