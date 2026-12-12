---
title: API and Interface Specification
doc_version: 1.0.3
last_updated: 2026-12-12
owner: UNVERIFIED
status: living
update_triggers: endpoint/route/CLI/webhook/event contract change
---

# 09 · API & Interface Specification

**666 URL rules** measured 2026-12-10 by booting `create_app()` and reading
`app.url_map` (matches `../SDLC/05_API_ROUTES.md` count). This doc specifies the
*contract families*; the exhaustive per-route inventory is `tools/urlmap.txt`
(619 lines, generated) — regenerate after route changes (snippet in §6).

## 1. Interface surfaces

| Surface | Count | Auth | Notes |
|---------|------:|------|-------|
| Server-rendered HTML pages | majority of 666 | session login (`/login`) | Jinja + flash; sidebar-driven nav |
| JSON APIs `/api/*` (app) | 46 | login + **deny-by-default permission floor** | `{ok: ...}` / `{error: ...}` shapes |
| Module JSON APIs (`/tasker/api/*`, `/payment-promises/api/*`, `/client-follow-up/api/*`, `/accounts/api/*`) | ~60 | login + module permission | Tasker/Promises/FollowUp use alarm-state polling |
| Public token pages (no login) | 6 | signed token | `/c/<token>` client ledger QR, `/b/<token>[.pdf]` bill verify (`_bills_verify.py:29–65`) |
| Static/upload | `/static/<path>`, `/uploads/<path:filename>` | static public; uploads: login-gated (`misc/extra.py:109`) | |
| CLI | `python main.py`, `python tools/maintenance.py …`, `tools/restore_drill.py`, `tools/data_status.py` | local shell | see 15_DEVOPS |

## 2. Conventions

- **Methods:** GET = page/read; POST = all mutations (no PUT/DELETE routes in app blueprints).
- **CSRF:** every mutating request needs `_csrf_token` form field or `X-CSRF-Token`
  header, compared with `secrets.compare_digest` (`app/hooks.py:367–394`). Login form
  included. Skip only in `TESTING` unless `AMS_CSRF_ALWAYS`.
- **JSON success:** `{"ok": true, ...}`; failure: `{"error": "..."}` (HTTP 400/403) or
  flash+redirect for HTML.
- **Permissions:** endpoint→permission mapping in `ENDPOINT_PERMISSION_MAP`
  (`app/services/constants.py:216`); `/api` blueprint has a deny-by-default floor
  (audit fix AMS-2026-1119-02, `app/blueprints/api.py`). Admin/root bypass.
- **Read-only users:** any POST/PUT/PATCH/DELETE blocked (403) by `app/hooks.py:476`.
- **Busy retry:** mutating routes wrapped by `install_busy_retry` (`app/__init__.py:331`)
  — waits out SQLite locks instead of 500.
- **Rate limiting:** none per-route; login throttle only (`login_throttle.py`: 5 fails /
  15 min per (ip, username)).

## 3. Key JSON endpoints (representative — full list in urlmap.txt)

| Method | Path | Auth/perm | Request | Response |
|--------|------|-----------|---------|----------|
| GET | `/api/health` | any | — | health JSON (module `api`) |
| GET | `/api/clients/search?q=` | login | query | client matches |
| GET | `/api/suppliers/search?q=` | login | query | supplier matches |
| GET | `/api/delivery_persons/search` | login | query | person matches |
| GET | `/api/material_next_code` | login | — | next material code |
| GET | `/api/client_next_code` | login | — | next client code |
| GET | `/api/last_sold_price?...` | login | product | last sold price |
| GET | `/api/client_booking_status/<client_code>` | login | code, optional `exclude_sale_id` | booked/delivered/returned per material + latest rate (`api.py:34`); `exclude_sale_id` (edit forms only) excludes that sale's own entries/allocations so the balance matches what the edit handler computes |
| GET | `/api/check_bill/<path:bill_no>` | login | bill no | collision info (`api.py:496`) |
| GET | `/api/ledger_revision` | login | — | change token for live reload |
| GET | `/api/grn_consumption` | login | — | GRN consumption data (`api.py:434`) |
| GET | `/api/notifications/due` (+`/ack`) | `can_manage_notifications` | — | due-bill reminders (`api.py:332,369`) |
| GET | `/api/activity/heartbeat`, `/api/activity/state` | login | — | presence (`logs.py:363,384`) |
| GET | `/api/audit/financial-integrity` | admin | — | integrity sweep (`api.py:583`) |
| GET | `/api/supplier_balance/<int:id>` | login | id | balance (`api.py:566`) |
| GET | `/api/ui/theme` | login | — | theme (`api.py:19`) |
| GET/POST | `/tasker/api/tasks` (+`/<id>`, `/action`, `/delete`, `/open_sale`, `/reset_deadline`, `/bulk_delete`) | login | JSON | Tasker CRUD (`blueprints/tasker/api.py`) |
| GET | `/tasker/api/alarm_state`, `/board`, `/cleanup`, `/tabs` | login | — | board/alarm polling |
| GET/POST | `/payment-promises/api/promises*` | login | JSON | promise CRUD |
| GET | `/client-follow-up/api/board`, `/notes*`, `/tabs*` | login (allowlist 403 others) | JSON | follow-up board |
| POST | `/import_export/upload`, `/uploads/<id>/start`, `/jobs/<id>/cancel` | admin-ish | multipart/JSON | import job lifecycle (`app/services/import_jobs.py:105–311`) |
| GET | `/import_export/jobs/<id>/progress` | login | — | progress snapshot |
| GET | `/full_db_export` / POST `/full_db_import` | admin/root | file | `.amsdb` snapshot round-trip |
| GET | `/c/<token>` | signed token | — | public client ledger page (`_client_ledger_qr.py:362`) |
| GET | `/ledger/<int:client_id>/material-analysis/print` | `can_view_client_ledger` | `report=category\|material` (default `category`), `lang=ur\|en` (default `ur` = approved Urdu bill sheet; `en` = English A4), `format=html` (force the browser print page), `auto=0\|1` (default `1`) | printable Material Analysis sheet — same `build_client_material_analysis` aggregation as the tab (`_client_material_analysis_print.py` → `urdu_material_analysis.py` / `client_material_analysis_print.html`); PDF when Nastaleeq shaping is available, else the same drawing as an HTML print page; `no-store` |
| GET | `/b/<token>` (+`.pdf`) | signed token | — | public bill verify page/PDF |

## 4. HTML page groups (by module, route counts measured)

| Group | Rules | Notable pages |
|-------|------:|---------------|
| accounts | 67 | dashboard, register, ledger, reconcile, loans, KPIs |
| api | 46 | (JSON only) |
| import_export | 33 | center, full raw, full DB, templates |
| settings | 28 | settings, activity, sessions |
| notifications | 26 | due/upcoming/bill detail |
| tenants | 20 | **effectively disabled** (`require_root()`→404, `permissions.py:78`) |
| inventory | 17 | stock, GRN wizard, cement conversion, lost ledger |
| tasker | 15 | board + APIs |
| legacy-migration | 14 | upload/run/dry-run/import/errors.xlsx |
| client-follow-up | 14 | board + APIs |
| root | 14 | recovery, backup settings |
| sales & bills | ~60 | direct sales, bookings, returns, pending bills, view/download/verify |
| masters | ~42 | clients, suppliers, materials, services, delivery persons |
| ledgers | ~24 | client/financial/decision/material/delivery-person |
| reports | ~24 | profit, cash flow, daily recon, tracker, payables |
| system | 42 | logs, sidebar, daily backup, tenants |
| misc | 45 | wipe, system report, users, terms, pending helpers |
| (core/login/…) | remainder | `/`, `/login`, `/logout` |

## 5. Events / jobs / webhooks

- **No inbound webhooks** and **no message queue** (`VERIFIED`: none in repo).
- **Background jobs** (only when `AMS_ENABLE_BACKGROUND_WORKERS=1`, i.e. dev `main.py`):
  hourly backup worker, auto-reconcile, daily backup scheduler — all gated by
  `state.WIPE_IN_PROGRESS`; production runs them via cron → `tools/maintenance.py backup-daily` (`wsgi.py:24–33`).
- **Presence heartbeat:** browser POSTs `/api/activity/heartbeat` (interval set in JS).
- **Alarm polling:** Tasker/Promises/FollowUp pages poll `alarm_state` endpoints (`static/tasker_alarm.js`, `payment_promises_siren.js` tests).

## 6. Regenerating the inventory

```bash
.venv/bin/python - <<'PY'
from app import create_app
app = create_app({'TESTING': True})
for r in sorted(app.url_map.iter_rules(), key=lambda r: str(r)):
    print(f"{str(r):60s} {r.endpoint:45s} {sorted(r.methods - {'HEAD','OPTIONS'})}")
print("total", len(app.url_map._rules))
PY
```

(Or `tools/urlmap.py` — note it hardcodes `/home/user/AMS` path; fix path before use.)

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Initial API spec: 666 routes measured, contract families, regeneration snippet | AI agent (Arena) | CHG-0001 |
| 2026-12-11 | Material Analysis print route documented | AI agent (Arena) | CHG-0003 |
| 2026-12-12 | `/api/client_booking_status` gained optional `exclude_sale_id` (edit-form view) | AI agent (Arena) | CHG-0007 |
