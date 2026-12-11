---
title: SDLC Loop Log (append-only)
doc_version: 1.0.3
last_updated: 2026-12-11
owner: UNVERIFIED
status: living
update_triggers: every change to the app
---

# SDLC Loop Log

Append-only, newest on top. Every change mapped to the phases it traversed.

`Date | Change ID | Title | Phase(s) traversed | Decision & rationale | Docs updated | Files changed | Outcome | By`

| Date | Change ID | Title | Phase(s) traversed | Decision & rationale | Docs updated | Files changed | Outcome | By |
|------|-----------|-------|--------------------|----------------------|--------------|---------------|---------|-----|
| 2026-12-11 | CHG-0005 | Notifications search becomes a searchable client combobox | Learn, Build, Test | Operator reported the Notifications search box had no suggestions, unlike the rest of the app. Decision: bind the existing search input to the **shared** combobox already used by Tracking/Client Ledger (`layout.html` global JS) instead of writing a page-local widget — one behaviour, one look, keyboard support for free; the field keeps `name="q"`, so picking a client and typing a bill/reason term both still flow through the unchanged server-side filter | 10_UI_UX_DESIGN_SYSTEM, 14_TEST_STRATEGY_AND_QA, CHANGELOG, this log | templates/notifications.html, tests/test_notifications_client_search.py, tests/js/notifications_client_combobox.js | shipped (4 new tests: markup contract, server-side filter, anonymous redirect, jsdom typing/click/keyboard run; suite 281 passed / 2 pre-existing env failures) | AI agent (Arena) |
| 2026-12-11 | CHG-0004 | Material Analysis print should look like the shop's Urdu bill | Plan, Design, Build, Test | Operator asked for the printed report to match the approved Urdu sale bill. Decision: reuse the one approved sheet engine (`urdu_receipt`) with a per-document column map instead of hand-drawing a second Urdu layout — one font stack, one geometry, one drawing path (PDF + browser print), and the bill itself stays byte-identical. English A4 sheet kept behind `?lang=en` | 04_FEATURE_CATALOG, 07_TECHNICAL_DESIGN, 09_API_AND_INTERFACE_SPEC, 10_UI_UX_DESIGN_SYSTEM, 14_TEST_STRATEGY_AND_QA, CHANGELOG, this log | app/services/urdu_material_analysis.py, app/services/urdu_receipt.py, app/blueprints/ledgers/_client_material_analysis_print.py, app/blueprints/ledgers/_client_financial_ledger.py, templates/client_ledger.html, tests/test_client_material_analysis_print.py | shipped (8 tests in the file, suite 277 passed / 2 pre-existing env failures) | AI agent (Arena) |
| 2026-12-11 | CHG-0003 | Client Ledger → Material Analysis → Print report printed a black-on-black page | Learn, Plan, Build, Test | Operator reported the print output; root cause found in the CSS cascade (`.table-dark` cell background vs forced black text). Decision: give the tab its own paper document (same builder, no second source of truth) and harden the in-page print CSS — a print button must never depend on the theme or on JS-driven tab state | 04_FEATURE_CATALOG, 09_API_AND_INTERFACE_SPEC, 10_UI_UX_DESIGN_SYSTEM, 14_TEST_STRATEGY_AND_QA, CHANGELOG, this log | app/blueprints/ledgers/_client_material_analysis_print.py, templates/client_material_analysis_print.html, templates/client_ledger.html, app/services/constants.py, tests/test_client_material_analysis_print.py | shipped (4 new tests, suite 273 passed / 2 pre-existing env failures) | AI agent (Arena) |
| 2026-12-10 | CHG-B05 | Tracking DB separation (Tasker/Promises/FollowUp → ams_tracking.db) | Build, Test, Release | Physical isolation so tracking data can never mix with business data; backups merge/restore split | (then SDLC/04, FIXES-2026-12-10) | app/services/tracking_db.py, models/*, tests/test_tracking_db.py | shipped | BACKFILLED |
| 2026-12-05 | CHG-B04 | Decision ledger time filter fix | Build, Test | operator needs period filtering | (then SDLC) | FIXES-2026-12-05-decision-ledger-time-filter.md | shipped | BACKFILLED |
| 2026-11-29 | CHG-B03 | Tasker plan-vs-actual + two-cards fixes | Build, Test | board correctness | (then SDLC) | FIXES-2026-11-29-*.md | shipped | BACKFILLED |
| 2026-11-21/22 | CHG-B02 | Cash-flow master-data & cement-conversion fixes | Build, Test | delete/edit flows must not 500 | (then SDLC) | FIXES-2026-11-21/22-*.md | shipped | BACKFILLED |
| 2026-11-19 | CHG-B01 | AMS v6 audit remediation release | Discover, Plan, Build, Test, Release | 6 audit findings; integrity detectors + /api permission floor | CHANGELOG_AMSV6.md (root), RELEASE_METADATA.json | multiple | shipped (86/86 chain) | BACKFILLED |
| 2026-12-10 | CHG-0002 | Verification gates + packaging | Test, Review | Doc system must prove itself before shipping | 00_PROGRESS_LEDGER, CHANGELOG | scripts/check_docs.sh, all docs | PASS | AI agent (Arena) |
| 2026-12-10 | CHG-0001 | Initial reverse-engineered documentation baseline | Plan, Design | Install living-doc rule first, then study code, then write docs from evidence | all (skeleton) | AGENTS.md, CLAUDE.md, sdlc-software-development-loop-cycle/** | in progress | AI agent (Arena) |

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Log created | AI agent (Arena) | CHG-0001 |
| 2026-12-11 | Material Analysis print sheet (bug fix) | AI agent (Arena) | CHG-0003 |
| 2026-12-11 | Material Analysis printed as the Urdu bill sheet | AI agent (Arena) | CHG-0004 |
| 2026-12-11 | Notifications search → shared client combobox | AI agent (Arena) | CHG-0005 |
