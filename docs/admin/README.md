# Admin Documentation

This directory contains all documentation related to the Very Open Router admin console and administrative features.

---

## Documentation Index

### [Console Guide](CONSOLE_GUIDE.md)
Complete guide to using the admin console web interface.

**Topics covered:**
- Dashboard overview and metrics
- Provider management (add, edit, toggle)
- Model configuration and candidates
- Settings and routing weights
- Request logs and monitoring
- Health check history
- Session management and authentication

**Use when:** You need to learn how to use the admin console or reference specific features.

---

### [Authentication](AUTHENTICATION.md)
Technical documentation for the authentication module.

**Topics covered:**
- Authentication module architecture
- Token-based authentication flow
- Session cookie management
- Security considerations
- Implementation details
- API endpoints for authentication

**Use when:** You need to understand or modify the authentication system.

---

### [Templates](TEMPLATES.md)
Reference for Jinja2 templates used in the admin console.

**Topics covered:**
- Template structure and organization
- Layout and base templates
- Page-specific templates
- Partial templates and components
- Template variables and context
- Styling and static assets

**Use when:** You need to customize or extend the admin console UI.

---

## Quick Links

### Getting Started
- [Main Quick Start Guide](../../GETTING_STARTED.md) - Get up and running in 10 minutes
- [Console Guide - Login Section](CONSOLE_GUIDE.md#authentication-and-login) - How to access the admin console

### Operations
- [Operations Guide](../OPERATIONS.md) - Production deployment and monitoring
- [Troubleshooting](../TROUBLESHOOTING.md) - Common admin console issues

### Development
- [Implementation Details](../IMPLEMENTATION.md) - v0.1 implementation summary
- [Knowledge Base](../../KNOWLEDGE_BASE.md) - Complete system architecture

---

## Admin Console Overview

The Very Open Router admin console provides a web-based interface for:

1. **Monitoring** - Real-time metrics, provider health, request logs
2. **Configuration** - Manage providers, models, and routing settings
3. **Operations** - Hot-reload configuration without restarts
4. **Troubleshooting** - View errors, health history, and debug information

### Key Features

- **Hot-Reload Configuration** - Changes take effect within 2 seconds
- **Real-Time Metrics** - Dashboard updates automatically every 10 seconds
- **Provider Management** - Add, edit, enable/disable providers on the fly
- **Model Configuration** - Configure model candidates with custom costs and capabilities
- **Request Monitoring** - View detailed logs of all API requests
- **Health Tracking** - Monitor provider health over time

### Architecture

The admin console consists of:
- **Backend** - FastAPI routes in `app/admin/api_routes.py` and `app/admin/web_routes.py`
- **Frontend** - Jinja2 templates with a **Compact Theme** (refined spacing and typography)
- **Authentication** - Token-based with secure session cookies
- **Database** - SQLite for configuration (`router.sqlite`) and separate Metrics DB for logs/health history (`metrics.sqlite`)

---

## Security

### Authentication
- Token-based authentication via `ROUTER_ADMIN_TOKEN` environment variable
- Session cookies with secure, httponly flags (when HTTPS enabled)
- 24-hour session timeout
- CSRF protection built into forms

### Best Practices
1. Use strong, randomly-generated tokens (32+ characters)
2. Never commit tokens to version control
3. Enable HTTPS in production
4. Restrict admin endpoints to trusted IPs
5. Regularly review audit logs
6. Backup database before configuration changes

See [Console Guide - Security](CONSOLE_GUIDE.md#security) for detailed security guidance.

---

## API Reference

The admin console exposes several API endpoints for programmatic access:

### Authentication
- `POST /admin/login` - Login with admin token
- `POST /admin/logout` - Logout and clear session

### Metrics
- `GET /admin/api/metrics/summary?window=1h|24h|7d`
- `GET /admin/api/metrics/providers?window=...`
- `GET /admin/api/metrics/models?window=...`
- `GET /admin/api/metrics/errors?window=...&limit=50`

### Providers
- `GET /admin/api/providers` - List all providers
- `POST /admin/api/providers` - Create provider
- `GET /admin/api/providers/{id}` - Get provider details
- `PUT /admin/api/providers/{id}` - Update provider
- `DELETE /admin/api/providers/{id}` - Delete provider
- `POST /admin/api/providers/{id}/toggle` - Enable/disable provider

### Models
- `GET /admin/api/logical-models` - List logical models
- `GET /admin/api/candidates?logical_model=...` - List candidates
- `POST /admin/api/candidates` - Create candidate
- `PUT /admin/api/candidates/{id}` - Update candidate
- `DELETE /admin/api/candidates/{id}` - Delete candidate

### Settings
- `GET /admin/api/settings` - Get all settings
- `PUT /admin/api/settings/{key}` - Update setting

### Health & Logs
- `GET /admin/api/health/latest` - Latest health check results
- `GET /admin/api/requests?limit=100&status=...&provider_id=...` - Request logs

See [Console Guide - API Reference](CONSOLE_GUIDE.md#api-reference) for detailed API documentation.

---

## Support

### Troubleshooting
- [Troubleshooting Guide](../TROUBLESHOOTING.md) - Common issues and solutions
- [Console Guide - Troubleshooting](CONSOLE_GUIDE.md#troubleshooting) - Admin-specific issues

### Testing
- [Testing Guide](../TESTING.md) - How to test the admin console
- [Testing Guide - Admin Tests](../TESTING_GUIDE.md) - Comprehensive manual testing

### Getting Help
If you encounter issues:
1. Check the [Troubleshooting Guide](../TROUBLESHOOTING.md)
2. Review application logs for error messages
3. Verify environment variables are set correctly
4. Consult the [Knowledge Base](../../KNOWLEDGE_BASE.md) for architecture details

---

## Contributing

When modifying the admin console:
1. Read [Authentication](AUTHENTICATION.md) to understand security model
2. Read [Templates](TEMPLATES.md) to understand UI structure
3. Test changes using [Testing Guide](../TESTING.md)
4. Update documentation if adding new features
5. Maintain backward compatibility with existing configuration

---

**Need to get started?** See the [Main Quick Start Guide](../../GETTING_STARTED.md) to set up and access the admin console in 10 minutes.
