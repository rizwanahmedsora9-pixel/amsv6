---
title: System Architecture
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: architecture/module/boundary/blueprint/boot change
---

# 06 · System Architecture

Flask application-factory ERP, hybrid blueprint layout, SQLite with two physical
databases, server-rendered Jinja frontend. All claims `VERIFIED` against code paths cited.

## 1. C4 — Context

```mermaid
flowchart LR
    staff[Shop staff / owner<br/>browser, LAN + HTTPS] -->|HTTP| ams[AMS v6<br/>Flask + SQLite ERP]
    admin[Administrator<br/>(admin/root roles)] --> ams
    ams --> db[(Main DB<br/>instance/ahmed_cement_v44_fresh.db)]
    ams --> tdb[(Tracking DB<br/>instance/ams_tracking.db)]
    ams -->|SMTP optional| mail[Email provider<br/>daily backup emails]
    ams -->|QR base URL| cf[Cloudflare Worker<br/>public_origin for /c/ and /b/ QRs]
    cron[Scheduled task / cron<br/>tools/maintenance.py] -->|backup-daily| ams
    legacy[Old AMS databases<br/>(.amsdb snapshots)] -->|legacy migration| ams
```

- Public QR URLs use `Settings.public_base_url` defaulting to
  `https://still-base-ac7a.rizwanahmedsora9.workers.dev` (`models/core.py:130`, `wsgi.py:19`).
- Outbound network: SMTP for backups/emails only (`LOCAL_RUN.md`: "makes no outbound
  network calls except when you configure SMTP"). `INFERRED:` no other egress intended.

## 2. C4 — Containers

```mermaid
flowchart TB
    subgraph process [One Python process]
        wsgi[Entry: wsgi.py (PA) / main.py (dev)]
        factory[create_app() — app/__init__.py]
        hooks[Request hooks — app/hooks.py<br/>CSRF · permissions · read-only · activity · busy-retry]
        bps[Blueprints<br/>app/blueprints/* (11 groups, 425 route decorators)<br/>blueprints/* feature packs (auto-loaded)]
        svc[Services layer — app/services/ (96 modules)]
        models[SQLAlchemy models — models/ (18 files, 87 tables)]
    end
    factory --> hooks --> bps --> svc --> models
    wsgi --> factory
    models -->|bind None| db[(Main SQLite)]
    models -->|bind tracking| tdb[(Tracking SQLite)]
    bps -->|module_loader| packs[blueprints/ packs]
```

Measured 2026-12-10: **666 URL rules**, **87 tables**, **153 templates**.

## 3. C4 — Component (blueprint groups)

Registered in `app/__init__.py:283–315` (order matters: core first so short names
are not stolen), then feature packs via `utils/module_loader.py:load_modules` at
`app/__init__.py:317`, then dynamic import-job routes
(`app/services/import_jobs.py:register_import_job_routes`).

| Group | Prefix | Contents (files) |
|-------|--------|------------------|
| core | (none) | `/` index (`app/blueprints/core.py`) |
| auth | (none) | login/logout/root recovery/backup settings (`auth.py`) |
| sales | (none) | bookings, payments, direct sales, returns, bills (`sales/` 30 files) |
| masters | (none) | clients, suppliers, materials, services, delivery persons (`masters/` 28 files) |
| ledgers | (none) | client/financial/decision/delivery-person ledgers, QR (`ledgers/` 17 files) |
| ops | (none) | dispatch, delivery rents, GRN (`ops/` 13 files) |
| reports | (none) | P&L, cash flow, recon, tracker (`reports/` 10 files) |
| api | (none) | JSON API (`api.py`, 46 rules) |
| system | (none) | settings, logs, notifications, backup, sidebar, tenants (`system/` 13 files) |
| misc | (none) | materials helpers, pending bills, users, wipe, terms (`misc/` 16 files) |
| legacy_migration | `/legacy-migration` | migration wizard (`migration.py`) |
| accounts | `/accounts` | 67 rules (`blueprints/accounts/`) |
| inventory | `/inventory` | stock, GRN page, cement conversion, lost ledger (`blueprints/inventory/`) |
| import_export | `/import_export` | 33 rules (`blueprints/import_export/`) |
| tasker | `/tasker` | 15 rules (`blueprints/tasker/`) |
| client_follow_up | `/client-follow-up` | 14 rules (`blueprints/client_followup/`) |
| payment_promises | `/payment-promises` | 8 rules (`blueprints/payment_promises.py`) |
| admin | `/admin` | wipe/rebuild (`blueprints/admin.py`) |
| data_lab | `/data_lab` | CSV corrections (`blueprints/data_lab.py`) |
| module_template | `/module_name` | **disabled** scaffolding (`MODULE_CONFIG['enabled']=False`) |

Blueprint packages split one legacy file into `_<area>_*.py` route files wired by
`utils/pkg_wire.py::wire_package` (e.g. `app/blueprints/sales/__init__.py`).

## 4. Request lifecycle

```mermaid
sequenceDiagram
    participant B as Browser
    participant H as app/hooks.py
    participant R as Route (blueprint)
    participant S as app/services/*
    participant M as models/db
    B->>H: request (POST has _csrf_token / X-CSRF-Token)
    H->>H: CSRF check (before_request :367)
    H->>H: login throttle (login only), permission floor (:428), read-only mode (:476)
    H->>R: dispatch
    R->>S: domain logic (never raw SQL in routes for business rules)
    S->>M: SQLAlchemy (PRAGMA foreign_keys=ON, busy_timeout=15000)
    M-->>S: rows
    S-->>R: result / flash
    R-->>B: Jinja HTML or {ok: ...} JSON
    H->>H: after_request: cache-control, CORS/iframe, activity capture, request log
    Note over H,R: Mutating routes are wrapped by db_busy retry (install_busy_retry, :331)
```

## 5. Boot sequence (`create_app`, `app/__init__.py`)

1. Resolve instance dir, `APP_DB_PATH`, schema version (only `v44` supported, line 44–56).
2. `ensure_instance_runtime` + `ensure_tracking_runtime` (files, journal mode) — lines 66–92.
3. Secret key: `SECRET_KEY` env or `instance/secret_key` (generated once) — lines 96–103.
4. Cookie policy: `SESSION_COOKIE_SECURE`/`AMS_HTTPS` (HTTP LAN support) — lines 105–120.
5. Jinja filters (`bill_label`, `bill_date`, age) — lines 122+.
6. Config: SQLAlchemy URI + `tracking` bind, backup/upload dirs, worker flags — lines 200–246.
7. `db.init_app` → `install_error_handling` → FK/busy_timeout pragma listeners — lines 253–297.
8. LoginManager (`session_protection='basic'`) + `load_user` — lines 299–314.
9. Register 11 core blueprints → `_alias_unprefixed_endpoints` → `load_modules` → `register_hooks` → `install_busy_retry` → import-job routes — lines 315–345.
10. Template bytecode cache + warm-up — lines 347–349.
11. Bootstrap under app context: health guard → `_bootstrap_database` (create_all → tracking migration → column ensure → defaults/admin) → auto-migrations → health snapshot → caches (lines 351–450+).
12. Dev: `main.py` sets `AMS_ENABLE_BACKGROUND_WORKERS=1`; WSGI (`wsgi.py`) pops it and forces rollback journal on PythonAnywhere.

## 6. Deployment topology

| Aspect | Value | Evidence |
|--------|-------|----------|
| Host | PythonAnywhere free tier (1 worker) | `DEPLOY_PA.md:1`, `app/services/login_throttle.py` docstring |
| Public URL | PA domain + Cloudflare Worker origin for QRs | `wsgi.py:19` |
| Process model | Single WSGI thread; scheduled work = separate cron task `python tools/maintenance.py backup-daily` | `wsgi.py:24–33` |
| Journal mode | WAL locally; `DELETE` forced on PA (network /home) | `wsgi.py:41–49` |
| CI/CD | **none in repo** (no `.github/`, no Dockerfile) — manual zip + manifest | `BUILD_INFO.txt`, `MANIFEST_SHA256.txt` |

## 7. Patterns & boundaries

- **Services, not fat routes**: business logic in `app/services/*` (largest: `profit_loss.py` 3850 lines).
- **Feature-pack auto-discovery**: `blueprints/*` with `MODULE_CONFIG` (`enabled: False` respected — `utils/module_loader.py:52`).
- **Two physical DBs, no cross-bind FKs**: tracking tables name-snapshot masters (`models/tasker.py`, `SDLC/04`).
- **Data isolation**: wipe registry classifies BUSINESS/PRESERVED/TRACKING (`app/services/full_wipe.py`).
- **Defense-in-depth hooks**: CSRF → permission floor → read-only → busy-retry.
- **Legacy split**: `permissions.py` still re-exports the old monolith (`app/services/permissions.py:1–76` imports from constants/state).

## 8. Known architectural debts (see KNOWN_ISSUES for full list)

- `permissions.py` / `constants.py` are legacy god-modules (635-line constants) — `INFERRED` refactor candidate.
- Booking FIFO planner (`booking_fifo.py`) not wired into production routes (`BOOKING_FIFO_RATE_AND_RETURNS_PLAN.md:1`).
- `app/blueprints/reports/cash.py` (1969 lines) and `_client_financial_ledger.py` (1480) exceed healthy module size — `INFERRED`.
- Two parallel blueprint roots (`app/blueprints/` vs `blueprints/`) confuse newcomers — intentional but undocumented outside this doc.

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Initial architecture doc from boot/route/model extraction | AI agent (Arena) | CHG-0001 |
