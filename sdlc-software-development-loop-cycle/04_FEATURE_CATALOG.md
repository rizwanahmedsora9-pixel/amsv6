---
title: Feature Catalog
doc_version: 1.0.2
last_updated: 2026-12-11
owner: UNVERIFIED
status: living
update_triggers: new/changed feature, route, screen, component
---

# 04 · Feature Catalog

Every feature found in code: purpose, status, entry points (routes/screens), primary files.
Route counts measured by booting the app (`create_app` → `app.url_map`) on 2026-12-10:
**666 routes total**. Status: `ACTIVE`, `PARTIAL`, `DISABLED`, `LEGACY`.
Full route list: [09_API_AND_INTERFACE_SPEC.md](09_API_AND_INTERFACE_SPEC.md) and `tools/urlmap.txt`.

## 1. Authentication & users

| ID | Feature | Status | Entry points | Key files |
|----|---------|--------|--------------|-----------|
| F-001 | Password login / logout | ACTIVE | `/login`, `/logout` | `app/blueprints/auth.py:20,268` |
| F-002 | Login throttling (5 fails/15 min per ip+user) | ACTIVE | hook in login path | `app/services/login_throttle.py` |
| F-003 | User CRUD + per-user permission flags (`can_*`) | ACTIVE | `/add_user`, `/edit_user_permissions/<id>`, `/delete_user/<id>`, `/toggle_user_status/<id>` | `app/blueprints/misc/users_settings.py:59–155`, `models/core.py:53` |
| F-004 | Account read-only mode (`access_mode='read_only'`) | ACTIVE | enforced by hook | `app/hooks.py:476` |
| F-005 | Password change | ACTIVE | `/change_password` | `app/blueprints/misc/extra.py:125` |
| F-006 | Root recovery codes / recovery | ACTIVE (root-only guard) | `/root/recovery`, `/root/recovery_codes` | `app/blueprints/auth.py:186,228`; `require_root()` 404s in single-store mode (`app/services/permissions.py`) |
| F-007 | Login sessions view | ACTIVE | `/settings/sessions` | `app/blueprints/system/settings.py:90` |

## 2. Masters (directory data)

| ID | Feature | Status | Entry points | Key files |
|----|---------|--------|--------------|-----------|
| F-010 | Clients CRUD, activate-all, transfer, reclaim, opening balance | ACTIVE | `/clients`, `/add_client`, `/edit_client/<id>`, `/delete_client/<id>`, `/transfer_client/<id>`, `/reclaim_client/<id>`, `/client_opening_balance/<id>` | `app/blueprints/masters/clients.py`, `edit_client.py`, … |
| F-011 | Client categories (ledger grouping) | ACTIVE | `/client-ledger/categories*` (GET/POST/rename/toggle/delete) | `app/blueprints/masters/client_categories.py` |
| F-012 | Suppliers CRUD, ledger shift, hard delete, transfer | ACTIVE | `/suppliers`, `/add_supplier`, `/shift_supplier_ledger/<id>`, `/hard_delete_supplier/<id>` | `app/blueprints/masters/suppliers.py`, `shift_supplier_ledger.py`, `delete_supplier.py` |
| F-013 | Materials CRUD, merge, rename label, bulk unit, categories | ACTIVE | `/materials`, `/add_material`, `/merge_materials`, `/material_categories/*` | `app/blueprints/masters/materials.py`, `app/blueprints/misc/materials.py` |
| F-014 | Services master (add/edit/toggle/delete/migrate/merge) | ACTIVE | `/services*` | `app/blueprints/masters/services.py` |
| F-015 | Delivery persons CRUD/toggle + opening balance | ACTIVE | `/delivery_persons*` | `app/blueprints/masters/delivery_persons_page.py`, `add/edit/toggle_delivery_person.py` |

## 3. Sales & booking

| ID | Feature | Status | Entry points | Key files |
|----|---------|--------|--------------|-----------|
| F-020 | Direct sales (POS-style counter sale with hold/resume drafts) | ACTIVE | `/direct_sales`, `/add_direct_sale`, `/add_sale`, `/direct_sales/hold*` , edit/delete | `app/blueprints/sales/_direct_sales_*.py`, `app/services/sales_core.py` |
| F-021 | Bookings (advance orders, items, rates) | ACTIVE | `/bookings`, `/add_booking`, `/bookings/<id>/edit-modal`, `/edit_bill/Booking/<id>` | `app/blueprints/sales/bookings.py`, `models/sales.py:33` |
| F-022 | Booking FIFO allocation (earliest booking first) | PARTIAL | used inside sale save; pure planner not wired | `app/services/booking_fifo.py`, `app/services/sales_core.py::_allocate_booking_quantities_for_sale_item`; plan: `BOOKING_FIFO_RATE_AND_RETURNS_PLAN.md` |
| F-023 | Booking cancellation + revert (plan & ledger impact) | ACTIVE | `/client_booking_cancel/<id>`, `/client_booking_cancel_revert/<id>/<entry_id>` | `app/blueprints/ledgers/booking_cancel.py`, `app/services/booking_cancel_plan.py` |
| F-024 | Payments (receipts) CRUD | ACTIVE | `/payments`, `/add_payment`, `/edit_bill/Payment/<id>` | `app/blueprints/sales/payments.py`, `app/services/payments_crud.py` |
| F-025 | Material returns (normal + booked returns) | ACTIVE | `/material_returns`, `/add_material_return`, `/edit_material_return/<id>` | `app/blueprints/sales/returns.py`, `models/sales.py:308` |
| F-026 | Bills: view, download invoice (PDF/Urdu), verify (public QR token) | ACTIVE | `/view_bill/<path>`, `/download_invoice/<path>`, `/b/<token>`, `/verify/bill/<token>` (+`.pdf`) | `app/blueprints/sales/_bills_view_bill.py`, `_bills_download_invoice.py`, `_bills_verify.py` |
| F-027 | Pending bills (receivables) CRUD, import/export | ACTIVE | `/pending_bills`, `/add_pending_bill`, `/edit_pending_bill/<id>`, `/delete_pending_bill/<id>`, `/export_pending_bills`, `/import_pending_bills` | `app/blueprints/sales/_bills_pending_bills.py`, `app/blueprints/misc/pending.py` |
| F-028 | Void / delete / unvoid transactions | ACTIVE | `/void_transaction/<type>/<id>`, `/delete_transaction/<type>/<id>` | `app/blueprints/sales/_bills_void_transaction.py`, `app/services/void_rebuild.py`, `void_purge.py` |
| F-029 | Waive-offs (discount settlement) | ACTIVE | via bills/waive flows | `app/services/waive.py`, `models/sales.py:158` |
| F-030 | Bill verification page + collision resolution | ACTIVE | `/verify/*`, `/bill_collision_resolution` template | `app/blueprints/sales/_bills_verify.py`, `app/services/bill_verify.py` |
| F-031 | Mixed transactions view | ACTIVE | `/mixed_transactions` | `app/blueprints/sales/_bills_mixed_transactions.py` |

## 4. Purchasing / stock (GRN & inventory)

| ID | Feature | Status | Entry points | Key files |
|----|---------|--------|--------------|-----------|
| F-040 | GRN wizard (goods received notes: items, charges, landed cost) | ACTIVE | `/grn` | `app/blueprints/ops/grn.py`, `app/services/grn_svc.py`, `grn_costing.py` |
| F-041 | GRN edit/cancel with re-costing of consumed sales | ACTIVE | `/edit_grn/<id>` (+ cancel service) | `app/services/grn_edit.py`, `grn_cancel.py` |
| F-042 | GRN payments to suppliers (per-GRN & batch) | ACTIVE | `/pay_grn`, `/grn_payments*`, `/accounts/pay_grn*` | `app/blueprints/misc/suppliers.py`, `app/services/grn_payments.py` |
| F-043 | Stock summary + physical count save | ACTIVE | `/stock_summary`, `/stock_summary/save_physical` | `app/blueprints/inventory/stock.py` |
| F-044 | Lost ledger (stock adjustments) | ACTIVE | `/lost_ledger`, `/lost_ledger/add|edit|delete|export` | `app/blueprints/inventory/lost_ledger.py`, `app/services/stock_adjustments.py` |
| F-045 | Cement conversion (bag ↔ open cement, layers, reverse) | ACTIVE | `/cement_conversion*` (10 routes) | `app/blueprints/inventory/cement_conversion.py`, `app/services/cement_conversion.py`, `open_cement.py` |
| F-046 | Dispatching / receiving / tracking (manual stock entries) | ACTIVE | `/dispatching`, `/add_record`, `/edit_entry/<id>`, `/delete_entry/<id>`, `/tracking`, `/import_dispatch_data` | `app/blueprints/ops/_dispatch_*.py`, `models/stock.py:4` |

## 5. Ledgers & client finance

| ID | Feature | Status | Entry points | Key files |
|----|---------|--------|--------------|-----------|
| F-050 | Client ledger (page, QR dialog, public QR `/c/<token>`) | ACTIVE | `/client_ledger`, `/client_ledger/<id>`, `/client_ledger_qr/<id>*`, `/c/<token>` | `app/blueprints/ledgers/_client_ledger_page.py`, `_client_client_ledger.py`, `_client_ledger_qr.py` |
| F-051 | Ledger downloads (ledger, clearance, full history PDFs) | ACTIVE | `/download_client_ledger/<id>`, `/download_client_clearance/<id>`, `/download_full_client_history/<id>` | `app/blueprints/ledgers/_client_download_*.py` |
| F-052 | Financial ledger per client + details | ACTIVE | `/ledger/<id>`, `/financial_ledger/<id>` | `app/blueprints/ledgers/_client_financial_ledger.py` (1480 lines) |
| F-053 | Decision ledger (time filters, categories, returns) | ACTIVE | `/decision_ledger` | `app/blueprints/ledgers/other.py:243`, `app/services/decision_ledger.py` |
| F-054 | Material ledger | ACTIVE | `/material_ledger/<mat_id>` | `app/blueprints/ledgers/other.py:371` |
| F-055 | Delivery-person ledger, pay/edit/void, download | ACTIVE | `/delivery_person_ledger/<id>*` (7 routes) | `app/blueprints/ledgers/delivery_person.py`, `app/services/driver_payments.py` |
| F-056 | Supplier ledger + payment receipts | ACTIVE | `/supplier_ledger/<id>`, `/download_supplier_ledger/<id>`, `/party_ledger/<id>` | `app/blueprints/misc/suppliers.py` |
| F-057 | Client ledger **Material Analysis** tab (category-wise / material-wise) + printable sheet — printed as the approved **Urdu bill** (default `?lang=ur`), English A4 sheet at `?lang=en` | ACTIVE | `/ledger/<id>?tab=analysis`, `/ledger/<id>/material-analysis/print?report=category\|material&lang=ur\|en` | `app/blueprints/ledgers/_client_financial_ledger.py` (`build_client_material_analysis`), `_client_material_analysis_print.py`, `app/services/urdu_material_analysis.py`, `app/services/urdu_receipt.py`, `templates/client_material_analysis_print.html` (English) |

## 6. Accounts, cash flow & finance

| ID | Feature | Status | Entry points | Key files |
|----|---------|--------|--------------|-----------|
| F-060 | Accounts module (bank/cash accounts, CRUD, ledger, reconcile) | ACTIVE | `/accounts*` (67 routes in module) | `blueprints/accounts/*.py` |
| F-061 | Account transactions (new/edit/void/delete) | ACTIVE | `/transactions/*` | `blueprints/accounts/transactions.py` |
| F-062 | Expenditures, receipts, transfers, purchase payables | ACTIVE | `/expenditures`, `/receipts`, `/transfers*`, `/purchase_payables` | `blueprints/accounts/{payments,register,dashboard}.py` |
| F-063 | Loan register (parties + movements, two-way) | ACTIVE | `/loans*` (8 routes) | `blueprints/accounts/loans.py`, `app/services/loan_register.py` |
| F-064 | Client/supplier payments center | ACTIVE | `/payments/clients*`, `/payments/suppliers*` | `blueprints/accounts/payments.py` |
| F-065 | KPI tiles (cash/money/receipts/payables…) | ACTIVE | `/kpi/*` (9 routes), `/api/kpi/*` | `blueprints/accounts/kpis.py` |
| F-066 | Cash flow ledger (entries, categories, meta, audit) | ACTIVE | `/cash_flow*` (10 routes), `/cash_flow/entry/<id>.json` | `app/blueprints/reports/cash.py` (1969 lines), `app/services/cash_flow_svc.py` |
| F-067 | Cash flow differences + reconciliation detail | ACTIVE | `/cash_flow_differences*` | `app/blueprints/reports/cash.py:1069,1958` |
| F-068 | Daily reconciliation board + difference resolve | ACTIVE | `/daily_reconciliation*` (6 routes) | `app/blueprints/reports/cash.py:1274+`, `app/services/cash_day_recon.py` |
| F-069 | Financial tracker matrix | ACTIVE | `/financial_tracker` | `app/blueprints/reports/cash.py:1926` |

## 7. Reports

| ID | Feature | Status | Entry points | Key files |
|----|---------|--------|--------------|-----------|
| F-070 | Profit & reports (P&L, per-transaction detail, PDF/Excel export) | ACTIVE | `/profit_reports*` (8 routes), `/profit_reports/transaction/<type>/<id>` | `app/blueprints/reports/_profit_profit_reports.py`, `app/services/profit_loss.py` (3850 lines) |
| F-071 | Daily transactions | ACTIVE | `/daily_transactions` | `app/blueprints/reports/_profit_daily_transactions_redirect.py` |
| F-072 | Unpaid transactions / current payables (+API, export) | ACTIVE | `/unpaid_transactions`, `/current_payables`, `/api/current_payables*`, `/export_current_payables` | `app/blueprints/reports/_profit_unpaid_transactions_page.py` |
| F-073 | Financial details | ACTIVE | `/financial_details` | `app/blueprints/reports/_profit_financial_details.py` |

## 8. Ops: delivery, dispatch & tracking

| ID | Feature | Status | Entry points | Key files |
|----|---------|--------|--------------|-----------|
| F-080 | Delivery rents (group, void, pay, pay-driver) | ACTIVE | `/delivery_rents*` (10 routes) | `app/blueprints/ops/delivery.py`, `app/services/delivery_rent_groups.py` |
| F-081 | Deliveries (stock deliveries) | ACTIVE | via dispatch module | `app/blueprints/ops/delivery.py`, `models/stock.py:175` |

## 9. Conversation tracking (separate SQLite DB)

| ID | Feature | Status | Entry points | Key files |
|----|---------|--------|--------------|-----------|
| F-090 | Tasker (tasks w/ stages, deadlines, alarms/siren, two-card open, plan-vs-actual) | ACTIVE | `/tasker*` (15 routes), `/tasker/api/*` | `blueprints/tasker/*.py`, `static/tasker*.js`, `models/tasker.py` |
| F-091 | Payment Promises (create/reset/complete/delete + alarm) | ACTIVE | `/payment-promises*` (8 routes) | `blueprints/payment_promises.py`, `models/payment_promise.py` |
| F-092 | Client Follow Up (tabs, notes, events, alarm) | ACTIVE | `/client-follow-up*` (14 routes) | `blueprints/client_followup/*.py`, `models/followup.py` |
| F-093 | Tracking DB separation (bind `tracking` → `ams_tracking.db`) | ACTIVE | boot + backup/restore split | `app/services/tracking_db.py`, `app/__init__.py:78–92`, `tests/test_tracking_db.py` |

## 10. Import / export & migration

| ID | Feature | Status | Entry points | Key files |
|----|---------|--------|--------------|-----------|
| F-100 | Import/Export center (XLSX master/transfer, templates, preview, execute) | ACTIVE | `/import_export*` (33 routes) | `blueprints/import_export/*.py` (engine 1083 lines) |
| F-101 | Full-raw XLSX export/import + history | ACTIVE | `/full_raw_export`, `/full_raw_import`, `/full_raw_import_history*` | `blueprints/import_export/_pages_full_raw_*.py` |
| F-102 | Full-DB snapshot (`.amsdb`) export/import/status/report | ACTIVE (2 tests fail on missing fixture) | `/import_export/full_db_export`, `/full_db_import*` | `blueprints/import_export/_pages_full_db.py`, `full_db_sync/engine.py` |
| F-103 | Tenant DB export/restore | ACTIVE | `/import_export/tenant_db_export`, `/tenant_db_restore` | `blueprints/import_export/_pages_tenant_db_export.py` |
| F-104 | Legacy migration wizard (old DB → v44) | ACTIVE | `/legacy-migration/*` (14 routes) | `app/blueprints/migration.py`, `app/services/legacy_migration.py` |

## 11. System, admin & data safety

| ID | Feature | Status | Entry points | Key files |
|----|---------|--------|--------------|-----------|
| F-110 | Settings (company, theme, terms & conditions) | ACTIVE | `/settings`, `/settings/terms-conditions*`, `/update_settings` | `app/blueprints/system/settings.py`, `app/blueprints/misc/terms.py` |
| F-111 | Logs center (server/errors/users/import-export/activity tabs) | ACTIVE | `/logs*` (7 routes), `/logs/server/download/<file>` | `app/blueprints/system/logs.py`, `app/services/system_logs.py` |
| F-112 | Notifications (due bills, reminders, severity, contact log, email toggle) | ACTIVE | `/notifications*` (26 routes), `/api/notifications/due*` | `app/blueprints/system/notifications.py`, `app/services/notify.py` |
| F-113 | Daily backup settings (schedule, email, run-now, history) | ACTIVE | `/settings/daily-backup*` (6 routes) | `app/blueprints/system/daily_backup.py`, `app/services/daily_backup.py` |
| F-114 | Root backup settings | ACTIVE (root-guarded) | `/root/backup-settings*` | `app/blueprints/auth.py:279–358` |
| F-115 | Sidebar customization | ACTIVE | `/settings/sidebar*` | `app/blueprints/system/sidebar.py`, `app/services/sidebar_nav.py` |
| F-116 | System report (integrity audit: sync/stock/money checks) | ACTIVE | `/system_report` | `app/blueprints/misc/_wipe_system_report.py` |
| F-117 | Data wipe flows (preview, selected delete, reconcile, rebuild) | ACTIVE | `/data_wipe_preview`, `/delete_selected_data`, `/reconcile_data`, `/admin/rebuild_erp_consistency`, `/delete_all_data` | `app/blueprints/misc/_wipe_*.py`, `app/services/full_wipe.py` |
| F-118 | Tenants admin (multi-tenant; disabled in single-store) | DISABLED (routes exist; `require_root()` → 404) | `/tenants*` (20 routes) | `app/blueprints/system/tenants.py`, `app/services/permissions.py:78` |
| F-119 | Activity log / heartbeat presence | ACTIVE | `/settings/activity`, `/api/activity/heartbeat`, `/api/activity/state`, `/activity_log` | `app/services/activity_capture.py`, `models/activity.py` |
| F-120 | Health & debug endpoints | ACTIVE (debug gated) | `/debug/db`, `/debug/recent_errors`, `/api/health` (module) | `app/services/health.py`, `app/blueprints/system/extra.py` |
| F-121 | Data lab (CSV basket corrections) | ACTIVE | `/data_lab/*` (4 routes: `/basket`, `/correct_bill`, `/legacy_import`) | `blueprints/data_lab.py` |
| F-122 | Admin module (accounts-domain wipe) | ACTIVE | `/admin/*` (8 routes incl. `/admin/accounts_domain_wipe`) | `blueprints/admin.py` |

## 12. API surface & misc

| ID | Feature | Status | Entry points | Key files |
|----|---------|--------|--------------|-----------|
| F-130 | JSON API (search, codes, booking status, ledger revision, GRN consumption, bill check, supplier balance, financial integrity) | ACTIVE — deny-by-default permission floor | `/api/*` (46 routes) | `app/blueprints/api.py`, `ENDPOINT_PERMISSION_MAP` (`app/services/constants.py:216`) |
| F-131 | UI theme API | ACTIVE | `/api/ui/theme` | `app/blueprints/api.py:19` |
| F-132 | Public uploads serving | ACTIVE | `/uploads/<path:filename>` | `app/blueprints/misc/extra.py:109` |
| F-133 | Unpaid export / fix system issues / dummy data | ACTIVE | `/export_unpaid_transactions`, `/fix_system_issues`, `/generate_dummy_data` | `app/blueprints/misc/extra.py` |

## Cross-cutting (not routes)

| ID | Feature | Key files |
|----|---------|-----------|
| F-140 | CSRF on every mutating endpoint | `app/hooks.py:367` |
| F-141 | Busy-retry wrapper for SQLite write contention | `app/services/db_busy.py` |
| F-142 | Auto schema migrations (0001–0018, idempotent) | `app/services/auto_migrate.py`, `app/migrations/` |
| F-143 | Edit policy (backdate window, privileged roles) | `app/services/edit_policy.py`, `EDIT_POLICY.md` |
| F-144 | Backup (embedded or scheduled CLI), encryption optional | `app/services/backup.py`, `backup_crypto.py`, `tools/maintenance.py` |
| F-145 | Template bytecode cache + warm-up | `app/__init__::_install_template_bytecode_cache` |
| F-146 | Error handling (reference codes, bounded log, retry) | `app/services/errors.py` |

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Initial catalog from full route/model extraction (666 routes, 18 modules) | AI agent (Arena) | CHG-0001 |
| 2026-12-11 | F-057 Material Analysis tab + printable sheet added | AI agent (Arena) | CHG-0003 |
