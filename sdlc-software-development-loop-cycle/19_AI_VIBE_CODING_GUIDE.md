---
title: AI Vibe Coding Guide
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: AI-agent workflow / repo structure change
---

# 19 · AI Vibe Coding Guide (how AI agents work in this repo)

## 1. Repo brief (load in 60 seconds)

- **What:** AMS v6 — single-store building-materials trading ERP (Flask 3 + SQLite v44,
  server-rendered Jinja, vanilla JS). Money, stock, ledgers, reports, 3 tracking boards.
- **Stack:** Python 3.11+, Flask/Flask-Login/Flask-SQLAlchemy, SQLite (2 files: main +
  `tracking`), Bootstrap 5.3 vendored. No Node, no CI, no Docker.
- **Shape:** `app/__init__.py` factory → `app/hooks.py` guards → blueprints
  (`app/blueprints/*` core groups + `blueprints/*` feature packs) → `app/services/*`
  (96 modules, the real logic) → `models/` (98 tables).
- **Deploy:** PythonAnywhere free tier, `wsgi.py`, cron `tools/maintenance.py`.
- **Rule:** living docs in this folder; see `../AGENTS.md`.

**10 most important files:**
1. `app/__init__.py` — factory/boot/registration
2. `app/hooks.py` — CSRF, permissions, read-only, activity
3. `app/services/permissions.py` + `constants.py` — authz map
4. `app/services/sales_core.py` — sale save + booking allocation
5. `app/services/edit_policy.py` — what may be edited when
6. `models/sales.py` + `models/stock.py` — core entities
7. `app/blueprints/sales/_direct_sales_add_direct_sale.py` — hottest route
8. `app/services/void_rebuild.py` — derived-state rebuild after voids
9. `app/services/tracking_db.py` — two-DB isolation
10. `tests/test_tracking_db.py` — example of pinning cross-cutting invariants

## 2. Golden rules

1. **Read first:** this folder's `README.md` + `01_PRD.md` + the area doc (map in README).
2. **Never touch:** `SDLC/` history entries, root `FIXES-*.md` history, `MANIFEST_SHA256.txt`
   (release artifact), `instance/` (runtime), vendored `static/vendor/`, secret files.
3. **Copy patterns from:** `app/blueprints/sales/` (route file layout),
   `blueprints/payment_promises.py` (feature pack), `tests/test_tasker.py` (test setup).
4. **Naming:** see [18_CODING_STANDARDS](18_CODING_STANDARDS_AND_PATTERNS.md).
5. **Errors:** human-explaining refusals; no silent coercions; wrap diagnostics.
6. **Tests:** add/extend pytest for any behavior change; run the suite.
7. **Money:** use services + `*_minor` + idempotency keys; never raw SQL writes.
8. **After any change:** update affected docs, append `CHANGELOG.md` + `SDLC_LOOP_LOG.md`,
   run `scripts/check_docs.sh` — **never declare done with stale docs** (the rule).

## 3. Read-before-you-write map

| Area | Read first |
|------|-----------|
| Sale/booking/return | 04 §3, 02 BR-005..007, `sales_core.py`, `BOOKING_FIFO_RATE_AND_RETURNS_PLAN.md` |
| GRN/stock | 04 §4, 02 BR-008, `grn_*.py`, `EDIT_POLICY.md` |
| Ledgers | 04 §5, `_client_financial_ledger.py` header comments |
| Accounts/cash | 04 §6, `models/cash.py`, `cash_flow_svc.py` |
| Auth/permissions | 13, `permissions.py`, `hooks.py:428–510`, `constants.py:216+` |
| Schema | 08, `models/*`, `app/migrations/README.md`, `auto_migrate.py` |
| Tracking modules | 04 §9, `tracking_db.py`, `test_tracking_db.py` |
| Import/export | 04 §10, `import_jobs.py`, `full_db_sync/` |
| UI | 10, `templates/layout.html`, `static/ui.js` |
| Deploy/ops | 15, `wsgi.py`, `DEPLOY_PA.md` |

## 4. Safe-change checklist (before you say "done")

- [ ] Targeted tests pass; full `pytest` run (note failures unrelated to you)
- [ ] New routes: permission map entry if protected; urlmap regenerated (09 §6)
- [ ] New tables: `full_wipe.py` classification + `08_DATA_MODEL` updated
- [ ] New env vars: listed in `12_CONFIG` with default
- [ ] Docs affected updated (use [DOC_UPDATE_CHECKLIST](DOC_UPDATE_CHECKLIST.md))
- [ ] `CHANGELOG.md` + `SDLC_LOOP_LOG.md` appended; headers bumped
- [ ] `scripts/check_docs.sh` passes
- [ ] No secrets in any doc or commit

## 5. Prompt-quality checklist

Attach: (a) feature/route/table names from this folder, (b) exact files, (c) the rule text
from `AGENTS.md`, (d) constraints (don't touch X), (e) expected test to prove it.

## 6. Common AI failure modes in *this* codebase

| Failure | Wrong | Right |
|---------|-------|-------|
| Inventing endpoints | guessing REST verbs/paths | read `09_API` + `tools/urlmap.txt`; app uses POST-everything mutations |
| Wrong DB assumptions | joining tracking tables to `client.id` | tracking DB is separate; name snapshots only |
| Growing `constants.py` | dumping new config into the god-file | new service module or specific existing service |
| Ignoring `is_void` | deleting rows | void + rebuild (`void_rebuild.py`) |
| Double-counting cancellations | subtracting `cancelled_qty` twice | plan doc §2A rules |
| WAL "fix" on PA | forcing WAL | PA needs DELETE journal (`wsgi.py:41`) |
| Hallucinated tooling | `npm test`, `docker compose` | `pytest`, `python main.py` only |
| Silent history edits | rewriting CHANGELOG/ADR | append or supersede |
| Skipping doc rule | code-only PR | docs + logs in same task |
| Trusting README alone | README is 6 lines | code + this folder are truth |

## 7. Context-window strategy

| Task type | Feed |
|-----------|------|
| Any task | README + 01_PRD + 19 (this) |
| Feature in one area | + 04 (that section) + 09 + 1–2 source files |
| Bugfix | + 02 rules + `KNOWN_ISSUES` + relevant FIXES-*.md |
| Schema change | + 08 + `models/*` + `app/migrations/` |
| Security | + 13 + `hooks.py` + `permissions.py` |
| Release | + 15 + 14 + `RELEASE_METADATA.json` pattern |

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | AI guide created | AI agent (Arena) | CHG-0001 |
