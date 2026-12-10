---
title: ADR-0002 — Separate tracking database (bind 'tracking')
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: accepted
update_triggers: supersede if storage strategy changes
---

# ADR-0002: Separate tracking database (bind `tracking`)

- **Date:** 2026-12-10 (FIXES-2026-12-10-tracking-database-separation.md)
- **Status:** Accepted (backfilled)
- **Context:** Tasker, Payment Promises and Client Follow Up data lived in the business DB; wipes/backups risked mixing domains.
- **Decision:** those 11 tables live in `instance/ams_tracking.db` via SQLAlchemy bind `tracking`; no cross-bind FKs (name snapshots instead); backups merge tables into one artifact, restores split them; wipe clears both.
- **Alternatives considered:** single DB with table prefixes (rejected — physical isolation stronger).
- **Consequences:** two files to back up correctly (handled in `tracking_db.py`); registry must stay in sync (pinned by `tests/test_tracking_db.py`).
- **Evidence:** `app/__init__.py:78–92`, `app/services/tracking_db.py`, `models/tasker.py:24`, `FIXES-2026-12-10-tracking-database-separation.md`.

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Backfilled from same-day change | AI agent (Arena) | CHG-0001 |
