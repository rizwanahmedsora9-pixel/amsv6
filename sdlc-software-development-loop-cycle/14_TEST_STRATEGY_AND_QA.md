---
title: Test Strategy and QA
doc_version: 1.0.5
last_updated: 2026-12-12
owner: UNVERIFIED
status: living
update_triggers: test/coverage/CI change
---

# 14 · Test Strategy & QA

## 1. How to run

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt pytest
.venv/bin/python -m pytest            # full suite
.venv/bin/python -m pytest tests/test_tasker.py -q   # one file
```

- `pytest.ini`: `testpaths=tests`, `pythonpath=.`, Deprecation/LegacyAPIWarning filtered.
- Fixtures use **throwaway temp DBs** (`TESTING=True` app factory); `instance/` untouched
  (`LOCAL_RUN.md`). Optional `tests/run_all.py` referenced in docs — **not present in this
  checkout** (`UNVERIFIED`: removed vs never imported).

## 2. Latest run (2026-12-10, this session)

| Metric | Value |
|--------|-------|
| Result | **269 passed, 2 failed, 7 skipped** (836 s) |
| Failures | `test_full_db_import_progress.py::test_json_upload_keeps_session_and_returns_report`, `test_full_db_snapshot_import.py::test_production_snapshot_upload` — both `FileNotFoundError` for fixture `OLD DATABASES …/AMS_FULL_20261116-044312.amsdb` (repo has only the 2026-12-09 snapshot) |
| Skips | 7 (likely optional deps / fixtures — see suite output) |

## 3. Test inventory (pyramid: mostly integration-style unit tests)

| Layer | Files | Covers |
|-------|-------|--------|
| Business logic | `test_booking_fifo`, `test_booking_rate_maintenance`, `test_cement_conversion`, `test_decision_ledger_*` (3), `test_sales_date_filter`, `test_transaction_chronology`, `test_delivery_person_totals`, `test_entries_register` | FIFO, costs, chronology, ledgers |
| Ledgers | `test_client_ledger_booking_due`, `…_pending_amounts`, `…_row_order`, `test_client_record_visibility`, `test_client_material_analysis_print` | ordering, dues, visibility, Material Analysis print sheet (Urdu bill sheet + English A4, report selection, totals, pagination with the "جاری" continuation header, every drawn run staying on the paper, tab wiring) |
| Tracking modules | `test_tasker`, `test_payment_promises`, `test_client_followup`, `test_tracking_db` | CRUD, alarms, **registry pin** |
| Import/export | `test_full_db_import_dialog`, `…_progress`, `…_snapshot_import`, JS `tests/js/*` | full-DB round trip (2 red) |
| Notifications | `test_notifications_client_search`, JS `tests/js/notifications_client_combobox.js` | search box is the shared list-style client combobox (markup contract, active clients only, server-side `q` filter for name/code/bill/reason, anonymous redirect, jsdom typing → narrow / click → fill / clear → restore / ArrowDown+Enter pick) |
| Sale flow (e2e) | `test_direct_sale_booked_due_flow` | Sale page → client with an open booking → **Booked + Due (Mixed Transaction)** create (booking item auto-split + due items + partial payment) → edit-modal → edit: flash contract (success vs `danger`), BookingAllocation survives the edit at the new qty, ledger entries rewritten with no stale rows, amount/paid recomputed, `Material.total` rebuilt from entries |
| Sale flow (edit view) | `test_booking_status_exclude_sale` | full-consumption booking: API balance 0 without `exclude_sale_id`, restored (balance + lot remaining + FIFO rate) with it; edit modal carries `data-exclude-sale-id`, add form does not; no-op edit keeps the booking allocation at rate 0 |
| Edit sheet contract | `test_edit_manual_bill_field` (+ `tests/js/edit_manual_bill_toggle.js`) | Manual Bill No never locked: no `readonly`/`disabled`/`None` in markup for sales with and without a bill; jsdom runtime: type → tick, untick → clear, re-type works, draft restore re-syncs the toggle |
| Misc | `test_cash_flow_master_data`, `test_payment_promises_siren.js`, `test_urdu_receipt_print` | master data, siren, Urdu PDF |

JS tests: plain Node-style files under `tests/js/` + `test_payment_promises_siren.js`
(run mechanism `UNVERIFIED` — no npm scripts; likely invoked by e2e tooling or manually).

## 4. Coverage gaps (`INFERRED` from inventory)

- No coverage measurement configured (no `coverage` config) — `UNVERIFIED` %.
- Untested-by-name: accounts module, cash flow UI routes, GRN wizard end-to-end (e2e
  scripts in `tools/e2e_*.py` exist as manual probes), notifications, wipe flows,
  backups, security hooks (audit probes were one-off evidence, not regression tests).
- No CI to run tests automatically — suite must be run manually (`15_DEVOPS`).

## 5. Manual QA / release checklist (from repo practice)

1. Fresh-DB boot → login with default admin → change password.
2. Business scenario chain + integrity sweep + fault injection + security probes
   (v6 evidence: 86/86, 20/20, 7/7, 8/8 — `RELEASE_METADATA.json`).
3. `sha256sum -c MANIFEST_SHA256.txt` on the release zip (`BUILD_INFO.txt`).
4. `python tools/restore_drill.py <backup>` after backup changes.
5. UAT checklist (shop): counter sale prints receipt; QR scans; day-close balances match
   cash count; `UNVERIFIED:` formal sign-off record.

## 6. Test case catalog (representative, with IDs)

| TC | Test | Result 2026-12-10 |
|----|------|--------------------|
| TC-001 | tracking registry matches models | pass |
| TC-002 | client ledger row order | pass |
| TC-003 | booking FIFO allocation | pass |
| TC-004 | decision ledger time filter | pass |
| TC-005 | full-DB snapshot import (prod fixture) | **fail (missing fixture)** |
| TC-006 | Urdu receipt print | pass |
| TC-007 | sales date filter | pass |
| TC-008 | transaction chronology | pass |

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Test strategy + full suite run recorded (269/2/7) | AI agent (Arena) | CHG-0001 |
| 2026-12-11 | Material Analysis print tests added to inventory | AI agent (Arena) | CHG-0003 |
| 2026-12-11 | Urdu bill sheet + layout-bounds tests added | AI agent (Arena) | CHG-0004 |
| 2026-12-11 | Notifications combobox tests added (py + jsdom) | AI agent (Arena) | CHG-0005 |
| 2026-12-12 | Booked+due sale create→save→edit e2e test added; suite collects 291 tests / 26 files | AI agent (Arena) | CHG-0006 |
| 2026-12-12 | Edit-view booking-status exclusion test added (full-consumption no-op edit); suite collects 292 tests / 27 files | AI agent (Arena) | CHG-0007 |
| 2026-12-12 | Manual-bill lock tests added (markup contract + jsdom runtime); suite collects 294 tests / 28 files | AI agent (Arena) | CHG-0008 |
