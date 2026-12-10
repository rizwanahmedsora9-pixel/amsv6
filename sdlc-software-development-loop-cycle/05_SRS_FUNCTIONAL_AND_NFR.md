---
title: SRS — Functional and Non-Functional Requirements
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: requirement change (new/changed FR or NFR)
---

# 05 · SRS — Functional & Non-Functional Requirements

IDs: FR-xxx functional, NFR-xxx non-functional. Traceability matrix:
[REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md). Status: `Implemented`,
`Partial`, `Planned`, `Disabled`.

## 1. Functional requirements

### Authentication & authorization
| ID | Requirement | Status | Evidence |
|----|-------------|--------|----------|
| FR-001 | Users log in with username/password; hashes via Werkzeug | Implemented | `auth.py:77,101` |
| FR-002 | Failed logins throttled 5/15 min per (ip,username) | Implemented | `login_throttle.py` |
| FR-003 | Role `admin`/`root` bypasses permission flags; others checked per endpoint via `ENDPOINT_PERMISSION_MAP` | Implemented | `permissions.py:93`, `constants.py:216` |
| FR-004 | Admin manages users & 30+ `can_*` flags | Implemented | `users_settings.py` |
| FR-005 | Read-only accounts cannot mutate (POST blocked) | Implemented | `hooks.py:476` |
| FR-006 | All mutations require valid CSRF token | Implemented | `hooks.py:367` |

### Sales & bookings
| ID | Requirement | Status | Evidence |
|----|-------------|--------|----------|
| FR-010 | Direct sale with items, discount, driver, payment method/account; auto+manual bill no | Implemented | `_direct_sales_add_direct_sale.py` |
| FR-011 | Hold/resume sale drafts | Implemented | `_direct_sales_hold*.py`, `drafts.py` |
| FR-012 | Booking with items & per-item rate; edit modal | Implemented | `bookings.py` |
| FR-013 | Booking allocation FIFO by date_posted | Partial | `sales_core.py`; `booking_fifo.py` planner not wired (plan doc) |
| FR-014 | Payments CRUD against bills; methods cash/bank | Implemented | `payments.py`, `payments_crud.py` |
| FR-015 | Material returns; booked returns restore availability (aggregate) | Implemented (exact per-allocation links Planned) | `returns.py`, plan doc |
| FR-016 | Void/delete/unvoid any transaction with rebuild of derived state | Implemented | `_bills_void_transaction.py`, `void_rebuild.py` |
| FR-017 | Waive-off settles receivable via discount | Implemented | `waive.py` |
| FR-018 | Invoice PDF/HTML download incl. Urdu layout | Implemented | `_bills_download_invoice.py` (1021 lines) |
| FR-019 | Public bill verification by signed token (+PDF) | Implemented | `_bills_verify.py` |

### Purchasing & stock
| ID | Requirement | Status | Evidence |
|----|-------------|--------|----------|
| FR-020 | GRN wizard: items, charges, landed cost, payment type | Implemented | `ops/grn.py`, `grn_costing.py` |
| FR-021 | GRN edit re-costs consuming sales; expense floor = paid amount | Implemented | `grn_edit.py`, EDIT_POLICY |
| FR-022 | GRN cancel with reversals | Implemented | `grn_cancel.py` |
| FR-023 | Stock summary + physical count | Implemented | `inventory/stock.py` |
| FR-024 | Lost-ledger adjustments w/ cost value | Implemented | `stock_adjustments.py` |
| FR-025 | Cement conversion bag↔kg with cost layers + reverse | Implemented | `cement_conversion.py`, tests |
| FR-026 | Dispatch/receiving entries; import dispatch XLSX | Implemented | `_dispatch_*.py` |
| FR-027 | Negative stock blocked unless setting allows | Implemented | `models/core.py:116` |

### Ledgers & finance
| ID | Requirement | Status | Evidence |
|----|-------------|--------|----------|
| FR-030 | Client ledger page ordered with pending amounts | Implemented | `tests/test_client_ledger_row_order.py`, `_client_client_ledger.py` |
| FR-031 | Public client-ledger QR page (signed token) | Implemented | `_client_ledger_qr.py:362` |
| FR-032 | Financial ledger per client | Implemented | `_client_financial_ledger.py` |
| FR-033 | Decision ledger with time filter/categories | Implemented | `decision_ledger.py`, tests |
| FR-034 | Supplier ledger, payments, ledger shift | Implemented | `supplier_ledger_shift.py` |
| FR-035 | Delivery-person ledger, pay, waive, void | Implemented | `ledgers/delivery_person.py` |
| FR-036 | Accounts: CRUD, transfers, reconcile, loans | Implemented | `blueprints/accounts/*` |
| FR-037 | Cash flow entries with categories/audit/revision | Implemented | `cash_flow_svc.py` |
| FR-038 | Daily reconciliation + difference resolution + day lock | Implemented | `reports/cash.py`, `cash_day_recon.py` |
| FR-039 | P&L with transaction drill-down, PDF/Excel export | Implemented | `profit_loss.py`, exports |
| FR-040 | Pending bills CRUD + import/export | Implemented | `misc/pending.py` |

### Tracking modules
| ID | Requirement | Status | Evidence |
|----|-------------|--------|----------|
| FR-050 | Tasker tasks: stages, deadlines, reset, alarms, cleanup, two-card open | Implemented | `blueprints/tasker/*`, FIXES-2026-11-23/29 |
| FR-051 | Payment promises CRUD + siren alarm | Implemented | `payment_promises.py`, tests |
| FR-052 | Client follow-up tabs/notes/events + alarm | Implemented | `client_followup/*`, tests |
| FR-053 | Tracking data physically separated; backup merges, restore splits | Implemented | `tracking_db.py`, `test_tracking_db.py` |

### System
| ID | Requirement | Status | Evidence |
|----|-------------|--------|----------|
| FR-060 | XLSX import/export (masters, transfers, full-raw) w/ preview & progress jobs | Implemented | `blueprints/import_export/*` |
| FR-061 | Full-DB `.amsdb` snapshot export/import + status | Implemented (2 tests fail on missing fixture) | `_pages_full_db.py`, `full_db_sync/` |
| FR-062 | Auto schema migrations on boot | Implemented | `auto_migrate.py` |
| FR-063 | Daily backup w/ email + history; root backup settings | Implemented | `daily_backup.py`, `auth.py:279+` |
| FR-064 | Integrity system report (4 detector families) | Implemented | `_wipe_system_report.py` |
| FR-065 | Classified data wipes w/ preview | Implemented | `full_wipe.py` |
| FR-066 | Notifications: due bills, reminders, severity, contact log | Implemented | `notifications.py` |
| FR-067 | Logs center: server/errors/users/import/activity tabs | Implemented | `system/logs.py` |
| FR-068 | Sidebar customization persisted | Implemented | `sidebar_nav.py` |
| FR-069 | Activity log + presence heartbeat | Implemented | `activity_capture.py` |
| FR-070 | Legacy migration wizard from old spreadsheets/DB | Implemented | `migration.py`, `legacy_migration.py` |
| FR-071 | Multi-tenant admin | **Disabled** | `permissions.py:78` (404) |

## 2. Non-functional requirements

| ID | Requirement | Target / measure | Evidence |
|----|-------------|------------------|----------|
| NFR-001 | Integrity | FKs ON, busy_timeout 15 s, drop-ratio health guard | `app/__init__.py:275`, `health.py` |
| NFR-002 | Availability on free tier | single worker, no background threads in web proc | `wsgi.py:24–39` |
| NFR-003 | Backup RPO | daily scheduled backup, keep `BACKUP_RETENTION=3` | `daily_backup.py` |
| NFR-004 | Security baseline | CSRF, throttle, hashed pw, permission floor, audit | see 13_SECURITY |
| NFR-005 | Latency | template bytecode cache + warm-up (avoid ~200 ms first hit) | `app/__init__.py:347` |
| NFR-006 | Upload limit | 64 MB default (`MAX_UPLOAD_MB`) | `app/__init__.py:64` |
| NFR-007 | Localization | English/Urdu bills & ledgers | `bilingual.py`, `urdu_receipt.py` |
| NFR-008 | Testability | pytest suite, throwaway DBs, 269 green | `tests/`, 2026-12-10 run |
| NFR-009 | Portability | core deps wheel-friendly for ARM/Android; no Node build | `requirements.txt` comments |
| NFR-010 | Observability | rotating logs, request summaries, error reference codes | `_configure_logging`, `errors.py` |

`UNVERIFIED:` numeric SLOs (uptime %, p95 latency) — none defined in repo.

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | FR/NFR set reverse-engineered (59 FR + 10 NFR) | AI agent (Arena) | CHG-0001 |
