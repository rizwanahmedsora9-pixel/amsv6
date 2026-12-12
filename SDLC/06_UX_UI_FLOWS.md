# 06 · UX / UI Flows

> **LIVING DOCUMENT** — see [README THE RULE](README.md).
> New page or user-visible flow → add it here (template count: 153 HTML).

## 1. Page map

| Area | Key pages (templates) |
|---|---|
| Entry | `login.html`, `index.html` dashboard, `layout.html` shell + sidebar |
| Masters | `clients.html`, client categories/modals, suppliers, materials, `delivery_persons.html`, terms |
| Sales | `bookings.html`, `direct_sales.html`, bill sheets (`_bill_sheet.html`), `bill_collision_resolution.html`, `bill_verify.html`, returns |
| Operations | `dispatching.html`, `deliveries.html`, `grn.html` + `grn_wizard.html`, `cement_conversion.html`, stock views |
| Money | `cash_flow.html`, `daily_reconciliation.html` (`_daily_recon_board.html`), `financial_tracker.html`, `financial_ledger.html`, `ledger.html` |
| Ledgers/reports | `client_ledger.html` (+print/public/QR variants), supplier ledger PDF, `decision_ledger.html`, `daily_transactions.html`, `transaction chronology`, P&L pages |
| Tracking boards | `tasker` board, payment promises board, `client_followup.html` (tabbed) |
| System | `settings.html` (users, wipe, backup), `daily_backup_settings.html`, logs (`activity_log.html`), `admin_dashboard.html`, `system report`, `import_export_new.html` + import review/progress |
| Public | QR bill view, `client_ledger_public.html` (read-only) |

## 2. Signature interaction patterns

* **Type-to-search combos** for client/material/supplier/delivery person.
  One shared implementation in `layout.html` (`showCombobox` / `filterCombobox` /
  `toggleCombobox` / `selectComboboxItem` + the fixed `.combobox-list` style):
  focus opens the list, typing filters it, click or ↑ ↓ + Enter picks a row
  (Escape/Tab closes). Pages opt in with an input-group + chevron toggle + a
  `[data-combo-code][data-combo-name]` list; `data-combo-list` /
  `data-combo-display` also switch on the delegated keyboard handling.
  Bind to these helpers — do not write a page-local autocomplete. Current users:
  Tracking (client, material), Client Ledger client search, Notifications search
  (active clients by code + name; bill-number / reason text still allowed).
* **Blocking alarms**: overdue Tasker/Promise/Follow-Up raise full-screen
  popups with a looping siren (WebAudio) that cannot be dismissed until the
  item is snoozed/resolved; alarm state is recomputed on read (no worker).
* **Typed confirmation** for destructive flows (`DELETE SELECTED`,
  `DELETE ALL DATA` on the wipe modal, with live preview of rows/tables).
* **Sidebar customization** (drag placement, persisted per user; private
  Follow Up entry only for the allowlisted user).
* **Bilingual documents**: English/Urdu bills & receipts with a language
  toggle on print layouts; Urdu name fields on masters.
* **Drafts**: unsaved direct sales persist as drafts (`direct_sale_draft`).
* **Status workflows with stamps**: bookings, GRN, Tasker stages show who +
  when; edit policies restrict retro changes (`EDIT_POLICY.md`).

## 3. User flows worth knowing

1. **Sale flow**: client → items (FIFO) → discounts → bill no (SB/MB) →
   print → optional return/waive → ledger reflects settlement.
2. **Booking flow**: booking with advance → allocation → convert/supply →
   pending bill cleared or cancelled (cancel plan computed).
3. **GRN flow**: wizard → landed cost + charges → FIFO layers → optional
   payment → supplier ledger.
4. **Daily close**: count cash/bank → post differences → shift close →
   day lock → reconciliation board resets.
5. **Wipe flow**: settings → tick datasets (preview counts) → typed confirm →
   post-wipe bookkeeping + audit entry.
6. **Restore flow** (maintenance): choose backup → safety backup → restore →
   split tracking DB → uploads swapped (see 09).

## 4. Accessibility/robustness notes

* Forms are CSRF-tagged; failures flash with actionable text (wipe errors
  explain the blocking step without leaking SQL).
* Tables keep row order stable (client ledger ordering tests pin this).
* Empty states are labelled; the Open Cement category is system-managed.

---

## Change log (append-only — never rewrite)

- 2026-12-10 · Document created from recursive app study (153 templates counted) · arena/cad15de0-amsv6 · (initial)
2026-12-11 · Notifications search box is now a searchable list-style client combobox (shared layout.html combobox: type-to-suggest active clients by code/name, chevron list, click/↑↓/Enter pick; free bill/reason text still filters server-side via q); 4 tests added · arena/a6bbdcdb-amsv6 — CHG-0005 · 06_UX_UI_FLOWS.md, 07_TESTING_QA.md
2026-12-12 · Fix: Edit sheet Manual Bill No field is never locked again — the has-bill checkbox became derived state (typing ticks it, unticking clears the field) instead of a readOnly gate, the modal renders value with or '' so a null bill no longer shows the literal text None, and draft restore re-syncs the toggle; same None-render fix in the booking edit modal and payments forms; 2 new tests (markup contract + jsdom runtime) (suite 294 tests / 28 files) · arena/e88219e6-amsv6 · 06_UX_UI_FLOWS.md, 07_TESTING_QA.md
