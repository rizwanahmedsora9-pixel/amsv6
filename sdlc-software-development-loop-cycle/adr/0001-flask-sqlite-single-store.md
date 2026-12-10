---
title: ADR-0001 — Flask + SQLite monolith for single-store ERP
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: accepted
update_triggers: supersede with new ADR if stack changes
---

# ADR-0001: Flask + SQLite monolith for single-store ERP

- **Date:** INFERRED pre-2026 (stack present in all builds; lock file generated 2026-11-16)
- **Status:** Accepted (backfilled 2026-12-10)
- **Context:** one shop, low concurrency, zero-ops hosting on PythonAnywhere free tier.
- **Decision:** Python/Flask application factory + SQLite file DB + server-rendered Jinja; no separate DB server, no Node build.
- **Alternatives considered:** Django (heavier), Postgres (ops cost), SPA (build chain) — `INFERRED` as not chosen.
- **Consequences:** simple deploys; single-writer lock contention handled by busy-retry; scaling = vertical only.
- **Evidence:** `requirements.txt`, `app/__init__.py`, `DEPLOY_PA.md`, `wsgi.py`.

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Backfilled from code evidence | AI agent (Arena) | CHG-0001 |
