---
title: Observability and Operations
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: logging/metrics/alert/runbook change
---

# 16 · Observability & Operations

## 1. Logging

| Stream | Where | Config |
|--------|-------|--------|
| App log | `instance/` rotating file via `_configure_logging` (`app/__init__.py`) | `AMS_LOG_MAX_BYTES`, `AMS_LOG_BACKUP_COUNT` |
| Error log (bounded, reference codes) | `errors.py` listener | `ERROR_LOG_MAX_BYTES`, `ERROR_LOG_BACKUP_COUNT` |
| Request summary | `hooks.py::_log_request_summary` (after_request) | one line per request: IP, method, path, status, ms |
| Server log browser | `/logs/server/download/<filename>` (admin) | `system/logs.py:344` |
| Security log | `logging.getLogger('security')` — CSRF rejections | `hooks.py:391` |

## 2. In-app observability surfaces

- **`/logs` center** (7 routes): tabs for entries, errors, users, import/export, server,
  activity summary (`templates/logs/*`, `system/logs.py`).
- **Activity log**: `activity_event` (category/result/module/action/entity/amount/JSON
  before-after) + `activity_session` presence (`activity_capture.py`, `/settings/activity`).
- **Audit**: `audit_log` (generic), `accounting_audit_log` (money with before/after minor
  amounts), `future_account_audit_log`.
- **Health**: `health.py` — pre/post bootstrap guard, drop-ratio baseline in
  `health_snapshot.json`, exposed at `/api/health` and `/debug/db` (admin).
- **System report** `/system_report`: integrity detectors (missing receivable, orphan
  receipt, paid-without-receipt, stock) — the shop's "is my data OK" page.
- **Import jobs**: live progress endpoints.

## 3. Metrics, alerts, SLOs

- **No external metrics/alerting** (no Prometheus/Sentry). `VERIFIED`
- **De-facto alerts:** browser-side alarm polling (Tasker/Promises/FollowUp siren),
  notification due-bills page, backup email failure statuses (`daily_db_backup_history`).
- **SLOs:** `UNVERIFIED` — none defined. Recommendation: backup-success check weekly,
  disk floor alert via `MIN_FREE_DISK_BYTES` guard (exists as code, alerting `INFERRED`).

## 4. Incident runbooks (condensed from repo docs)

| Symptom | Runbook |
|---------|---------|
| HTTP 500 everywhere | `TROUBLESHOOT_500.md`; check `/debug/recent_errors`, startup traceback served by `wsgi.py`; DB health snapshot |
| "database is locked" | `PATCH-DB-LOCKED-FIX.md`; busy-retry budget envs; ensure only 1 worker (`DEPLOY_PA.md` §6) |
| Data suspected lost | `DATA-LOSS-AUDIT.md`, `/system_report` detectors, `DATA_RESET.md` (dangerous) |
| Backup failed | `/settings/daily-backup` history; `daily_db_backup_history.email_status`; cron check |
| Need to restore | `tools/restore_drill.py` (test), PA file replace per `DEPLOY_PA.md` |
| Upload/import failing | `MAX_UPLOAD_MB`, PA free-tier limits (`DEPLOY_PA.md` §6a) |
| QR links wrong | `Settings.public_base_url` / `PUBLIC_BASE_URL`, `DEPLOY_QR_DOWNLOADS.md` |

## 5. Daily/weekly ops checklist

- Daily: backup history green (`last_status`), recon board cleared, notifications triaged.
- Weekly: `tools/data_status.py`, spot `/system_report` (Sync Issues 0), restore drill monthly.
- After deploy: login smoke, suite run, manifest verify.

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Observability + runbooks documented | AI agent (Arena) | CHG-0001 |
