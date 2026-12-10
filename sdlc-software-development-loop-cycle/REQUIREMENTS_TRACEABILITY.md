---
title: Requirements Traceability Matrix
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: requirement/feature/test change
---

# Requirements Traceability

Requirement → feature → code → test. FR/NFR from [05_SRS](05_SRS_FUNCTIONAL_AND_NFR.md),
features from [04_FEATURE_CATALOG](04_FEATURE_CATALOG.md).

| Req | Feature | Primary code | Test(s) | Status |
|-----|---------|--------------|---------|--------|
| FR-001..006 | F-001..005 | `app/blueprints/auth.py`, `hooks.py`, `permissions.py` | implicit via e2e tools; `SEC` probes one-off | Partial coverage |
| FR-010 | F-020 | `_direct_sales_add_direct_sale.py`, `sales_core.py` | `test_sales_date_filter`, `test_transaction_chronology` | Covered |
| FR-011 | F-020 | `_direct_sales_hold*.py`, `drafts.py` | — | Gap |
| FR-012 | F-021 | `bookings.py` | `test_booking_rate_maintenance` | Covered |
| FR-013 | F-022 | `sales_core.py::_allocate…`, `booking_fifo.py` | `test_booking_fifo` | Partial (not wired) |
| FR-014 | F-024 | `payments.py`, `payments_crud.py` | — | Gap |
| FR-015 | F-025 | `returns.py` | `test_decision_ledger_returns` | Partial |
| FR-016 | F-028 | `_bills_void_transaction.py`, `void_rebuild.py` | `test_transaction_chronology` | Partial |
| FR-017 | F-029 | `waive.py` | — | Gap |
| FR-018/019 | F-026/030 | `_bills_download_invoice.py`, `_bills_verify.py` | `test_urdu_receipt_print` | Partial |
| FR-020..022 | F-040..041 | `grn_*.py` | `test_cement_conversion` (adjacent) | Gap (GRN e2e) |
| FR-023/024 | F-043/044 | `inventory/stock.py`, `stock_adjustments.py` | — | Gap |
| FR-025 | F-045 | `cement_conversion.py` | `test_cement_conversion` | Covered |
| FR-026 | F-046 | `_dispatch_*.py` | — | Gap |
| FR-030 | F-050 | `_client_client_ledger.py` | `test_client_ledger_row_order`, `_booking_due`, `_pending_amounts` | Covered |
| FR-031 | F-050 | `_client_ledger_qr.py` | — | Gap |
| FR-032/033 | F-052/053 | `_client_financial_ledger.py`, `decision_ledger.py` | `test_decision_ledger_categories/returns/time_filter` | Covered |
| FR-034..035 | F-056/055 | `supplier_ledger_shift.py`, `delivery_person.py` | `test_delivery_person_totals` | Partial |
| FR-036..038 | F-060..068 | `blueprints/accounts/*`, `cash_flow_svc.py`, `cash_day_recon.py` | `test_cash_flow_master_data` | Partial |
| FR-039 | F-070 | `profit_loss.py` | — | Gap |
| FR-040 | F-027 | `misc/pending.py` | — | Gap |
| FR-050 | F-090 | `blueprints/tasker/*` | `test_tasker` (+siren js) | Covered |
| FR-051 | F-091 | `payment_promises.py` | `test_payment_promises` | Covered |
| FR-052 | F-092 | `client_followup/*` | `test_client_followup` | Covered |
| FR-053 | F-093 | `tracking_db.py` | `test_tracking_db` | Covered |
| FR-060 | F-100/101 | `import_export/*` | `test_full_db_import_dialog` | Partial |
| FR-061 | F-102 | `_pages_full_db.py`, `full_db_sync/` | `test_full_db_import_progress`, `test_full_db_snapshot_import` | **Red (fixture)** |
| FR-062 | F-142 | `auto_migrate.py` | boot-time in every test | Covered |
| FR-063 | F-113/114 | `daily_backup.py` | — | Gap |
| FR-064 | F-116 | `_wipe_system_report.py` | audit probes (one-off) | Gap (regression) |
| FR-065 | F-117 | `full_wipe.py` | — | Gap |
| FR-066 | F-112 | `notifications.py` | — | Gap |
| FR-067..068 | F-111/115 | `logs.py`, `sidebar_nav.py` | — | Gap |
| FR-069 | F-119 | `activity_capture.py` | — | Gap |
| FR-070 | F-104 | `legacy_migration.py` | — | Gap |
| NFR-001..010 | F-140..146 | hooks/services as cited in 05 | suite smoke | Partial |

**Coverage summary (`INFERRED` from matrix):** strong on ledgers/tracking/booking/chronology;
gaps in accounts UI, notifications, wipes, backups, GRN e2e, security-hook regression tests.
No coverage % measured (no tooling).

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Initial matrix (59 FR rows) | AI agent (Arena) | CHG-0001 |
