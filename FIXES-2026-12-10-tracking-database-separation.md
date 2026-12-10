# FIXES 2026-12-10 — Tracking modules stored in a SEPARATE database

**Owner request:** Tasker, Payment Promises and Client Follow Up are only for
tracking our conversations. Store them separately in the database so they can
never mix with other data — but keep them inside every backup file, clear them
on a data wipe, and bring them back on restore. Nothing else may be disturbed.

## What changed

### 1. Physical separation — `ams_tracking.db`

The eleven tables of the three modules (`tasker_*`, `payment_promise*`,
`client_followup_*`) now live in their **own SQLite file**:

```
instance/
├── ahmed_cement_v44_fresh.db   ← business data only (no tracking tables at all)
└── ams_tracking.db             ← Tasker · Payment Promises · Client Follow Up
```

* The models carry `__bind_key__ = 'tracking'` (SQLAlchemy bind). Every query
  is routed automatically — no module code changed, and nothing outside these
  modules can join, reference or touch their rows.
* The file path follows the main database (`TRACKING_DB_PATH` env overrides).
* **One-time migration at boot**: if an older installation (or a backup file
  copied over the main database by hand) still has these tables embedded in
  the main database, boot moves their rows into `ams_tracking.db` and drops
  the embedded copies. A pre-existing tracking file with rows is archived to
  `ams_tracking.archived-<timestamp>.db` first — no row is ever destroyed
  silently.

### 2. Backups carry them (same one-file artifacts as always)

Every backup surface folds the tracking tables back into the single artifact,
so nothing changes for emails/downloads/tools:

| Backup surface | Behaviour |
|---|---|
| Daily Database Backup (`ams_db_*.db` emailed/downloaded) | tracking tables merged into the file |
| Maintenance backups (`backups/db/backup_*/database.sqlite3`) | merged before hashing/manifest |
| Full DB snapshots (`.amsdb` export) | merged into the snapshot |
| Root hourly backup zip | automatic (it zips the maintenance backup) |

### 3. Wipes clear all three

* **Full Data Wipe** (all boxes ticked → full wipe) clears the tracking
  database in the same transaction as the rest — and also clears any embedded
  legacy copies left in the main database.
* **Selective wipe**: a new checkbox group *Conversation Tracking (separate
  database)* with the target `Tasker · Payment Promises · Client Follow Up`
  wipes only these three modules (business data untouched).
* `full_db_sync clean` clears the tracking file too.

### 4. Restore brings them back — separated again

* Restoring a maintenance backup splits the folded-in tables out of the
  restored file into `ams_tracking.db` immediately (backup defines the state;
  a pre-restore safety backup carries the tracking state too, so a failed
  restore rolls both stores back).
* Importing a `.amsdb` snapshot loads the tracking rows into the target's
  tracking file (`clean_replace` replaces it, `append` adds missing rows) and
  keeps the main database free of tracking tables.
* Restoring an OLD single-file backup by hand (copying it over
  `ahmed_cement_v44_fresh.db`) is handled by the boot migration above.

### 5. Nothing else changes

* All module pages/APIs work exactly as before (ORM routing).
* The legacy full-raw XLSX export/import still includes the tracking sheets
  (cross-bind table list), so old workbook flows do not silently lose them.
* Health checks, entry register, sidebar, alarms and permissions are
  unaffected.

## Files touched

* `full_db_sync/tracking.py` (new) — merge/split/wipe helpers, table registry.
* `app/services/tracking_db.py` (new) — bind key, path resolution, boot
  migration, transactional wipe.
* `models/tasker.py`, `models/payment_promise.py`, `models/followup.py` —
  `__bind_key__ = 'tracking'`.
* `app/__init__.py` — `SQLALCHEMY_BINDS`, tracking runtime bootstrap, FK
  pragma listener for every engine.
* `app/services/schema.py` — bind-aware `_ensure_model_columns`, boot
  migration in `_bootstrap_database`.
* `app/services/maintenance.py` — backup merges tracking tables; restore
  splits them back out (both the success and the rollback path).
* `app/services/daily_backup.py` — daily file carries the tracking tables.
* `app/services/full_wipe.py` — full wipe clears both stores; `tracking`
  dataset key; embedded copies classified as wipeable data.
* `app/services/wipe.py`, `app/blueprints/misc/_wipe_delete_selected_data.py`,
  `templates/settings.html` — granular `tracking` target + preview.
* `full_db_sync/engine.py`, `full_db_sync/cli.py`,
  `blueprints/import_export/*` — snapshot export/import/clean + XLSX list
  aware of the tracking store.
* `tests/test_tracking_db.py` (new) — pins the whole contract end to end.

## Test results

* `tests/test_tracking_db.py` — 11 passed (separation, migration+archive,
  backup/restore round trip, daily backup, snapshot round trip, full and
  granular wipes, clean, XLSX list).
* Existing suite — 278 tests: all pass except the two pre-existing failures
  that need the missing fixture
  `OLD DATABASES WHICH WE NEED TO MIGRATE SAFELY IN NEW SCHEMA/AMS_FULL_20261116-044312.amsdb`
  (they fail on the base commit as well).
