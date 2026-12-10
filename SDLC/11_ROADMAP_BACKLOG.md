# 11 · Roadmap & Backlog

> **LIVING DOCUMENT** — see [README THE RULE](README.md).
> New idea / debt / open item → append it here (status column keeps it honest).

## 1. Proposed roadmap (next PLANNING loop)

| Priority | Item | Status |
|---|---|---|
| P1 | Replace the 2 pre-existing test failures' missing fixture (`AMS_FULL_20261116-044312.amsdb`) with a checked-in miniature fixture or explicit skip | open |
| P1 | Update `deliverables/AMS_Documentation_Pack` docs 06_DATABASE_DESIGN/16_BACKUP_DR for the `ams_tracking.db` layout (they predate PR #42) | open |
| P2 | Numeric KPIs for goal measures in the PRD (save latency, incident rate, restore duration) with dashboard surfacing | proposed |
| P2 | Configurable Client-Follow-Up access (role instead of username allowlist) | question with owner |
| P3 | Load/performance smoke suite (import 100k rows, ledger render timing) | proposed |
| P3 | jsdom installed in CI so browser JS checks run instead of skip | proposed |
| P3 | `tools/data_status.py`: add a tracking-database section | open |

## 2. Known debt / caveats

* AMS-2026-1119-03 (partially fixed): repo-vs-shipped test divergence —
  reconcile when the shipped tree is next imported.
* GET-side effects on some legacy read routes (PRD §8 caveat).
* Backup encryption requires optional `cryptography` package + passphrase
  discipline (out-of-band).
* `MANIFEST_SHA256.txt` is a release-era artifact; regenerate at release time.

## 3. Out-of-scope parking lot

* Multi-tenant SaaS activation (root/tenant code exists, disabled).
* Online payments, e-invoicing, payroll, multi-branch.

---

## Change log (append-only — never rewrite)

- 2026-12-10 · Document created from recursive app study · arena/cad15de0-amsv6 · (initial)
