# API Reference

Complete reference for all Very Open Router API endpoints.

---

## Table of Contents

1. [Gateway API](#gateway-api)
2. [Admin API](#admin-api)
3. [Request/Response Formats](#requestresponse-formats)
4. [Authentication](#authentication)
5. [Error Handling](#error-handling)

---

## Gateway API

Public-facing API endpoints for LLM requests.

### Health Endpoints

#### GET /healthz

Basic health check endpoint.

**Request:**
```bash
curl http://localhost:8080/healthz
```

**Response:**
```json
{
  "status": "healthy"
}
```

**Status Codes:**
- `200 OK` - Service is healthy
- `503 Service Unavailable` - Service is unhealthy

---

#### GET /health/strategies

Detailed provider health information.

**Request:**
```bash
curl http://localhost:8080/health/strategies
```

**Response:**
```json
{
  "strategies": [
    {
      "provider": "openai",
      "status": "healthy",
      "last_check": "2026-02-22T10:30:00Z",
      "latency_ms": 250,
      "error_rate": 0.02
    },
    {
      "provider": "anthropic",
      "status": "healthy",
      "last_check": "2026-02-22T10:30:00Z",
      "latency_ms": 180,
      "error_rate": 0.01
    }
  ]
}
```

**Status Codes:**
- `200 OK` - Health info returned

---

### OpenAI-Compatible Endpoints

#### POST /v1/chat/completions

OpenAI-compatible chat completion endpoint.

**Request:**
```bash
curl -X POST http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "auto",
    "messages": [
      {"role": "system", "content": "You are a helpful assistant."},
      {"role": "user", "content": "Hello!"}
    ],
    "temperature": 0.7,
    "max_tokens": 100,
    "stream": false
  }'
```

**Request Body:**
```json
{
  "model": "auto|low|mid|high",      // Required: logical model
  "messages": [                       // Required: conversation history
    {
      "role": "system|user|assistant",
      "content": "string"
    }
  ],
  "temperature": 0.7,                 // Optional: 0.0-2.0, default 0.7
  "max_tokens": 100,                  // Optional: max response tokens
  "stream": false,                    // Optional: enable streaming
  "top_p": 1.0,                       // Optional: nucleus sampling
  "frequency_penalty": 0.0,           // Optional: -2.0 to 2.0
  "presence_penalty": 0.0,            // Optional: -2.0 to 2.0
  "stop": ["string"],                 // Optional: stop sequences
  "n": 1,                             // Optional: number of completions
  "user": "string"                    // Optional: user identifier
}
```

**Response (Non-Streaming):**
```json
{
  "id": "chatcmpl-123",
  "object": "chat.completion",
  "created": 1677652288,
  "model": "gpt-3.5-turbo",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": "Hello! How can I help you today?"
      },
      "finish_reason": "stop"
    }
  ],
  "usage": {
    "prompt_tokens": 20,
    "completion_tokens": 10,
    "total_tokens": 30
  }
}
```

**Response (Streaming):**
```
data: {"id":"chatcmpl-123","object":"chat.completion.chunk","created":1677652288,"model":"gpt-3.5-turbo","choices":[{"index":0,"delta":{"role":"assistant","content":"Hello"},"finish_reason":null}]}

data: {"id":"chatcmpl-123","object":"chat.completion.chunk","created":1677652288,"model":"gpt-3.5-turbo","choices":[{"index":0,"delta":{"content":"!"},"finish_reason":null}]}

data: {"id":"chatcmpl-123","object":"chat.completion.chunk","created":1677652288,"model":"gpt-3.5-turbo","choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}

data: [DONE]
```

**Status Codes:**
- `200 OK` - Request successful
- `400 Bad Request` - Invalid request format
- `503 Service Unavailable` - No healthy providers

---

### Anthropic-Compatible Endpoints

#### POST /v1/messages

Anthropic-compatible messages endpoint.

**Request:**
```bash
curl -X POST http://localhost:8080/v1/messages \
  -H "Content-Type: application/json" \
  -H "anthropic-version: 2023-06-01" \
  -d '{
    "model": "auto",
    "messages": [
      {"role": "user", "content": "Hello!"}
    ],
    "max_tokens": 100,
    "temperature": 0.7
  }'
```

**Request Headers:**
- `Content-Type: application/json` (required)
- `anthropic-version: 2023-06-01` (required)

**Request Body:**
```json
{
  "model": "auto|low|mid|high",      // Required: logical model
  "messages": [                       // Required: conversation history
    {
      "role": "user|assistant",
      "content": "string"
    }
  ],
  "max_tokens": 100,                  // Required: max response tokens
  "temperature": 0.7,                 // Optional: 0.0-1.0, default 0.7
  "top_p": 1.0,                       // Optional: nucleus sampling
  "top_k": 0,                         // Optional: top-k sampling
  "stream": false,                    // Optional: enable streaming
  "stop_sequences": ["string"],       // Optional: stop sequences
  "system": "string"                  // Optional: system prompt
}
```

**Response (Non-Streaming):**
```json
{
  "id": "msg_123",
  "type": "message",
  "role": "assistant",
  "content": [
    {
      "type": "text",
      "text": "Hello! How can I help you today?"
    }
  ],
  "model": "claude-3-sonnet-20240229",
  "stop_reason": "end_turn",
  "stop_sequence": null,
  "usage": {
    "input_tokens": 10,
    "output_tokens": 10
  }
}
```

**Response (Streaming):**
```
event: message_start
data: {"type":"message_start","message":{"id":"msg_123","type":"message","role":"assistant","content":[],"model":"claude-3-sonnet-20240229","stop_reason":null,"stop_sequence":null,"usage":{"input_tokens":10,"output_tokens":0}}}

event: content_block_start
data: {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}

event: content_block_delta
data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"Hello"}}

event: content_block_delta
data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"!"}}

event: content_block_stop
data: {"type":"content_block_stop","index":0}

event: message_delta
data: {"type":"message_delta","delta":{"stop_reason":"end_turn","stop_sequence":null},"usage":{"output_tokens":10}}

event: message_stop
data: {"type":"message_stop"}
```

**Status Codes:**
- `200 OK` - Request successful
- `400 Bad Request` - Invalid request format
- `503 Service Unavailable` - No healthy providers

---

## Admin API

Authentication-protected endpoints for administration.

### Authentication Endpoints

#### GET /admin/login

Display login page.

**Request:**
```bash
curl http://localhost:8080/admin/login
```

**Response:**
- HTML login page

**Status Codes:**
- `200 OK` - Page returned
- `302 Found` - Already authenticated, redirect to dashboard

---

#### POST /admin/login

Authenticate with admin token.

**Request:**
```bash
curl -X POST http://localhost:8080/admin/login \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "token=your-admin-token"
```

**Form Data:**
- `token` (required): Admin token from `ROUTER_ADMIN_TOKEN` env var

**Response:**
- `302 Found` - Redirect to `/admin` with session cookie
- `401 Unauthorized` - Invalid token

**Sets Cookie:**
```
Set-Cookie: session=<signed-token>; Path=/; HttpOnly; Max-Age=86400
```

---

#### POST /admin/logout

Logout and clear session.

**Request:**
```bash
curl -X POST http://localhost:8080/admin/logout \
  -H "Cookie: session=<your-session>"
```

**Response:**
- `302 Found` - Redirect to `/admin/login` with cleared cookie

---

### Metrics Endpoints

All metrics endpoints require authentication (session cookie).

#### GET /admin/api/metrics/summary

Summary metrics for time window.

**Request:**
```bash
curl http://localhost:8080/admin/api/metrics/summary?window=1h \
  -H "Cookie: session=<your-session>"
```

**Query Parameters:**
- `window` (required): `1h`, `24h`, or `7d`

**Response:**
```json
{
  "total_requests": 1234,
  "success_count": 1200,
  "error_count": 34,
  "success_rate": 97.2,
  "error_rate": 2.8,
  "avg_latency_ms": 450,
  "p50_latency_ms": 380,
  "p95_latency_ms": 850
}
```

**Status Codes:**
- `200 OK` - Metrics returned
- `401 Unauthorized` - Not authenticated
- `400 Bad Request` - Invalid window parameter

---

#### GET /admin/api/metrics/providers

Provider-level metrics.

**Request:**
```bash
curl http://localhost:8080/admin/api/metrics/providers?window=24h \
  -H "Cookie: session=<your-session>"
```

**Query Parameters:**
- `window` (required): `1h`, `24h`, or `7d`

**Response:**
```json
[
  {
    "provider_id": "openai",
    "display_name": "OpenAI",
    "status": "healthy",
    "request_count": 800,
    "error_count": 10,
    "error_rate": 1.25,
    "avg_latency_ms": 420,
    "last_check": "2026-02-22T10:30:00Z"
  },
  {
    "provider_id": "anthropic",
    "display_name": "Anthropic",
    "status": "healthy",
    "request_count": 434,
    "error_count": 5,
    "error_rate": 1.15,
    "avg_latency_ms": 380,
    "last_check": "2026-02-22T10:30:00Z"
  }
]
```

---

#### GET /admin/api/metrics/models

Model-level metrics.

**Request:**
```bash
curl http://localhost:8080/admin/api/metrics/models?window=24h \
  -H "Cookie: session=<your-session>"
```

**Response:**
```json
[
  {
    "logical_model": "auto",
    "request_count": 600,
    "success_rate": 98.5,
    "avg_latency_ms": 400
  },
  {
    "logical_model": "mid",
    "request_count": 400,
    "success_rate": 97.0,
    "avg_latency_ms": 420
  }
]
```

---

#### GET /admin/api/metrics/errors

Recent error logs.

**Request:**
```bash
curl http://localhost:8080/admin/api/metrics/errors?window=24h&limit=50 \
  -H "Cookie: session=<your-session>"
```

**Query Parameters:**
- `window` (required): `1h`, `24h`, or `7d`
- `limit` (optional): Max errors to return, default 50

**Response:**
```json
[
  {
    "timestamp": "2026-02-22T10:25:00Z",
    "provider_id": "openai",
    "logical_model": "mid",
    "model_used": "gpt-4",
    "error_type": "RateLimitError",
    "error_message": "Rate limit exceeded",
    "request_id": "req_123"
  }
]
```

---

### Provider Management

#### GET /admin/api/providers

List all providers.

**Request:**
```bash
curl http://localhost:8080/admin/api/providers \
  -H "Cookie: session=<your-session>"
```

**Response:**
```json
[
  {
    "provider_id": "openai",
    "provider_type": "openai",
    "display_name": "OpenAI",
    "enabled": true,
    "config": {
      "api_key_env": "OPENAI_API_KEY",
      "base_url": "https://api.openai.com/v1"
    }
  },
  {
    "provider_id": "anthropic",
    "provider_type": "anthropic",
    "display_name": "Anthropic",
    "enabled": true,
    "config": {
      "api_key_env": "ANTHROPIC_API_KEY"
    }
  }
]
```

---

#### POST /admin/api/providers

Create a new provider.

**Request:**
```bash
curl -X POST http://localhost:8080/admin/api/providers \
  -H "Cookie: session=<your-session>" \
  -H "Content-Type: application/json" \
  -d '{
    "provider_id": "openai-backup",
    "provider_type": "openai",
    "display_name": "OpenAI Backup",
    "enabled": true,
    "config": {
      "api_key_env": "OPENAI_BACKUP_API_KEY",
      "base_url": "https://api.openai.com/v1"
    }
  }'
```

**Request Body:**
```json
{
  "provider_id": "string",           // Required: unique ID
  "provider_type": "openai|anthropic|bedrock|ollama|internal",  // Required
  "display_name": "string",          // Required
  "enabled": true,                   // Optional: default true
  "config": {                        // Required: provider-specific config
    "api_key_env": "string",         // Environment variable name
    "base_url": "string",            // Optional: override base URL
    ...                              // Other provider-specific fields
  }
}
```

**Response:**
```json
{
  "provider_id": "openai-backup",
  "provider_type": "openai",
  "display_name": "OpenAI Backup",
  "enabled": true,
  "config": {...}
}
```

**Status Codes:**
- `201 Created` - Provider created
- `400 Bad Request` - Invalid data
- `409 Conflict` - Provider ID already exists

---

#### GET /admin/api/providers/{provider_id}

Get provider details.

**Request:**
```bash
curl http://localhost:8080/admin/api/providers/openai \
  -H "Cookie: session=<your-session>"
```

**Response:**
```json
{
  "provider_id": "openai",
  "provider_type": "openai",
  "display_name": "OpenAI",
  "enabled": true,
  "config": {
    "api_key_env": "OPENAI_API_KEY",
    "base_url": "https://api.openai.com/v1"
  }
}
```

**Status Codes:**
- `200 OK` - Provider returned
- `404 Not Found` - Provider doesn't exist

---

#### PUT /admin/api/providers/{provider_id}

Update provider.

**Request:**
```bash
curl -X PUT http://localhost:8080/admin/api/providers/openai \
  -H "Cookie: session=<your-session>" \
  -H "Content-Type: application/json" \
  -d '{
    "display_name": "OpenAI Primary",
    "enabled": true,
    "config": {
      "api_key_env": "OPENAI_API_KEY",
      "base_url": "https://api.openai.com/v1",
      "timeout": 30
    }
  }'
```

**Response:**
```json
{
  "provider_id": "openai",
  "provider_type": "openai",
  "display_name": "OpenAI Primary",
  "enabled": true,
  "config": {...}
}
```

**Status Codes:**
- `200 OK` - Provider updated
- `404 Not Found` - Provider doesn't exist
- `400 Bad Request` - Invalid data

---

#### DELETE /admin/api/providers/{provider_id}

Delete provider.

**Request:**
```bash
curl -X DELETE http://localhost:8080/admin/api/providers/openai-backup \
  -H "Cookie: session=<your-session>"
```

**Response:**
```json
{
  "message": "Provider deleted successfully"
}
```

**Status Codes:**
- `200 OK` - Provider deleted
- `404 Not Found` - Provider doesn't exist

---

#### POST /admin/api/providers/{provider_id}/toggle

Toggle provider enabled/disabled.

**Request:**
```bash
curl -X POST http://localhost:8080/admin/api/providers/openai/toggle \
  -H "Cookie: session=<your-session>"
```

**Response:**
```json
{
  "provider_id": "openai",
  "enabled": false
}
```

**Status Codes:**
- `200 OK` - Provider toggled
- `404 Not Found` - Provider doesn't exist

---

### Model Management

#### GET /admin/api/logical-models

List all logical models.

**Request:**
```bash
curl http://localhost:8080/admin/api/logical-models \
  -H "Cookie: session=<your-session>"
```

**Response:**
```json
[
  {
    "logical_model": "auto",
    "description": "Automatic model selection",
    "candidate_count": 10
  },
  {
    "logical_model": "low",
    "description": "Low-cost models",
    "candidate_count": 3
  }
]
```

---

#### GET /admin/api/candidates

List model candidates.

**Request:**
```bash
curl http://localhost:8080/admin/api/candidates?logical_model=auto \
  -H "Cookie: session=<your-session>"
```

**Query Parameters:**
- `logical_model` (optional): Filter by logical model

**Response:**
```json
[
  {
    "id": 1,
    "logical_model": "auto",
    "provider_id": "openai",
    "model_id": "gpt-3.5-turbo",
    "tier": "low",
    "cost_per_1k": 0.002,
    "supports_streaming": true,
    "supports_tools": true,
    "supports_vision": false
  },
  {
    "id": 2,
    "logical_model": "auto",
    "provider_id": "openai",
    "model_id": "gpt-4",
    "tier": "high",
    "cost_per_1k": 0.03,
    "supports_streaming": true,
    "supports_tools": true,
    "supports_vision": false
  }
]
```

---

#### POST /admin/api/candidates

Create model candidate.

**Request:**
```bash
curl -X POST http://localhost:8080/admin/api/candidates \
  -H "Cookie: session=<your-session>" \
  -H "Content-Type: application/json" \
  -d '{
    "logical_model": "auto",
    "provider_id": "openai",
    "model_id": "gpt-4-turbo",
    "tier": "mid",
    "cost_per_1k": 0.01,
    "supports_streaming": true,
    "supports_tools": true,
    "supports_vision": true
  }'
```

**Request Body:**
```json
{
  "logical_model": "auto|low|mid|high",  // Required
  "provider_id": "string",               // Required
  "model_id": "string",                  // Required: provider's model ID
  "tier": "low|mid|high",                // Required
  "cost_per_1k": 0.01,                   // Required: cost per 1k tokens
  "supports_streaming": true,            // Optional: default false
  "supports_tools": true,                // Optional: default false
  "supports_vision": false               // Optional: default false
}
```

**Response:**
```json
{
  "id": 10,
  "logical_model": "auto",
  "provider_id": "openai",
  "model_id": "gpt-4-turbo",
  "tier": "mid",
  "cost_per_1k": 0.01,
  "supports_streaming": true,
  "supports_tools": true,
  "supports_vision": true
}
```

**Status Codes:**
- `201 Created` - Candidate created
- `400 Bad Request` - Invalid data

---

#### PUT /admin/api/candidates/{id}

Update model candidate.

**Request:**
```bash
curl -X PUT http://localhost:8080/admin/api/candidates/10 \
  -H "Cookie: session=<your-session>" \
  -H "Content-Type: application/json" \
  -d '{
    "cost_per_1k": 0.008,
    "supports_vision": true
  }'
```

**Response:**
```json
{
  "id": 10,
  "logical_model": "auto",
  "provider_id": "openai",
  "model_id": "gpt-4-turbo",
  "tier": "mid",
  "cost_per_1k": 0.008,
  "supports_streaming": true,
  "supports_tools": true,
  "supports_vision": true
}
```

**Status Codes:**
- `200 OK` - Candidate updated
- `404 Not Found` - Candidate doesn't exist

---

#### DELETE /admin/api/candidates/{id}

Delete model candidate.

**Request:**
```bash
curl -X DELETE http://localhost:8080/admin/api/candidates/10 \
  -H "Cookie: session=<your-session>"
```

**Response:**
```json
{
  "message": "Candidate deleted successfully"
}
```

**Status Codes:**
- `200 OK` - Candidate deleted
- `404 Not Found` - Candidate doesn't exist

---

### Settings Management

#### GET /admin/api/settings

Get all settings.

**Request:**
```bash
curl http://localhost:8080/admin/api/settings \
  -H "Cookie: session=<your-session>"
```

**Response:**
```json
{
  "routing": {
    "cost_weight": 0.4,
    "latency_weight": 0.3,
    "error_rate_weight": 0.2,
    "health_weight": 0.1
  },
  "health_check": {
    "interval": 1.0,
    "timeout": 600
  },
  "classifier": {
    "enabled": true,
    "model": "llama3.2:3b",
    "timeout": 5000,
    "fallback_tier": "mid"
  }
}
```

---

#### PUT /admin/api/settings/{key}

Update a setting.

**Request:**
```bash
curl -X PUT http://localhost:8080/admin/api/settings/routing.cost_weight \
  -H "Cookie: session=<your-session>" \
  -H "Content-Type: application/json" \
  -d '{"value": 0.5}'
```

**Request Body:**
```json
{
  "value": <any-type>  // Type depends on setting
}
```

**Response:**
```json
{
  "key": "routing.cost_weight",
  "value": 0.5,
  "updated_at": "2026-02-22T10:30:00Z"
}
```

**Status Codes:**
- `200 OK` - Setting updated
- `400 Bad Request` - Invalid value
- `404 Not Found` - Setting doesn't exist

---

### Health & Logs

#### GET /admin/api/health/latest

Latest health check results.

**Request:**
```bash
curl http://localhost:8080/admin/api/health/latest \
  -H "Cookie: session=<your-session>"
```

**Response:**
```json
[
  {
    "provider_id": "openai",
    "status": "healthy",
    "checked_at": "2026-02-22T10:30:00Z",
    "latency_ms": 250,
    "error": null
  },
  {
    "provider_id": "anthropic",
    "status": "healthy",
    "checked_at": "2026-02-22T10:30:00Z",
    "latency_ms": 180,
    "error": null
  }
]
```

---

#### GET /admin/api/requests

Request logs with filtering.

**Request:**
```bash
curl "http://localhost:8080/admin/api/requests?limit=100&status=error&provider_id=openai" \
  -H "Cookie: session=<your-session>"
```

**Query Parameters:**
- `limit` (optional): Max records, default 100
- `status` (optional): Filter by status (success/error)
- `provider_id` (optional): Filter by provider
- `logical_model` (optional): Filter by logical model
- `tier` (optional): Filter by tier

**Response:**
```json
[
  {
    "request_id": "req_123",
    "started_at": "2026-02-22T10:25:00Z",
    "ended_at": "2026-02-22T10:25:01Z",
    "latency_ms": 450,
    "logical_model": "auto",
    "provider_id": "openai",
    "model_used": "gpt-3.5-turbo",
    "tier": "low",
    "status": "success",
    "error": null,
    "prompt_tokens": 20,
    "completion_tokens": 50,
    "total_tokens": 70
  }
]
```

---

## Request/Response Formats

### Common Request Headers

**Gateway API:**
- `Content-Type: application/json` (required)
- `anthropic-version: 2023-06-01` (required for Anthropic endpoints)

**Admin API:**
- `Content-Type: application/json` (required for POST/PUT)
- `Cookie: session=<token>` (required for authentication)

### Common Response Headers

- `Content-Type: application/json`
- `X-Request-ID: <uuid>` (for tracing)

### Logical Models

Valid logical model names:
- `auto` - Automatic selection based on request
- `low` - Low-cost models (e.g., gpt-3.5-turbo, claude-haiku)
- `mid` - Mid-tier models (e.g., gpt-4, claude-sonnet)
- `high` - High-performance models (e.g., o1, claude-opus)

### Provider Types

Supported provider types:
- `openai` - OpenAI API
- `anthropic` - Anthropic API
- `bedrock` - AWS Bedrock
- `ollama` - Ollama (local)
- `internal` - Custom internal provider

### Tiers

Model tier classifications:
- `low` - Low cost, fast, good for simple tasks
- `mid` - Balanced cost/performance
- `high` - High performance, higher cost

---

## Authentication

### Admin Token Authentication

Admin endpoints require authentication via session cookie.

**Login flow:**
1. Navigate to `/admin/login`
2. Enter `ROUTER_ADMIN_TOKEN` value
3. Receive session cookie (valid 24 hours)
4. Include cookie in subsequent requests

**Session cookie:**
```
Cookie: session=<signed-token>
```

**Cookie properties:**
- `Path=/` - Valid for all paths
- `HttpOnly` - Not accessible to JavaScript
- `Secure` - Only sent over HTTPS (in production)
- `SameSite=Lax` - CSRF protection
- `Max-Age=86400` - 24 hours

### Session Expiration

Sessions expire after:
- 24 hours from login
- Server restart (in-memory sessions)
- Manual logout

When expired, redirect to `/admin/login`.

---

## Error Handling

### Error Response Format

```json
{
  "error": {
    "type": "ErrorType",
    "message": "Human-readable error message",
    "details": {
      // Optional additional context
    }
  }
}
```

### Common Error Types

**Gateway API:**
- `ValidationError` - Invalid request format
- `NoHealthyProvidersError` - All providers unavailable
- `ProviderError` - Upstream provider error
- `TimeoutError` - Request timeout
- `RateLimitError` - Rate limit exceeded

**Admin API:**
- `AuthenticationError` - Invalid or expired session
- `ValidationError` - Invalid request data
- `NotFoundError` - Resource doesn't exist
- `ConflictError` - Resource already exists
- `DatabaseError` - Database operation failed

### HTTP Status Codes

- `200 OK` - Request successful
- `201 Created` - Resource created
- `400 Bad Request` - Invalid request
- `401 Unauthorized` - Authentication required/invalid
- `403 Forbidden` - Insufficient permissions
- `404 Not Found` - Resource not found
- `409 Conflict` - Resource conflict (duplicate ID)
- `500 Internal Server Error` - Server error
- `503 Service Unavailable` - Service unavailable (no healthy providers)

### Error Examples

**Invalid request:**
```json
{
  "error": {
    "type": "ValidationError",
    "message": "Missing required field: messages"
  }
}
```

**No healthy providers:**
```json
{
  "error": {
    "type": "NoHealthyProvidersError",
    "message": "No healthy providers available for tier 'mid'",
    "details": {
      "tier": "mid",
      "providers_checked": ["openai", "anthropic"],
      "all_unhealthy": true
    }
  }
}
```

**Authentication error:**
```json
{
  "error": {
    "type": "AuthenticationError",
    "message": "Invalid or expired session"
  }
}
```

---

## Rate Limiting

Currently, Very Open Router does not implement its own rate limiting. Rate limits are imposed by upstream providers.

**Provider rate limits:**
- **OpenAI**: Varies by plan (see OpenAI docs)
- **Anthropic**: Varies by plan (see Anthropic docs)
- **Bedrock**: AWS account limits
- **Ollama**: No rate limits (local)

**Best practices:**
- Monitor error rates in dashboard
- Implement client-side rate limiting
- Use multiple providers for failover
- Handle 429 responses with exponential backoff

---

## Versioning

### API Versions

Gateway API follows provider version schemes:
- OpenAI endpoints: `/v1/*` (OpenAI v1 API)
- Anthropic endpoints: `/v1/*` with `anthropic-version` header

Admin API:
- Current version: v0.2.1
- No versioning in URLs (yet)
- Breaking changes will increment major version

### Compatibility

- Gateway API maintains backward compatibility with OpenAI/Anthropic APIs
- Admin API may change between minor versions
- Breaking changes will be announced in release notes

---

## Additional Resources

- [Getting Started](../GETTING_STARTED.md) - Setup and quick start
- [Admin Console Guide](admin/CONSOLE_GUIDE.md) - Using the admin interface
- [Operations Guide](OPERATIONS.md) - Production deployment
- [Troubleshooting](TROUBLESHOOTING.md) - Common issues
- [Knowledge Base](../KNOWLEDGE_BASE.md) - Complete reference
