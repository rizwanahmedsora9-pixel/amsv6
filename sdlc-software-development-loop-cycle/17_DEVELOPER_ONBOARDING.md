---
title: Developer Onboarding
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: setup/command/convention change
---

# 17 · Developer Onboarding (setup from zero)

## 1. Prerequisites

- Python **3.11+** (tested by team on 3.13; this checkout verified on 3.11), git.
- No Node.js required.
- ~150 MB disk.

## 2. First run (5 minutes)

```bash
git clone <repo> && cd amsv6
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt pytest     # core + tests
python main.py                             # dev server, background workers ON
# open http://127.0.0.1:5000
# login Admin / Admin@fbm12345  → change immediately (Settings → Users)
```

First boot creates `instance/` (DB `ahmed_cement_v44_fresh.db`, `secret_key`, logs).
Delete `instance/` to reset locally (never in prod!).

Optional extras: `requirements-pdf.txt` (PDF receipts), `-crypto` (encrypted backups),
`-data` (pandas exports), `-dev` (full test stack incl. pymupdf).

## 3. Essential commands

| Task | Command |
|------|---------|
| Run tests | `.venv/bin/python -m pytest` (see [14_TEST_STRATEGY](14_TEST_STRATEGY_AND_QA.md)) |
| Dev server | `python main.py` |
| Route inventory | snippet in [09_API §6](09_API_AND_INTERFACE_SPEC.md) |
| Daily backup (sim) | `python tools/maintenance.py backup-daily` |
| Restore drill | `python tools/restore_drill.py <backup.amsenc>` |
| Data status | `python tools/data_status.py` |
| Append SDLC entry (legacy) | `python tools/sdlc_append.py "what changed" --ref "PR #n" --files 01_PRD.md` |
| Doc check (this folder) | `sdlc-software-development-loop-cycle/scripts/check_docs.sh` |

## 4. Folder guide

```
app/                 framework side: create_app, hooks, blueprints (11 groups), services (96), migrations
blueprints/          auto-discovered feature packs (tasker, accounts, import_export, …)
models/              SQLAlchemy models (2 binds) — 18 files
utils/               audit, money, module_loader, pkg_wire, sessions, …
full_db_sync/        stdlib snapshot engine (.amsdb)
templates/ static/   Jinja (153) + vanilla JS/CSS (25) + vendored libs
tools/               CLI ops (maintenance, e2e probes, urlmap, sdlc_append)
tests/               pytest suite
SDLC/                legacy living docs (still valid)
sdlc-software-development-loop-cycle/   ← this system (canonical)
FIXES-*.md, *_PLAN.md, DEPLOY_*.md      root-level working docs (evidence sources)
```

## 5. Day-to-day workflow

1. Read [README](README.md) + `01_PRD.md` + area docs (**the rule** in `../AGENTS.md`).
2. Find the feature in [04_FEATURE_CATALOG](04_FEATURE_CATALOG.md); routes in 09.
3. Change code → run targeted tests → full suite for big changes.
4. Update affected docs + append `CHANGELOG.md` & `SDLC_LOOP_LOG.md`; run `scripts/check_docs.sh`.
5. Commit with message referencing CHANGELOG id (`CHG-…`).

## 6. Common pitfalls

- Editing a route but forgetting `ENDPOINT_PERMISSION_MAP` for `/api` or protected pages.
- Assuming WAL on PA — it's DELETE there (network FS); don't "fix" journal mode blindly.
- Double-subtracting `cancelled_qty` (see plan doc §2A).
- Putting tracking-module FKs to masters — forbidden; use name snapshots.
- Running two web workers (PA) → lock contention.
- Touching `SDLC/` docs without this folder (or vice versa) → drift; update both or migrate first.
- Expecting `tests/run_all.py` — not in this checkout.

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Onboarding guide written; commands verified in session | AI agent (Arena) | CHG-0001 |
