# 03 · Architecture & Design

> **LIVING DOCUMENT** — see [README THE RULE](README.md).
> Recount module sizes whenever the layout changes.

## 1. Shape

Flask application factory (`app:create_app`) + Flask-SQLAlchemy 3 + SQLite,
with a hybrid blueprint layout:

```
amsv6/
├── main.py / wsgi.py          entry points (dev / WSGI)
├── app/
│   ├── __init__.py            create_app: config, binds, bootstrap, workers
│   ├── hooks.py               CSRF, busy-retry, activity hooks
│   ├── migrations/            NNNN_*.sql auto-migrations (0001–0018)
│   ├── blueprints/            framework-side blueprint groups
│   │   ├── auth.py, core.py, api.py, migration.py
│   │   ├── masters/ sales/ ledgers/ reports/ ops/ misc/ system/
│   └── services/              97 domain service modules (the engine room)
├── blueprints/                feature modules (auto-discovered)
│   ├── tasker/ client_followup/ payment_promises/
│   ├── accounts/ inventory/ import_export/ data_lab.py
│   ├── admin.py, module_template.py (disabled template)
├── models/                    SQLAlchemy models (per-file, 2 binds)
├── utils/                     audit, reconciliation, module_loader, urdu …
├── full_db_sync/              pure-stdlib snapshot engine + tracking helpers
├── templates/  static/        153 Jinja templates, JS/CSS assets
├── tools/                     CLI: maintenance, restore_drill, data_status …
└── tests/                     pytest suite (see 07_TESTING_QA)
```

## 2. Layers and request flow

```
browser ─► Flask route (blueprint / core handlers)
             │  hooks: CSRF → login throttle → busy-retry wrapper
             ▼
          app/services/*  (domain logic: billing, accounting, FIFO, wipes …)
             ▼
          models (SQLAlchemy) ── bind None ──► ahmed_cement_v44_fresh.db
                     └────── bind 'tracking' ► ams_tracking.db
```

* **Module loader** (`utils/module_loader.py`) auto-registers every enabled
  module in `blueprints/` (`module_template` is the disabled example).
* **Services, not fat routes**: legacy ERP core was split into
  `app/services/*` (billing, ledgers, accounting, full_wipe, maintenance …).
* **`models/__base.py`** holds `db`, PK-timestamp helpers and bill-number
  normalisation used across models.
* **Background workers** (opt-in `AMS_ENABLE_BACKGROUND_WORKERS=1`): hourly
  backup worker, auto-reconcile worker, daily backup scheduler; all stand
  down during wipes (`state.WIPE_IN_PROGRESS`).

## 3. Key cross-cutting mechanisms

| Concern | Where | Notes |
|---|---|---|
| AuthN/AuthZ | `app/services/permissions.py`, `app/hooks.py` | roles + `can_*` flags; `/api` deny-by-default |
| CSRF | `app/hooks.py` | per-session token, form/header |
| Errors | `app/services/errors.py` | reference code + bounded log + retry |
| Busy/locks | `app/services/db_busy.py`, `locks.py` | retry budget, write-lock budget |
| Audit | `utils/audit.py`, `activity_capture.py` | audit_log + activity tables |
| Health | `app/services/health.py` | pre/post-bootstrap guard, snapshot baseline |
| Schema boot | `app/services/schema.py` | create_all, tracking migration, column ensure, defaults |
| Auto-migrate | `app/services/auto_migrate.py` | numbered SQL files, idempotent |
| Backup | `app/services/maintenance.py`, `daily_backup.py` | see 09_OPERATIONS_RUNBOOK |
| Wipe | `app/services/full_wipe.py`, `wipe.py` | classified tables, atomic reset |
| Snapshots | `full_db_sync/engine.py` (+`tracking.py`) | stdlib, portable, CLI+UI |
| Bilingual docs | `app/services/bilingual.py`, `bill_urdu.py`, `urdu_*` | receipts/ledgers |

## 4. Data isolation by design

* Tracking modules (Tasker, Payment Promises, Client Follow Up) use the
  SQLAlchemy bind **`tracking`** → `ams_tracking.db`. No cross-bind foreign
  keys; name snapshots instead of FKs to masters (see
  [04_DATABASE_DESIGN](04_DATABASE_DESIGN.md)).
* Public QR pages read via signed URLs with a narrow, explicit surface.

## 5. Boot sequence (`create_app`)

1. Resolve paths/env (instance dir, `APP_DB_PATH`, journal mode).
2. `ensure_instance_runtime` + `ensure_tracking_runtime` (files/pragma).
3. Config: SQLAlchemy URI + binds, backup/upload dirs, cookie policy.
4. `db.init_app` → error handling → FK pragma listeners (every engine).
5. Login manager, module loading, blueprint registration.
6. Bootstrap: v44 SQL bundle (optional) → `_bootstrap_database`
   (create_all → **tracking migration** → column ensure → defaults/admin →
   accounting backfills → indexes) → health check → warm caches.

## 6. Design decisions on record

* One SQLite file per store (main + tracking) instead of shared tables —
  physical isolation so tracking data can never mix with business data
  (FIXES-2026-12-10).
* Backup artifacts stay **single files** (tracking tables folded in at
  backup time, split out on restore) — no format change for emails/tools.
* Deletes in domain code are explicit and classified (see full_wipe
  registries) — unknown tables abort a full wipe rather than being dropped.

---

## Change log (append-only — never rewrite)

- 2026-12-10 · Document created from recursive app study · arena/cad15de0-amsv6 · (initial)
