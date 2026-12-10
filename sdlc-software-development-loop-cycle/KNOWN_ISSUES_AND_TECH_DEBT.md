---
title: Known Issues and Tech Debt
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: bug/debt found or resolved
---

# Known Issues & Tech Debt

Append-only. When resolved, move the row to §Resolved (keep the ID; never delete).

## Open

| ID | Sev | Issue | Evidence | Suggested fix |
|----|-----|-------|----------|---------------|
| KI-001 | MED | 2 tests fail: missing fixture `OLD DATABASES …/AMS_FULL_20261116-044312.amsdb` (only 2026-12-09 snapshot present) | suite run 2026-12-10 | restore fixture or re-point tests (BL-002) |
| KI-002 | MED | Booking FIFO exact-rate display not wired; status API picks latest rate w/o deterministic tie-break | `BOOKING_FIFO…PLAN.md` §2 | ship plan phases |
| KI-003 | LOW | `app/services/wipe.py:364` TODO — further ledger consistency fixes | code comment | extend wipe rebuild registry |
| KI-004 | MED | God-modules: `profit_loss.py` 3850 l, `cash.py` blueprint 1969 l, `_client_financial_ledger.py` 1480 l, `constants.py` 635 l | `wc -l` | incremental extraction (refactor safely, P3) |
| KI-005 | MED | `user.password_plain` column retained; purged only opportunistically | `models/core.py:57`, `schema.py:878` | backfill purge + drop |
| KI-006 | LOW | `tests/run_all.py` + `tests/README.md` referenced by `LOCAL_RUN.md` but absent | file listing | restore or fix docs |
| KI-007 | LOW | `tools/urlmap.py` hardcodes `/home/user/AMS` sys.path | `tools/_urlmap.py:2` | make path-relative |
| KI-008 | LOW | 7 skipped tests — reasons not documented in suite output | run log | annotate skip markers |
| KI-009 | MED | No CI; suite must be run by hand | no `.github/` | BL-003 |
| KI-010 | LOW | `module_template` example pack ships enabled=False but still in tree (confusing) | `module_template.py` | move to `docs/examples/` |
| KI-011 | MED | Root has 40+ working docs (FIXES/PLAN/AUDIT) with no index; discovery burden | repo listing | index in 21_ROADMAP or root README |
| KI-012 | LOW | Google OAuth columns unused | `models/core.py:119–124` | confirm intent (Open Q2) |

## Resolved (keep IDs; append resolution note)

| ID | Issue | Resolved |
|----|-------|----------|
| — | (none yet in this folder) | |

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | 12 issues recorded from study + suite run | AI agent (Arena) | CHG-0001 |
