# Admin Templates Documentation

This directory contains Jinja2 templates for the LLM Gateway admin interface.

## Template Structure

### Base Template

**base.html** - Main layout template used by all pages
- Navigation menu with active page highlighting
- HTMX and DaisyUI v5 (Tailwind) included via CDN
- Error/success message display
- Consistent header and footer
- Responsive container layout

All other templates extend this base template.

### Page Templates

#### login.html
- Login form for admin authentication
- Accepts admin token via password field
- Error message display
- No navigation (standalone page)

#### dashboard.html
- Main dashboard with metrics overview
- Summary cards: total requests, success rate, errors, latency
- Provider health table with auto-refresh (10s interval)
- Top models by usage
- Recent errors list
- Time window selector (1h, 6h, 24h, 7d)
- Uses HTMX for auto-refresh without page reload

#### settings.html
- Gateway configuration form
- Health check settings (interval, timeout)
- Routing weights configuration (cost, latency, error rate, health)
- Complexity classifier settings
- Request logging preferences
- Form submission via HTMX with success feedback

#### providers.html
- List of configured providers
- Provider status toggle switches (enable/disable)
- Health status indicators
- Add/Edit/Delete actions
- Auto-refresh table (15s interval)
- Links to provider edit form

#### provider_form.html
- Dynamic form for adding/editing providers
- Provider type selector
- Dynamic fields based on provider type (loaded via HTMX)
- Model configuration with add/remove
- Common settings (priority, timeout)
- Client-side JavaScript for dynamic model entries

#### models.html
- Logical models overview
- Provider model candidates table
- Tier filtering
- Cost and performance metrics
- Health status for each candidate
- Auto-refresh (30s interval)
- Explanation section for model mapping

#### requests.html
- Request log viewer with filtering
- Filters: status, provider, model, tier, time window
- Paginated results
- Request detail modal (loaded via HTMX)
- Sortable columns
- Auto-refresh disabled (manual refresh only)

#### health.html
- Provider health history viewer
- Provider selector dropdown
- Current health status summary
- Health check history table
- Statistics cards (uptime, latency percentiles)
- ASCII timeline visualization
- Auto-refresh (30s interval)

### Partial Templates

#### provider_fields/
Provider-specific configuration field templates:

- **openai.html** - API key, base URL, organization
- **anthropic.html** - API key, base URL, API version
- **bedrock.html** - AWS credentials, region, session token
- **ollama.html** - Base URL, timeout
- **internal.html** - Base URL, API key, custom headers

#### request_detail.html
- Request detail modal content
- Request/routing information
- Token usage breakdown
- Error details (if applicable)
- Request/response bodies (if logging enabled)
- Loaded dynamically via HTMX

## HTMX Usage Patterns

### Auto-Refresh
```html
<div hx-get="/admin/api/endpoint"
     hx-trigger="every 10s"
     hx-swap="innerHTML">
```

### Form Submission
```html
<form hx-post="/admin/api/endpoint"
      hx-target="#result"
      hx-swap="outerHTML">
```

### Dynamic Content Loading
```html
<button hx-get="/admin/api/details/123"
        hx-target="#modal-content"
        hx-swap="innerHTML">
```

### Toggle Actions
```html
<input type="checkbox"
       hx-post="/admin/api/toggle"
       hx-swap="none">
```

### Conditional Triggers
```html
<select hx-get="/admin/form-fields"
        hx-trigger="change"
        hx-target="#dynamic-fields">
```

## CSS Classes

### Status Badges
- `.status-badge` - Base badge style
- `.status-ok` - Green (healthy/success)
- `.status-error` - Red (error/failed)
- `.status-success` - Green (success)
- `.status-unknown` - Gray (unknown)

### Tier Badges
- `.tier-badge` - Base badge style
- `.tier-low` - Blue (low complexity)
- `.tier-mid` - Orange (mid complexity)
- `.tier-high` - Red (high complexity)

### Cards
- `.metrics-cards` - Grid layout for metric cards
- `.metric-card` - Individual metric card
- `.metric-value` - Large metric number
- `.metric-detail` - Small metric details

### Layout
- `.filter-bar` - Filter form container
- `.toolbar` - Action button toolbar
- `.button-group` - Grouped buttons
- `.error-message` - Truncated error text
- `.error-box` - Warning/error box

### Interactive Elements
- `.toggle-switch` - On/off toggle
- `.model-entry` - Model configuration fieldset
- `.refresh-indicator` - Loading indicator

## Template Filters

Custom Jinja2 filters that need to be registered:

### format_timestamp(timestamp_ms)
Converts millisecond timestamp to human-readable format.
```python
def format_timestamp(timestamp_ms):
    dt = datetime.fromtimestamp(timestamp_ms / 1000)
    return dt.strftime('%Y-%m-%d %H:%M:%S')
```

### format_number(num)
Formats numbers with thousands separators.
```python
def format_number(num):
    return f"{num:,}"
```

## JavaScript Integration

### admin.js
Provides additional client-side functionality:

- `formatTimeAgo(timestamp)` - Relative time formatting
- `updateTimeAgo()` - Updates all timeago elements
- `formatNumber(num)` - Number formatting
- `confirmDelete(message)` - Confirmation dialog
- `toggleElement(id)` - Show/hide elements
- `copyToClipboard(text)` - Copy text to clipboard

### HTMX Event Handlers
```javascript
// After HTMX swap
document.body.addEventListener('htmx:afterSwap', function(event) {
    updateTimeAgo();
});

// On HTMX error
document.body.addEventListener('htmx:responseError', function(event) {
    showError('Request failed');
});
```

## Security Considerations

1. **Authentication**: All pages (except login) require valid session cookie
2. **CSRF Protection**: Forms use POST with session validation
3. **Secrets**: Password fields for API keys and tokens
4. **Escaping**: All user input is automatically escaped by Jinja2
5. **Content Security**: No inline JavaScript in templates (except small handlers)

## Responsive Design

Templates use DaisyUI v5 (Tailwind CSS) which provides:
- Mobile-first responsive design
- Automatic breakpoints
- Grid layout for cards and forms
- Touch-friendly buttons and controls

Mobile breakpoint: 768px
- Single column layouts on mobile
- Smaller fonts and spacing
- Scrollable tables

## Accessibility

- Semantic HTML5 elements
- ARIA labels where needed
- Keyboard navigation support
- Focus indicators
- Screen reader friendly
- High contrast mode support

## Browser Compatibility

Requires modern browsers supporting:
- ES6+ JavaScript
- CSS Grid
- CSS Custom Properties
- Fetch API
- HTMX (included via CDN)

Tested on:
- Chrome/Edge 90+
- Firefox 88+
- Safari 14+

## Development Tips

### Adding a New Page

1. Create template extending base.html
2. Add navigation link in base.html
3. Create route in admin routes
4. Add any custom CSS to style.css
5. Register custom filters if needed

### Adding HTMX Auto-Refresh

```html
<div id="my-content"
     hx-get="/admin/api/my-endpoint"
     hx-trigger="load, every 15s"
     hx-swap="innerHTML">
    Initial content here
</div>
```

### Adding Custom Filters

```python
# In your FastAPI route setup
from jinja2 import Environment

env = Environment()
env.filters['my_filter'] = my_filter_function
```

## Performance Considerations

1. **Auto-refresh intervals**:
   - Dashboard: 10s (high priority)
   - Providers: 15s (medium priority)
   - Health: 30s (low priority)
   - Models: 30s (low priority)

2. **HTMX swap strategies**:
   - `innerHTML` - Replace content (most common)
   - `outerHTML` - Replace element
   - `none` - No swap (for actions)

3. **Image/Asset Loading**:
   - All CSS/JS from CDN (cached)
   - Minimal custom CSS (<10KB)
   - No images (icon fonts/SVG only)

## Testing

### Manual Testing Checklist

- [ ] Login form accepts valid token
- [ ] Login form rejects invalid token
- [ ] Dashboard loads with data
- [ ] Dashboard auto-refreshes
- [ ] Time window selector works
- [ ] Provider list displays
- [ ] Provider toggle works
- [ ] Provider edit form loads
- [ ] Provider add form works
- [ ] Model list displays
- [ ] Settings form saves
- [ ] Request log filters work
- [ ] Request detail modal opens
- [ ] Health history displays
- [ ] Logout works
- [ ] Mobile responsive layout
- [ ] Dark mode works

### Browser Console

No errors should appear in browser console for:
- JavaScript execution
- HTMX requests
- CSS loading
- Network requests

## Troubleshooting

### HTMX Not Working
- Check HTMX CDN loaded
- Verify hx-* attributes correct
- Check browser console for errors
- Verify API endpoints return correct content-type

### Styles Not Applied
- Check DaisyUI/Tailwind CDN loaded
- Verify style.css path correct
- Clear browser cache
- Check dark mode preference

### Auto-Refresh Not Working
- Verify hx-trigger syntax
- Check network tab for requests
- Ensure endpoint returns HTML
- Check console for HTMX errors

### Modal Not Opening
- Check JavaScript event listeners
- Verify modal HTML structure
- Check for JavaScript errors
- Ensure HTMX afterSwap fires

## Future Enhancements

Potential improvements:

- [ ] Real-time charts (Chart.js)
- [ ] Advanced filtering UI
- [ ] Bulk operations
- [ ] Export to CSV
- [ ] Dark mode toggle
- [ ] Customizable dashboard
- [ ] Keyboard shortcuts
- [ ] Advanced search
- [ ] Saved filters
- [ ] User preferences
