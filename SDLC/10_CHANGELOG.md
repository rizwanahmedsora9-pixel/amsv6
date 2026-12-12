# 10 · Master Change Log (APPEND-ONLY)

> **LIVING DOCUMENT — APPEND ONLY.** Every change to the app adds one entry
> at the **bottom** of the active section. Never edit or delete old entries.
> Format: `YYYY-MM-DD · <what changed, one line> · <PR/commit/author> · <SDLC files touched>`
>
> Older history before 2026-12-10 is reconstructed from `RELEASE_METADATA.json`,
> `CHANGELOG_AMSV6.md`, `RELEASE_NOTES_*` and `FIXES-*.md`.

## v6.0 era (reconstructed baseline)

- 2026-11-18 · v5.2-era release notes and deployment docs produced · RELEASE_NOTES_2026-11-18 · (historical)
- 2026-11-19 · AMS v6.0 released (schema v44): integrity audit for deleted receivables/orphan receipts, /api deny-by-default floor, version/manifest metadata, invalid posting dates refused, cash-basis expense policy documented · RELEASE_METADATA.json · (historical)
- 2026-11-21 · Cash-flow master data fixes · FIXES-2026-11-21 · (historical)
- 2026-11-22 · Cash-flow delete-data error fixed; cash-flow runtime actions; cement-conversion linked destination + source-link filter · FIXES-2026-11-22-* · (historical)
- 2026-11-22 · Tasker implemented as isolated delivery tracking board (plan→as-built) · TASKER_PLAN.md · (historical)
- 2026-11-23 · Tasker: alarm siren, auto-refresh, cleanup + auto-clean, double-create fix, siren sound · FIXES-2026-11-23-tasker-* · (historical)
- 2026-11-29 · Tasker plan-vs-actual + two-cards-open-in-sale fix · FIXES-2026-11-29-tasker-* · (historical)
- 2026-12-05 · Decision-ledger time filter · FIXES-2026-12-05 · (historical)
- 2026-12-08 · Documentation pack 00–31 + appendices produced (PRD/SRS/design/runbooks) · deliverables/AMS_Documentation_Pack_2026-12-08.zip · (historical)

## Active log

- 2026-12-10 · Tracking modules (Tasker, Payment Promises, Client Follow Up) moved to a separate `ams_tracking.db` (SQLAlchemy bind `tracking`); boot migration archives/moves legacy embedded tables; backups merge + restore splits the tables; full & selective wipes clear both stores; 11 roundtrip contract tests added · PR #42 (3220a938) · FIXES-2026-12-10-tracking-database-separation.md
- 2026-12-10 · SDLC living-documentation folder created from a recursive app study (666 routes, 98 tables, 97 services, 153 templates, 278 tests counted); the append-on-change rule added (`AGENTS.md`) · arena/cad15de0-amsv6 · SDLC/* (initial)
2026-12-10 · Branch history rebuild housekeeping: tracking-DB separation work (PR #42, 1dcfdc6) re-committed onto rebuilt branch with identical content (22df516); extracted PRD copy added to deliverables/ · 22df516 · 10_CHANGELOG.md

- 2026-12-11 · Client Ledger → Material Analysis → **Print report** now opens a dedicated printable sheet (`/ledger/<id>/material-analysis/print?report=category|material`, template `client_material_analysis_print.html`) instead of printing the dark ledger page (`.table-dark` cell background behind black text = black-on-black sheet); in-page print CSS flattened to paper, page-break rules fixed (long reports no longer clipped, headers repeat); analysis pane server-rendered active for `?tab=analysis`; permission map + 4 tests · arena/fcff6752-amsv6 · sdlc-software-development-loop-cycle/{CHANGELOG,SDLC_LOOP_LOG,04_FEATURE_CATALOG,09_API_AND_INTERFACE_SPEC,10_UI_UX_DESIGN_SYSTEM,14_TEST_STRATEGY_AND_QA}.md

- 2026-12-11 · Client Ledger → Material Analysis → Print report now prints the **approved Urdu bill sheet** (letterhead, QR, navy rules, time/date strip, party panels, navy table header, zebra rows, summary bar, signature rule) via new `app/services/urdu_material_analysis.py` on the shared `urdu_receipt` engine (per-document column map — the bill's own output is byte-identical); `?lang=ur` default, `?lang=en` keeps the plain A4 report, `?format=html` forces the browser print page; material rows carry the catalogue's saved `name_ur` · arena/fcff6752-amsv6 · sdlc-software-development-loop-cycle/{CHANGELOG,SDLC_LOOP_LOG,04_FEATURE_CATALOG,07_TECHNICAL_DESIGN,09_API_AND_INTERFACE_SPEC,10_UI_UX_DESIGN_SYSTEM,14_TEST_STRATEGY_AND_QA}.md
2026-12-11 · Notifications search box is now a searchable list-style client combobox (shared layout.html combobox: type-to-suggest active clients by code/name, chevron list, click/↑↓/Enter pick; free bill/reason text still filters server-side via q); 4 tests added · arena/a6bbdcdb-amsv6 — CHG-0005 · 06_UX_UI_FLOWS.md, 07_TESTING_QA.md
2026-12-12 · New end-to-end test tests/test_direct_sale_booked_due_flow.py guards the Sale page -> client-with-booking -> booked+due (Mixed Transaction) sale create -> save -> edit cycle (flash contract, booking-allocation survival, entry rewrite, stock rebuild); suite now collects 291 tests in 26 files · arena/e88219e6-amsv6 · 07_TESTING_QA.md
2026-12-12 · Fix: edit sale sheet no longer blocks saving with a false 'Rate is required for the non-booked qty' on booked rows the sale itself already consumed — /api/client_booking_status gains ?exclude_sale_id= mirroring the edit handler's own-entry/own-allocation exclusion and the edit modal passes data-exclude-sale-id; new test tests/test_booking_status_exclude_sale.py (suite 292 tests / 27 files) · arena/e88219e6-amsv6 · 07_TESTING_QA.md
2026-12-12 · Fix: Edit sheet Manual Bill No field is never locked again — the has-bill checkbox became derived state (typing ticks it, unticking clears the field) instead of a readOnly gate, the modal renders value with or '' so a null bill no longer shows the literal text None, and draft restore re-syncs the toggle; same None-render fix in the booking edit modal and payments forms; 2 new tests (markup contract + jsdom runtime) (suite 294 tests / 28 files) · arena/e88219e6-amsv6 · 06_UX_UI_FLOWS.md, 07_TESTING_QA.md
