---
title: DevOps, CI/CD and Deployment
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: pipeline/infra/deploy/release change
---

# 15 · DevOps, CI/CD & Deployment

**No CI/CD in repo** (`VERIFIED`: no `.github/`, Dockerfile, gitlab-ci). Releases are
manual zips with checksum manifests. Git history in this checkout: single squashed
import commit (`1f1fb90 Merge pull request #43`).

## 1. Environments

| Env | How | Notes |
|-----|-----|-------|
| Local dev | `python main.py` → http://127.0.0.1:5000 | workers ON; `LOCAL_RUN.md` |
| Test | pytest (temp DBs) | never touches `instance/` |
| Production | PythonAnywhere free tier, `wsgi.py` | 1 worker, cron task, journal DELETE (`DEPLOY_PA.md`) |
| Public QR origin | Cloudflare Worker `still-base-ac7a…workers.dev` | `wsgi.py:19` |

## 2. Build & release procedure (as practiced — from BUILD_INFO/RELEASE docs)

1. Apply fixes; run test suite + audit probes (86/86 chain etc.).
2. Bump `VERSION` (6.0), write `RELEASE_METADATA.json` (base commit, findings table).
3. Zip whitelist of app files (`amsv6.zip` / `AMS-full-app-<date>-<sha>.zip`).
4. Generate `MANIFEST_SHA256.txt` for verification.
5. Deploy: upload to PA, `pip install -r requirements-lock.txt`, point WSGI at `wsgi.py`.
6. Verify: login, `sha256sum -c MANIFEST_SHA256.txt`.

## 3. Runtime processes

| Process | Command | Schedule |
|---------|---------|----------|
| Web | PA WSGI (`wsgi.py`) | always |
| Daily backup + reconcile | `python tools/maintenance.py backup-daily` | cron on PA (per `wsgi.py:31` comment) |
| Dev server | `python main.py` | manual |
| Restore drill | `python tools/restore_drill.py <file>` | on demand |
| Data status | `python tools/data_status.py` | on demand |

Web process deliberately runs **no background workers** (`wsgi.py:24–33`).

## 4. Database migrations in deploy

- Auto-migrations `app/migrations/0001–0018` apply at boot (idempotent).
- Destructive statements gated by `MIGRATIONS_ALLOW_DESTRUCTIVE=0`.
- v44 baseline: `v44_schema.py` bootstraps fresh DBs; legacy files retired.
- Rollback: restore previous backup (`.amsdb`/`.amsenc`) via tools; **no down-migrations**
  (`INFERRED` risk: schema rollback = restore-only).

## 5. Rollback & hotfix

- **Rollback:** restore DB snapshot + redeploy previous zip (manifest-verified).
- **Hotfix path:** `INFERRED` from `FIXES-2026-MM-DD-*.md` practice: fix → evidence doc
  at repo root → suite run → new zip. No branch/PR automation visible (PR #43 merged on
  GitHub though — `gh` available).
- **Branching:** `INFERRED` single mainline + feature branches (`arena/*`); no protected-
  branch config in repo.

## 6. Runbooks (pointer)

Ops detail lives in [16_OBSERVABILITY](16_OBSERVABILITY_AND_OPERATIONS.md) and repo docs:
`DEPLOY_PA.md` (deploy), `DEPLOY_SAFETY.md`, `DEPLOY_QR_DOWNLOADS.md`, `TROUBLESHOOT_500.md`,
`PATCH-DB-LOCKED-FIX.md`, `DATA_RESET.md`, `PROBLEM_REPORTING.md`, `SDLC/09_OPERATIONS_RUNBOOK.md`.

## 7. Recommendations (gaps)

1. Add CI (GitHub Actions) running `pytest` on PR — currently human-only.
2. Pin Python version in a `.python-version`/runtime.txt for PA parity.
3. Automate manifest generation as a `tools/release.py`.
4. Protect `main` with required checks once CI exists.

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Deployment/release picture documented from build & deploy docs | AI agent (Arena) | CHG-0001 |
