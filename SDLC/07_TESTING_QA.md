# 07 · Testing & QA

> **LIVING DOCUMENT** — see [README THE RULE](README.md).
> New behaviour → new/updated test in `tests/` AND a line here if the suite
> inventory changes.

## 1. Suite inventory (measured 2026-12-10)

* **pytest**: 23 files, **278 tests** collected (`pytest.ini`: `testpaths=tests`).
* **Node JS checks** (run directly with `node`): `tests/test_payment_promises_siren.js`,
  `tests/js/client_followup_save_tab.js`, `tests/js/full_db_import_dialog.js`
  (jsdom-dependent ones skip gracefully when jsdom is absent).

| Test file | Area |
|---|---|
| `test_booking_fifo.py`, `test_booking_rate_maintenance.py` | FIFO allocation, booking rates |
| `test_cash_flow_master_data.py` | cash-flow masters |
| `test_cement_conversion.py` | conversions + full-wipe classification |
| `test_client_followup.py` (+js) | Follow Up lifecycle, gate, tab isolation, alarms |
| `test_client_ledger_*.py` (3) | ledger amounts, order, booking dues |
| `test_client_record_visibility.py` | record visibility rules |
| `test_decision_ledger_*.py` (3) | categories, returns, time filters |
| `test_delivery_person_totals.py` | driver totals |
| `test_entries_register.py` | entries register incl. promises |
| `test_full_db_import_dialog.py`, `test_full_db_import_progress.py`, `test_full_db_snapshot_import.py` | `.amsdb` snapshot flows |
| `test_payment_promises.py` (+js) | promise lifecycle + isolation |
| `test_sales_date_filter.py` | sales date filtering |
| `test_tasker.py` | Tasker lifecycle, deadlines, alarms, FK isolation |
| `test_tracking_db.py` | **tracking DB contract**: separation, migration+archive, backup/restore roundtrip, daily backup, snapshot roundtrip, wipes, XLSX list |
| `test_transaction_chronology.py` | chronology |
| `test_urdu_receipt_print.py` | Urdu receipt rendering |

## 2. How to run

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-lock.txt -r requirements-dev.txt
.venv/bin/python -m pytest tests/ -q            # full suite (~15–20 min)
.venv/bin/python -m pytest tests/test_tracking_db.py -q   # roundtrip contract
node tests/test_payment_promises_siren.js       # siren JS check
```

## 3. Conventions

* **Isolated `desk` fixture pattern**: each test builds its own app with
  `APP_DB_PATH`/`INSTANCE_PATH` in `tmp_path`, `TESTING=True`, workers off;
  logs in as a seeded admin (and clerk where needed).
* **Isolation tests are first-class**: several suites snapshot table counts
  before/after flows and assert nothing outside the module changed (the
  owner's hard requirement for tracking modules).
* **Roundtrip tests gate merges** (owner rule 2026-12-10): backup→wipe→restore
  and snapshot export→import must pass before merging data-path changes.

## 4. Known failures / gaps

* **2 pre-existing failures** need the missing fixture file
  `OLD DATABASES WHICH WE NEED TO MIGRATE SAFELY IN NEW SCHEMA/AMS_FULL_20261116-044312.amsdb`
  (`test_production_snapshot_upload`, `test_json_upload_keeps_session_and_returns_report`);
  they fail on the base commit as well. Fix = add the fixture or skip when absent.
* jsdom-dependent browser checks skip on machines without jsdom.
* No load/performance suite yet (see roadmap).

## 5. QA gates for a change

- [ ] affected suites pass locally (`pytest tests/…`)
- [ ] data-path changes: `test_tracking_db.py` roundtrips pass
- [ ] schema changes: wipe classification + `04_DATABASE_DESIGN.md` updated
- [ ] UI changes: template listed in `06_UX_UI_FLOWS.md` if new

---

## Change log (append-only — never rewrite)

- 2026-12-10 · Document created; 278 pytest tests / 23 files counted · arena/cad15de0-amsv6 · (initial)
2026-12-11 · Notifications search box is now a searchable list-style client combobox (shared layout.html combobox: type-to-suggest active clients by code/name, chevron list, click/↑↓/Enter pick; free bill/reason text still filters server-side via q); 4 tests added · arena/a6bbdcdb-amsv6 — CHG-0005 · 06_UX_UI_FLOWS.md, 07_TESTING_QA.md
