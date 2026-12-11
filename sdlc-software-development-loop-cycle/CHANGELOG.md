---
title: Changelog (append-only, newest first)
doc_version: 1.0.1
last_updated: 2026-12-11
owner: UNVERIFIED
status: living
update_triggers: every change to the app
---

# Changelog

Newest at top. Append-only — never rewrite or delete entries.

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
