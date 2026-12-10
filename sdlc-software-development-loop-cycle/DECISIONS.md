---
title: Decisions (ADR Index)
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: new ADR
---

# Decisions (ADR Index)

Architecture Decision Records live in [`adr/`](adr/). Never edit an old ADR — supersede it
with a new numbered ADR and note the supersession here.

| ADR | Title | Status | Date |
|-----|-------|--------|------|
| [0000](adr/0000-template.md) | Template | n/a | 2026-12-10 |
| [0001](adr/0001-flask-sqlite-single-store.md) | Flask + SQLite monolith for single-store ERP | Accepted (backfilled) | INFERRED pre-2026 |
| [0002](adr/0002-two-database-tracking-isolation.md) | Separate tracking database (bind `tracking`) | Accepted (backfilled) | 2026-12-10 |
| [0003](adr/0003-no-ci-release-via-manifest-zip.md) | Release via manifest-verified zip (no CI) | Accepted (backfilled); BL-003 to improve | 2026-11 |
| [0004](adr/0004-module-loader-feature-packs.md) | Auto-discovered feature packs with MODULE_CONFIG | Accepted (backfilled) | INFERRED |
| [0005](adr/0005-wipe-table-classification.md) | Classified wipe registry (unknown tables abort) | Accepted (backfilled) | INFERRED |

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Index created | AI agent (Arena) | CHG-0001 |
