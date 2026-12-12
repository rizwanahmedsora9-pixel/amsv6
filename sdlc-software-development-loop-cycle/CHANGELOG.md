---
title: Changelog (append-only, newest first)
doc_version: 1.0.6
last_updated: 2026-12-12
owner: UNVERIFIED
status: living
update_triggers: every change to the app
---

# Changelog

Newest at top. Append-only — never rewrite or delete entries.

## CHG-0008 — 2026-12-12 — fix

- **Summary:** Edit sheet **Manual Bill No is never locked again** — the owner reported *"manual book no field seems uneditible when we try to edit after first save"*. Two stacked causes: (1) the "This transaction has a Bill No" checkbox was a **gate** — whenever a sale had been saved without a manual bill (normal: auto invoice), `initializeLazyEditSaleModal` set the input to `readOnly` + cleared it, so the field went dead exactly when the server demands a bill for credit-style edits; (2) the modal rendered `value="{{ sale.manual_bill_no }}"` and this Jinja renders a null column as the literal text **`None`** — the old lock's init-clear used to wipe that text, masking the bug. Fix: `bindEditHasBillToggle` makes the field **always editable** with the checkbox as derived state (typing ticks it, unticking empties the field, re-typing works — the old lock trapped operators after an untick); the template renders `value="{{ sale.manual_bill_no or '' }}"` (same one-liner applied to `_booking_edit_modal.html` and `payments.html`); `applyEditSaleDraft` re-syncs the toggle after a draft restore (programmatic `.value` writes don't fire `input`). The edit handler never read `has_bill`, so no server change was needed. New tests: markup contract (no `readonly`/`disabled`/`None` for sales with and without a bill) + a jsdom run driving the real rendered page and modal (type → tick, untick → clear, re-type, draft sync).
- **Files touched:** `templates/direct_sales.html`, `templates/_direct_sale_edit_modal.html`, `templates/_booking_edit_modal.html`, `templates/payments.html`, `tests/test_edit_manual_bill_field.py` (new), `tests/js/edit_manual_bill_toggle.js` (new)
- **Docs updated:** SDLC/10_CHANGELOG, SDLC/06_UX_UI_FLOWS, SDLC/07_TESTING_QA, CHANGELOG, SDLC_LOOP_LOG, 10_UI_UX_DESIGN_SYSTEM, 14_TEST_STRATEGY_AND_QA
- **Author:** AI agent (Arena)

## CHG-0007 — 2026-12-12 — fix

- **Summary:** Editing a sale no longer blocks with a **false** `Rate is required for the non-booked qty (…)` on booked rows that the sale being edited already consumed (production report from rizwanahmed.pythonanywhere.com: dialog listing "Manual Bill No is required" + rate demands for rows 1 and 3). Root cause: `/api/client_booking_status/<client_code>` counted the edited sale's own delivery/allocations, so re-opening a sale that used the client's whole booking showed balance 0, the row badge flipped to NON-BOOKED, and `validateSaleFormBeforeSubmit` demanded a rate for fulfilment the server still treats as rate-0 — while the edit handler (`_direct_sales_edit_direct_sale.py`) explicitly excludes the edited sale's own entries when recomputing balances (client/server divergence). Fix: the API gains an optional `?exclude_sale_id=` that applies the **same** exclusion predicate to delivered totals, booked returns and per-lot `BookingAllocation` remainders; the edit modal form carries `data-exclude-sale-id="{{ sale.id }}"` and `updateBookingStatus` passes it automatically (the add form never does). The "Manual Bill No is required for this sale type" line in the same dialog is correct — it matches the server's edit policy (Credit Customer / Mixed Transaction / Open Khata require a manual bill on save) and the operator simply fills it in. New test `tests/test_booking_status_exclude_sale.py` reproduces the full-consumption case (balance 0 without the param, restored with it), asserts the markup contract (edit modal carries the attribute, add form does not) and that a no-op edit keeps the booking allocation.
- **Files touched:** `app/blueprints/api.py`, `templates/direct_sales.html`, `templates/_direct_sale_edit_modal.html`, `tests/test_booking_status_exclude_sale.py` (new)
- **Docs updated:** SDLC/10_CHANGELOG, SDLC/07_TESTING_QA, CHANGELOG, SDLC_LOOP_LOG, 09_API_AND_INTERFACE_SPEC, 14_TEST_STRATEGY_AND_QA
- **Author:** AI agent (Arena)

## CHG-0006 — 2026-12-12 — test

- **Summary:** New end-to-end test `tests/test_direct_sale_booked_due_flow.py` guards the exact cycle the operator asked to be verified: open the Sale page, pick a client that has an open booking, save a **Booked + Due (Mixed Transaction)** sale containing his booking item (rate blank → auto-split against the booking balance) plus due items (chargeable @ rate) with a partial payment, then open the edit modal and edit the same bill (booking qty 10 → 25, due qty 200 → 300, paid 2000 → 1500). Every step asserts the redirect **and** the flash contract (success vs `danger`), then the persisted rows: sale bound to the client, booking line at rate 0, BookingAllocation created on save **and surviving the edit at the new qty** (the edit handler excludes the edited sale's own entries when recomputing booking balances), ledger entries rewritten with no stale rows (`Booking Delivery` / `Credit Customer` categories), invoice/amount/paid recomputed, and `Material.total` rebuilt from entries (due 5000→4800→4700, booked 500→490→475). Result: **all checks pass — no errors in create → save → edit**. Stock must be seeded with GRN + IN entries because `_rebuild_material_totals` recomputes totals from active IN/OUT Entry rows.
- **Files touched:** `tests/test_direct_sale_booked_due_flow.py` (new)
- **Docs updated:** SDLC/10_CHANGELOG, SDLC/07_TESTING_QA, CHANGELOG, SDLC_LOOP_LOG, 14_TEST_STRATEGY_AND_QA
- **Author:** AI agent (Arena)

## CHG-0005 — 2026-12-11 — feat

- **Summary:** Notifications (`/notifications`) → filter bar → **Search** is now a searchable, list-style client combobox, matching the combobox already used on Tracking and Client Ledger. Typing a word live-filters the active-client suggestion list (client code + name per row), a chevron button opens the full list, and clicking a row fills the box with the chosen client name; ArrowDown/Enter/Escape/Tab keyboard picking is picked up from the shared `layout.html` combobox JS via `data-combo-list` / `data-combo-display`. The input keeps `name="q"` inside the existing GET filter form, so a picked client and a free-text bill-number or reason term both still filter through the unchanged server-side search (`_build_notification_rows`). No route, model or service change.
- **Files touched:** `templates/notifications.html`, `tests/test_notifications_client_search.py` (new), `tests/js/notifications_client_combobox.js` (new)
- **Docs updated:** CHANGELOG, SDLC_LOOP_LOG, 10_UI_UX_DESIGN_SYSTEM, 14_TEST_STRATEGY_AND_QA, SDLC/10_CHANGELOG
- **Author:** AI agent (Arena)

## CHG-0004 — 2026-12-11 — feat

- **Summary:** Client Ledger → Material Analysis → **Print report** now prints the **approved Urdu bill sheet** the shop uses for a sale (letterhead in Nastaleeq, QR block, navy rules, four-cell time/date strip, pale party panels, navy table header over zebra rows, summary box with the solid navy total bar, signature rule, notes band) instead of a plain English A4 report. Same route `GET /ledger/<id>/material-analysis/print`; new `?lang=ur` (default) / `?lang=en` (the English A4 sheet, kept for internal use) and `?format=html` (force the browser print page). The sheet carries its own table columns (material / category / qty / amount / rent, or category / items / qty / payment / rent / share) through a new per-document column map in `urdu_receipt`; the bill's own columns, wording and geometry are unchanged (byte-identical HTML verified before/after). Figures come from the same `build_client_material_analysis` aggregation as the tab. `build_client_material_analysis` now carries the catalogue's saved `name_ur` so a material with an Urdu spelling prints with it. New service `urdu_material_analysis.py`.
- **Files touched:** `app/services/urdu_material_analysis.py` (new), `app/services/urdu_receipt.py`, `app/blueprints/ledgers/_client_material_analysis_print.py`, `app/blueprints/ledgers/_client_financial_ledger.py`, `templates/client_ledger.html`, `tests/test_client_material_analysis_print.py`
- **Docs updated:** CHANGELOG, SDLC_LOOP_LOG, 04_FEATURE_CATALOG, 07_TECHNICAL_DESIGN, 09_API_AND_INTERFACE_SPEC, 10_UI_UX_DESIGN_SYSTEM, 14_TEST_STRATEGY_AND_QA, SDLC/10_CHANGELOG
- **Author:** AI agent (Arena)

## CHG-0003 — 2026-12-11 — fix

- **Summary:** Client Ledger → Material Analysis → **Print report** now opens a proper printable sheet (`/ledger/<id>/material-analysis/print?report=category|material`, new template `client_material_analysis_print.html`, new module `_client_material_analysis_print.py`) instead of calling `window.print()` on the dark-themed ledger page. Root cause of the unreadable printout: Bootstrap's `.table-dark` paints each cell from `--bs-table-bg` (#212529) while the page print block forces text to black, and `print-color-adjust: exact` made the printer honour it. Also fixed in-page print CSS for the tab: `.table-dark` cells flattened to paper (variables + cell boxes), header/total rows kept distinguishable, `break-inside: avoid` no longer applied to `table`/`thead`/`tbody`/`.card` (it clipped long reports), column headers repeat per page, report heading never orphaned. The analysis pane is now server-rendered as the active pane for `?tab=analysis`, so a JS-off view (and Ctrl+P) shows/prints the requested tab. New permission mapping `print_client_material_analysis → can_view_client_ledger`.
- **Files touched:** `app/blueprints/ledgers/_client_material_analysis_print.py` (new), `templates/client_material_analysis_print.html` (new), `templates/client_ledger.html`, `app/services/constants.py`, `tests/test_client_material_analysis_print.py` (new)
- **Docs updated:** CHANGELOG, SDLC_LOOP_LOG, 04_FEATURE_CATALOG, 09_API_AND_INTERFACE_SPEC, 10_UI_UX_DESIGN_SYSTEM, 14_TEST_STRATEGY_AND_QA, SDLC/10_CHANGELOG
- **Author:** AI agent (Arena)

## CHG-0002 — 2026-12-10 — docs

- **Summary:** Verification gates executed: check_docs.sh PASS (32 docs, 6 ADRs, 6 templates); route/env/dep cross-checks green (666 routes, 46 env vars, deps); accuracy spot-check 10/10; secret scan clean (only SEC-001 default-credential discussion); Mermaid ERD 32 relationship lines syntax-validated.
- **Files touched:** all docs in this folder; `scripts/check_docs.sh`
- **Docs updated:** 00_PROGRESS_LEDGER (verification results), CHANGELOG, SDLC_LOOP_LOG
- **Author:** AI agent (Arena)

## CHG-0001 — 2026-12-10 — docs

- **Summary:** Initial reverse-engineered documentation baseline: rule installed, skeleton created.
- **Files touched:** `AGENTS.md`, `CLAUDE.md`, `sdlc-software-development-loop-cycle/**`
- **Docs updated:** all (skeleton)
- **Author:** AI agent (Arena)

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Changelog created | AI agent (Arena) | CHG-0001 |
| 2026-12-11 | Material Analysis print sheet (bug fix) | AI agent (Arena) | CHG-0003 |
| 2026-12-11 | Material Analysis printed as the Urdu bill sheet | AI agent (Arena) | CHG-0004 |
