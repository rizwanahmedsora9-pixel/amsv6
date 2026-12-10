# 01 · PRD — Product Requirements Document

> **LIVING DOCUMENT** — see [README THE RULE](README.md). Update when the
> product changes; append to the change log at the bottom.
> Status: reconstructed from the implementation (v6.0, schema v44).

## 1. Product summary

**AMS v6** (*AMS SYSTEM FOR EASE*) is a **single-store building-materials
trading ERP** for a shop/yard (source defaults branded for Fazal Building
Materials / Ahmed Cement). It records purchases, advance bookings, cash and
credit sales, deliveries, payments and receipts, and keeps stock, party
balances, financial accounts and profit/loss consistent — printable on
English and Urdu bills with QR links.

Its distinguishing business concerns:

* **booked vs supplied** quantities (bookings allocate from FIFO stock),
* **delivered vs undelivered** financial obligations (pending bills),
* **landed FIFO inventory cost** (GRN landed cost + allocations),
* **a commercial document is not its money settlement** (invoices vs payments),
* **isolated conversation tracking** (Tasker, Payment Promises, Client Follow
  Up) that deliberately posts **no** accounting entries.

## 2. Problem and intended value

Staff juggle paper bills, yard dispatches, bookings, supplier obligations and
cash. Without consistent linkage, receipts get double counted, bookings look
like revenue, returns reverse stock without cost, and nobody can explain a
cash difference. AMS must make these questions answerable from traceable
records:

* What stock is available, in what unit, at what landed cost?
* What has each customer ordered, paid, received, returned, cancelled?
* What do we owe suppliers, charge recipients and delivery people?
* Which cash/bank movement settled which obligation?
* Why does physical cash differ from the ledger?
* Which profit figures are supported by recorded cost?
* Who changed a record, when, and with what visible effect?

## 3. Users and access boundaries

| Persona | Jobs | Access concept |
|---|---|---|
| Owner / store admin | Masters, users, accounts, imports, backup, corrections, wipes | `admin` (plus `root` helpers, mostly disabled) |
| Sales / cash counter | Bookings, sales, receipts, print bills | `user` + per-permission `can_*` flags |
| Purchasing / yard | GRN receiving, dispatch, stock | module permissions |
| Accountant | Accounts, supplier/driver payments, cash flow, reconciliation, reports | permissions; some masters admin-only |
| Read-only reviewer | inspect without writes | `access_mode='read_only'` |
| Delivery team | advance Tasker stages | any signed-in user (stages) |
| Private follow-up user | Client Follow Up notes | username allowlist (Adnan Ahmed) |
| External recipient | read one bill / live client ledger | signed QR URL, no account |

## 4. Goals and success measures

| Goal | Measure | Evidence |
|---|---|---|
| Reliable posting | no partial document/stock/account state after failures | transaction fault tests |
| Consistent finances | source, ledger, posting agree to the paisa | reconciliation + integrity audit |
| Accurate stock | IN − OUT = closing per material/unit; corrections have sources | stock/conversion/return tests |
| Recoverability | verified backup + staged restore drill | restore drill, backup manifest hashes |
| Visible obligations | every overdue task/promise/note alarms its owner | browser/alarm UAT |
| Auditability | every change has who/when trail | audit_log, activity logs, module event tables |

## 5. In-scope capability groups

1. **Masters** — clients, suppliers, materials, categories, services,
   delivery persons, account masters, terms & conditions.
2. **Purchasing / receiving** — GRN with landed costs, charges, payments,
   FIFO layers, consumption & conversions (cement bags ↔ open cement).
3. **Sales & bookings** — bookings with FIFO allocation, direct sales,
   invoices, returns, waive-offs, drafts, bill numbering (SB/MB).
4. **Delivery & rents** — dispatch/load, delivery persons, driver payments,
   delivery rents.
5. **Money** — payments/receipts, pending bills, loan register, account
   transactions, cash flow, cash drawer, daily reconciliation & shift close.
6. **Reporting & ledgers** — client/supplier ledgers, financial tracker,
   profit & loss (realised/unresolved), decision ledger, entries register,
   daily transactions, stock reports.
7. **Conversation tracking (isolated)** — Tasker board (NEW→NOTED→LOADED→
   DISPATCHED→DELIVERED with deadlines + sirens), Payment Promises, Client
   Follow Up (tabbed notes, overdue blocking alarm). Stored in a separate
   tracking database; wiped with data wipes; carried in backups.
8. **Documents** — English/Urdu bills & receipts (PDF/print), QR codes to
   bills and live client ledgers.
9. **Data movement** — full-raw XLSX import/export, full DB snapshots
   (`.amsdb`), legacy migration, data lab, import review/triage.
10. **System & safety** — users/permissions, audit & activity logs, settings,
    sidebar customization, daily/root backups, data wipe (full & selective),
    health snapshot, notifications, system report.

## 6. Non-negotiable business rules

* Bookings are **not** revenue; only supplied/delivered goods are.
* FIFO landed cost is the cost basis for profit; unresolved cost is labelled
  as such, never silently invented.
* Document ≠ settlement: invoices, payments, receipts and returns are
  separate records with explicit links.
* Bill numbers (SB auto / MB manual) are permanent and collision-checked.
* Tracking modules never post accounting entries and never follow master
  data (plain-text snapshots).
* A wipe must be explicit (typed confirmation), covered by a backup path,
  and preserve identity/config/system history.
* Timestamps are naive **Asia/Karachi** everywhere.
* Every financial correction leaves an audit trail.

## 7. Out of scope / not claimed

* Multi-tenant SaaS (root/tenant surfaces exist but are disabled).
* Payroll, HR, manufacturing, multi-branch consolidation.
* Online payment gateways, e-invoicing authority integrations.
* Automatic exchange-rate or multi-currency handling (PKR only).

## 8. Constraints and dependencies

* Single-process-friendly Flask app on **SQLite** (WAL or DELETE per host);
  works on low-power hosts (PythonAnywhere, LAN yards).
* Python 3.11+; deps pinned in `requirements-lock.txt`.
* Urdu fonts for receipts (pymupdf/reportlab optional stacks).
* SMTP (optional) for backup emails; encryption of backups optional
  (`AMS_BACKUP_ENCRYPTION_*`).

## 9. Prioritized roadmap (proposed)

See [11_ROADMAP_BACKLOG.md](11_ROADMAP_BACKLOG.md) — kept there so this PRD
stays stable; roadmap changes append to both files.

## 10. Approval questions

* Are the goal measures above accepted, and which KPIs get numeric targets?
* Should Client Follow Up stay username-allowlisted or become a role?
* Retention policy for audit/activity logs beyond current defaults?

---

## Change log (append-only — never rewrite)

- 2026-12-10 · Document created from recursive app study (v6.0 / schema v44) · arena/cad15de0-amsv6 · (initial)
