---
title: User Personas and Journeys
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: user flow / persona / navigation change
---

# 03 · Personas, Journeys & Use Cases

Personas are `INFERRED` from permission flags (`models/core.py:53–95`), module set and
policy docs; journeys are `VERIFIED` against routes.

## 1. Personas

| Persona | Permissions evidence | Typical screens |
|---------|---------------------|-----------------|
| **Owner/Admin** | `role in ('admin','root')` bypasses all checks (`permissions.py:93`) | `/system_report`, `/profit_reports`, `/daily_reconciliation`, `/settings`, backups |
| **Counter salesman** | defaults: sales/bookings/payments on; masters off (`USER_PERMISSION_DEFAULTS`) | `/direct_sales`, `/bookings`, `/payments`, client search |
| **Accountant (often read-only)** | `access_mode='read_only'`, `can_manage_accounts` | `/accounts`, `/cash_flow`, `/client_ledger`, `/pending_bills` |
| **Follow-up coordinator** | `can_manage_notifications`, Tasker/Promises/FollowUp modules | `/notifications`, `/tasker`, `/payment-promises`, `/client-follow-up` |
| **Stock keeper** | `can_view_stock`, `can_manage_grn` | `/grn`, `/stock_summary`, `/dispatching`, `/lost_ledger` |

`UNVERIFIED:` actual headcount/roles at the shop.

## 2. Primary journeys

### J1 — Counter cash sale (happy path)
1. Login (`/login`, throttled) → sidebar → `/direct_sales`.
2. Search client (`/api/clients/search`) → add items (price from master, booked qty shown from `/api/client_booking_status`).
3. Save `/add_direct_sale` → validates, allocates booking FIFO, writes `direct_sale`+items, `payment`, `entry` rows, optional `invoice`.
4. Receipt renders (English/Urdu) → print (`partials/_receipt_auto_print.html`).
- Failure paths: hold draft (`/direct_sales/hold`), bill-no collision page, CSRF 400.

### J2 — Booking → delivery → balance
1. `/bookings` → `/add_booking` (client, material, qty, rate, date).
2. Counter sale consumes booking → `booking_allocation` rows (earliest first).
3. `/api/client_booking_status` shows remaining; `/client_ledger` shows dues.
4. Cancel path: `/client_booking_cancel/<id>` computes plan (`booking_cancel_plan.py`), revert available.

### J3 — Purchase (GRN) with landed cost
1. `/grn` wizard: supplier, items, charges (freight/loading/other, recipient, cost treatment).
2. Save → `grn`+`grn_item`+`grn_charge`, landed unit cost per item (allocation basis).
3. Later `/edit_grn/<id>` re-costs consuming sales (`grn_edit.py`).
4. Pay: `/pay_grn` or `/grn_payments` → `supplier_payment` linked by `grn_id`.

### J4 — Day close
1. `/daily_reconciliation` board → compare expected vs counted per account.
2. Differences recorded → resolve (`/daily_reconciliation/differences/<id>/resolve`) → posted to accounts.
3. Cash-day lock freezes positions (`cash_day_lock`).

### J5 — Follow-up on overdue money
1. `/notifications` (due API `/api/notifications/due`) → set severity/reminder.
2. Log contact (`/notifications/log_contact/<bill_id>` → `follow_up_contact`).
3. Close/ack when paid (`mark_paid`, `resolve_due`, `ack_reminder`).

### J6 — Admin backup & restore
1. `/settings/daily-backup` schedule + email recipients.
2. Cron runs `tools/maintenance.py backup-daily` (production).
3. Restore drill: `python tools/restore_drill.py <backup.amsenc>` (`LOCAL_RUN.md`).

### J7 — Tracking boards
Tasker: create task → stage moves (`/tasker/api/tasks/<id>/action`) → deadline alarms poll `/tasker/api/alarm_state` (siren JS). Promises/FollowUp analogous.

## 3. Use cases ↔ features

| UC | Feature ID (04_FEATURE_CATALOG) |
|----|--------------------------------|
| Sell at counter | F-020, F-024, F-026 |
| Take bookings | F-021, F-022, F-023 |
| Receive stock | F-040–F-042 |
| Track stock | F-043–F-046 |
| Chase money | F-027, F-050, F-112, F-091, F-092 |
| Bookkeep | F-060–F-069 |
| Report | F-070–F-073 |
| Administer | F-003, F-110, F-113, F-117 |

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Personas + 7 journeys reverse-engineered | AI agent (Arena) | CHG-0001 |
