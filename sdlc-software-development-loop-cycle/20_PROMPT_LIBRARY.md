---
title: Prompt Library
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: new/revised reusable prompt
---

# 20 · Prompt Library (repo-specific)

Each prompt: **context to attach** → **instruction** → **constraints** → **expected
output** → **verification**. Paths are real.

---

## P1 — Add a feature

- **Context:** `AGENTS.md` rule, `README.md`, `01_PRD.md`, `04_FEATURE_CATALOG.md`
  (target section), `09_API_AND_INTERFACE_SPEC.md`, closest existing route file.
- **Instruction:** "Add <feature>. Follow the layout of `app/blueprints/<domain>/`;
  put logic in `app/services/<new_or_existing>.py`; add templates following
  `templates/_ui/` partials; add tests like `tests/test_<area>_*.py`."
- **Constraints:** no changes outside feature scope; use `is_void` not DELETE; add
  permission-map entry if endpoint is protected; no secrets in docs.
- **Expected output:** route file + service + template + tests + doc updates
  (04, 09, 08 if schema, CHANGELOG + SDLC_LOOP_LOG entries).
- **Verification:** `.venv/bin/python -m pytest tests/<new>.py` then full suite;
  boot app and hit the route.

## P2 — Fix a bug

- **Context:** symptom + error text, `KNOWN_ISSUES_AND_TECH_DEBT.md`, related
  `FIXES-*.md`, suspected files with line numbers.
- **Instruction:** "Root-cause <bug> in `path:LINE`. Fix minimally; add a regression
  test named `test_<area>_<bug>` proving old → broken → fixed."
- **Constraints:** no drive-by refactors; preserve void/audit semantics; explain any
  user-facing refusal change per `EDIT_POLICY.md`.
- **Expected output:** fix + test + root-cause note appended to `KNOWN_ISSUES` (resolved)
  + CHANGELOG entry.
- **Verification:** new test red before/green after; full suite.

## P3 — Refactor safely

- **Context:** target module, callers (`grep -rn`), `18_CODING_STANDARDS`.
- **Instruction:** "Extract <behavior> from `big.py` into `app/services/<name>.py`
  without changing routes or outputs; keep public function names as thin re-exports
  if imported elsewhere."
- **Constraints:** behavior-preserving only; no schema change; run suite after each step.
- **Expected output:** smaller modules, same routes, suite green, ADR if architectural.
- **Verification:** full `pytest`; `git diff --stat` reviewed for accidental edits.

## P4 — Add tests

- **Context:** `14_TEST_STRATEGY_AND_QA.md`, existing test for the area, app-factory
  test pattern (`{'TESTING': True}`).
- **Instruction:** "Write tests for <module> covering <behaviors>, using temp instance
  path like `tests/test_tasker.py`; include one failure-path case."
- **Constraints:** no network; no touching `instance/`; deterministic (no wall-clock races).
- **Expected output:** `tests/test_<x>.py` with ≥N cases + docs §14 updated.
- **Verification:** `.venv/bin/python -m pytest tests/test_<x>.py -v`.

## P5 — Review a PR

- **Context:** `DOC_UPDATE_CHECKLIST.md`, `13_SECURITY`, `18_CODING_STANDARDS`, diff.
- **Instruction:** "Review this diff for: permission-map gaps, missing doc updates,
  void-vs-delete violations, tracking-DB FK violations, secret leakage, test gaps.
  Cite `file:line`."
- **Constraints:** findings only, no rewriting the PR.
- **Expected output:** prioritized findings (blocker/major/minor) + checklist result.
- **Verification:** every blocker maps to a rule/doc reference.

## P6 — Add an endpoint

- **Context:** `09_API` conventions, a sibling route, `ENDPOINT_PERMISSION_MAP`
  (`app/services/constants.py:216`).
- **Instruction:** "Add GET/POST `/…` in `app/blueprints/<pkg>/<file>.py` returning
  `{ok:…}`/`{error:…}`, CSRF-compliant, permission mapped, registered via package
  `__init__` if new file."
- **Constraints:** no new auth mechanisms; mutating = POST only.
- **Expected output:** route + map entry + urlmap regeneration (09 §6) + 09 doc row.
- **Verification:** curl via logged-in test client; 403 without permission.

## P7 — Add a DB migration

- **Context:** `08_DATA_MODEL`, `app/migrations/README.md`, `auto_migrate.py` idempotency rules.
- **Instruction:** "Create `app/migrations/00NN_<change>.sql` additive-first; ensure
  re-run safe (guard duplicate columns); update model in `models/…` and `_ensure_model_columns`
  if needed."
- **Constraints:** destructive statements require `MIGRATIONS_ALLOW_DESTRUCTIVE`;
  classify new tables in `full_wipe.py`; no data backfill without dry-run note.
- **Expected output:** SQL + model + 08 doc + wipe registry + test if feasible.
- **Verification:** fresh `TESTING` boot applies migration; re-boot idempotent (log lines).

## P8 — Upgrade a dependency

- **Context:** `11_TECH_STACK`, `requirements*.txt` roles, lock-ceiling philosophy.
- **Instruction:** "Bump `<pkg>` in the right requirements file(s); run full suite;
  note behavioral changes."
- **Constraints:** keep ARM-safe core minimal; don't mix floor and ceiling edits blindly.
- **Expected output:** version change + suite result + 11 doc + CHANGELOG.
- **Verification:** `pytest` green; `python main.py` boots.

## P9 — Security review

- **Context:** `13_SECURITY_AND_PRIVACY.md` findings table, `hooks.py`, `permissions.py`.
- **Instruction:** "Audit <area> for: authz gaps, CSRF bypass, secret leakage, injection,
  unsafe defaults. Add findings SEC-0xx with evidence `file:line` (append-only)."
- **Constraints:** no exploit code; document only.
- **Expected output:** findings table rows + severity + suggested fix.
- **Verification:** every claim cites a line; grep confirms no secrets copied.

## P10 — Performance investigation

- **Context:** `07_TECHNICAL_DESIGN` §5, suspect route, `tools/` probes.
- **Instruction:** "Profile `<route>` path: identify N+1s/missing pagination in
  `service.py`; propose measured fix with before/after timings from local run."
- **Constraints:** no schema change without migration plan; keep single-writer model.
- **Expected output:** findings + fix + numbers + 22_RISK entry if residual.
- **Verification:** local timing script output attached.

## P11 — Write release notes

- **Context:** `CHANGELOG.md` entries since last release, `FIXES-*.md`,
  `RELEASE_METADATA.json` template, `BUILD_INFO.txt` format.
- **Instruction:** "Draft release notes <version> in the style of `RELEASE_NOTES_2026-11-18.md`:
  what changed, evidence, known issues, upgrade steps."
- **Constraints:** claims must cite tests/audit numbers; no secrets; keep old notes intact.
- **Expected output:** notes draft + updated `RELEASE_METADATA.json` fields (staged, not committed).
- **Verification:** cross-check each claim against CHANGELOG/test run.

## P12 — Update docs after a change

- **Context:** the change diff, `DOC_UPDATE_CHECKLIST.md`, rule in `AGENTS.md`.
- **Instruction:** "For this diff, list affected docs, apply minimal edits, append
  CHANGELOG + SDLC_LOOP_LOG entries, bump `doc_version`/`last_updated`, run
  `scripts/check_docs.sh`."
- **Constraints:** append-only history; no rewrites; no secrets.
- **Expected output:** doc diffs + checker output.
- **Verification:** `scripts/check_docs.sh` exits 0.

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | 12 repo-specific prompts created | AI agent (Arena) | CHG-0001 |
