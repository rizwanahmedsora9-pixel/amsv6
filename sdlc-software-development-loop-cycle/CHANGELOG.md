---
title: Changelog (append-only, newest first)
doc_version: 1.0.3
last_updated: 2026-12-11
owner: UNVERIFIED
status: living
update_triggers: every change to the app
---

# Changelog

Newest at top. Append-only — never rewrite or delete entries.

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
