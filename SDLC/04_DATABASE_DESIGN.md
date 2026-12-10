# 04 · Database Design

> **LIVING DOCUMENT** — see [README THE RULE](README.md).
> **New table → add it here AND classify it in `app/services/full_wipe.py`
> (BUSINESS / PRESERVED / TRACKING) in the same change.**

## 1. Engine and files

* SQLite via SQLAlchemy 3; journal mode WAL (or DELETE on network/PA hosts).
* Two physical databases (SQLAlchemy binds):

| Bind | File (default) | Contents |
|---|---|---|
| `None` (default) | `instance/ahmed_cement_v44_fresh.db` | all business + system tables |
| `tracking` | `instance/ams_tracking.db` | the 3 conversation-tracking modules only |

Schema version: **v44** (`schema_version` table + `AMS_SCHEMA_VERSION` env).
Timestamps: naive **Asia/Karachi** (`pk_model_now`).

## 2. Main database — 87 tables by domain

| Domain | Tables |
|---|---|
| Identity/config | `user`, `user_login_session`, `settings`, `terms_and_conditions`, `sidebar_category`, `sidebar_item`, `system_lock`, `root_recovery_code` |
| Masters | `client`, `client_category`, `supplier`, `material`, `material_category`, `service`, `delivery_person`, `account`, `account_category` |
| Sales/booking | `booking`, `booking_item`, `booking_allocation`, `booking_allocation_repair_archive`, `direct_sale`, `direct_sale_item`, `direct_sale_draft`, `invoice`, `pending_bill`, `payment`, `waive_off`, `material_return`, `material_return_item`, `bill_counter`, `sale_delivery_persons` |
| Stock/purchasing | `entry`, `stock_adjustment`, `grn`, `grn_item`, `grn_allocation`, `grn_charge`, `cement_conversion`, `cement_conversion_layer` |
| Delivery | `delivery`, `delivery_item`, `delivery_rent`, `delivery_person_payment` |
| Accounts/cash | `account_transaction`, `account_reconciliation`, `loan_party`, `loan_movement`, `cash_flow_entry`, `cash_flow_entry_audit`, `cash_flow_category`, `cash_flow_subcategory`, `cash_flow_party`, `cash_flow_difference_adjustment`, `cash_flow_reconciliation_audit`, `cash_day_account_position`, `cash_day_difference`, `cash_day_lock`, `cash_day_shift_close`, `cash_day_shift_close_position`, `fbm_cash_drawer_entry`, `fbm_cash_drawer_category` |
| Rentals (FBM) | `fbm_client`, `fbm_rental`, `fbm_rental_item` |
| Notifications | `follow_up_contact`, `follow_up_reminder`, `staff_email` |
| Import/migration | `import_upload`, `import_job`, `import_history_entry`, `migration_run`, `migration_row`, `migration_mapping` |
| Logs/audit | `audit_log`, `accounting_audit_log`, `future_account_audit_log`, `activity_event`, `activity_session` |
| Backup/system | `daily_db_backup_settings`, `daily_db_backup_history`, `root_backup_settings`, `root_backup_email_history`, `tenant_wipe_backup_history`, `recon_basket`, `schema_version` |

## 3. Tracking database — 11 tables (bind `tracking`)

Owned by Tasker, Payment Promises and Client Follow Up
(models carry `__bind_key__ = 'tracking'`; registry in
`full_db_sync/tracking.py::TRACKING_TABLES`, pinned by
`tests/test_tracking_db.py::test_registry_matches_models`):

| Module | Tables |
|---|---|
| Tasker | `tasker_task`, `tasker_item`, `tasker_event`, `tasker_deadline_reset`, `tasker_setting`, `tasker_cleanup_log` |
| Payment Promises | `payment_promise`, `payment_promise_event` |
| Client Follow Up | `client_followup_tab`, `client_followup_note`, `client_followup_event` |

Design rules (non-negotiable):

* **No foreign keys to any main-database table** — client/material are plain
  text snapshots (optional integer ref hints, never FKs).
* The only FKs are *within* the tracking bind (children-first delete order is
  the `TRACKING_TABLES` tuple).
* Backups merge these tables into the single artifact; restore/import split
  them back out; wipes clear both stores (see
  [09_OPERATIONS_RUNBOOK](09_OPERATIONS_RUNBOOK.md)).

## 4. Integrity conventions

* `PRAGMA foreign_keys=ON` on every connection (engine listeners).
* Bill numbers: `SB-<NS>-<seq>` / `MB NO.<n>` with collision detection
  (`bill_counter`, `entry_seq` permanent numbering on 8 transaction tables).
* Wipe classification (`app/services/full_wipe.py`): **BUSINESS_TABLES**
  (wiped), **PRESERVED_TABLES** (identity/config/system history — survive),
  **TRACKING** (own store + embedded legacy copies, wiped). Unknown tables
  abort a full wipe protectively.

## 5. Schema lifecycle

1. `db.create_all()` per bind (models are authoritative).
2. **Tracking migration** (`app/services/tracking_db.py`): embedded legacy
   tracking tables in the main file move to `ams_tracking.db` (previous
   tracking file archived as `ams_tracking.archived-<ts>.db`).
3. `_ensure_model_columns()` — bind-aware ALTER for missing model columns.
4. `app/services/auto_migrate.py` — numbered SQL `app/migrations/0001–0018`.
5. Defaults backfills (admin user, open-cement category, bill counter,
   permission defaults, account classifications …).

## 6. Backup artifact layout (single-file contract)

| Artifact | Layout |
|---|---|
| Daily backup | one `ams_db_<ts>.db` = main **+ merged tracking tables** |
| Maintenance backup | `backup_<ts>/database.sqlite3` (merged) + `uploads/` + `manifest.json` (sha256 + table list) |
| `.amsdb` snapshot | one SQLite file incl. `__ams_full_db_meta__` + merged tracking tables |

Restore/import always **split** the tracking tables back to `ams_tracking.db`.

---

## Change log (append-only — never rewrite)

- 2026-12-10 · Document created from recursive app study (87+11 tables counted live) · arena/cad15de0-amsv6 · (initial)
