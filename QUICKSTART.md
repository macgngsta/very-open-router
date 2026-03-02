# Quick Start

Get Very Open Router running in under 5 minutes.

## What is this?

Very Open Router is a self-hosted LLM gateway. It sits between your app and LLM providers (OpenAI, Anthropic, Gemini, Bedrock, Ollama, Groq, Together, and more), giving you:

- **Unified API** — use the OpenAI or Anthropic SDK, route to any provider
- **Response caching** — identical requests served instantly from cache
- **Failover** — automatic retry across providers when one fails
- **Smart routing** — picks the best provider based on cost, latency, and error rates
- **Admin dashboard** — monitor requests, health, and configure everything in a web UI
- **Data privacy** — everything runs on your infrastructure, nothing leaves your network

## Prerequisites

- [mise](https://mise.jdx.dev/) (manages Python + uv automatically)

Or manually:

- Python 3.11+
- [uv](https://docs.astral.sh/uv/)

## 1. Setup

**One command** (installs deps, generates secure `.env`, starts server):

```bash
git clone https://github.com/macgngsta/very-open-router.git
cd very-open-router
./start.sh
```

Or manually:

```bash
mise install        # installs Python 3.12 + uv (skip if already installed)
make setup          # installs deps + creates .env
```

## 2. Configure

Edit `.env` and add at least one provider API key:

```bash
# Add your keys
OPENAI_API_KEY=sk-...

# Disable providers you don't have keys for
ANTHROPIC_ENABLED=false
BEDROCK_ENABLED=false
GEMINI_ENABLED=false
```

## 3. Run

```bash
make dev
```

Verify it's up:

```bash
curl http://localhost:6001/healthz
# {"status": "ok"}
```

## 4. Make a request

Use the standard OpenAI SDK — just point it at the router:

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://localhost:6001/v1",
    api_key="your-api-key"
)

response = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Explain quantum computing in one sentence"}]
)
print(response.choices[0].message.content)
```

Or with curl:

```bash
curl http://localhost:6001/v1/chat/completions \
  -H "Authorization: Bearer your-api-key" \
  -H "Content-Type: application/json" \
  -d '{"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "Say hello"}]}'
```

### Streaming

```python
for chunk in client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Write a haiku"}],
    stream=True
):
    if chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="")
```

### Anthropic format

```python
import anthropic

client = anthropic.Anthropic(
    base_url="http://localhost:6001",
    api_key="your-api-key"
)

response = client.messages.create(
    model="claude-sonnet-4-20250514",
    max_tokens=1024,
    messages=[{"role": "user", "content": "Explain recursion"}]
)
print(response.content[0].text)
```

## 5. Admin dashboard

Open **http://localhost:6001/admin** and log in with the `ROUTER_ADMIN_TOKEN` from your `.env`.

From here you can:

- View request volume, latency, and error rates
- See provider health status in real time
- Add/remove providers and configure API keys
- Switch routing modes (passthrough, failover, smart)
- View and clear the response cache

## 6. Response caching

Repeated identical requests are served from an in-memory cache (default 5-minute TTL). This is especially useful during development when you're iterating on prompts.

Check cache status in response headers:

```
X-Router-Cache: hit
X-Router-Cache-Age-Ms: 1250
```

Bypass the cache for a specific request:

```bash
curl ... -H "X-Router-No-Cache: true"
```

## How routing works

| You send `model=` | What happens |
|---|---|
| `gpt-4o-mini` | Passthrough to the provider that has this model |
| `low` | Routes to a small/cheap model |
| `mid` | Routes to a mid-tier model |
| `high` | Routes to a premium model |
| `auto` | Classifier picks the tier based on request complexity |

| Routing mode | Behavior |
|---|---|
| **passthrough** (default) | Routes directly to the configured provider |
| **failover** | Tries providers in priority order, retries on 429/5xx |
| **smart** | Classifies complexity, scores candidates by cost/latency/errors |

## Running tests

```bash
make test              # all tests (490+, no API keys needed)
make test-parallel     # parallel execution (~2x faster)
```

## Next steps

- **Add providers**: Admin > Providers — add API keys for more providers
- **Configure routing**: Admin > Routing — switch to failover or smart mode
- **Run in production**: See the [README](README.md#production-deployment) for Docker and nginx setup
- **View the roadmap**: [ROADMAP.md](ROADMAP.md)
