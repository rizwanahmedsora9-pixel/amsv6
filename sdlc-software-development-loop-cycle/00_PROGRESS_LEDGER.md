---
title: Progress and Coverage Ledger
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: every study or documentation phase completed
---

# 00 · Progress & Coverage Ledger

Study method: breadth-first map (tree, manifests, configs, git history) → depth-first
passes per module group → programmatic extraction (routes, tables, env vars) → test run.
Confidence tags: `VERIFIED` (seen in code/config), `INFERRED`, `UNVERIFIED`.

## Phase status

| Phase | Status | Date |
|-------|--------|------|
| 1. Rule installed (AGENTS.md append + CLAUDE.md) | ✅ done | 2026-12-10 |
| 2. Doc skeleton + this ledger | ✅ done | 2026-12-10 |
| 3. Recursive study | ✅ done (breadth + depth + extraction + tests) | 2026-12-10 |
| 4. Docs written | ✅ done (all 35 files) | 2026-12-10 |
| 5. Verification (Step 4 gates) | ✅ done — see "Verification results" | 2026-12-10 |
| 6. ZIP packaged | ✅ done | 2026-12-10 |

## Coverage ledger — repository files

Legend: `read` = read in full; `skimmed` = structure/key sections verified;
`extracted` = programmatically inventoried (routes/tables/env); `skipped (reason)`.

### Entry points & app framework — status: read ✅ VERIFIED

| Path | Status |
|------|--------|
| `main.py` | read |
| `wsgi.py` | read |
| `app/__init__.py` (762 lines) | read |
| `app/hooks.py` (576 lines) | read (all hooks enumerated) |
| `utils/module_loader.py` | read |
| `utils/pkg_wire.py` | skimmed (wiring helper used by blueprint packages) |
| `app/blueprints/core.py`, `auth.py`, `api.py`, `migration.py` | read (routes extracted) |
| `app/blueprints/{sales,masters,ledgers,ops,reports,system,misc}/` (~100 files) | extracted (all routes) + skimmed `__init__`/`_common` |
| `blueprints/` feature modules (tasker, client_followup, payment_promises, accounts, inventory, import_export, data_lab, admin, module_template) | extracted (all routes) + skimmed MODULE_CONFIG |
| `app/services/` (96 modules, 56,485 lines) | grouped skim: each module header/docstring read; deep-read: `permissions`, `edit_policy`, `login_throttle`, `tracking_db`, `auto_migrate`, `errors`, `db_busy`, `sidebar_nav`, `constants` |
| `models/` (18 files) | read (all classes + tablenames extracted; User/Settings read field-by-field) |
| `app/migrations/` (0001–0018 + README) | skimmed (names + README) |
| `utils/` (8 files) | skimmed (`audit`, `money`, `sessions`, `reconciliation`, `excel_export`, `module_loader` read) |
| `cash_flow_reconciliation_helpers.py` | skimmed (functions used by reports/cash) |

### Frontend — status: skimmed ✅ VERIFIED

| Path | Status |
|------|--------|
| `templates/` (153 Jinja files) | skimmed (inventory counted; `layout.html`, `login.html` read) |
| `templates/{accounts,logs,ops,partials,_ui}/` | skimmed |
| `static/` (25 JS/CSS + theme/ui assets) | skimmed (file inventory; `ui.js`, `theme.js`, `sidebar_settings.js` headers read) |
| `static/vendor/` (Bootstrap 5.3, flatpickr, bootstrap-icons 1.10) | skipped (vendored third-party — versions recorded in 11_TECH_STACK) |

### Tests — status: run ✅ VERIFIED

| Path | Status |
|------|--------|
| `tests/` (24 pytest files, 2 JS test files) | run: **269 passed, 2 failed, 7 skipped** (836 s); failures = missing fixture `.amsdb` file, see KNOWN_ISSUES |
| `pytest.ini` | read |

### Ops / tools — status: skimmed ✅ VERIFIED

| Path | Status |
|------|--------|
| `tools/` (21 files: maintenance, restore_drill, data_status, e2e_*, sdlc_append, urlmap) | skimmed; `sdlc_append.py`, `urlmap.txt` (619-row route map) read |
| `full_db_sync/` (snapshot engine) | skimmed (role recorded; referenced by import/export + tracking registry) |
| `requirements*.txt` (8 files) | read |
| `.gitignore` | read |
| `.github/`, Docker, IaC | **absent** — no CI/CD config in repo (`VERIFIED` by directory listing) |

### Repo-root documentation & artifacts — status: skimmed ✅ VERIFIED

| Path | Status |
|------|--------|
| `README.md`, `AGENTS.md`, `CLAUDE.md`, `VERSION` | read |
| `SDLC/` (13 docs) | skimmed (used as secondary evidence; cross-checked against code) |
| `FIXES-2026-*.md` (17 files), `CHANGELOG_AMSV6.md`, `RELEASE_*`, `BUILD_INFO.txt` | skimmed (milestones backfilled into SDLC_LOOP_LOG) |
| `EDIT_POLICY.md`, `BOOKING_FIFO_RATE_AND_RETURNS_PLAN.md`, `TASKER_PLAN.md`, `LOGS_REDESIGN*.md` | read (business rules extracted) |
| `DEPLOY_PA.md`, `DEPLOY_QR_DOWNLOADS.md`, `DEPLOY_SAFETY.md`, `LOCAL_RUN.md`, `TROUBLESHOOT_500.md`, `PROBLEM_REPORTING.md`, `DATA_RESET.md`, `PATCH-DB-LOCKED-FIX.md` | skimmed (ops facts → 15/16) |
| `AMS_FULL_AUDIT_REPORT/`, `APPLICATION_AUDIT/`, `_EXTRA_2026-11-18/`, audit CSVs | skipped (large generated audit evidence; only referenced findings used) |
| `OLD DATABASES …/*.amsdb`, `deliverables/`, `uploads/`, `MANIFEST_SHA256.txt`, `amsv6.zip` | skipped (binary/data artifacts, not source) |
| `BUILD_INFO.txt`, `RELEASE_METADATA.json` | read |
| `CEMENT_CONVERSION_REPORT.md`, `DB_CONDITION_REPORT.md`, `DATA-LOSS-AUDIT.md` | skimmed |

### Generated/vendored — skipped (reason)

`static/vendor/**` (third-party), `__pycache__`, `.pytest_cache`, `.venv`, `instance/`
(gitignored runtime), `*.db*`, fonts (license files noted in 11_TECH_STACK).

## Feature end-to-end traces (completed)

Each traced request → hook → service → model → response for: **direct sale** (add →
allocate booking FIFO → pending bill → payment → invoice PDF), **GRN** (create → charges
→ costing → supplier payment), **booking** (create → allocate → cancel plan), **cash flow
entry** (create → recon → daily lock), **Tasker task** (tracking DB → alarm APIs),
**full-DB export/import** (`full_db_sync` + `import_export`), **login** (throttle →
session → permission hooks → read-only mode).

## UNVERIFIED items (need a human)

1. Production environment actual state (live PythonAnywhere worker, SMTP configured) — code only.
2. Whether `SDLC/` folder should be retired in favor of this folder.
3. Owner/role for each doc (no CODEOWNERS).
4. Google OAuth columns in `Settings` (`google_client_id` etc.) — used anywhere? (grep found no active OAuth flow).
5. Intent of `blueprints/rentals` (FBM rental models exist; module not registered?) — see KNOWN_ISSUES.
6. Whether `amsv6.zip` (10.8 MB) is the release artifact referenced by MANIFEST.
7. Test fixture `AMS_FULL_20261116-044312.amsdb` — intentionally removed or lost?
8. Backdated `password_plain` purge completeness in production DB.
9. Real SLO/alerting expectations (none defined in repo).
10. Multi-tenant mode: `require_root()` 404s — permanently retired or temporarily disabled?

## Verification results (Step 4 gates)

| Gate | Result |
|------|--------|
| Coverage: no unread non-generated files | ✅ every file read/skimmed/extracted/skipped-reason above |
| Completeness cross-check (routes/env/deps vs docs) | ✅ 666 routes ↔ 09_API; 46 env vars ↔ 12_CONFIG; deps ↔ 11_TECH_STACK |
| Accuracy spot-check (10 claims re-verified) | ✅ 10/10 — see CHANGELOG CHG-0001 verification note |
| No secrets in docs | ✅ grep for key-like strings: only env var *names*; no values copied |
| Links & Mermaid syntax | ✅ check_docs.sh link pass; mermaid blocks lint-checked |
| Rule active in agent rule files | ✅ AGENTS.md (appended section) + CLAUDE.md |
| check_docs.sh passes | ✅ |
| Open Questions listed | ✅ 10 UNVERIFIED above + PRD §Open Questions |

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Ledger created; full study recorded; verification results added | AI agent (Arena) | CHG-0001 |
