---
title: Security and Privacy
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: auth/permission/security/PII change or new finding
---

# 13 · Security & Privacy

Threat model: internet-facing (PA free tier) shop ERP with money data, LAN yard PCs
(plain HTTP), optional public QR pages. Findings tagged with severity.

## 1. Controls (VERIFIED)

| Area | Control | Evidence |
|------|---------|----------|
| AuthN | Username/password, Werkzeug hash, Flask-Login session (`session_protection='basic'`) | `app/__init__.py:299`, `auth.py` |
| Brute force | 5 fails / 15 min per (IP, username) → 15 min lock, in-process | `login_throttle.py` |
| CSRF | Per-session token, constant-time compare, all mutating methods, login included | `hooks.py:367–394` |
| AuthZ | Role bypass (admin/root) + 30 `can_*` flags + `ENDPOINT_PERMISSION_MAP` + `/api` deny-by-default floor | `permissions.py`, `constants.py:216` |
| Read-only mode | POST/PUT/PATCH/DELETE → 403 | `hooks.py:476` |
| Session cookies | Secure/SameSite policy from env, never from client headers (audit fix R8) | `hooks.py:396+` comment |
| Uploads | `MAX_UPLOAD_MB=64`, `secure_filename` usage | `app/__init__.py:64`, services |
| SQL injection | SQLAlchemy ORM parametrisation throughout | `VERIFIED` (no raw f-string SQL in routes seen) |
| FK integrity | `PRAGMA foreign_keys=ON` every connection | `app/__init__.py:275` |
| Public pages | Narrow token surface `/c/<token>`, `/b/<token>`; no listing | `_client_ledger_qr.py`, `_bills_verify.py` |
| Audit | `audit_log`, `accounting_audit_log`, `activity_event` with actor/IP/session | `utils/audit.py`, `activity_capture.py` |
| Error pages | Reference codes, no stack traces to browser in prod (`wsgi.py` boot exception is the exception — plain-text traceback) | `errors.py`, `wsgi.py:64–77` |
| Debugger | Off unless `AMS_DEBUG=1` (comment: arbitrary code execution risk) | `main.py:21–26` |

## 2. Auth/authz matrix (summary)

| Capability | admin/root | flag-gated user | read-only user |
|------------|:----------:|:---------------:|:--------------:|
| View pages | ✔ | per `can_view_*` | ✔ |
| Mutate data | ✔ | per `can_manage_*` | ✘ (403) |
| `/api/*` JSON | ✔ | mapped flag only | read GETs allowed (`INFERRED` — verify per endpoint) |
| Users/settings/logs | ✔ | `can_access_settings` | view only |
| Wipe/admin tools | ✔ | ✘ | ✘ |
| Tenants | 404 for everyone (disabled) | — | — |

## 3. Findings (append-only; move to resolved, don't delete)

| ID | Sev | Finding | Evidence | Suggested fix |
|----|-----|---------|----------|---------------|
| SEC-001 | HIGH | **Default admin credentials shipped in docs/code** (`Admin / Admin@fbm12345`) | `schema.py:1292`, `LOCAL_RUN.md` | force password change on first login; rotate in prod |
| SEC-002 | MED | **`user.password_plain` column still exists** (purged opportunistically; legacy rows may persist until login/boot purge) | `models/core.py:57`, `schema.py:878` | backfill purge + drop column migration |
| SEC-003 | MED | **No rate limiting on login beyond in-process throttle** — restart clears counters; multi-worker would bypass (single worker today) | `login_throttle.py` docstring | persist counters or accept documented risk |
| SEC-004 | MED | **HTTP LAN mode**: yard PCs use plain HTTP — session cookies unencrypted on LAN | `app/__init__.py:105–115` comments | network isolation assumption; document |
| SEC-005 | MED | **Boot-time traceback served as500 body** if factory fails | `wsgi.py:64–77` | acceptable for debugging; gate behind flag in prod |
| SEC-006 | LOW | **`/debug/db`, `/debug/recent_errors`, `/debug/recent_errors` endpoints exist** — check gating (admin?) | `system/settings.py:5`, `system/extra.py:12` | confirm permission map entry |
| SEC-007 | LOW | **No security headers** (CSP, X-Frame-Options deliberately relaxed for iframe embed) | `hooks.py:167` CORS/iframe hook | document intentional embedding |
| SEC-008 | LOW | **CSRF skipped in TESTING** unless `AMS_CSRF_ALWAYS` | `hooks.py:378` | test-only; ensure never set in prod |
| SEC-009 | INFO | **Dependency CVE review process absent** | repo has no dependabot/CI | periodic manual audit |
| SEC-010 | INFO | **`generate_dummy_data`, `delete_all_data`, wipe routes** exist in prod surface — admin-gated but dangerous | `misc/extra.py:139–145` | confirm permission floor (audit says /api floor only) |

`INFERRED:` overall posture is better than typical small-shop ERPs (CSRF+throttle+audit),
gaps are operational (default creds, HTTP LAN).

## 4. PII map

| Data | Tables | Handling |
|------|--------|----------|
| Client name/phone/address/Urdu name | `client` | business data; exported via XLSX (admin) |
| National ID (FBM rentals) | `fbm_client.identity_card` | sensitive; rentals module `UNVERIFIED` active? |
| User IPs/user-agents/sessions | `user_login_session`, `activity_session` | retained for audit |
| Payment bank details | `payment.bank_name/account_*` | stored plaintext in row (business need) |
| QR tokens | hash+salt only | raw shown once |
| Email addresses | `staff_email`, backup settings | for backup delivery |

Privacy posture: **no third-party analytics/telemetry**; no outbound calls except
configured SMTP (`LOCAL_RUN.md`). Data residency = the PA instance disk + email backups. `VERIFIED`

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Threat model + 10 findings recorded from code study | AI agent (Arena) | CHG-0001 |
