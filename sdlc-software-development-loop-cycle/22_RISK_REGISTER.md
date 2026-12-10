---
title: Risk Register
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: new/changed risk
---

# 22 · Risk Register

Likelihood/Impact: L/M/H. Owner `UNVERIFIED` (assume repo maintainer).

| ID | Risk | L | I | Mitigation (existing) | Residual / action | Evidence |
|----|------|---|---|----------------------|-------------------|----------|
| R-001 | Single-host data loss (PA disk) — backups are email attachments only | M | H | daily backup, keep 3, restore drill | `UNVERIFIED` offsite copy; add second destination | `daily_backup.py`, `DEPLOY_PA.md` |
| R-002 | SQLite lock contention →500s on writes | M | M | busy-retry, 15 s timeout, single worker rule | monitor error log | `db_busy.py`, `PATCH-DB-LOCKED-FIX.md` |
| R-003 | Default admin creds unchanged in prod | M | H | login throttle | force rotate (BL-004) | SEC-001 |
| R-004 | Booking FIFO mismatch: display rate ≠ saved allocation | H | M | plan doc warns; tests for aggregates | ship BL-001 or fix display | plan doc §2 |
| R-005 | No CI — regressions ship unnoticed | H | M | manual suite + audit probes | BL-003 | 15 §1 |
| R-006 | 2 red tests normalize "suite not green" | H | L | fixture documented | BL-002 | 14 §2 |
| R-007 | Money stored in float columns alongside minor ints — rounding drift | M | M | `*_minor` ints pattern, Decimal in services | audit remaining float-only paths | `models/*` |
| R-008 | Free-tier outage / PA limits block counter sales | M | H | local test install path (`LOCAL_RUN.md`) | document manual fallback runbook | `DEPLOY_PA.md` |
| R-009 | God-modules (`profit_loss.py` 3850 l) break under parallel edits | H | M | services layer exists | incremental extraction (BL-…/18) | wc -l |
| R-010 | Public QR token leak ⇒ ledger visibility | L | M | signed tokens, hash+salt at rest | token rotation story `UNVERIFIED` | `_client_ledger_qr.py` |
| R-011 | Wipe routes abused by privileged account | L | H | admin-only, preview, registry guards | audit_log review | `full_wipe.py` |
| R-012 | Stale vendored JS (Bootstrap 5.3.0) with unpatched CVEs | M | L | static, no runtime exposure beyond XSS surface | periodic vendor refresh | `static/vendor/` |
| R-013 | P&L reads *current* booking rates ⇒ historical reports change when rates edit | H | M | BR-006 rate-lock planned (unenforced) | enforce (BL-001) | plan doc §3.4 |
| R-014 | Two doc systems (`SDLC/` vs this folder) drift | M | M | both living-ruled | decide retirement (L-012) | README §relationship |
| R-015 | Single developer bus-factor | M | H | extensive root docs + this system | onboarding (17) | repo shape |

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | 15 risks registered from study | AI agent (Arena) | CHG-0001 |
