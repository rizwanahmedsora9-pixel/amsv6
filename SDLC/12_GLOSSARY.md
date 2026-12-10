# 12 · Glossary & Data Policy

> **LIVING DOCUMENT** — see [README THE RULE](README.md).
> New domain term or entity → add it here.

## 1. Domain terms

| Term | Meaning |
|---|---|
| AMS | Ahmed/Fazal Building Materials management system (this app) |
| SB / MB | System Bill (`SB-<NS>-<seq>`, auto) / Manual Bill (`MB NO.<n>`) |
| entry_seq | permanent sequence number stamped on transaction rows (migration 0016) |
| GRN | Goods Received Note — supplier purchase with landed FIFO cost layers |
| FIFO allocation | stock layers consumed in first-in-first-out order by sales/returns |
| Open Cement | reserved material category for bag↔loose-cement conversion |
| Pending bill | undelivered financial obligation (delivered-vs-undelivered tracking) |
| Waive-off | documented write-off of a receivable with reason + audit |
| Recon basket | working set of rows under cash reconciliation |
| Shift close / day lock | daily cash-count close with persisted snapshots |
| FBM | Fazal Building Materials (rental module prefix `fbm_*`) |
| Tasker | isolated delivery-tracking board (NEW→NOTED→LOADED→DISPATCHED→DELIVERED) |
| Payment Promise | tracked promise that a party will pay by a due time |
| Follow-Up note | private conversation-tracking note on a tabbed board |
| Alarm / siren | overdue blocking UI (full-screen + looping sound) |
| `.amsdb` | portable full-database SQLite snapshot (with `__ams_full_db_meta__`) |
| AMSENC1 | encrypted backup container format (salt + Fernet) |
| Tracking DB | `ams_tracking.db` — separate database for the 3 tracking modules |
| Wipe | explicit typed-confirmation data reset (full or selective datasets) |
| PK time | naive Asia/Karachi timestamps used everywhere |
| Void / unvoid | reverse a sale/entry with stock + ledger restoration |

## 2. Data policy notes

* Identity (`user`) and configuration survive data wipes; business data does
  not; system audit history is preserved by design.
* Tracking-module rows are conversation logs: snapshots (text names), never
  links to masters; wiped with data wipes; carried in every backup.
* Backups may contain every credential hash — encrypt before leaving the host.
* Public QR pages expose exactly one bill or one client ledger per signed URL.

---

## Change log (append-only — never rewrite)

- 2026-12-10 · Document created from recursive app study · arena/cad15de0-amsv6 · (initial)
