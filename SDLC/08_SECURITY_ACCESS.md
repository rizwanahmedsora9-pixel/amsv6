# 08 · Security & Access

> **LIVING DOCUMENT** — see [README THE RULE](README.md).
> New privileged surface or secret handling → update here.

## 1. Authentication

* Flask-Login with **session protection "basic"** (marks — not drops —
  IP+UA changes, so shared-NAT yard PCs survive).
* Login throttling (`app/services/login_throttle.py`), password hashing
  (Werkzeug), legacy `password_plain` purge (`AMS_PURGE_PASSWORD_PLAIN`),
  `root_recovery_code` for recovery flows.
* Cookies: `ams_session`, HttpOnly, SameSite Lax/None+Secure via `AMS_HTTPS`.
* Default admin bootstrap via `DEFAULT_ADMIN_USER` / `DEFAULT_ADMIN_PASSWORD`
  only when no user exists.

## 2. Authorization model

| Layer | Mechanism |
|---|---|
| Role | `root` (mostly disabled via `require_root()`→404), `admin`, `user` |
| Per-user flags | `can_view_stock`, `can_view_daily`, `can_view_history`, module permissions |
| Read-only | `access_mode='read_only'` |
| Endpoint map | `ENDPOINT_PERMISSION_MAP` in `app/services/constants.py` |
| `/api` floor | deny-by-default (audit fix AMS-2026-1119-02) |
| Follow Up gate | **username allowlist** (Adnan Ahmed, tolerant match) — every route 403 otherwise (`app/services/followup_access.py`) |
| Tracking writes | Tasker create/reset/cancel = admin; stage buttons = any signed-in user; Promise reschedule/delete = admin |
| Import/export | admin-only; full-DB sync also gated by `FULL_DB_SYNC_ENABLED` |

## 3. Web hardening

* CSRF tokens per session (form `_csrf_token` / `X-CSRF-Token` header).
* Uploads capped (`MAX_UPLOAD_MB`, default 64), stored in instance temp dirs,
  secure filenames.
* Public QR pages are **signed, single-resource URLs** (bill / client ledger),
  read-only, no session.

## 4. Data protection

* Backups optionally encrypted (AUDIT-111/R16): `AMSENC1` container =
  magic + salt(16) + Fernet token, key = PBKDF2-HMAC-SHA256(passphrase, salt,
  200k). Passphrase lives out-of-band (`AMS_BACKUP_ENCRYPTION_PASSWORD`),
  never in the mailbox with the backup.
* SMTP passwords via env (`AMS_BACKUP_SMTP_PASSWORD`), never persisted in DB.
* Secret key persisted in `instance/secret_key` (mode-safe) when not in env.
* Audit trail: `audit_log`, `accounting_audit_log`, activity tables, module
  event tables (tracking) — attribution via username snapshots.

## 5. Threat notes (accepted/known)

* Root/tenant admin routes exist but return 404 — deliberate single-store
  posture.
* GET-side effects remain a design caveat on some legacy read routes (noted
  in the PRD).
* Anyone with filesystem access to `instance/` owns the data — rely on host
  permissions; use backup encryption when backups leave the host.

---

## Change log (append-only — never rewrite)

- 2026-12-10 · Document created from recursive app study · arena/cad15de0-amsv6 · (initial)
