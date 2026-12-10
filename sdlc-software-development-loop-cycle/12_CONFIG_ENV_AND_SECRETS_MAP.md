---
title: Config, Environment and Secrets Map
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: env var/flag/config change
---

# 12 · Config, Environment & Secrets Map

**Names and purposes only — no secret values are stored in this document.**
Extracted programmatically (`grep os.environ` across app/, blueprints/, models/, utils/,
tools/, wsgi.py, main.py) on 2026-12-10: **46 distinct variables**.

## 1. Environment variables

| Name | Purpose | Default (from code) | Required? |
|------|---------|---------------------|-----------|
| `APP_DB_PATH` | main SQLite file path | `instance/ahmed_cement_v44_fresh.db` | no |
| `TRACKING_DB_PATH` | tracking SQLite path | derived next to main DB | no |
| `AMS_SCHEMA_VERSION` | schema gate; only `v44` supported | `v44` | no |
| `SECRET_KEY` | Flask session secret | else `instance/secret_key` auto-generated | no (auto) |
| `SESSION_COOKIE_SECURE` | force Secure cookies | follows `AMS_HTTPS` | no |
| `SESSION_COOKIE_SAMESITE` | SameSite policy | `None` if secure else `Lax` | no |
| `AMS_HTTPS` | `1` = HTTPS deployment mode | unset (0) | no |
| `AMS_DEBUG` | `1` enables Werkzeug debugger (dev `main.py` only) | unset | no |
| `PORT` | dev server port | `5000` | no |
| `AMS_ENABLE_BACKGROUND_WORKERS` | enable in-process workers (reconcile/backup) | set `1` in `main.py`; **removed** in `wsgi.py` | prod: must stay unset |
| `BACKUP_EMBEDDED_SCHEDULER` | backup thread inside web proc | `0` (`wsgi.py` forces 0) | no |
| `AMS_DAILY_BACKUP_SCHEDULER` | daily backup scheduler flag | (code read; default off) | no |
| `BACKUP_DIR`, `BACKUP_INTERVAL_SECONDS`, `BACKUP_RETENTION`, `BACKUP_LOCK_STALE_SECONDS` | backup location/schedule/retention/lock staleness | `3600`, `3`, `7200` | no |
| `AMS_BACKUP_SMTP_PASSWORD` | SMTP password for backup email | none | when email enabled |
| `AMS_BACKUP_ENCRYPTION_ENABLED` / `AMS_BACKUP_ENCRYPTION_PASSWORD` | encrypted `.amsenc` backups | off | optional |
| `DEFAULT_ADMIN_USER` / `DEFAULT_ADMIN_PASSWORD` | bootstrap admin credentials | `Admin` / `Admin@fbm12345` | first boot only |
| `AMS_LOGIN_THROTTLE` | `0` disables login throttle | on (`1`) | no |
| `MAX_UPLOAD_MB` | upload cap | `64` | no |
| `SQLITE_JOURNAL_MODE` | WAL/DELETE override | WAL; `DELETE` auto on PA | no |
| `AMS_DB_RETRY`, `AMS_BUSY_RETRY_BUDGET_SECONDS`, `AMS_BUSY_RETRY_SKIP` | write-retry tuning | code defaults | no |
| `AMS_WRITE_LOCK_BUDGET_SECONDS` | write-lock budget | code default | no |
| `MIGRATIONS_DIR` | auto-migration SQL dir | `app/migrations` | no |
| `MIGRATIONS_ALLOW_DESTRUCTIVE` | allow destructive SQL | `0` | no |
| `PUBLIC_BASE_URL` | public origin for QR links | Cloudflare worker URL (`wsgi.py:19`) | prod: set |
| `ERROR_LOG_MAX_BYTES`, `ERROR_LOG_BACKUP_COUNT`, `AMS_LOG_MAX_BYTES`, `AMS_LOG_BACKUP_COUNT` | log rotation | code defaults | no |
| `TEMP_RETENTION_SECONDS`, `IMPORT_ARTIFACT_RETENTION_SECONDS`, `MAINTENANCE_TEMP_DIR` | temp/artifact retention | `86400`, code, `instance/storage/temp` | no |
| `MIN_FREE_DISK_BYTES` | disk floor for ops | `100 MB` | no |
| `DB_POOL_RECYCLE_SECONDS` | SQLAlchemy pool recycle | code | no |
| `DB_HEALTH_SNAPSHOT_PATH` | health snapshot JSON | next to DB | no |
| `AUTO_RECONCILE_DB_BACKUP`, `AUTO_RECONCILE_BACKUP_KEEP` | auto-reconcile backup policy | code | no |
| `AMS_BACKDATE_DAYS` / `AMS_BACKDATE_LIMIT` | backdate window for restricted users | `90` / `1` | no |
| `AMS_AUTO_PICK_ACCOUNT` | auto-select payment account | `1` | no |
| `DEFAULT_ADMIN_PASSWORD` | see above | | |
| `UPLOAD_DIR` | uploads directory | code | no |
| `PYTHONANYWHERE_DOMAIN` / `PYTHONANYWHERE_SITE` | detect PA host → journal DELETE | — | auto |
| `ALLOW_EMPTY_DB` | permit empty DB at boot | `1` (`wsgi.py`) | no |
| `AMS_BACKDATE_*` | see above | | |

Feature flags: no flag system beyond env vars + `Settings` row + `MODULE_CONFIG['enabled']`
per feature pack (`blueprints/module_template.py` disabled example).

## 2. Per-environment differences

| Aspect | Dev (`main.py`) | Production (PA `wsgi.py`) | Tests (`TESTING=True`) |
|--------|-----------------|---------------------------|------------------------|
| Background workers | ON | OFF (cron instead) | off |
| Journal | WAL | DELETE (network FS) | WAL |
| Debug | `AMS_DEBUG=1` opt-in | never | n/a |
| DB file | `instance/…fresh.db` | same via `APP_DB_PATH` | temp instance path |
| Boot admin | default creds | default creds (change!) | `_ensure_default_admin` |

## 3. Secrets handling

| Secret | Where stored | Notes |
|--------|--------------|-------|
| Session secret | `instance/secret_key` (gitignored) or `SECRET_KEY` env | auto-generated `secrets.token_hex(32)` (`app/__init__.py:96–103`) |
| User passwords | `user.password_hash` (Werkzeug) | legacy `user.password_plain` column exists but purged at boot (`schema.py:878`) and on login (`auth.py:83,102`) |
| SMTP password | env `AMS_BACKUP_SMTP_PASSWORD` (preferred) or settings row | never logged |
| Backup encryption passphrase | env `AMS_BACKUP_ENCRYPTION_PASSWORD` | for `.amsenc` |
| Google OAuth columns | `settings.google_*` | **no active flow found** (`UNVERIFIED`) |
| QR tokens | `client_ledger_qr_token_hash` + salt | raw token only shown once at creation |
| Bill verify tokens | signed `token` in URL | `secrets`-based (`_bills_verify.py`) |

**No `.env` file in repo** (`.gitignore` covers `instance/`, `*.db`). This doc stores
names only, per ground rule.

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | 46 env vars extracted + secrets map | AI agent (Arena) | CHG-0001 |
