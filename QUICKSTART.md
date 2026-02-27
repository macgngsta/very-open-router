# Quick Start Guide

Get Very Open Router running in 5 minutes.

## What is this?

Very Open Router is an LLM gateway that sits between your app and LLM providers (OpenAI, Anthropic, AWS Bedrock, Google Gemini, Ollama). It provides:

- **Smart routing** — automatically picks the right model based on request complexity
- **Failover** — retries across providers when one fails
- **Passthrough** — direct routing to a specific provider
- **Admin dashboard** — monitor requests, health, and configure routing

## 1. Install

```bash
git clone <repo-url> && cd very-open-router
pip install -r requirements.txt
```

Or with Docker:
```bash
docker compose up -d
```

## 2. Configure

Copy the example env file and add at least one provider key:

```bash
cp .env.example .env
```

Edit `.env` — the minimum you need:

```bash
# At least one provider API key
OPENAI_API_KEY=sk-...

# Admin dashboard (optional but recommended)
ROUTER_ADMIN_TOKEN=pick-a-secure-token
ROUTER_COOKIE_SECRET=pick-another-secret
```

Disable providers you don't have keys for:

```bash
ANTHROPIC_ENABLED=false
BEDROCK_ENABLED=false
GEMINI_ENABLED=false
OLLAMA_ENABLED=false
```

## 3. Run

```bash
uvicorn app.main:app --host 0.0.0.0 --port 5001
```

Verify it's up:
```bash
curl http://localhost:5001/healthz
# {"status": "ok"}
```

## 4. Make a request

Use the standard OpenAI SDK — just point it at the router:

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://localhost:5001/v1",
    api_key="anything"  # or your API key if auth is configured
)

response = client.chat.completions.create(
    model="high",          # tier: low, mid, or high
    messages=[{"role": "user", "content": "Explain quantum computing"}]
)
print(response.choices[0].message.content)
```

Or with curl:

```bash
curl http://localhost:5001/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "low",
    "messages": [{"role": "user", "content": "Say hello"}]
  }'
```

### Streaming

```python
stream = client.chat.completions.create(
    model="mid",
    messages=[{"role": "user", "content": "Write a haiku"}],
    stream=True
)
for chunk in stream:
    if chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="")
```

### Anthropic format

The router also accepts Anthropic-format requests:

```bash
curl http://localhost:5001/v1/messages \
  -H "Content-Type: application/json" \
  -H "x-api-key: anything" \
  -H "anthropic-version: 2023-06-01" \
  -d '{
    "model": "high",
    "max_tokens": 1024,
    "messages": [{"role": "user", "content": "Explain recursion"}]
  }'
```

## 5. Admin dashboard

Open http://localhost:5001/admin and log in with your `ROUTER_ADMIN_TOKEN`.

From here you can:
- View request metrics, latency percentiles, and error rates
- See provider health status in real time
- Add/remove providers and model candidates
- Configure routing modes and settings

## How routing works

### Model names = routing hints

| You send `model=` | What happens |
|---|---|
| `low` | Routes to a small/cheap model (e.g., GPT-4o-mini) |
| `mid` | Routes to a mid-tier model (e.g., Claude Sonnet) |
| `high` | Routes to a premium model (e.g., GPT-4, Claude Opus) |
| `auto` | Classifier analyzes complexity, picks the tier |
| `gpt-4o` (exact) | Passthrough to the specific provider/model |

### Routing modes

| Mode | Behavior | Use case |
|---|---|---|
| **smart** (default) | Classifies complexity, scores candidates by cost/latency/errors | General use |
| **failover** | Tries providers in priority order, retries on failure | High availability |
| **passthrough** | Routes directly to a configured provider | Dedicated setups |

The mode is set globally via the admin dashboard. You can also override per-ingress or per-request.

## Project structure

```
app/
├── main.py              # FastAPI app, background tasks
├── config.py            # Environment settings (Pydantic)
├── config_manager.py    # Hot-reload config from DB
├── db.py                # SQLite setup, request logging
├── health.py            # Provider health checks
├── api/
│   ├── openai_routes.py     # POST /v1/chat/completions
│   └── anthropic_routes.py  # POST /v1/messages
├── routing/
│   ├── modes.py         # Mode detection (smart/failover/passthrough)
│   ├── smart_routing.py # Smart routing logic
│   ├── failover.py      # Failover chain
│   ├── passthrough.py   # Direct routing
│   ├── executor.py      # Attempt execution + circuit breaker
│   ├── classifier.py    # Complexity classification
│   └── scoring.py       # Candidate scoring
├── providers/
│   ├── base.py          # ProviderAdapter interface
│   ├── registry.py      # @register_provider decorator
│   ├── factory.py       # Adapter creation
│   ├── openai.py        # OpenAI adapter
│   ├── anthropic.py     # Anthropic adapter
│   ├── bedrock.py       # AWS Bedrock adapter
│   ├── gemini.py        # Google Gemini adapter
│   └── ollama.py        # Ollama adapter
└── admin/
    ├── web_routes.py    # Dashboard pages
    ├── api_routes.py    # Admin API endpoints
    └── queries.py       # Metrics queries
```

## Running tests

```bash
pip install -e ".[dev]"
pytest tests/ --ignore=tests/e2e -q
```

## Next steps

- **Add more providers**: Go to Admin > Providers and add API keys
- **Configure model candidates**: Admin > Models — map logical models to provider models
- **Tune routing**: Admin > Settings — adjust routing weights, classifier, timeouts
- **Monitor**: Admin > Dashboard — watch request volume, latency, and errors
- See [docs/OPERATIONS.md](docs/OPERATIONS.md) for production deployment
