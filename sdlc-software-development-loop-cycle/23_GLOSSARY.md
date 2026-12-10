---
title: Glossary
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: new domain term
---

# 23 · Glossary (as used in this codebase)

| Term | Meaning here |
|------|--------------|
| **AMS** | The application ("AHMED SYSTEM FOR EASE" / v6 ERP) |
| **AMSDB** | Full-database snapshot file (`.amsdb`) produced by `full_db_sync` |
| **AMSENC** | Encrypted backup (`.amsenc`, optional crypto extras) |
| **Auto bill no** | System-generated bill number via `bill_counter` namespace |
| **Booking** | Advance order from client at agreed rate (`booking`, `booking_item`) |
| **Booking allocation** | Link consuming a booking line's qty from a sale (`booking_allocation`) |
| **Booked return** | Material return restoring booking availability (tagged entries) |
| **Cash day** | Reconciliation day per account (`cash_day_*` tables); lock freezes it |
| **Cement conversion** | Bag ↔ open-cement transformation with cost layers |
| **Client ledger** | Statement of a client's bills/payments/balances |
| **Decision ledger** | Owner's view combining transactions with filters (see decision_ledger.py) |
| **Direct sale** | Counter sale (`direct_sale`) — the POS flow |
| **Dispatch / receiving** | Manual stock out/in entries (`entry` table, `/dispatching`) |
| **GRN** | Goods Received Note — purchase receipt with landed costs |
| **Landed cost** | Purchase price + freight/loading allocated per item |
| **Lost ledger** | Stock adjustments for shrinkage/damage (`stock_adjustment`) |
| **Minor units** | Integer paisa columns (`*_minor`) for precise money |
| **Open Khata** | Special open-credit account code (`OPEN_KHATA_CODE` in constants) |
| **Pending bill** | Receivable row owed by client (`pending_bill`) |
| **P&L** | Profit & loss reports (`profit_reports`) |
| **Tracking DB** | Second SQLite file for Tasker/Promises/FollowUp (`ams_tracking.db`) |
| **Tasker** | Task board module with stages/deadlines/alarms |
| **Void** | Soft-delete marking money rows inactive + rebuild derived state |
| **Waive-off** | Settling a receivable by discount instead of cash |
| **Wipe** | Classified data reset (`full_wipe.py`: BUSINESS/PRESERVED/TRACKING) |
| **v44** | Current schema version (only supported runtime schema) |
| **PA** | PythonAnywhere (production host) |
| **Busy-retry** | Wrapper waiting out SQLite locks on mutations |
| **CSRF token** | Per-session `_csrf_token` required on mutating requests |
| **`can_*` flag** | Per-user boolean permission column on `user` |
| **Feature pack** | Auto-discovered module under `blueprints/` with `MODULE_CONFIG` |
| **pkg_wire** | Helper wiring blueprint packages (`utils/pkg_wire.py`) |
| **PA cron** | Scheduled `tools/maintenance.py` runs (backup-daily) |
| **QR public URL** | Signed `/c/<token>` or `/b/<token>` page (no login) |
| **Recon basket** | `recon_basket` helper rows matching invoices during recon |
| **Entry seq** | Monotonic per-document sequence (`entry_seq` column) |
| **Idempotency key** | Client-generated key preventing duplicate money POSTs |

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | 34 terms defined | AI agent (Arena) | CHG-0001 |
