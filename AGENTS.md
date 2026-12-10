# RULE — keep the SDLC documents alive

**This rule applies to every person and every AI agent that changes this app.**

Whenever **any new thing happens** in this repository — a feature, a fix, a
schema change, a config/env change, a module, a test, a UI change — you MUST:

1. **APPEND** one entry to [`SDLC/10_CHANGELOG.md`](SDLC/10_CHANGELOG.md)
   (append-only master log — never edit or delete old entries).
2. **UPDATE** the affected living documents in [`SDLC/`](SDLC/) so they match
   reality (PRD, SRS, architecture, database design, routes, UX, testing,
   security, operations, roadmap — whichever the change touches).
3. **APPEND** a one-line entry to the *Change log (append-only)* footer of
   every SDLC document you touched.

The SDLC folder is the **software development life cycle** documentation of
AMS v6: plan → requirements → design → build → test → release → operate →
change → back to plan. Documents marked *living* must never fall behind the
code. When code and docs disagree, the code is the truth and the docs must be
fixed the same change.

Entry format (copy/paste):

```
YYYY-MM-DD · <what changed, one line> · <PR/commit/author> · <SDLC files touched>
```

Or run the helper, which appends the entry to the master log and every doc
you list:

```bash
python tools/sdlc_append.py "what changed" --ref "PR #43" --files 01_PRD.md
```

Questions the reviewer may ask before accepting any PR:

- [ ] Is `SDLC/10_CHANGELOG.md` appended (not rewritten)?
- [ ] Do the affected `SDLC/*.md` files still describe the code accurately?
- [ ] New table / route / env var / module → is it listed in the right SDLC doc?

See [`SDLC/README.md`](SDLC/README.md) for the full loop and document index.

---

## RULE: LIVING SDLC DOCUMENTATION (MANDATORY, ALWAYS ON)

The folder `sdlc-software-development-loop-cycle/` is the single source of truth for this app's
product, design, architecture and process. It must never drift from the code.

BEFORE starting any task:
1. Read `sdlc-software-development-loop-cycle/README.md` and `01_PRD.md`, plus the docs
   relevant to the task area (use the doc map in the README).

AFTER completing ANY change, in the SAME task and before declaring it done:
2. Update every affected document (PRD, design, architecture, API, data model, tests, deployment,
   security, etc.). Change only what is affected, keep everything else intact.
3. APPEND an entry to `CHANGELOG.md` (newest at top): date, type (feat/fix/refactor/chore/docs/
   security/perf), summary, files touched, docs updated, author (human or AI agent).
4. APPEND an entry to `SDLC_LOOP_LOG.md`: which SDLC phase this change passed through
   (Plan, Design, Build, Test, Release, Monitor, Learn), the decision made and why.
5. If a significant technical choice was made, add a new numbered ADR in
   `adr/` and link it from `DECISIONS.md`. Never edit old ADRs; supersede them with a new ADR.
6. If a bug was found or fixed, update `KNOWN_ISSUES_AND_TECH_DEBT.md` (and move to resolved,
   don't delete).
7. If requirements changed, update `01_PRD.md` and `REQUIREMENTS_TRACEABILITY.md`.
8. Update `Last updated:` and the `Doc version` in each touched file's header.
9. Re-run the doc check: `sdlc-software-development-loop-cycle/scripts/check_docs.sh` (or the
   manual checklist in `DOC_UPDATE_CHECKLIST.md`) and report the result.

Triggers that REQUIRE a doc update: new/changed feature, route, endpoint, screen, component,
DB schema or migration, env var, dependency, config, CI/CD change, infra change, permission/auth
change, bug fix, refactor that changes structure, performance change, third-party integration,
new decision, new risk, new test, or any user instruction that changes scope.

If you are unsure whether a doc is affected, assume it is and verify. Never mark work complete
with stale docs. Never put secrets in docs. Never delete history, append to it.
