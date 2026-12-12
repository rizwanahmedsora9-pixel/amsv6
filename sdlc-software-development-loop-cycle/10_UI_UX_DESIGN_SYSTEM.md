---
title: UI/UX Design System
doc_version: 1.0.3
last_updated: 2026-12-12
owner: UNVERIFIED
status: living
update_triggers: screen/component/design-token/navigation change
---

# 10 · UI/UX Design System

Server-rendered Jinja + Bootstrap 5.3 + vanilla JS. No SPA, no build step.
153 templates, 25 first-party JS/CSS files (measured 2026-12-10).

## 1. Navigation map (data-driven)

Sidebar rows come from `SidebarCategory`/`SidebarItem` (`models/sidebar.py`), seeded by
`app/services/sidebar_nav.py` (996 lines), user-editable at `/settings/sidebar`.
Top-level areas (defaults, `VERIFIED` from seed descriptions):

```
Home (/) · Dashboard · Direct Sales · Bookings · Payments · Pending Bills ·
Returns · GRN · Stock · Dispatch · Cement Conversion · Lost Ledger ·
Clients · Suppliers · Materials · Services · Delivery Persons ·
Client Ledger · Financial Ledger · Decision Ledger · Supplier Ledger ·
Accounts · Cash Flow · Reconciliation · Tracker · P&L Reports ·
Notifications · Tasker · Promises · Follow Up · Import/Export ·
Logs · Settings · System Report · Wipe tools (admin)
```

Hidden-by-default items can be re-enabled per user (`is_hidden`, `sort_order`).

## 2. Screens (templates by area)

| Area | Key templates |
|------|---------------|
| Shell | `layout.html`, `login.html`, `index.html` |
| Sales | `direct_sales.html`, `bookings.html`, `payments.html`, `pending_bills.html`, `view_bill.html`, `material_returns.html`, `mixed_transactions.html`, `bill_collision_resolution.html`, `bill_verify.html` |
| Stock | `grn.html`, `grn_wizard.html`, `stock_summary.html`, `lost_ledger.html`, `cement_conversion*.html`, `dispatching.html`, `tracking.html`, `receiving.html` |
| Ledgers | `client_ledger.html`, `client_ledger_material_analysis_print.html`, `client_ledger_public.html`, `client_ledger_qr.html`, `financial_ledger.html`, `decision_ledger.html`, `supplier_ledger.html`, `delivery_persons.html`, `material_ledger.html` |
| Finance | `accounts/*` (19), `cash_flow.html`, `daily_reconciliation.html`, `financial_tracker.html`, `profit_reports.html`, `unpaid_transactions.html` |
| Tracking | `tasker.html`, `payment_promises.html`, `client_followup.html` |
| System | `settings.html`, `logs/*` (7), `notifications*.html`, `system_report.html`, `sidebar_settings.html`, `admin_dashboard.html`, `import_export*.html` |
| Partials | `_ui/*` (page_header, kpi_tile, filter_bar, data_table_card), `partials/*` (receipt print, profit tables), `_bill_sheet.html`, modals |

## 3. Design tokens & theming

| Token/style | Where |
|-------------|-------|
| Default theme `dark_navy` (persisted in `settings.ui_theme`) | `models/core.py:117`, `/api/ui/theme` |
| Colors, spacing, typography | `static/theme.css`, `static/ui.css` |
| Fonts | `static/fonts/` Inter + DejaVu (license files present) |
| Icons | vendored Bootstrap Icons 1.10.0 |
| Components | Bootstrap 5.3.0 CSS/JS (vendored), flatpickr 4.6.13 (dates) |

Theme switch: `static/theme.js` + `sidebar_settings.js`.

## 4. Interaction patterns

- **Searchable selects (combobox):** one shared implementation lives in `layout.html`
  (`showCombobox` / `filterCombobox` / `toggleCombobox` / `selectComboboxItem` + the fixed-position
  `.combobox-list` / `.combobox-item` styles). A filter field opts in by rendering an input-group
  input with `onfocus="showCombobox(...)"` / `oninput="filterCombobox(...)"`, a chevron toggle, and a
  `.combobox-list` of `[data-combo-code][data-combo-name]` rows; adding `data-combo-list` /
  `data-combo-display` also enables the delegated keyboard handling (↑ ↓, Enter, Escape, Tab).
  Used by Tracking (client/material), Client Ledger client search, and — since 2026-12-11 — the
  **Notifications** search box (active clients by code + name; free bill/reason text still allowed).
  Never write a page-local autocomplete; bind to these helpers.
- **Tables:** server-rendered rows + `data_table_card` partial; filter bars; print styles.
- **Modals:** lazy-loaded via `lazy_modal_loader.js` (`/modals` endpoints, e.g.
  `clients.py:107`, `pending_bills.py:78`) to keep first paint light.
- **Live data:** `/api/ledger_revision` polling (`ledger_live.js`); Tasker alarm polling
  (`tasker_alarm.js`), siren sound (`tasker_siren.js`, tested by `tests/test_payment_promises_siren.js`).
- **Receipts:** print CSS partials + auto-print hook (`partials/_receipt_auto_print.html`);
  Urdu terms modal (`partials/urdu_terms_modal.html`).
- **Dates:** flatpickr; PK naive timestamps.
- **Feedback:** Flask `flash` messages; confirm dialogs before destructive actions.

## 5. Accessibility & i18n

- `UNVERIFIED:` no automated a11y tests or ARIA audit found — Bootstrap provides baseline
  semantics only. Gap recorded in [21_ROADMAP](21_ROADMAP_AND_BACKLOG.md).
- i18n: **not** gettext-based; bilingualism is feature-level — Urdu bill labels via
  `bill_label` Jinja filter, Urdu names (`urdu_names.py`), Urdu receipt PDF
  (`urdu_receipt.py`, `tests/test_urdu_receipt_print.py`). UI chrome is English.
- Printed client documents share that one sheet: the Material Analysis report
  prints through `urdu_material_analysis.py` on the same primitives (letterhead,
  QR, navy table header, zebra rows, summary bar, signature rule), with its own
  column map (`?lang=ur`); `?lang=en` gives the plain A4 report.

## 6. Frontend conventions

- No npm/Node: edit `static/*.js` directly; keep vanilla ES, no framework.
- CSRF: layout auto-attaches `_csrf_token` to forms and patches `fetch` to send
  `X-CSRF-Token` (`app/hooks.py:370–376` comment).
- Mobile: yard PCs over LAN HTTP; UI is desktop-first (`INFERRED` from dense tables).

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | UI system documented from templates/static inventory | AI agent (Arena) | CHG-0001 |
| 2026-12-11 | Material Analysis print sheet added to Ledgers templates | AI agent (Arena) | CHG-0003 |
| 2026-12-11 | Material Analysis printed as the Urdu bill sheet | AI agent (Arena) | CHG-0004 |
| 2026-12-11 | Notifications search → shared client combobox documented | AI agent (Arena) | CHG-0005 |
| 2026-12-12 | Edit sheet Manual Bill No: always editable, has-bill checkbox derived (never a lock); null bill renders empty, not "None" | AI agent (Arena) | CHG-0008 |
