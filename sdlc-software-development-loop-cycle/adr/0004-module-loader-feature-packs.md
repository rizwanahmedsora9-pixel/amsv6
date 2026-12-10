---
title: ADR-0004 — Auto-discovered feature packs with MODULE_CONFIG
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: accepted
update_triggers: loader behavior change
---

# ADR-0004: Auto-discovered feature packs (`blueprints/` + MODULE_CONFIG)

- **Date:** INFERRED (pattern mature across tasker/accounts/import_export)
- **Status:** Accepted (backfilled)
- **Context:** need to add whole features without editing the factory.
- **Decision:** `utils/module_loader.py` imports every non-underscore module in `blueprints/`, registers Blueprint objects at `url_prefix = /{name}` or `MODULE_CONFIG['url_prefix']`; `enabled: False` skips (module_template).
- **Consequences:** core blueprints registered first to protect short URLs (`app/__init__.py:283`); new packs must avoid endpoint-name collisions.
- **Evidence:** `utils/module_loader.py:19–75`, `blueprints/module_template.py:24`.

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Backfilled from loader code | AI agent (Arena) | CHG-0001 |
