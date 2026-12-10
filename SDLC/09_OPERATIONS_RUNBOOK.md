# 09 · Operations Runbook

> **LIVING DOCUMENT** — see [README THE RULE](README.md).
> New env var / backup surface / recovery step → update here.

## 1. Run modes

* Dev: `python main.py` (see `LOCAL_RUN.md`).
* Prod: WSGI (`wsgi.py`) — e.g. PythonAnywhere; set `AMS_HTTPS=1` behind TLS.
* Background work is **off by default** in web workers:
  `AMS_ENABLE_BACKGROUND_WORKERS=1` turns on hourly/daily backups and
  auto-reconcile.

## 2. Data files

| File | Purpose |
|---|---|
| `instance/ahmed_cement_v44_fresh.db` | main database |
| `instance/ams_tracking.db` | tracking modules (Tasker/Promises/Follow Up) |
| `instance/ams_tracking.archived-<ts>.db` | archive created when a migration replaces a populated tracking file |
| `instance/secret_key`, `instance/logs/`, `instance/storage/` | secrets, logs, temp |
| `backups/db/` (`BACKUP_DIR`) | maintenance backups (`backup_<ts>/`) |
| `backups/db/` daily files | `ams_db_<ts>.db` (email/download) |

## 3. Backup surfaces (all carry the tracking data inside)

| Surface | Trigger | Artifact |
|---|---|---|
| Daily DB backup | scheduler / Settings → run-now / download | single `ams_db_<ts>.db` (merged tracking tables), optional email + `AMSENC1` encryption |
| Maintenance backup | hourly worker / tools | `backup_<ts>/{database.sqlite3 (merged), uploads/, manifest.json}` |
| Root hourly zip | root backup settings | zip of a maintenance backup |
| `.amsdb` snapshot | Import/Export page or `python -m full_db_sync export` | one portable SQLite file (merged) |

Retention: `BACKUP_RETENTION` (maintenance), `keep_days` (daily),
`keep_history_count` (root zip).

## 4. Restore procedures

1. **Maintenance backup → live** (`tools/maintenance.py restore <dir> --confirm`,
   or app maintenance UI): validates manifest+hashes → pre-restore safety
   backup → restores DB+uploads → **splits tracking tables back into
   `ams_tracking.db`** → rollback path also re-splits from the safety backup.
2. **`.amsdb` snapshot → live** (Import/Export → Full DB import): automatic
   pre-import backup of main **and** tracking files → clean_replace (or
   append) → tracking rows land in `ams_tracking.db`, main file stays free of
   tracking tables.
3. **Old single-file backup copied over the main DB by hand**: next boot
   auto-migrates the embedded tracking tables into `ams_tracking.db`
   (archiving a populated tracking file first). No manual step needed.
4. **Encrypted daily backup**: decrypt with `tools/restore_drill.py` + the
   out-of-band passphrase; the drill verifies the restored view.

## 5. Wipes (data reset)

* Settings → Data Wipe: tick datasets (live preview), type `DELETE SELECTED`
  (or `DELETE ALL DATA` with hard-delete override). Full wipe clears business
  tables **and the tracking database** in one transaction; identity, config
  and system history survive (`PRESERVED_TABLES`).
* Selective "Tasker · Payment Promises · Client Follow Up" target wipes only
  the tracking store.
* Accounts-domain wipe (admin page) resets financial domains only.
* `python -m full_db_sync clean --db … --confirm` clears a database file
  including its tracking store.

## 6. Health & monitoring

* `instance/health_snapshot.json` — boot-time baseline; row-count drops warn
  (`DB_HEALTH_DROP_*`).
* Logs in `instance/logs/` (`AMS_LOG_MAX_BYTES`, `AMS_LOG_BACKUP_COUNT`).
* `/system_report`, `/activity_log`, `/api/audit/financial-integrity` for
  in-app diagnostics; `tools/data_status.py` counts every table.
* Busy contention: retry budget `AMS_BUSY_RETRY_BUDGET_SECONDS`; wipe runs
  set `state.WIPE_IN_PROGRESS` so workers stand down.

## 7. Key environment variables (full list in code: `os.environ.get(...)`)

| Var | Default | Meaning |
|---|---|---|
| `APP_DB_PATH` | `instance/ahmed_cement_v44_fresh.db` | main DB file |
| `TRACKING_DB_PATH` | `<main dir>/ams_tracking.db` | tracking DB file |
| `AMS_SCHEMA_VERSION` | `v44` | schema generation |
| `BACKUP_DIR` | `backups/db` | backup root |
| `AMS_ENABLE_BACKGROUND_WORKERS` | off | backup/reconcile workers |
| `AMS_DAILY_BACKUP_SCHEDULER` | on | daily backup scheduler |
| `AMS_BACKUP_ENCRYPTION_ENABLED` / `_PASSWORD` | off | AMSENC1 email encryption |
| `AMS_BACKUP_SMTP_PASSWORD` | — | SMTP secret (env only) |
| `AMS_HTTPS` | off | secure cookies |
| `PUBLIC_BASE_URL` | — | QR link origin behind proxies |
| `FULL_DB_SYNC_ENABLED` | on | snapshot import/export UI |
| `MAX_UPLOAD_MB` | 64 | upload cap |
| `MIN_FREE_DISK_BYTES` | 100 MB | backup disk floor |
| `DEFAULT_ADMIN_USER` / `_PASSWORD` | Admin | first-run bootstrap only |
| `SQLITE_JOURNAL_MODE` | auto WAL/DELETE | override journal mode |

## 8. Incident quick refs

* **"database is locked"** → `TROUBLESHOOT_500.md`, `PATCH-DB-LOCKED-FIX.md`;
  wait out busy budget; avoid manual file copies while workers run.
* **500 on boot** → `TROUBLESHOOT_500.md`; check `AMS_BOOTSTRAP_ERROR` and logs.
* **Tracking rows "missing"** → check `ams_tracking.db` exists beside the main
  DB; look for `ams_tracking.archived-*.db`; boot logs mention migrations.

---

## Change log (append-only — never rewrite)

- 2026-12-10 · Document created; tracking-database procedures included · arena/cad15de0-amsv6 · (initial)
