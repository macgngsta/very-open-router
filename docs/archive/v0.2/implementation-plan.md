# v0.2 Implementation Plan: Routing Modes

## Overview
Add three routing modes (pass-through, failover, smart routing) with admin controls and enhanced observability.

## Implementation Phases

### Phase 1: Database Schema & Settings (30 min)
- [ ] Add new settings to seed data
- [ ] Update request_log table with routing fields
- [ ] Migration for existing data

### Phase 2: Core Routing Engine (2 hours)
- [ ] `app/routing/modes.py` - Mode detection and selection
- [ ] `app/routing/passthrough.py` - Pass-through mode
- [ ] `app/routing/failover.py` - Failover mode with retry logic
- [ ] `app/routing/smart.py` - Smart routing with classifier
- [ ] `app/routing/executor.py` - Execution engine with attempts tracking
- [ ] Update `app/routing/router.py` to use new modes

### Phase 3: Admin UI - Routing Configuration (1.5 hours)
- [ ] `/admin/routing` page - Mode selection
- [ ] Per-ingress configuration
- [ ] Pass-through provider selection
- [ ] Failover chain editor (drag/drop reordering)
- [ ] Smart routing weights/settings

### Phase 4: Dashboard Enhancements (1 hour)
- [ ] Routing mode breakdown
- [ ] Failover metrics (attempt counts, reasons)
- [ ] Smart routing metrics (tier distribution, classifier usage)
- [ ] Top failing providers/models

### Phase 5: Testing & Documentation (45 min)
- [ ] Test each mode independently
- [ ] Test mode switching
- [ ] Test failover chains
- [ ] Update API docs
- [ ] Create migration guide

## Key Files to Create/Modify

### New Files
- `app/routing/modes.py` - Mode selection logic
- `app/routing/passthrough.py` - Pass-through implementation
- `app/routing/failover.py` - Failover implementation
- `app/routing/executor.py` - Execution engine
- `app/admin/templates/routing.html` - Routing config page
- `app/admin/templates/routing_mode_selector.html` - Partial
- `docs/ROUTING_MODES.md` - User guide

### Modified Files
- `app/db.py` - Add request_log fields
- `app/admin/seed.py` - Add new settings
- `app/routing/router.py` - Use new mode system
- `app/routing/smart.py` - Extract from router.py
- `app/admin/web_routes.py` - Add routing config routes
- `app/admin/templates/dashboard.html` - Add mode metrics

## Settings Structure

```python
# Global mode
"routing.mode.global": "smart"

# Per-ingress modes
"routing.mode.by_ingress": {
    "openai_chat": "smart",
    "anthropic_messages": "passthrough"
}

# Default logical models per ingress
"routing.default_logical_model.by_ingress": {
    "openai_chat": "auto",
    "anthropic_messages": "claude_code_default"
}

# Pass-through providers
"routing.passthrough.provider_by_ingress": {
    "openai_chat": "openai",
    "anthropic_messages": "anthropic"
}

# Pass-through model mapping (optional)
"routing.passthrough.model_map.by_ingress": {
    "anthropic_messages": {
        "sonnet": "claude-3-7-sonnet-latest"
    }
}

# Failover config
"routing.failover.retryable_status_codes": [429, 500, 502, 503, 504]
"routing.failover.non_retryable_status_codes": [400, 401, 403, 404, 422]
"routing.failover.per_attempt_timeout_ms": 120000
"routing.failover.max_attempts": 0

# Smart routing config
"routing.smart.weights": {"cost": 0.5, "latency": 0.3, "error": 0.2}
"routing.smart.tier_fallback_order": ["local", "mid", "premium"]
"routing.smart.classifier_enabled": true
"routing.smart.classifier_timeout_ms": 400
"routing.smart.fallback_tier_when_classifier_down": "mid"
```

## Request Log Schema Updates

```sql
ALTER TABLE request_log ADD COLUMN routing_mode TEXT;
ALTER TABLE request_log ADD COLUMN logical_model TEXT;
ALTER TABLE request_log ADD COLUMN final_provider_id TEXT;
ALTER TABLE request_log ADD COLUMN final_provider_model_id TEXT;
ALTER TABLE request_log ADD COLUMN attempt_count INTEGER DEFAULT 1;
ALTER TABLE request_log ADD COLUMN attempts_json TEXT;
ALTER TABLE request_log ADD COLUMN classification_json TEXT;
```

## Routing Flow

```
Request arrives
  ↓
Determine mode (per-request header → per-ingress config → global)
  ↓
┌─────────────────┬──────────────────┬─────────────────┐
│  Pass-through   │    Failover      │  Smart Routing  │
├─────────────────┼──────────────────┼─────────────────┤
│ 1. No classifier│ 1. Determine     │ 1. Determine    │
│ 2. Use PT       │    logical model │    logical model│
│    provider     │ 2. Load ordered  │ 2. Run classifier│
│ 3. Forward      │    candidates    │ 3. Filter by    │
│    as-is        │ 3. Try each in   │    tier+scoring │
│ 4. No retry     │    order until   │ 4. Execute with │
│                 │    success       │    tier fallback│
└─────────────────┴──────────────────┴─────────────────┘
  ↓
Log attempt(s) and routing metadata
  ↓
Return response
```

## Testing Scenarios

1. **Pass-through mode**:
   - Request hits anthropic_messages endpoint
   - Routes directly to configured provider
   - No classifier call
   - Model name preserved

2. **Failover mode**:
   - First candidate returns 429
   - Router tries second candidate
   - Second succeeds
   - Both attempts logged

3. **Smart routing mode**:
   - Classifier returns "premium" tier
   - Router picks best premium candidate
   - If fails, tries next premium, then falls to mid tier
   - Classification logged

4. **Mode switching**:
   - Change anthropic_messages from passthrough to failover
   - Verify next request uses failover logic
   - No restart required

## Success Criteria

- ✅ All three modes implemented and working
- ✅ Admin UI allows mode configuration without restart
- ✅ Failover chain is user-configurable
- ✅ Dashboard shows mode breakdown and failover metrics
- ✅ Request logs capture all attempts and routing decisions
- ✅ Classifier usage is tracked and visible
- ✅ Pass-through mode bypasses classifier entirely
- ✅ Smart routing falls back correctly when classifier is down

## Time Estimate: 5-6 hours total
