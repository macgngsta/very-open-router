# Very Open Router - Quick Reference

One-page reference for the most important information about v0.1.

---

## 🏗️ Architecture (1 Sentence)

**Intelligent LLM routing gateway with FastAPI backend, SQLite database, hot-reload configuration, and HTMX admin console.**

---

## 📁 Project Structure

```
app/
├── main.py                    # FastAPI app with lifespan
├── config.py                  # Environment settings
├── config_manager.py          # Hot-reload config system
├── db.py                      # Database schema & queries
├── health.py                  # Health check logic
├── models/
│   ├── canonical.py           # Protocol-agnostic models
│   ├── openai.py             # OpenAI protocol models
│   └── anthropic.py          # Anthropic protocol models
├── providers/
│   ├── base.py               # ProviderAdapter ABC
│   ├── openai.py             # OpenAI adapter
│   ├── anthropic.py          # Anthropic adapter
│   ├── bedrock.py            # AWS Bedrock adapter
│   ├── ollama.py             # Ollama adapter
│   └── internal.py           # Internal endpoint adapter
├── routing/
│   ├── router.py             # Main routing engine
│   ├── classifier.py         # Complexity classification
│   └── scoring.py            # Multi-factor scoring
├── api/
│   ├── openai_routes.py      # /v1/chat/completions
│   └── anthropic_routes.py   # /v1/messages
└── admin/
    ├── auth.py               # Token auth + cookies
    ├── api_routes.py         # JSON API (26 endpoints)
    ├── web_routes.py         # HTML pages (12 routes)
    ├── queries.py            # Dashboard SQL queries
    ├── seed.py               # Default data migration
    ├── templates/            # 16 Jinja2 templates
    └── static/               # CSS + JS
```

---

## 🗄️ Database Schema (8 Tables)

| Table | Purpose | Key Columns |
|-------|---------|-------------|
| **app_settings** | Key-value config | key, value_json, updated_at |
| **providers** | Provider configs | provider_id, type, enabled, config_json |
| **logical_models** | Model names (auto/low/mid/high) | logical_model, tier, enabled |
| **model_candidates** | Provider models | logical_model, provider_id, provider_model_id, tier |
| **audit_log** | Change tracking | actor, action, entity_type, entity_id, diff_json |
| **health_checks** | Health history | provider_id, checked_at, ok, latency_ms |
| **strategy_state** | Latest health | provider_id, ok, latency_ms, checked_at |
| **request_log** | Request tracking | request_id, started_at, routed_provider_id, status |

---

## 🔑 Key Patterns

### 1. Canonical Model Pattern
```
API Request → Canonical → Routing → Provider → Canonical → API Response
```

### 2. Immutable Config Snapshot
```python
@dataclass(frozen=True)
class ConfigSnapshot:
    version: int
    settings: Dict[str, Any]
    providers: Dict[str, ProviderConfig]
    model_registry: Dict[str, Dict[str, ModelConfig]]
```
Thread-safe reads without locking!

### 3. Hot-Reload Watch Loop
```
Every 2 seconds:
  Check MAX(updated_at) for config tables
  If changed → Load new config → Atomic swap
```

### 4. Multi-Factor Scoring
```
score = (cost × 0.4) + (latency × 0.3) + (error_rate × 0.2) + (health × 0.1)
```

---

## 🚀 Quick Start

```bash
# 1. Setup
cp .env.example .env
python3 -c "import secrets; print('ROUTER_ADMIN_TOKEN='+secrets.token_urlsafe(32))" >> .env
echo "OPENAI_API_KEY=sk-your-key" >> .env

# 2. Install dependencies (using uv - faster)
curl -LsSf https://astral.sh/uv/install.sh | sh  # Install uv if needed
uv venv && source .venv/bin/activate
uv pip install -r requirements.txt
# Or: pip install -r requirements.txt  # Traditional method

# 3. Test setup
python3 quick_test.py

# 4. Start server
uvicorn app.main:app --host 0.0.0.0 --port 5001 --reload

# 5. Run tests (new terminal)
./run_tests.sh

# 6. Open admin
open http://localhost:5001/admin
```

---

## 🔧 Common Commands

```bash
# Generate secure tokens
python3 -c "import secrets; print(secrets.token_urlsafe(32))"

# Test API endpoint
curl -X POST http://localhost:5001/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"auto","messages":[{"role":"user","content":"hi"}]}'

# Check database
sqlite3 ./data/router.sqlite "SELECT * FROM providers WHERE enabled=1"

# View logs (dashboard queries)
sqlite3 ./data/router.sqlite "SELECT COUNT(*) FROM request_log WHERE status='success'"

# Backup database
cp ./data/router.sqlite ./data/router.sqlite.backup
```

---

## 📊 Admin Console Routes

| Route | Purpose |
|-------|---------|
| `/admin/login` | Login page |
| `/admin` | Dashboard (metrics, health, errors) |
| `/admin/settings` | Edit routing weights, health checks |
| `/admin/providers` | Manage providers (add/edit/delete) |
| `/admin/models` | Manage model candidates |
| `/admin/requests` | View request logs with filtering |
| `/admin/health` | Provider health history |

---

## 🎯 Key Decisions

| Decision | Choice | Why |
|----------|--------|-----|
| **Language** | Python (async) | FastAPI speed, ecosystem |
| **Database** | SQLite | Simplicity, good for 1M+ req/day |
| **Frontend** | HTMX + Jinja2 | SSR, less JS complexity |
| **CSS** | Pico.css | Beautiful by default, minimal |
| **Auth** | Token + cookies | Simple, stateless |
| **Config** | Database-driven | Runtime updates |
| **Classifier** | Ollama local | Free, fast, no API costs |

---

## ⚡ Performance

- **Latency:** P50 ~800ms (mostly LLM API), gateway overhead <50ms
- **Throughput:** ~100 req/sec (LLM-limited)
- **Hot-reload:** <2 seconds for config changes
- **Memory:** ~50-100MB stable
- **Capacity:** Handles 1M requests/day single instance

---

## 🐛 Troubleshooting

| Issue | Solution |
|-------|----------|
| Server won't start | Check `.env` exists, port not in use |
| Admin console 404 | Verify `ROUTER_ADMIN_TOKEN` set |
| Config not reloading | Check logs for watch loop errors |
| Health checks failing | Verify provider API keys |
| Database locked | Verify WAL mode enabled |

---

## 📚 Documentation Map

**Main Documentation:**
- **QUICK_REFERENCE.md** (this) - One-page overview
- **[README.md](README.md)** - Project overview and quick start
- **[GETTING_STARTED.md](GETTING_STARTED.md)** - Complete setup guide (10 min)
- **[CHANGELOG.md](CHANGELOG.md)** - Version history and release notes
- **[KNOWLEDGE_BASE.md](KNOWLEDGE_BASE.md)** - Complete system architecture (11 sections)

**Admin Console:**
- **[docs/admin/README.md](docs/admin/README.md)** - Admin docs index
- **[docs/admin/CONSOLE_GUIDE.md](docs/admin/CONSOLE_GUIDE.md)** - Using the admin console
- **[docs/admin/AUTHENTICATION.md](docs/admin/AUTHENTICATION.md)** - Auth module details
- **[docs/admin/TEMPLATES.md](docs/admin/TEMPLATES.md)** - Template reference

**Operational Guides:**
- **[docs/PROVIDERS.md](docs/PROVIDERS.md)** - Provider setup and configuration
- **[docs/OPERATIONS.md](docs/OPERATIONS.md)** - Production deployment & maintenance
- **[docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)** - Common issues & solutions
- **[docs/MIGRATION.md](docs/MIGRATION.md)** - Migrating between versions
- **[docs/API_REFERENCE.md](docs/API_REFERENCE.md)** - Complete API documentation

**Testing:**
- **[docs/TESTING.md](docs/TESTING.md)** - Testing overview and quick start
- **[docs/TESTING_GUIDE.md](docs/TESTING_GUIDE.md)** - Comprehensive testing procedures
- **[tests/e2e/README.md](tests/e2e/README.md)** - End-to-end test suite

**Scripts & Tools:**
- **[scripts/README.md](scripts/README.md)** - Operational utility scripts

**Reference:**
- **[docs/IMPLEMENTATION.md](docs/IMPLEMENTATION.md)** - Implementation details
- **[docs/archive/](docs/archive/)** - Historical implementation docs and release summaries

---

## 🎓 Key Learnings

1. **SQLite is powerful** - Handles 1M+ req/day single file
2. **Hot-reload is essential** - Config changes without restart
3. **Immutable snapshots** - Thread-safety without locks
4. **HTMX is underrated** - Simpler than React for dashboards
5. **Start simple** - v0 → v0.1 evolution worked well
6. **Test as you build** - Automated + manual testing
7. **Documentation matters** - Write as you implement
8. **Canonical pattern** - Decouple protocols from providers
9. **Audit trail** - Track all changes for compliance
10. **Health monitoring** - Continuous checks enable smart routing

---

## 🚦 Production Checklist

### Pre-Deploy
- [ ] `python scripts/quick_test.py` passes
- [ ] `pytest tests/test_routing*.py -v` passes
- [ ] Load test completed
- [ ] Strong admin token set (32+ chars)
- [ ] HTTPS configured
- [ ] Backup strategy configured

### Post-Deploy
- [ ] `/healthz` responds
- [ ] Admin console accessible
- [ ] Test API request succeeds
- [ ] Metrics in dashboard
- [ ] No errors in logs

### Weekly
- [ ] Check error rate
- [ ] Review audit log
- [ ] Verify database size
- [ ] Security updates

---

## 🔮 Future Roadmap

- **v0.2** - Multi-user, encrypted secrets, RBAC
- **v0.3** - Cost tracking, budgets, optimization
- **v0.4** - Advanced routing, A/B testing, circuit breakers
- **v0.5** - Observability, Grafana, tracing
- **v0.6** - PostgreSQL, Redis, horizontal scaling
- **v1.0** - HA, zero-downtime, production hardening

---

## 📈 Metrics to Track

**Golden Signals:**
- Latency (P50/P95/P99)
- Traffic (req/sec)
- Errors (error rate %)
- Saturation (DB size, memory)

**Business:**
- Cost per request
- Provider distribution
- Tier usage (low/mid/high)
- Model popularity

---

## 💡 Pro Tips

1. Use `--reload` during development
2. Wait 2 seconds after config changes
3. Check logs first when debugging
4. Test with Ollama if no API keys
5. Backup database before major changes
6. Monitor dashboard regularly
7. Use browser dev tools (F12) for UI issues
8. Load test before deploying
9. Set alerts for error rate >5%
10. Document as you go

---

**Version:** v0.2.1 | **Updated:** 2026-02-24
