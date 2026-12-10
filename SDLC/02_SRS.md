# 02 · SRS — Software Requirements Specification

> **LIVING DOCUMENT** — see [README THE RULE](README.md).
> Requirements are numbered `FR-<module>-<n>`; tests in `tests/` reference
> behaviour, not these IDs — keep both sides honest when one changes.

## 1. Functional requirements by module

### 1.1 Masters (FR-MST)
* FR-MST-1 Clients: codes (auto next-code), categories, financial/cement/steel
  book-page fields, QR tokens, opening balances, soft archive.
* FR-MST-2 Suppliers, delivery persons, service/rent labels, material master
  with categories, bag↔open-cement conversion flags.
* FR-MST-3 Terms & conditions for printed bills (editable master).
* FR-MST-4 Account master: categories, reserved accounts, archive-not-delete
  when referenced by history.

### 1.2 Purchasing / GRN (FR-GRN)
* FR-GRN-1 GRN wizard: supplier, items (FIFO layers), landed cost, extra
  charges (recipient party), payment at receive time.
* FR-GRN-2 FIFO allocation to sales; allocation integrity repair; GRN
  cancellation/void with cost + stock restoration.
* FR-GRN-3 Consumption and cement conversion (bag ↔ open cement) with linked
  sources; open-cement reserved category.

### 1.3 Sales, bookings, returns (FR-SAL)
* FR-SAL-1 Bookings: items, advances, FIFO allocation at booking, edit
  history, cancel plan, booking→bill links.
* FR-SAL-2 Direct sales: multi-line, service lines, line discounts, returns
  (whole/partial) with cost reversal, drafts.
* FR-SAL-3 Bill numbering: auto `SB-<NS>-<seq>` / manual `MB NO.<n>`;
  collision resolution; permanent numbers; void/unvoid with stock effects.
* FR-SAL-4 Pending bills (undelivered obligations) with reasons, link to
  notifications/follow-ups.

### 1.4 Delivery & rents (FR-DEL)
* FR-DEL-1 Dispatching (OUT) and receiving (IN) entries, delivery documents,
  delivery persons, driver payments tied to ledger postings.
* FR-DEL-2 Delivery rents with sale links and rent groups.

### 1.5 Money: accounts, cash, reconciliation (FR-ACC)
* FR-ACC-1 Payments & receipts against bills/parties; waive-off with reason.
* FR-ACC-2 Account transactions (double-entry-ish money movements) with
  source links (GRN payment, driver payment …); loan register (two-way).
* FR-ACC-3 Cash flow categories/parties/entries, cash drawer entries,
  difference adjustments with audit chain.
* FR-ACC-4 Daily reconciliation: physical counts, difference posting,
  shift close snapshots, day locks, counter postings.

### 1.6 Reports & ledgers (FR-RPT)
* FR-RPT-1 Client ledger (book-page aware), supplier ledger (+PDF),
  financial tracker, daily transactions, transaction chronology.
* FR-RPT-2 Profit & loss: realised vs unresolved cost honesty, breakdowns,
  exports.
* FR-RPT-3 Decision ledger (returns categories, time filters) and entries
  register (every record's history, incl. tracking promises).
* FR-RPT-4 English/Urdu bills & receipts (print/PDF), bill verification page.

### 1.7 Conversation tracking — isolated (FR-TRK)
* FR-TRK-1 Tasker board: create (admin), stage workflow NEW→NOTED→LOADED→
  DISPATCHED→DELIVERED (+CANCEL/REOPEN), deadlines with red alarm + siren,
  admin deadline resets (audit), cleanup + auto-clean, cleanup log.
* FR-TRK-2 Payment Promises: party snapshot, amount, due time, reschedule/
  complete/delete with event trail, overdue alarm state.
* FR-TRK-3 Client Follow Up: tabbed boards (Clients/Contractors/New/…custom),
  notes with subject/details/follow-up time, snooze, done/reopen, missed flag,
  **full-screen blocking overdue alarm** (allowlisted user only, 403 for all).
* FR-TRK-4 Storage isolation: all `tasker_*`/`payment_promise*`/
  `client_followup_*` tables live in the separate `ams_tracking.db`; backups
  carry them; wipes clear them; restores bring them back (see
  [04_DATABASE_DESIGN](04_DATABASE_DESIGN.md)).

### 1.8 Documents & QR (FR-DOC)
* FR-DOC-1 Bilingual label/date filters; Urdu receipt layout tests.
* FR-DOC-2 QR on receipts/ledgers → public signed URLs (bill view, live
  client ledger) without login; `PUBLIC_BASE_URL` support behind proxies.

### 1.9 Import / export / migration (FR-IMP)
* FR-IMP-1 Full-raw XLSX export/import (all tables, ordered, FK-safe),
  previews, triage, import jobs with progress + reports.
* FR-IMP-2 Full DB snapshots (`.amsdb`): export, verify, clean, import
  (clean_replace / append) via UI + CLI (`python -m full_db_sync`).
* FR-IMP-3 Legacy database migration tooling; data lab (CSV corrections).
* FR-IMP-4 Every import backs the target up first; tamper/sidecar gates for
  plain `.db` files.

### 1.10 System & safety (FR-SYS)
* FR-SYS-1 Users, roles, per-permission flags, read-only mode, login throttle,
  sessions.
* FR-SYS-2 Audit log + activity log (sessions, page views, entry register),
  system report, integrity audit endpoint.
* FR-SYS-3 Daily DB backup (scheduler/email/download) + maintenance backups
  (dir + manifest + uploads) + root hourly zip; optional encryption.
* FR-SYS-4 Data wipe: full wipe (typed `DELETE ALL DATA`/`DELETE SELECTED`),
  selective datasets incl. tracking, wipe preview, accounts-domain wipe.
* FR-SYS-5 Settings, sidebar customization, notifications & staff emails,
  health snapshot re-baseline, busy-retry write locks.

## 2. Non-functional requirements

* NFR-1 **Reliability**: all-or-nothing writes (savepoints/transactions),
  busy-timeout + retry for SQLite contention, FK enforcement ON.
* NFR-2 **Portability**: runs on low-power hosts; journal mode WAL or DELETE
  auto-selected per filesystem; 64 MB upload default.
* NFR-3 **Performance**: dropdown caches, Jinja bytecode cache, pooled
  connections with pre-ping/recycle; batch inserts in engines.
* NFR-4 **Security**: session hardening, CSRF tokens, permission map
  deny-by-default on `/api`, optional backup encryption, plaintext password
  purge.
* NFR-5 **Auditability**: every mutation can be attributed (username
  snapshots; event tables in tracking modules).
* NFR-6 **Localisation**: English UI with Urdu bill/receipt printing.
* NFR-7 **Data safety**: pre-import backups, pre-restore safety backup,
  manifest SHA-256 verification, archive-before-migration policy.

---

## Change log (append-only — never rewrite)

- 2026-12-10 · Document created from recursive app study · arena/cad15de0-amsv6 · (initial)
