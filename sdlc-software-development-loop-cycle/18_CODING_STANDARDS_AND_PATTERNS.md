---
title: Coding Standards and Patterns
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: convention/pattern change
---

# 18 · Coding Standards & Patterns (as actually used)

No linter/formatter config in repo (no ruff/flake8/black files — `VERIFIED`). These
conventions are **observed** in code; follow them.

## 1. Layout patterns

- **Blueprint package split:** one domain = package `app/blueprints/<domain>/` with
  `_common.py` (shared helpers) + one file per route group named `_<area>_<route>.py`,
  re-exported in `__init__.py` and wired via `utils/pkg_wire.wire_package`.
  Copy: `app/blueprints/sales/__init__.py`.
- **Feature pack:** standalone module in `blueprints/` with
  `MODULE_CONFIG = {'name', 'url_prefix', 'enabled'}` discovered by `module_loader`.
  Copy: `blueprints/payment_promises.py`.
- **Service extraction:** business logic in `app/services/<domain>.py`; routes stay thin.
- **Constants god-file:** `app/services/constants.py` re-exported by legacy
  `permissions.py` — new code should import from the specific service, not grow this file (`INFERRED` advice).

## 2. Naming

- Files: `snake_case.py`; route files prefixed `_area_action.py`.
- Env vars: `AMS_*` for app behavior, plain names for infra (`BACKUP_DIR`, `PORT`).
- DB: `snake_case` tables, singular (`client`, `grn`); bools `is_*`; money `*_minor` ints.
- Permission flags: `can_<verb>_<noun>`; endpoint map keys = Flask endpoint names.
- Tests: `test_<area>_<behavior>.py`.

## 3. Error handling style

- Domain refusals: raise/flash human messages ("… refused with a message"), never silent
  re-dating (audit fix AMS-2026-1119-04).
- Unhandled: `errors.py` reference code + bounded log + rollback + one retry.
- Diagnostic blocks wrapped so a safety page can never 500 (`CHANGELOG_AMSV6.md` §01).
- `DO:` explain refusals and return operator to their page (EDIT_POLICY).

## 4. Data-access style

- ORM only for reads/writes; explicit transactions around multi-row money ops.
- Void with audit instead of DELETE; rebuild derived rows (`void_rebuild`).
- Idempotency keys on money POSTs.
- Timestamps: `pk_model_now()` naive PK-time (Asia/Karachi) — don't use UTC now() in models.
- `DO` add `*_minor` alongside float amounts for new money columns (pattern since audit).

## 5. Testing style

- App factory with `{'TESTING': True}`; temp `INSTANCE_PATH`; client login helper.
- Assert behavior, not markup, where possible; JS tests are standalone scripts.
- Pin cross-cutting registries with equality tests (`test_tracking_db`).

## 6. Documentation style

- Root `FIXES-YYYY-MM-DD-topic.md` evidence docs for each fix batch (repo habit).
- Living docs in `SDLC/` + this folder: append-only change tables, never rewrite.
- Comments explain **why** (long war-story comments are the norm — keep them).

## 7. Do / Don't

| Do | Don't |
|----|-------|
| Add route → add to `ENDPOINT_PERMISSION_MAP` if protected | leave `/api` routes unmapped (deny-by-default 403s) |
| Classify new tables in `full_wipe.py` registry | add table unknown to wipe (aborts) |
| Use `bill_no` helpers for numbering | invent raw bill strings |
| Keep tracking tables FK-free to masters | add cross-bind FKs |
| Wrap destructive ops in confirm + audit | hard-delete money rows |
| Follow busy-retry (don't add raw sqlite3 writes) | bypass ORM for business writes |
| Append history | rewrite CHANGELOG/ADR/log entries |

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Conventions extracted from code inspection | AI agent (Arena) | CHG-0001 |
