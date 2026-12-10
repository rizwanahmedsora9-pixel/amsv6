---
title: ADR-0003 — Release via manifest-verified zip (no CI)
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: accepted
update_triggers: adoption of CI/CD
---

# ADR-0003: Release via manifest-verified zip (no CI)

- **Date:** INFERRED from v5.2/v6 build practice (2026-11-16/19)
- **Status:** Accepted (backfilled); improvement backlog BL-003
- **Context:** solo maintainer, no pipeline config in repo.
- **Decision:** manually built whitelist zip + `MANIFEST_SHA256.txt` + `RELEASE_METADATA.json` + `VERSION`; verification = sha256sum + audit probes.
- **Alternatives considered:** GitHub Actions (backlogged), vendor deploy hooks.
- **Consequences:** human discipline required; regressions only caught by manual `pytest`.
- **Evidence:** `BUILD_INFO.txt`, `MANIFEST_SHA256.txt`, `RELEASE_METADATA.json`, absence of `.github/`.

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Backfilled from release artifacts | AI agent (Arena) | CHG-0001 |
