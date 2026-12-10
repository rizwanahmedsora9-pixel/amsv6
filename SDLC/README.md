# SDLC — Software Development Life Cycle (living documentation)

This folder is the **software development loop cycle** of AMS v6. Every file
here is a **living document**: it must be updated and appended to whenever any
new thing happens in the app (see [THE RULE](#the-rule) below and `../AGENTS.md`).

```
   ┌──────────────────────────────────────────────────────────────┐
   │                      THE SDLC LOOP                           │
   │                                                              │
   │   PLAN ──► REQUIRE ──► DESIGN ──► BUILD ──► TEST ──► RELEASE │
   │    ▲                                                     │    │
   │    │                                                     ▼    │
   │    └──── CHANGE ◄──── MONITOR ◄──── OPERATE ◄─────────────┘    │
   │           (10_CHANGELOG + 11_ROADMAP feed the next PLAN)       │
   └──────────────────────────────────────────────────────────────┘
```

## THE RULE

**Any change to this app (feature, fix, schema, config, UI, test) MUST:**

1. **Append** an entry to [`10_CHANGELOG.md`](10_CHANGELOG.md) — the master
   append-only log. Never rewrite history there.
2. **Update the affected living documents below** so they match the code.
3. **Append** one line to the *Change log (append-only)* footer at the bottom
   of each document you touched.

Entry format (identical everywhere):

```
YYYY-MM-DD · <what changed, one line> · <PR/commit/author> · <files touched>
```

One-command helper (appends the same line to the master log and the listed
docs — never edits history):

```bash
python tools/sdlc_append.py "what changed" --ref "PR #43" --files 01_PRD.md 04_DATABASE_DESIGN.md
```

Reviewer checklist for every change:

- [ ] `10_CHANGELOG.md` appended (not edited)
- [ ] affected `SDLC/*.md` updated to match code
- [ ] new table / route / env var / module appears in the right document

## Document index

| # | File | Loop stage | What it holds |
|---|------|-----------|---------------|
| 1 | [01_PRD.md](01_PRD.md) | PLAN | Product requirements — what AMS is, users, goals, business rules |
| 2 | [02_SRS.md](02_SRS.md) | REQUIRE | Functional requirements per module (FR-xxx) + non-functional requirements |
| 3 | [03_ARCHITECTURE_DESIGN.md](03_ARCHITECTURE_DESIGN.md) | DESIGN | Architecture, code map, module layout, request flow |
| 4 | [04_DATABASE_DESIGN.md](04_DATABASE_DESIGN.md) | DESIGN | Schema v44, table inventory, tracking database, migrations, wipe classes |
| 5 | [05_API_ROUTES.md](05_API_ROUTES.md) | DESIGN | Route/API surface (666 routes), interface contracts |
| 6 | [06_UX_UI_FLOWS.md](06_UX_UI_FLOWS.md) | DESIGN | Pages, user flows, alarms, bilingual receipts |
| 7 | [07_TESTING_QA.md](07_TESTING_QA.md) | TEST | Test strategy, suite inventory, how to run, known failures |
| 8 | [08_SECURITY_ACCESS.md](08_SECURITY_ACCESS.md) | DESIGN/OPERATE | Auth, roles, permissions, privacy, backup encryption |
| 9 | [09_OPERATIONS_RUNBOOK.md](09_OPERATIONS_RUNBOOK.md) | OPERATE | Deploy, backup, restore, wipe, health, env vars |
| 10 | [10_CHANGELOG.md](10_CHANGELOG.md) | CHANGE | **Master append-only change log** |
| 11 | [11_ROADMAP_BACKLOG.md](11_ROADMAP_BACKLOG.md) | PLAN (next) | Proposed roadmap, open items, debt |
| 12 | [12_GLOSSARY.md](12_GLOSSARY.md) | all | Domain terms and entities |

## Conventions

* **Living**: content sections are corrected in place when reality changes;
  *Change log* footers and `10_CHANGELOG.md` are **append-only**.
* **Truth rule**: when code and docs disagree, the code is the truth and the
  doc is fixed in the same change.
* **Sources**: docs are reconstructed from the codebase and existing project
  artifacts (`RELEASE_METADATA.json`, `CHANGELOG_AMSV6.md`, `FIXES-*.md`,
  `AMS_FULL_AUDIT_REPORT/`, `deliverables/AMS_Documentation_Pack_2026-12-08.zip`).
* **Scope**: AMS v6 (schema v44), repository `rizwanahmedsora9-pixel/amsv6`.

---

## Change log (append-only — never rewrite)

- 2026-12-10 · SDLC folder created from a recursive study of the whole app; the rule added (`AGENTS.md`) · arena/cad15de0-amsv6 · (initial: all files)
