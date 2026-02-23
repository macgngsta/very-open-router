# Provider Configuration Bug Fix

## The Problem You Found

**Symptom**: In dev mode, OpenAI and Bedrock settings from `.env` file were not being loaded when making requests through providers configured in the admin UI.

**Root Cause**: The `create_adapter()` function was **hardcoded** to use global `settings` object instead of reading from provider configuration in the database.

## The Architecture Bug

### How It Should Work

```
1. Admin creates provider via UI:
   provider_id: "my-openai"
   provider_type: "openai"
   api_key_env: "OPENAI_API_KEY"  ← Environment variable NAME
   base_url: "https://api.openai.com/v1"

2. When routing a request:
   - Load provider config from database
   - Read API key from os.getenv("OPENAI_API_KEY")
   - Create adapter with that API key
```

### How It Actually Worked (Bug)

```
1. Admin creates provider via UI:
   provider_id: "my-openai"
   api_key_env: "OPENAI_API_KEY"  ← IGNORED!

2. When routing a request:
   - ❌ Ignore provider config
   - ❌ Hardcode: use settings.openai_api_key
   - ❌ If .env has different key name, it won't work
```

## The Buggy Code

**File**: `app/routing/router.py` (before fix)

```python
def create_adapter(provider_id: str, model_id: str) -> ProviderAdapter:
    if provider_id == "openai":
        return OpenAIAdapter(
            provider_id=provider_id,
            model_id=model_id,
            api_key=settings.openai_api_key,    # ❌ Hardcoded!
            base_url=settings.openai_base_url   # ❌ Hardcoded!
        )
```

This meant:
- The providers table `api_key_env` field was useless
- You couldn't have multiple OpenAI providers with different API keys
- Provider-specific base URLs from admin UI were ignored
- Environment variables had to match exact names (`OPENAI_API_KEY`, not `OPENAI_API_KEY_PROD`)

## The Fix

### What Changed

**File**: `app/routing/router.py`

1. **Added provider_config parameter** to `create_adapter()`:
   ```python
   def create_adapter(
       provider_id: str,
       model_id: str,
       provider_config: Optional[Dict[str, Any]] = None  # ✅ NEW
   ) -> ProviderAdapter:
   ```

2. **Load config from database**:
   ```python
   if provider_config is None:
       config = get_config_manager().get_snapshot()
       provider_obj = config.get_provider(provider_id)
       if provider_obj:
           provider_config = provider_obj.model_dump()
   ```

3. **Read API keys from environment variables**:
   ```python
   def get_api_key(api_key_env: Optional[str], fallback_key: Optional[str] = None):
       """Get API key from environment variable name."""
       if api_key_env:
           key = os.getenv(api_key_env)  # ✅ Uses provider's api_key_env
           if key:
               return key
       return fallback_key  # ✅ Falls back to global settings
   ```

4. **Use provider-specific config**:
   ```python
   if provider_type == "openai":
       api_key = get_api_key(
           provider_config.get('api_key_env'),  # ✅ From provider config
           settings.openai_api_key              # ✅ Fallback to global
       )
       base_url = provider_config.get('base_url') or settings.openai_base_url
   ```

5. **Updated call sites** to pass provider config:
   ```python
   # Get provider config from snapshot
   provider_config_obj = config.get_provider(best_provider) if config else None
   provider_config_dict = provider_config_obj.model_dump() if provider_config_obj else None

   # Pass to adapter
   adapter = create_adapter(best_provider, best_model, provider_config_dict)
   ```

## What This Enables

### ✅ Multiple Providers of Same Type
```bash
# .env
OPENAI_API_KEY_PROD=sk-prod-key
OPENAI_API_KEY_DEV=sk-dev-key
```

```python
# Admin UI - Create two OpenAI providers
Provider 1:
  provider_id: "openai-prod"
  api_key_env: "OPENAI_API_KEY_PROD"  ✅ Uses prod key

Provider 2:
  provider_id: "openai-dev"
  api_key_env: "OPENAI_API_KEY_DEV"   ✅ Uses dev key
```

### ✅ Provider-Specific URLs
```python
# Admin UI
Provider:
  provider_id: "openai-azure"
  api_key_env: "AZURE_OPENAI_KEY"
  base_url: "https://my-resource.openai.azure.com"  ✅ Custom URL
```

### ✅ Dynamic Environment Variable Names
```bash
# .env
MY_CUSTOM_OPENAI_KEY=sk-...
```

```python
# Admin UI
Provider:
  api_key_env: "MY_CUSTOM_OPENAI_KEY"  ✅ Any env var name
```

### ✅ Bedrock with Multiple AWS Accounts
```bash
# .env
AWS_ACCESS_KEY_ID_PROD=AKIA...
AWS_SECRET_ACCESS_KEY_PROD=...

AWS_ACCESS_KEY_ID_DEV=AKIA...
AWS_SECRET_ACCESS_KEY_DEV=...
```

```python
# Admin UI - Multiple Bedrock providers
Provider 1:
  provider_id: "bedrock-prod"
  api_key_env: "AWS_ACCESS_KEY_ID_PROD"  ✅ Prod account

Provider 2:
  provider_id: "bedrock-dev"
  api_key_env: "AWS_ACCESS_KEY_ID_DEV"   ✅ Dev account
```

## Backwards Compatibility

The fix is **backwards compatible**:

✅ **Old behavior still works**:
- If `api_key_env` is not set in provider config, falls back to global settings
- Existing providers without `api_key_env` will use `settings.openai_api_key`

✅ **Gradual migration**:
- Can add `api_key_env` to providers as needed
- Don't have to update all providers at once

✅ **Fallback chain**:
```
1. Try provider's api_key_env → os.getenv(api_key_env)
2. If not set, try global settings.openai_api_key
3. If not set, adapter will fail (as it should)
```

## Testing the Fix

### Before Fix (Bug)
```bash
# .env
OPENAI_API_KEY=sk-dev-key
```

```python
# Admin UI - Create provider
provider_id: "my-openai"
api_key_env: "MY_CUSTOM_KEY"  # ❌ IGNORED!

# Request fails: Can't find OPENAI_API_KEY
```

### After Fix (Working)
```bash
# .env
MY_CUSTOM_KEY=sk-custom-key
```

```python
# Admin UI - Create provider
provider_id: "my-openai"
api_key_env: "MY_CUSTOM_KEY"  # ✅ USED!

# Request works: Uses os.getenv("MY_CUSTOM_KEY")
```

## Migration Guide

### For Existing Deployments

If you have providers already configured, you may want to update them:

1. **Check current config** via Admin UI → Providers
2. **Update api_key_env** if needed:
   - Default OpenAI: `OPENAI_API_KEY`
   - Default Anthropic: `ANTHROPIC_API_KEY`
   - Default Bedrock: `AWS_ACCESS_KEY_ID`

3. **Verify environment variables** are set:
   ```bash
   echo $OPENAI_API_KEY
   echo $ANTHROPIC_API_KEY
   echo $AWS_ACCESS_KEY_ID
   ```

### For New Providers

When creating providers via Admin UI:

```python
# OpenAI
provider_type: "openai"
api_key_env: "OPENAI_API_KEY"  # or your custom env var
base_url: "https://api.openai.com/v1"  # or custom

# Anthropic
provider_type: "anthropic"
api_key_env: "ANTHROPIC_API_KEY"
base_url: "https://api.anthropic.com"

# Bedrock
provider_type: "bedrock"
api_key_env: "AWS_ACCESS_KEY_ID"
region: "us-east-1"

# Ollama (no API key needed)
provider_type: "ollama"
base_url: "http://localhost:11434"
```

## Files Modified

1. **`app/routing/router.py`**:
   - Updated `create_adapter()` function
   - Added provider_config parameter
   - Added `get_api_key()` helper function
   - Uses provider config from database
   - Falls back to global settings
   - Updated 2 call sites to pass provider config

## Summary

**Before**: Provider configuration in database was ignored; hardcoded to use global settings.
**After**: Provider configuration from database is used; falls back to global settings.

This fix makes the system **actually use** the provider configuration you set up in the Admin UI, especially the `api_key_env` field and custom base URLs. 🎉
