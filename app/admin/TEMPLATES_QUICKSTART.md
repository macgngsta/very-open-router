# Admin Templates Quick Start Guide

## Files Created

### Templates (16 files)
```
templates/
├── base.html                    # Base layout (all pages extend this)
├── login.html                   # Login page
├── dashboard.html               # Main dashboard with metrics
├── settings.html                # Gateway configuration form
├── providers.html               # Provider list/management
├── provider_form.html           # Add/edit provider form
├── models.html                  # Model configuration viewer
├── requests.html                # Request log viewer
├── health.html                  # Provider health history
├── request_detail.html          # Request details modal content
└── provider_fields/             # Dynamic provider config fields
    ├── openai.html
    ├── anthropic.html
    ├── bedrock.html
    ├── ollama.html
    └── internal.html
```

### Static Files (2 files)
```
static/
├── style.css                    # Custom styles (~400 lines, 10KB)
└── admin.js                     # Client-side utilities (~100 lines, 2KB)
```

### Documentation
```
templates/README.md              # Comprehensive template documentation
PHASE6_IMPLEMENTATION.md         # Implementation summary
TEMPLATES_QUICKSTART.md          # This file
```

**Total**: 1,870 lines of code

---

## Tech Stack

- **CSS Framework**: DaisyUI v5 + Tailwind CSS (via CDN)
- **JavaScript**: HTMX 1.9.10 (via CDN)
- **Template Engine**: Jinja2
- **Build Tools**: None needed!

---

## Quick Integration

### 1. Setup Jinja2 Templates

```python
from fastapi import FastAPI
from fastapi.templating import Jinja2Templates
from datetime import datetime

app = FastAPI()
templates = Jinja2Templates(directory="app/admin/templates")

# Register custom filters
def format_timestamp(timestamp_ms):
    dt = datetime.fromtimestamp(timestamp_ms / 1000)
    return dt.strftime('%Y-%m-%d %H:%M:%S')

def format_number(num):
    return f"{num:,}"

templates.env.filters['format_timestamp'] = format_timestamp
templates.env.filters['format_number'] = format_number
```

### 2. Mount Static Files

```python
from fastapi.staticfiles import StaticFiles

app.mount("/admin/static", StaticFiles(directory="app/admin/static"), name="admin_static")
```

### 3. Create a Sample Route

```python
from fastapi import Request

@app.get("/admin/dashboard")
async def admin_dashboard(request: Request):
    # Get data from your queries
    summary = await get_summary_metrics(window_ms=3600000)
    providers = await get_provider_metrics(window_ms=3600000)
    models = await get_model_metrics(window_ms=3600000)
    errors = await get_recent_errors(window_ms=3600000)

    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "summary": summary,
        "providers": providers,
        "models": models,
        "errors": errors,
        "window_ms": 3600000
    })
```

---

## Template Usage Patterns

### Extending Base Template

```jinja2
{% extends "base.html" %}

{% block title %}My Page{% endblock %}

{% block content %}
<h1>My Content</h1>
<p>Page content goes here</p>
{% endblock %}

{% block scripts %}
<script>
// Optional page-specific scripts
</script>
{% endblock %}
```

### HTMX Auto-Refresh

```html
<div id="my-content"
     hx-get="/admin/api/my-endpoint"
     hx-trigger="load, every 10s"
     hx-swap="innerHTML">
    Initial content
</div>
```

### HTMX Form Submission

```html
<form hx-post="/admin/api/save"
      hx-target="#result"
      hx-swap="outerHTML">
    <input type="text" name="field" required>
    <button type="submit">Save</button>
</form>
```

### Toggle Switch

```html
<label class="toggle-switch">
    <input type="checkbox"
           {% if enabled %}checked{% endif %}
           hx-post="/admin/api/toggle"
           hx-swap="none">
    <span class="slider"></span>
</label>
```

### Status Badge

```html
<span class="status-badge status-{{ status }}">
    {{ status }}
</span>
```

Where `status` is: `ok`, `error`, `success`, or `unknown`

### Tier Badge

```html
<span class="tier-badge tier-{{ tier }}">
    {{ tier }}
</span>
```

Where `tier` is: `low`, `mid`, or `high`

---

## Page-Specific Data Requirements

### Dashboard (`dashboard.html`)
```python
{
    "summary": {
        "total_calls": int,
        "success_rate": float,
        "error_count": int,
        "avg_latency_ms": float,
        "p50_latency_ms": float,
        "p95_latency_ms": float
    },
    "providers": [{
        "provider_id": str,
        "current_health": str,  # 'ok' or 'error'
        "total_calls": int,
        "success_rate": float,
        "avg_latency_ms": float,
        "error_count": int,
        "last_checked_at": int,  # timestamp ms
        "last_error_message": str
    }],
    "models": [{
        "model_id": str,
        "total_calls": int,
        "success_rate": float,
        "avg_latency_ms": float,
        "total_prompt_tokens": int,
        "total_completion_tokens": int
    }],
    "errors": [{
        "started_at": int,  # timestamp ms
        "provider_id": str,
        "model_id": str,
        "tier": str,
        "error_type": str,
        "error_message": str
    }],
    "window_ms": int
}
```

### Settings (`settings.html`)
```python
{
    "config": {
        "health_check_interval": int,
        "health_check_timeout": int,
        "scoring_weights": {
            "cost": int,
            "latency": int,
            "error_rate": int,
            "health": int
        },
        "classifier_enabled": bool,
        "classifier_model": str,
        "default_tier": str,
        "log_requests": bool,
        "log_request_bodies": bool,
        "log_retention_days": int
    }
}
```

### Providers (`providers.html`)
```python
{
    "providers": [{
        "id": str,
        "type": str,
        "enabled": bool,
        "models": list,
        "health_status": str,
        "last_error": str
    }]
}
```

### Requests (`requests.html`)
```python
{
    "requests": [{
        "request_id": str,
        "started_at": int,
        "status": str,
        "routed_provider_id": str,
        "routed_model_id": str,
        "tier": str,
        "latency_ms": float,
        "total_tokens": int,
        "prompt_tokens": int,
        "completion_tokens": int
    }],
    "filters": {
        "status": str,
        "provider": str,
        "model": str,
        "tier": str,
        "window_ms": int,
        "limit": int
    },
    "available_providers": list,
    "available_models": list,
    "total_count": int,
    "page": int,
    "total_pages": int
}
```

---

## HTMX Endpoints Required

### API Endpoints (return HTML or JSON)

1. **`GET /admin/api/providers`** - Provider table rows
2. **`POST /admin/api/providers`** - Create provider
3. **`PUT /admin/api/providers/{id}`** - Update provider
4. **`DELETE /admin/api/providers/{id}`** - Delete provider
5. **`POST /admin/api/providers/{id}/toggle`** - Toggle provider
6. **`GET /admin/api/models/candidates`** - Model candidates table
7. **`GET /admin/api/requests/{id}`** - Request detail HTML
8. **`POST /admin/api/settings`** - Save settings
9. **`GET /admin/providers/form-fields?type=openai`** - Dynamic provider fields

---

## CSS Classes Reference

### Status Indicators
- `.status-badge` + `.status-ok` - Green badge
- `.status-badge` + `.status-error` - Red badge
- `.status-badge` + `.status-success` - Green badge
- `.status-badge` + `.status-unknown` - Gray badge

### Tier Indicators
- `.tier-badge` + `.tier-low` - Blue badge
- `.tier-badge` + `.tier-mid` - Orange badge
- `.tier-badge` + `.tier-high` - Red badge

### Layouts
- `.metrics-cards` - Grid of metric cards
- `.metric-card` - Individual metric card
- `.metric-value` - Large metric number
- `.metric-detail` - Small metric details
- `.filter-bar` - Filter form container
- `.toolbar` - Action button toolbar
- `.button-group` - Grouped buttons

### Components
- `.toggle-switch` - Toggle switch container
- `.slider` - Toggle switch slider
- `.error-message` - Truncated error text
- `.error-box` - Warning/error box
- `.model-entry` - Model configuration fieldset
- `.refresh-indicator` - Loading indicator

### Utilities
- `.small` - Small button/text
- `.timeago` - Auto-updating timestamp

---

## JavaScript API

Access via `window.adminUI`:

```javascript
// Format timestamp as "2 minutes ago"
adminUI.formatTimeAgo(timestamp_ms)

// Format number with commas
adminUI.formatNumber(1234567)  // "1,234,567"

// Show confirmation dialog
if (adminUI.confirmDelete("Delete this provider?")) {
    // proceed
}

// Toggle element visibility
adminUI.toggleElement('my-element-id')

// Copy to clipboard
adminUI.copyToClipboard('text to copy')
```

---

## Testing Checklist

### Visual Testing
- [ ] All pages render correctly
- [ ] Navigation highlights active page
- [ ] Status badges have correct colors
- [ ] Tier badges have correct colors
- [ ] Tables display properly
- [ ] Forms are properly styled
- [ ] Mobile layout works
- [ ] Dark mode works

### Functional Testing
- [ ] Login form submits
- [ ] Dashboard auto-refreshes
- [ ] Time window selector works
- [ ] Provider toggles work
- [ ] Provider add/edit forms work
- [ ] Model filters work
- [ ] Request log filters work
- [ ] Request detail modal opens
- [ ] Health history displays
- [ ] Settings form saves

### HTMX Testing
- [ ] Auto-refresh triggers
- [ ] Form submissions work
- [ ] Partial updates work
- [ ] Toggle actions work
- [ ] Dynamic loading works
- [ ] Error handling works

---

## Common Issues & Solutions

### HTMX Not Loading
**Problem**: HTMX attributes not working
**Solution**: Check CDN URL in base.html, verify network access

### Styles Not Applied
**Problem**: Page looks unstyled
**Solution**: Check DaisyUI/Tailwind CDN URL, verify /admin/static mount

### Auto-Refresh Not Working
**Problem**: Dashboard not updating
**Solution**: Check hx-trigger syntax, verify API endpoints return HTML

### Modal Not Opening
**Problem**: Request details don't show
**Solution**: Check JavaScript event listeners, verify HTMX afterSwap

### Toggle Switch Not Styled
**Problem**: Checkbox shows instead of toggle
**Solution**: Check style.css loaded, verify .toggle-switch class

---

## Browser Console Debugging

### Check HTMX
```javascript
// In browser console
htmx.version  // Should show "1.9.10"
```

### Check adminUI
```javascript
// In browser console
window.adminUI  // Should show object with functions
```

### Monitor HTMX Events
```javascript
// In browser console
htmx.logAll()  // Enable HTMX debug logging
```

---

## Performance Tips

1. **Auto-refresh intervals**:
   - High priority (dashboard): 10s
   - Medium priority (providers): 15s
   - Low priority (health, models): 30s

2. **Optimize queries**:
   - Use database indexes
   - Limit result counts
   - Cache static data

3. **HTMX best practices**:
   - Use `hx-swap="innerHTML"` for content
   - Use `hx-swap="none"` for actions
   - Use `hx-indicator` for loading states

---

## Next Steps

1. **Implement FastAPI routes** (Phase 8)
2. **Test with real data**
3. **Add authentication middleware**
4. **Deploy and monitor**

---

## Need Help?

- **Templates**: See `templates/README.md`
- **Implementation**: See `PHASE6_IMPLEMENTATION.md`
- **DaisyUI**: https://daisyui.com/docs
- **HTMX**: https://htmx.org/docs/

---

**Last Updated**: 2026-02-22
**Status**: Ready for integration
**Questions**: Check template documentation or implementation summary
