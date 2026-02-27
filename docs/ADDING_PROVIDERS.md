# Example: Adding a New Provider

This document shows a complete example of adding a new provider (Cohere) to Very Open Router using the plugin architecture.

## The Complete Provider File

This is the **ONLY** file you need to create. Everything else happens automatically.

**File**: `app/providers/cohere.py`

```python
"""Cohere provider adapter."""
import httpx
import json
from typing import AsyncGenerator

from app.providers.base import ProviderAdapter
from app.providers.registry import register_provider, ProviderConfigSchema, ConfigField
from app.models.canonical import (
    CanonicalRequest, CanonicalResponse, CanonicalStreamChunk,
    CanonicalUsage
)


@register_provider("cohere")  # ← This decorator automatically registers the provider
class CohereAdapter(ProviderAdapter):
    """Adapter for Cohere Command models."""

    def __init__(self, provider_id: str, model_id: str, api_key: str, base_url: str):
        """Initialize Cohere adapter.

        Args:
            provider_id: Unique provider instance ID
            model_id: Model to use (e.g., "command-r-plus")
            api_key: Cohere API key
            base_url: API base URL
        """
        super().__init__(provider_id, model_id)
        self.api_key = api_key
        self.base_url = base_url.rstrip('/')

    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
        """Return configuration schema for Cohere provider.

        This schema is used to:
        - Auto-generate admin UI forms
        - Validate configuration
        - Build environment variable mappings
        - Document provider capabilities
        """
        return ProviderConfigSchema(
            provider_type="cohere",
            display_name="Cohere",
            description="Cohere Command and Command R models",
            auth_method="bearer",
            supports_streaming=True,
            supports_tools=True,  # Cohere supports tool use
            supports_vision=False,  # Command models don't support vision yet
            config_fields=[
                ConfigField(
                    name="api_key",
                    type="password",
                    label="API Key",
                    description="Your Cohere API key from the dashboard",
                    required=True,
                    placeholder="Enter your Cohere API key",
                    env_var_name="COHERE_API_KEY",
                    sensitive=True  # Will be masked in logs
                ),
                ConfigField(
                    name="base_url",
                    type="url",
                    label="API Base URL",
                    description="Cohere API endpoint (use default unless using proxy)",
                    required=False,
                    default="https://api.cohere.ai/v1",
                    env_var_name="COHERE_BASE_URL"
                )
            ]
        )

    async def execute(self, request: CanonicalRequest) -> CanonicalResponse:
        """Execute non-streaming request.

        Args:
            request: Normalized canonical request

        Returns:
            Canonical response with completion
        """
        # Convert canonical request to Cohere format
        cohere_request = self._canonical_to_cohere(request)

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{self.base_url}/chat",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                    "X-Client-Name": "very-open-router"
                },
                json=cohere_request
            )

            if response.status_code != 200:
                error_msg = f"Cohere API error: {response.status_code} - {response.text}"
                return CanonicalResponse(
                    request_id=request.request_id,
                    content="",
                    model=self.model_id,
                    provider_id=self.provider_id,
                    tier="unknown",
                    error=error_msg
                )

            data = response.json()

            # Extract response content
            content = data.get("text", "")

            # Extract usage information
            usage = None
            if data.get("meta") and data["meta"].get("tokens"):
                tokens = data["meta"]["tokens"]
                usage = CanonicalUsage(
                    prompt_tokens=tokens.get("input_tokens", 0),
                    completion_tokens=tokens.get("output_tokens", 0),
                    total_tokens=tokens.get("input_tokens", 0) + tokens.get("output_tokens", 0)
                )

            return CanonicalResponse(
                request_id=request.request_id,
                content=content,
                model=self.model_id,
                provider_id=self.provider_id,
                tier="unknown",
                finish_reason=data.get("finish_reason"),
                usage=usage
            )

    async def execute_stream(
        self, request: CanonicalRequest
    ) -> AsyncGenerator[CanonicalStreamChunk, None]:
        """Execute streaming request.

        Args:
            request: Normalized canonical request

        Yields:
            Stream chunks as they arrive
        """
        cohere_request = self._canonical_to_cohere(request)
        cohere_request["stream"] = True

        async with httpx.AsyncClient(timeout=60.0) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/chat",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                    "X-Client-Name": "very-open-router"
                },
                json=cohere_request
            ) as response:
                if response.status_code != 200:
                    error_text = await response.aread()
                    raise Exception(f"Cohere API error: {response.status_code} - {error_text.decode()}")

                async for line in response.aiter_lines():
                    if not line.strip():
                        continue

                    try:
                        # Cohere uses JSON lines for streaming
                        chunk_data = json.loads(line)

                        # Extract text delta
                        if chunk_data.get("event_type") == "text-generation":
                            delta = chunk_data.get("text", "")

                            if delta:
                                yield CanonicalStreamChunk(
                                    request_id=request.request_id,
                                    delta=delta,
                                    finish_reason=None
                                )

                        # Handle stream end
                        elif chunk_data.get("event_type") == "stream-end":
                            yield CanonicalStreamChunk(
                                request_id=request.request_id,
                                delta="",
                                finish_reason=chunk_data.get("finish_reason")
                            )

                    except json.JSONDecodeError:
                        continue

    def _canonical_to_cohere(self, request: CanonicalRequest) -> dict:
        """Convert canonical request to Cohere format.

        Args:
            request: Canonical request

        Returns:
            Cohere API request dict
        """
        # Build message history
        chat_history = []
        message = ""

        for msg in request.messages:
            if msg.role == "user":
                message = msg.content
            elif msg.role == "assistant":
                chat_history.append({
                    "role": "CHATBOT",
                    "message": msg.content
                })
            elif msg.role == "system":
                # Cohere uses preamble for system messages
                chat_history.append({
                    "role": "SYSTEM",
                    "message": msg.content
                })

        cohere_request = {
            "model": self.model_id,
            "message": message,
            "chat_history": chat_history if chat_history else None,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }

        # Add preamble if system message provided
        if request.system:
            cohere_request["preamble"] = request.system

        return cohere_request
```

## What Happens Automatically

### On Server Startup

1. **Discovery** (in `app/main.py` lifespan):
   ```python
   discover_and_load_providers()  # Finds and imports cohere.py
   ```

2. **Registration** (via decorator):
   ```python
   @register_provider("cohere")  # Adds to global registry
   ```

3. **Database Creation** (in `app/main.py` lifespan):
   ```python
   auto_initialize_providers()  # Creates "cohere" record in DB
   ```

   SQL executed:
   ```sql
   INSERT INTO providers (
       provider_id, provider_type, display_name, enabled, metadata
   ) VALUES (
       'cohere', 'cohere', 'Cohere', 0, '{"auto_initialized": true}'
   )
   ```

### In Admin UI

1. **Provider Dropdown** automatically includes "Cohere"
2. **Configuration Form** automatically generated with:
   - Password field for API key
   - URL field for base URL
   - Environment variable hints
   - Validation rules

3. **Test Connection** button automatically works

### When Creating Adapter

1. **Router calls**:
   ```python
   adapter = create_adapter("cohere", "command-r-plus", config)
   ```

2. **Factory executes**:
   ```python
   # 1. Lookup provider class
   CohereAdapter = get_provider_class("cohere")

   # 2. Get schema
   schema = CohereAdapter.get_config_schema()

   # 3. Build kwargs from schema
   kwargs = {
       "api_key": config.get("api_key") or os.getenv("COHERE_API_KEY"),
       "base_url": config.get("base_url") or "https://api.cohere.ai/v1"
   }

   # 4. Instantiate
   return CohereAdapter("cohere", "command-r-plus", **kwargs)
   ```

## Environment Configuration (Optional)

You can optionally set environment variables for defaults:

```bash
# .env
COHERE_API_KEY=your-key-here
COHERE_BASE_URL=https://api.cohere.ai/v1
COHERE_ENABLED=true
```

## Enable in Admin Console

1. Navigate to: `http://localhost:8000/admin/providers`
2. Find "Cohere" in the list (status: disabled)
3. Click "Edit"
4. Fill in:
   - API Key: `your-cohere-key`
   - Base URL: (leave default or customize)
5. Optional: Click "Test Connection" to verify
6. Enable the provider
7. Save

## Add Model Candidates

1. Navigate to: `http://localhost:8000/admin/models`
2. Create or edit a logical model (e.g., "smart")
3. Add candidate:
   - Provider: `cohere`
   - Model: `command-r-plus`
   - Tier: `smart`
   - Priority: `100`
4. Save

## Test the Provider

```bash
curl http://localhost:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "smart",
    "messages": [{"role": "user", "content": "Hello!"}]
  }'
```

The router will now consider Cohere when routing requests!

## That's It!

**Total files created**: 1 (`app/providers/cohere.py`)
**Total files modified**: 0
**Lines of code**: ~200 (the provider adapter itself)

Everything else is handled automatically by the plugin architecture:
- ✅ Auto-discovery on startup
- ✅ Registry population
- ✅ Database record creation
- ✅ Admin UI form generation
- ✅ Factory-based instantiation
- ✅ Configuration validation
- ✅ Test connection support

## Comparison: Before vs After

### Before (Old System)

To add Cohere, you would need to modify:

1. ❌ `app/routing/router.py` - Add elif case in create_adapter() (~20 lines)
2. ❌ `app/config/settings.py` - Add COHERE_API_KEY, COHERE_BASE_URL, etc.
3. ❌ `scripts/setup_providers.py` - Add Cohere initialization
4. ❌ `app/admin/templates/provider_fields/cohere.html` - Create form template
5. ❌ `app/admin/templates/provider_form.html` - Add Cohere to if/elif chain
6. ❌ `app/providers/cohere.py` - Create adapter (same as now)

**Total**: 6 files modified/created
**Risk**: Easy to miss a step, inconsistent patterns

### After (Plugin Architecture)

1. ✅ `app/providers/cohere.py` - Create adapter with decorator and schema

**Total**: 1 file created
**Risk**: Minimal - everything else is automatic

## Benefits Demonstrated

- **Low Friction**: Just write the provider adapter
- **Self-Documenting**: Schema serves as documentation
- **Type-Safe**: Pydantic validation ensures correctness
- **User-Friendly**: Admin UI forms auto-generated
- **Maintainable**: No scattered changes across codebase
- **Testable**: Built-in test_connection() method
- **Discoverable**: Automatically appears in admin UI
