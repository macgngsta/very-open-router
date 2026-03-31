---
title: "fix: Provider config fields silently dropped on save"
type: fix
status: completed
date: 2026-03-31
---

# fix: Provider config fields silently dropped on save

## Overview

Editing a Bedrock provider (and other provider types) in the admin console silently discards config fields. The user sees "Provider saved" but the values are never written to the database. This affects both the static template path (Bedrock, OpenAI, etc.) and the dynamic form generator path (Gemini, Groq, etc.), plus the test connection flow uses wrong config due to a field name mapping gap.

## Problem Frame

The admin console has two rendering paths for provider forms:
1. **Static templates** for 5 types (openai, anthropic, bedrock, ollama, internal) — use bare field names like `aws_region`
2. **Dynamic form generator** for all other types — uses `config_` prefixed names like `config_aws_region`

Neither path correctly maps to the `ProviderUpdate` Pydantic model or DB columns:
- Static Bedrock template sends `aws_region`, but the Pydantic model expects `region`
- Dynamic forms send `config_api_key`, but the Pydantic model expects `api_key`
- Both are silently dropped by Pydantic validation

Additionally, the DB has only 4 config columns (`base_url`, `api_key`, `api_key_env`, `region`), so provider-specific fields like `aws_profile` have nowhere to be stored even if the form/API bugs were fixed.

## Requirements Trace

- R1. Editing any provider type in the admin console must persist all config fields
- R2. The Bedrock provider must expose all 5 config fields (aws_region, aws_profile, aws_access_key_id, aws_secret_access_key, aws_session_token)
- R3. Test connection must use the saved provider config, not fall back to env vars/defaults
- R4. Creating a new provider via the admin console must persist config fields
- R5. Existing providers seeded at startup must continue to work unchanged

## Scope Boundaries

- Not adding new provider types
- Not changing the env var fallback chain in the factory (it remains as a fallback, but saved DB values should take priority)
- Not adding browser-based E2E tests (can follow up separately)
- Not changing the setup wizard flow (minor issue, separate fix)
- Not addressing the inability to null-out a field (minor, separate fix)

## Context & Research

### Relevant Code and Patterns

| File | Role |
|------|------|
| `app/admin/templates/provider_fields/bedrock.html` | Static template — only renders `aws_region`, uses bare name |
| `app/admin/templates/provider_form.html` (lines 70-77) | Template branching: static vs dynamic |
| `app/admin/templates/provider_form.html` (lines 249-256) | JS `submitProvider()` collects `#provider-fields` inputs by `name` |
| `app/admin/form_generator.py` | Dynamic form generator — uses `config_` prefix on all field names |
| `app/admin/api_routes.py` (lines 91-106) | `ProviderUpdate` Pydantic model — fixed DB column names only |
| `app/admin/api_routes.py` (lines 546-581) | PUT handler — filters None, calls `db.update_provider()` |
| `app/db.py` (lines 1098-1145) | `update_provider()` — `allowed_fields` whitelist |
| `app/db.py` (lines 102-120) | `providers` table schema — only `region`, no `aws_profile` etc. |
| `app/providers/bedrock.py` (lines 58-107) | Bedrock config schema — 5 `ConfigField` entries |
| `app/providers/factory.py` (lines 130-175) | `_build_adapter_kwargs` — looks up fields by schema name |
| `app/providers/registry.py` | `ConfigField` and `ProviderConfigSchema` definitions |
| `tests/test_admin_api_providers.py` | Existing provider CRUD tests — only OpenAI/Anthropic |

### Institutional Learnings

- **Provider config was previously ignored** (`docs/archive/bugfixes/provider-config-fixes.md`): `create_adapter()` was hardcoded to global settings. A `get_api_key()` helper was added with the fallback chain: provider config -> env var -> global settings. The current fix must preserve this chain.
- **Parameter name mismatches cause silent fallbacks** (`docs/archive/bugfixes/v0.2.1-fixes.md`): Frontend sent `window_ms` but backend expected `window`. Same class of bug as `aws_region` vs `region`.

## Key Technical Decisions

- **Unify on dynamic form generator, remove static templates**: The dynamic form generator already renders all config fields from the schema. Static templates are a maintenance burden and the source of the field name divergence. Removing them eliminates the dual-path problem. Rationale: the dynamic generator handles all 14 provider types via schema, and generates correct field types (password, URL, etc.).

- **Store provider-specific config in `metadata` JSON column**: The DB has a `metadata TEXT` column. Provider-specific fields that don't map to fixed columns (`aws_profile`, `aws_access_key_id`, etc.) will be stored there. Rationale: avoids a DB migration to add columns for every provider's unique fields. The `metadata` column already exists and is used by discovery (`discovery.py:202` reads `metadata.get("aws_profile")`).

- **Strip `config_` prefix in JS before submission**: The form generator's `config_` prefix is useful for avoiding HTML name collisions, but the API layer should receive clean field names. The JS `submitProvider()` will strip the prefix before sending. Rationale: simpler than modifying the API layer, and keeps the Pydantic model aligned with DB column names.

- **Map schema field names to DB storage in the API layer**: The update endpoint will map known schema field names to DB columns (e.g., `aws_region` -> `region`) and route unknown config fields to `metadata`. Rationale: this is where the translation belongs — between user-facing schema names and storage.

- **Fix factory to read provider-specific fields from `metadata`**: `_build_adapter_kwargs` will check `metadata` for fields not found in top-level provider config. Rationale: completes the round-trip so saved values are actually used.

## Open Questions

### Resolved During Planning

- **Should we extend the DB schema?** No — use the existing `metadata` JSON column. Adding columns per-provider-type doesn't scale.
- **Should we remove static templates?** Yes — they duplicate what the dynamic generator does and introduce naming inconsistencies.
- **Where should the `config_` prefix be stripped?** In the JS `submitProvider()` function, before the fetch call.

### Deferred to Implementation

- **Exact handling of boolean config fields**: The form generator emits a hidden `config_{name}_exists` field for checkboxes. The JS stripping logic will need to handle this. Exact approach TBD during implementation.
- **Whether `get_provider()` should auto-merge metadata into the top-level dict**: May simplify the factory, but could cause key collisions. Decide during implementation.

## Implementation Units

- [x] **Unit 1: Strip `config_` prefix in JS and add config-to-DB field mapping in API**

  **Goal:** Make form submissions from both static and dynamic forms save correctly to the database.

  **Requirements:** R1, R4

  **Dependencies:** None

  **Files:**
  - Modify: `app/admin/templates/provider_form.html` (JS `submitProvider()`)
  - Modify: `app/admin/api_routes.py` (`ProviderUpdate` model and update/create handlers)
  - Modify: `app/db.py` (`update_provider()` and `create_provider()` to handle metadata)
  - Test: `tests/test_admin_api_providers.py`

  **Approach:**
  - In `submitProvider()` JS (lines 249-256): when iterating `#provider-fields` inputs, strip the `config_` prefix from `field.name` before adding to the request body
  - In the API update handler: after Pydantic validation, check for fields that aren't in `ProviderUpdate` but were sent in the raw body. Map known schema fields to DB columns (e.g., `aws_region` -> `region`). Route remaining provider-specific fields into the `metadata` dict
  - In `db.update_provider()`: when `metadata` is in the update dict, merge new metadata keys with existing metadata rather than replacing it wholesale

  **Patterns to follow:**
  - Existing `update_dict` filtering pattern in the PUT handler (line 561)
  - Existing `metadata` JSON serialization in `update_provider()` (line 1128)

  **Test scenarios:**
  - Happy path: PUT update with `aws_region` field maps to `region` in DB and persists
  - Happy path: PUT update with `aws_profile` field stores in `metadata` JSON
  - Happy path: PUT update with standard fields (`base_url`, `api_key`) continues to work unchanged
  - Happy path: POST create with config fields persists both DB columns and metadata
  - Edge case: Update with both `region` and `aws_region` — `aws_region` takes precedence (it's the user-facing name)
  - Edge case: Update metadata preserves existing metadata keys not in the update
  - Error path: Update with empty body returns 400

  **Verification:**
  - Creating and updating a Bedrock provider via API persists `aws_region` as `region` and `aws_profile` in metadata
  - Existing OpenAI/Anthropic provider updates still work

- [x] **Unit 2: Remove static templates, unify on dynamic form generator**

  **Goal:** Eliminate the dual rendering path so all provider types use the dynamic form generator with consistent field naming.

  **Requirements:** R1, R2

  **Dependencies:** Unit 1

  **Files:**
  - Modify: `app/admin/templates/provider_form.html` (remove static template branching)
  - Delete: `app/admin/templates/provider_fields/bedrock.html`
  - Delete: `app/admin/templates/provider_fields/openai.html`
  - Delete: `app/admin/templates/provider_fields/anthropic.html`
  - Delete: `app/admin/templates/provider_fields/ollama.html`
  - Delete: `app/admin/templates/provider_fields/internal.html`
  - Modify: `app/admin/web_routes.py` (always pass `generated_fields_html` for edit)
  - Test: `tests/test_admin_web_routes.py`

  **Approach:**
  - In `provider_form.html` (lines 70-77): replace the static/dynamic branching with always rendering `generated_fields_html`
  - In `web_routes.py` `provider_edit()`: always generate and pass `generated_fields_html`, remove the conditional
  - Delete all 5 static template files in `provider_fields/`
  - Verify the dynamic generator renders all Bedrock fields (it already does via schema)

  **Patterns to follow:**
  - Existing dynamic form generator usage in the create flow (HTMX endpoint at `/admin/providers/form-fields`)
  - Existing `generate_provider_form_html()` call pattern in `provider_edit()` (line 955-957)

  **Test scenarios:**
  - Happy path: Bedrock edit page renders all 5 config fields (aws_region, aws_profile, aws_access_key_id, aws_secret_access_key, aws_session_token)
  - Happy path: OpenAI edit page still renders base_url, api_key, api_key_env fields
  - Happy path: Anthropic edit page still renders its config fields
  - Happy path: Edit page for dynamic-only types (gemini, groq) renders correctly
  - Edge case: Provider with existing saved values populates the form fields on load
  - Integration: Editing a Bedrock provider, saving, and reloading shows the saved values

  **Verification:**
  - All provider edit pages render form fields from the dynamic generator
  - No references to static template files remain in the codebase

- [x] **Unit 3: Fix factory to resolve config fields from metadata**

  **Goal:** Make `_build_adapter_kwargs` find provider-specific fields stored in `metadata`, and correctly map `region` -> `aws_region`.

  **Requirements:** R3, R5

  **Dependencies:** Unit 1

  **Files:**
  - Modify: `app/providers/factory.py` (`_build_adapter_kwargs`)
  - Test: `tests/test_provider_factory.py` (new file)

  **Approach:**
  - In `_build_adapter_kwargs`, after step 3 (check `provider_config` directly), add a step 3b: check `provider_config.get("metadata", {})` for the field by schema name
  - Add a field alias mapping for known DB column name differences: when looking up `aws_region` and not found, also check for `region` in provider_config
  - Keep the existing fallback chain intact (env var -> settings -> schema default)

  **Patterns to follow:**
  - Existing resolution chain in `_build_adapter_kwargs` (lines 130-175)
  - Existing `metadata` usage in `discovery.py` (`metadata.get("aws_profile")`)

  **Test scenarios:**
  - Happy path: Bedrock adapter created with `region` in provider config -> resolves as `aws_region`
  - Happy path: Bedrock adapter created with `aws_profile` in metadata -> resolves correctly
  - Happy path: Bedrock adapter created with `aws_access_key_id` in metadata -> resolves correctly
  - Happy path: OpenAI adapter creation unchanged — no metadata needed
  - Edge case: Both `region` in config and `aws_region` in metadata — metadata (more specific) wins
  - Edge case: Field in metadata but also set as env var — env var takes priority per existing chain
  - Edge case: Empty metadata dict — falls through to env var/default as before
  - Integration: Full round-trip — save Bedrock config via API, create adapter, verify adapter has correct region and credentials

  **Verification:**
  - `create_adapter` for Bedrock uses saved DB values (region, profile, credentials) instead of falling back to defaults
  - Existing provider adapter creation for non-Bedrock types continues unchanged

- [x] **Unit 4: Fix test connection to use resolved config**

  **Goal:** Ensure the test connection endpoint creates the adapter with fully resolved config including metadata fields.

  **Requirements:** R3

  **Dependencies:** Unit 3

  **Files:**
  - Modify: `app/admin/api_routes.py` (test connection handler, lines 652-706)
  - Test: `tests/test_admin_api_providers.py`

  **Approach:**
  - The test connection handler calls `create_adapter(provider_id, test_model, provider)` where `provider` is the raw DB dict. After Unit 3, the factory will check metadata, so this should work. Verify the provider dict passed includes the `metadata` field from `db.get_provider()`.
  - If `get_provider()` doesn't return `metadata` parsed from JSON, add JSON deserialization there.

  **Patterns to follow:**
  - Existing test connection flow (lines 666-678)
  - Existing `get_provider()` return shape

  **Test scenarios:**
  - Happy path: Test connection for Bedrock provider with saved region uses that region, not the default
  - Happy path: Test connection for Bedrock with saved aws_profile creates boto3 session with that profile
  - Happy path: Test connection for OpenAI provider continues to work unchanged
  - Error path: Test connection for provider with invalid credentials returns success=false with error detail
  - Edge case: Test connection for provider with no saved config fields falls back to env vars (existing behavior preserved)

  **Verification:**
  - Test connection for a Bedrock provider with a saved non-default region connects to the correct AWS region
  - Test connection for providers without metadata continues to work

- [x] **Unit 5: Add Bedrock-specific provider tests**

  **Goal:** Add test coverage for the Bedrock provider CRUD and config round-trip, which is currently untested.

  **Requirements:** R1, R2, R3

  **Dependencies:** Units 1-4

  **Files:**
  - Modify: `tests/test_admin_api_providers.py`
  - Test: `tests/test_admin_api_providers.py`

  **Approach:**
  - Add test cases for creating, reading, updating, and testing a Bedrock provider
  - Test the full round-trip: create with config fields -> read back -> verify fields persisted -> create adapter -> verify adapter config
  - Test edge cases around the region mapping and metadata storage

  **Patterns to follow:**
  - Existing `test_create_provider_openai` and `test_create_provider_anthropic` patterns
  - Existing `seed_providers` fixture pattern

  **Test scenarios:**
  - Happy path: Create Bedrock provider with region and aws_profile -> read back -> both fields present
  - Happy path: Update Bedrock provider region -> read back -> region changed
  - Happy path: Update Bedrock provider aws_profile -> read back -> stored in metadata
  - Happy path: Create Bedrock provider with aws_access_key_id and aws_secret_access_key -> stored in metadata, marked sensitive
  - Edge case: Create Bedrock provider with no config fields -> uses defaults
  - Edge case: Update only aws_profile without touching region -> region preserved
  - Integration: Create Bedrock provider -> test connection uses saved config -> returns expected result structure

  **Verification:**
  - All new tests pass
  - Existing provider tests continue to pass
  - Test coverage for provider CRUD includes Bedrock

## System-Wide Impact

- **Interaction graph:** The form generator, JS submission, API handler, DB layer, and factory all participate in the config data flow. Changes span all layers but each unit is focused on one seam.
- **Error propagation:** Pydantic's silent field dropping is the core issue. After the fix, unknown fields will be routed to metadata rather than dropped.
- **State lifecycle risks:** Merging metadata (Unit 1) must be additive — never overwrite unrelated metadata keys.
- **API surface parity:** The create and update endpoints both need the same config-to-DB mapping logic.
- **Unchanged invariants:** The env var fallback chain in the factory remains intact. Providers configured solely via env vars continue to work. The `ProviderUpdate` Pydantic model's core fields don't change.

## Risks & Dependencies

| Risk | Mitigation |
|------|------------|
| Removing static templates breaks a provider type's edit form | Dynamic generator already handles all types via schema; verify each type renders correctly |
| Metadata merge overwrites existing keys | Merge strategy: update only keys present in the request, preserve others |
| Factory changes break non-Bedrock providers | Unit 3 only adds a new resolution step after existing steps; fallback chain preserved |
| Sensitive credentials (aws_secret_access_key) stored in metadata JSON | Already the case for `api_key` in the main column; metadata column has same DB-level access. Consider encryption in a follow-up |

## Sources & References

- Related bugfix: `docs/archive/bugfixes/provider-config-fixes.md` — prior provider config ignored bug
- Related bugfix: `docs/archive/bugfixes/v0.2.1-fixes.md` — parameter name mismatch pattern
- Related code: `app/admin/discovery.py:202` — existing `metadata.get("aws_profile")` usage confirms metadata is the intended storage
