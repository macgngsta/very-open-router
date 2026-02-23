# Phase 8: Exact Code Changes

## File 1: app/main.py

### Added Imports (Lines 8-9, 16)
```python
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
# ... (line 16)
from app.config_manager import ConfigManager
```

### Global Instances (Lines 25-30)
```python
# Global instances
config_manager = ConfigManager(db_path=settings.database_path)

# Background task handles
health_task = None
config_watch_task = None
```

### Modified Lifespan Function (Lines 72-82, 97-103)

**Startup additions:**
```python
# Load configuration
await config_manager.load_config()
logger.info("Configuration loaded")

# Start background tasks
global health_task, config_watch_task
health_task = asyncio.create_task(health_loop())
logger.info("Health check loop started")

config_watch_task = asyncio.create_task(config_manager.start_watch_loop())
logger.info("Configuration watch loop started")
```

**Shutdown additions:**
```python
if config_watch_task:
    config_manager.stop_watch()
    config_watch_task.cancel()
    try:
        await config_watch_task
    except asyncio.CancelledError:
        pass
```

### Admin Routes Registration (Lines 120-135)
```python
# Register admin routes if token is configured
if settings.router_admin_token:
    from app.admin.api_routes import router as admin_api_router
    from app.admin.web_routes import router as admin_web_router

    app.include_router(admin_api_router, prefix="/admin/api", tags=["Admin API"])
    app.include_router(admin_web_router, prefix="/admin", tags=["Admin Web"])
    logger.info("Admin console enabled at /admin")

    # Mount static files for admin console
    import os
    static_dir = os.path.join(os.path.dirname(__file__), "admin", "static")
    if os.path.exists(static_dir):
        app.mount("/admin/static", StaticFiles(directory=static_dir), name="admin_static")
else:
    logger.warning("Admin console disabled: ROUTER_ADMIN_TOKEN not set")
```

## File 2: app/routing/router.py

### Added Helper Function (After imports, around line 23)
```python
def get_config_manager():
    """Get the global config manager instance.

    This function imports the config_manager from app.main to avoid
    circular import issues.
    """
    from app.main import config_manager
    return config_manager
```

### Modified route_request Function (Lines ~103-135)

**Replace the beginning of route_request:**
```python
async def route_request(
    request: CanonicalRequest
) -> Tuple[ProviderAdapter, str, str]:
    """
    Route a request to the optimal provider.

    Returns:
        Tuple of (adapter, provider_id, tier)
    """
    # Get current config snapshot
    try:
        config = get_config_manager().get_snapshot()
    except RuntimeError:
        # Fallback to hardcoded MODEL_REGISTRY if config not loaded yet
        logger.warning("Config not loaded, using hardcoded MODEL_REGISTRY")
        config = None
        model_registry = MODEL_REGISTRY
    else:
        # Build model_registry from config in the old format for compatibility
        # Format: {provider_id: {model_id: {tier, cost_per_1k_tokens}}}
        model_registry = {}
        for logical_model, providers in config.model_registry.items():
            for provider_id, model_config in providers.items():
                if provider_id not in model_registry:
                    model_registry[provider_id] = {}
                model_registry[provider_id][model_config.provider_model_id] = {
                    "tier": model_config.tier,
                    "cost_per_1k_tokens": model_config.cost_per_1k_prompt_tokens or 0.0
                }

    # Check for forced provider override
    if request.forced_provider:
        logger.info(f"Using forced provider: {request.forced_provider}")
        # Pick first model from that provider (simplified for v0)
        models = model_registry.get(request.forced_provider, {})
        # ... rest remains the same
```

**Key changes:**
1. Try to get config snapshot
2. On RuntimeError (config not loaded), use hardcoded MODEL_REGISTRY
3. On success, build model_registry from config
4. Replace all `MODEL_REGISTRY` references with `model_registry` variable

## File 3: app/db.py

### Added Seed Data Initialization (Lines 187-189)
```python
        await db.commit()

    # Initialize seed data if tables are empty
    from app.admin.seed import init_seed_data
    await init_seed_data()
```

**Location:** At the very end of the `init_db()` function, after all table creation and indexes.

## File 4: app/admin/web_routes.py

### Added Custom Filters (After templates configuration, around line 55)

```python
# Configure Jinja2 templates
templates_dir = Path(__file__).parent / "templates"
templates = Jinja2Templates(directory=str(templates_dir))


# ============================================================================
# Custom Jinja2 Filters
# ============================================================================

def format_timestamp(timestamp_ms):
    """Format Unix timestamp (milliseconds) to human-readable date/time."""
    if not timestamp_ms:
        return "N/A"
    from datetime import datetime
    try:
        dt = datetime.fromtimestamp(timestamp_ms / 1000)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, OSError):
        return "Invalid"


def format_number(num):
    """Format large numbers with thousands separators."""
    if num is None:
        return "0"
    try:
        return f"{int(num):,}"
    except (ValueError, TypeError):
        return str(num)


# Register custom filters
templates.env.filters["format_timestamp"] = format_timestamp
templates.env.filters["format_number"] = format_number


# ============================================================================
# Authentication Helper
# ============================================================================
```

## Summary of Changes

### app/main.py
- **Lines added:** ~30
- **Lines modified:** ~15
- **Key changes:** Config manager integration, admin routes, static files, background tasks

### app/routing/router.py
- **Lines added:** ~30
- **Lines modified:** ~5
- **Key changes:** Dynamic config loading, fallback to hardcoded registry

### app/db.py
- **Lines added:** 3
- **Lines modified:** 0
- **Key changes:** Seed data initialization call

### app/admin/web_routes.py
- **Lines added:** ~35
- **Lines modified:** 0
- **Key changes:** Custom Jinja2 filters for templates

## Total Impact
- **Files modified:** 4
- **Total lines added:** ~98
- **Total lines modified:** ~20
- **New dependencies:** 0 (all already in requirements.txt)

## Testing Commands

```bash
# Syntax check
python3 -m py_compile app/main.py app/routing/router.py app/db.py app/admin/web_routes.py

# Start application
export ROUTER_ADMIN_TOKEN="your-secure-token"
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Test endpoints
curl http://localhost:8000/healthz
curl http://localhost:8000/admin/login
```

## Verification Points

1. ✅ Config manager instance created globally
2. ✅ Config loaded on startup
3. ✅ Config watch loop started as background task
4. ✅ Admin routes registered conditionally
5. ✅ Static files mounted at /admin/static
6. ✅ Dynamic config used in routing
7. ✅ Fallback to hardcoded registry if config fails
8. ✅ Seed data initialized on first run
9. ✅ Custom Jinja2 filters registered
10. ✅ All syntax checks pass

## Rollback Instructions

If you need to rollback these changes:

1. **app/main.py:** Remove lines 8-9, 16, 25-30, 72-82, 97-103, 120-135
2. **app/routing/router.py:** Remove get_config_manager() and revert route_request() to use MODEL_REGISTRY directly
3. **app/db.py:** Remove lines 187-189
4. **app/admin/web_routes.py:** Remove lines 57-91 (filter definitions and registrations)

## Dependencies Already Satisfied

All required packages are in `requirements.txt`:
- fastapi>=0.104.0 ✅
- uvicorn[standard]>=0.24.0 ✅
- httpx>=0.25.0 ✅
- pydantic>=2.0.0 ✅
- pydantic-settings>=2.0.0 ✅
- aiosqlite>=0.19.0 ✅
- python-multipart>=0.0.6 ✅
- jinja2>=3.1.0 ✅
- itsdangerous>=2.1.0 ✅

No new dependencies need to be added.

---

**Phase 8 Integration Complete ✅**

All code changes implemented and verified.
