---
title: Technical Design
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: module design/algorithm/sequence change
---

# 07 · Technical Design (module-by-module)

Companion to [06_SYSTEM_ARCHITECTURE](06_SYSTEM_ARCHITECTURE.md). Key algorithms,
sequences and module internals. All `VERIFIED` unless tagged.

## 1. Service layer map (96 modules in `app/services/`)

| Cluster | Modules | Role |
|---------|---------|------|
| Sales core | `sales_core`, `billing`, `entry_seq`, `codes`, `drafts`, `pricing` | sale save, bill numbering, drafts |
| Booking | `booking_fifo`, `booking_rates`, `booking_cancel_plan`, `allocation_integrity` | FIFO planner (partial), cancel plans |
| GRN | `grn_svc`, `grn_costing`, `grn_costs`, `grn_edit`, `grn_cancel`, `grn_payments`, `grn_consumption`, `grn_allocation` helpers | landed cost lifecycle |
| Ledgers | `ledgers`, `financial_ledgers`, `finance_clients`, `supplier_ledger_pdf`, `supplier_ledger_shift`, `loan_register`, `decision_ledger` | ledger computation/render |
| Money | `accounting`, `payments_crud`, `cash_flow_svc`, `cash_day_recon`, `recon_counter`, `waive`, `return_discounts`, `driver_payments`, `delivery_rent_groups` | cash bookkeeping |
| P&L | `profit_loss` (3850 l), `profit_loss_breakdown`, `profit_loss_exports` | reporting |
| Stock | `stock_adjustments`, `open_cement`, `cement_conversion`, `void_rebuild`, `void_purge`, `entries_register` | stock + derived rebuilds |
| Platform | `schema`, `auto_migrate`, `v44_schema`, `tracking_db`, `instance_files`, `db_busy`, `locks`, `errors`, `health`, `maintenance`, `backup`, `backup_crypto`, `daily_backup`, `full_wipe`, `wipe`, `edit_policy`, `permissions`, `login_throttle`, `notify`, `activity_capture`, `system_logs`, `sidebar_nav`, `presence`, `state`, `constants`, `errors` | boot, safety, policy |
| I/O | `import_jobs`, `import_artifacts`, `files_pdf`, `pdf_layout`, `pdf_fallback`, `qr_code`, `client_qr`, `urdu_receipt`, `urdu_material_analysis`, `urdu_text`, `urdu_names`, `bill_urdu`, `bilingual`, `terms`, `public_url` | exports, QR, Urdu |
| Legacy | `erp_core`(?), `legacy_migration`, `client_identity`, `lookups`, `followup_access`, `time_money`, `recovery`, `risk`, `api` | glue |

## 2. Key algorithms

### 2.1 Booking allocation (sale save)
`sales_core.py::_allocate_booking_quantities_for_sale_item` — orders candidate
`BookingItem`s by (`date_posted`, `booking_id`, `item_id`), consumes FIFO, writes
`BookingAllocation(sale_id, sale_item_id, booking_item_id, qty)`.
**Known gap:** returns handled as customer/material aggregate, not per-allocation;
planned exact model in `BOOKING_FIFO_RATE_AND_RETURNS_PLAN.md` (Phase A–D, not merged).

### 2.2 GRN landed costing
Charges (`grn_charge`) carry `cost_treatment` (capitalise vs expense), `allocation_basis`
and `allocation_json`; costing writes per-item `landed_unit_cost_minor`
(`grn_costing.py`, migration 0003–0005). Edit path re-costs `grn_allocation` consumers
(`grn_edit.py`) so sale COGS follows corrected cost.

### 2.3 Void & rebuild
`void_rebuild.py` (2216 lines): voiding a document recomputes pending bills, allocations,
stock and account rows in one transaction; `void_purge.py` hard-deletes only admin-approved
purges; repair archives keep original rows (`booking_allocation_repair_archive`).

### 2.4 Daily reconciliation
```mermaid
sequenceDiagram
    participant U as User
    participant C as reports/cash.py
    participant R as cash_day_recon.py
    participant M as models/cash.py
    U->>C: /daily_reconciliation (enter counted per account)
    C->>R: compute expected from cash_flow_entry + transfers
    R-->>C: positions (opening/in/out/expected)
    C->>M: upsert cash_day_account_position + cash_day_difference
    U->>C: /differences/<id>/resolve
    C->>M: status→resolved, post adjustment tx (out/in) to accounts
    Note over M: cash_day_lock freezes after close
```

### 2.5 Busy-retry (SQLite writes)
`db_busy.py::install_busy_retry` wraps every mutating view: on `database is locked`
retries within `AMS_BUSY_RETRY_BUDGET_SECONDS` (default from `app/__init__.py` config),
else surfaces the error page (`TROUBLESHOOT_500.md` context).

### 2.6 Error handling
`errors.py::install_error_handling`: `got_request_exception` listener → reference code,
bounded rotating error log (`ERROR_LOG_MAX_BYTES`), transaction rollback, one retry for
transient lock; factory failure at boot returns plain-text traceback (`wsgi.py:64–77`).

### 2.7 Import job pipeline
`import_jobs.py` registers dynamic routes: upload → `import_upload` row → start job →
`import_job` progress (rows processed) → `import_history_entry` events → report file.
Progress polled by `/import_export/jobs/<id>/progress`.

### 2.8 Full-DB snapshot round-trip
`full_db_sync/engine.py` — stdlib SQLite page/table copy into single `.amsdb`, with
tracking tables merged at export and split at restore (`tracking.py::TRACKING_TABLES`);
checksums via `hash_io.py`.

## 3. Frontend design

- Single `templates/layout.html` shell; data-driven sidebar (`sidebar_nav.py` seed list,
  user-customizable via `sidebar_settings.js`).
- Page partials in `templates/_ui/` (`kpi_tile`, `filter_bar`, `data_table_card`, `page_header`).
- Vanilla JS per feature (`static/*.js`, 20 files): `ui.js` (tables/modals), `theme.js`
  (dark_navy theme), `ledger_live.js` (revision polling via `/api/ledger_revision`),
  `tasker*.js`, `grn_*.js`, `lazy_modal_loader.js`.
- No SPA framework, no bundler, no Node — static files served as-is. `VERIFIED`
- Design tokens: `static/theme.css`, `static/ui.css` (colors/spacing for dark navy UI).

## 4. Cross-cutting sequence (mutation)

See [06_SYSTEM_ARCHITECTURE §4](06_SYSTEM_ARCHITECTURE.md). Additional guards in order:
CSRF → login required (view decorator) → permission map / read-only hook → busy-retry
wrapper → service transaction → audit/activity capture → response stamping.

## 5. Performance notes (VERIFIED mechanisms; measured numbers `UNVERIFIED`)

- Template bytecode cache persisted + warm-up at boot (`app/__init__.py:347–349`).
- Missing indexes added by migration 0013.
- P&L and ledgers load full client history — potential hot path (`INFERRED` risk: large
  clients ⇒ slow pages; no pagination seen in `_client_financial_ledger.py`).
- Single process ⇒ concurrent heavy pages serialize (PA free-tier constraint).

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Technical design from service/route study | AI agent (Arena) | CHG-0001 |
