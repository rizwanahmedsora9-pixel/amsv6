---
title: ADR-0005 — Classified wipe registry (unknown tables abort)
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: accepted
update_triggers: wipe strategy change
---

# ADR-0005: Classified wipe registry (unknown tables abort)

- **Date:** INFERRED (pre-2026 audit era)
- **Status:** Accepted (backfilled)
- **Context:** destructive "reset data" tooling must never drop unknown/new tables blindly.
- **Decision:** every table classified BUSINESS / PRESERVED / TRACKING in `app/services/full_wipe.py`; unknown table ⇒ wipe aborts.
- **Consequences:** adding a table requires classifying it in the same change (rule in SDLC/04 header).
- **Evidence:** `app/services/full_wipe.py`, `SDLC/04_DATABASE_DESIGN.md` header.

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Backfilled from wipe registry | AI agent (Arena) | CHG-0001 |
