# 05 · API & Routes (interface surface)

> **LIVING DOCUMENT** — see [README THE RULE](README.md).
> **New route → count it here** (regenerate the inventory with the snippet at
> the bottom and update the table).

## 1. Inventory (measured 2026-12-10, v6.0)

**Total: 666 routes** across 20 endpoint groups.

| Endpoint group | Routes | Covers |
|---|---:|---|
| (core) legacy handlers | 259 | dashboard, clients/materials/sales/payments forms & lists, most `/api/*` lookups, notifications, settings posts |
| accounts | 67 | financial accounts, transactions, reconciliations, loan register, cash day boards |
| misc | 45 | data wipe flows, system report, pending, terms, users/settings, materials helpers |
| masters | 42 | clients/suppliers/materials/services/delivery-person masters |
| system | 42 | logs, notifications admin, daily backup settings, tenants (disabled), sidebar, settings pages |
| sales | 32 | bookings, direct sales, returns, bills, void/unvoid, waivers |
| import_export | 24 | full-raw XLSX, full DB snapshots, templates, preview, transfer |
| ledgers | 24 | client/supplier ledgers, financial ledger, clearance |
| reports | 24 | P&L, decision ledger, daily transactions, tracker, exports |
| inventory | 17 | stock, GRN, cement conversion, dispatching/receiving |
| api | 16 | permission-gated JSON API surface |
| tasker | 15 | Tasker board + APIs (stages, deadlines, cleanup, alarm) |
| client_followup | 14 | Follow Up board + APIs (tabs, notes, alarm) |
| ops | 12 | entries register, ops views |
| auth | 9 | login/logout, profile |
| payment_promises | 8 | Promises board + APIs (create, reset, complete, delete, alarm) |
| legacy_migration | 7 | old-database migration wizard |
| admin | 4 | accounts-domain wipe, ERP consistency rebuild |
| data_lab | 4 | CSV basket corrections |
| core | 1 | core index |

## 2. Key public/JSON contracts

| Surface | Notes |
|---|---|
| `/api/*` (16 routes) | deny-by-default permission floor (2026-11-19 audit fix) |
| `/api/clients/search`, `/api/suppliers/search`, `/api/delivery_persons/search`, `/api/material_next_code` | type-to-search combos |
| `/api/notifications/due` (+`/ack`), `/api/activity/heartbeat` | alarms & presence |
| `/api/audit/financial-integrity` | integrity audit results |
| Tasker: `/tasker/api/*` | board, create, stage, deadlines, cleanup, alarm_state |
| Promises: `/payment-promises/api/*` | board, CRUD, alarm_state |
| Follow Up: `/client-follow-up/api/*` | board, tabs, notes, alarm (allowlist 403 for others) |
| QR public: bill view + live client ledger | signed URLs, no login |
| Import/export: `/import_export/full_db_export`, `/full_db_import`, `/full_db_import_status` | `.amsdb` round trips (admin/root) |

## 3. Conventions

* HTML routes use server-rendered Jinja + flash messages; JSON APIs return
  `{ok, ...}` shapes and are CSRF-protected (form `_csrf_token` or
  `X-CSRF-Token` header).
* Mutating routes are wrapped by the busy-retry layer (`app/hooks.py`).
* Permission mapping lives in `ENDPOINT_PERMISSION_MAP`
  (`app/services/constants.py`) — new protected endpoints must be added there.

## 4. Regenerating this inventory

```python
# with the app booted (see tests' create_app pattern):
rules = sorted(app.url_map.iter_rules(), key=lambda r: (r.endpoint, r.rule))
from collections import Counter
print(Counter(r.endpoint.split('.')[0] if '.' in r.endpoint else '(core)' for r in rules))
print(len(rules))
```

---

## Change log (append-only — never rewrite)

- 2026-12-10 · Document created; inventory measured live: 666 routes / 20 groups · arena/cad15de0-amsv6 · (initial)
