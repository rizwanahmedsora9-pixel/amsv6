---
title: SDLC Documentation Index
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED (repo has no CODEOWNERS; owner role inferred as "maintainer")
status: living
update_triggers: any doc added/removed/renamed; reading-order change
---

# AMS v6 — Living SDLC Documentation System

**AMS (AHMED SYSTEM) v6** is a single-store building-materials trading ERP
(FAZAL BUILDING MATERIALS, Gujrat, Pakistan): sales, bookings, GRN purchasing,
stock, ledgers, accounts/cash flow, reports and three conversation-tracking
modules (Tasker, Payment Promises, Client Follow Up). Flask 3 + SQLite (schema
v44), server-rendered Jinja UI, deployed on PythonAnywhere free tier.

> This folder is the **single source of truth** for product, design, architecture
> and process. The governing rule lives in [`../AGENTS.md`](../AGENTS.md)
> ("RULE: LIVING SDLC DOCUMENTATION"). When code and docs disagree, **the code
> is the truth** and the docs must be fixed in the same change.

## The rule (one line for any future AI agent)

> Before any task read `sdlc-software-development-loop-cycle/README.md` + `01_PRD.md`;
> after any change update every affected doc in this folder, append to `CHANGELOG.md`
> and `SDLC_LOOP_LOG.md`, add an ADR for significant choices, bump doc headers, and run
> `sdlc-software-development-loop-cycle/scripts/check_docs.sh` — never declare done with stale docs.

## Doc map (reading order)

| # | File | Read it when… |
|---|------|---------------|
| — | [README.md](README.md) | starting any task (you are here) |
| — | [00_PROGRESS_LEDGER.md](00_PROGRESS_LEDGER.md) | checking study coverage / resuming work |
| 01 | [01_PRD.md](01_PRD.md) | understanding what the product is and why |
| 02 | [02_BRD_AND_BUSINESS_RULES.md](02_BRD_AND_BUSINESS_RULES.md) | business rules (pricing, FIFO, edit policy) |
| 03 | [03_USER_PERSONAS_AND_JOURNEYS.md](03_USER_PERSONAS_AND_JOURNEYS.md) | who uses it and their flows |
| 04 | [04_FEATURE_CATALOG.md](04_FEATURE_CATALOG.md) | finding where a feature lives |
| 05 | [05_SRS_FUNCTIONAL_AND_NFR.md](05_SRS_FUNCTIONAL_AND_NFR.md) | requirements with IDs (FR/NFR) |
| 06 | [06_SYSTEM_ARCHITECTURE.md](06_SYSTEM_ARCHITECTURE.md) | understanding layers/modules/boot |
| 07 | [07_TECHNICAL_DESIGN.md](07_TECHNICAL_DESIGN.md) | module internals & algorithms |
| 08 | [08_DATA_MODEL_AND_DB.md](08_DATA_MODEL_AND_DB.md) | tables, ERD, migrations, binds |
| 09 | [09_API_AND_INTERFACE_SPEC.md](09_API_AND_INTERFACE_SPEC.md) | every route/endpoint contract |
| 10 | [10_UI_UX_DESIGN_SYSTEM.md](10_UI_UX_DESIGN_SYSTEM.md) | screens, templates, theme, a11y |
| 11 | [11_TECH_STACK_AND_DEPENDENCIES.md](11_TECH_STACK_AND_DEPENDENCIES.md) | stack, versions, licenses, risk |
| 12 | [12_CONFIG_ENV_AND_SECRETS_MAP.md](12_CONFIG_ENV_AND_SECRETS_MAP.md) | env vars, flags, defaults |
| 13 | [13_SECURITY_AND_PRIVACY.md](13_SECURITY_AND_PRIVACY.md) | auth/authz, CSRF, findings |
| 14 | [14_TEST_STRATEGY_AND_QA.md](14_TEST_STRATEGY_AND_QA.md) | tests, how to run, gaps |
| 15 | [15_DEVOPS_CICD_DEPLOYMENT.md](15_DEVOPS_CICD_DEPLOYMENT.md) | deploy, backup, rollback |
| 16 | [16_OBSERVABILITY_AND_OPERATIONS.md](16_OBSERVABILITY_AND_OPERATIONS.md) | logs, health, runbooks |
| 17 | [17_DEVELOPER_ONBOARDING.md](17_DEVELOPER_ONBOARDING.md) | setup from zero |
| 18 | [18_CODING_STANDARDS_AND_PATTERNS.md](18_CODING_STANDARDS_AND_PATTERNS.md) | conventions actually used |
| 19 | [19_AI_VIBE_CODING_GUIDE.md](19_AI_VIBE_CODING_GUIDE.md) | AI agent working in this repo |
| 20 | [20_PROMPT_LIBRARY.md](20_PROMPT_LIBRARY.md) | reusable repo-specific prompts |
| 21 | [21_ROADMAP_AND_BACKLOG.md](21_ROADMAP_AND_BACKLOG.md) | TODOs, backlog, MoSCoW |
| 22 | [22_RISK_REGISTER.md](22_RISK_REGISTER.md) | risks & mitigations |
| 23 | [23_GLOSSARY.md](23_GLOSSARY.md) | domain terms |
| — | [REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md) | requirement → code → test matrix |
| — | [KNOWN_ISSUES_AND_TECH_DEBT.md](KNOWN_ISSUES_AND_TECH_DEBT.md) | bugs & debt (append-only) |
| — | [DECISIONS.md](DECISIONS.md) + [adr/](adr/) | architectural decisions |
| — | [SDLC_LOOP_CYCLE.md](SDLC_LOOP_CYCLE.md) | the process itself (phases, DoD) |
| — | [SDLC_LOOP_LOG.md](SDLC_LOOP_LOG.md) | every change's phase history |
| — | [CHANGELOG.md](CHANGELOG.md) | newest-first change list |
| — | [DOC_UPDATE_CHECKLIST.md](DOC_UPDATE_CHECKLIST.md) | "I changed X → update Y" lookup |
| — | [templates/](templates/) · [scripts/check_docs.sh](scripts/check_docs.sh) | creating artifacts / verifying docs |

## How to use

1. **Before a task:** read this README, `01_PRD.md`, then the docs for your area (map above).
2. **After a change:** follow the rule in [`../AGENTS.md`](../AGENTS.md) — update affected
   docs, append `CHANGELOG.md` + `SDLC_LOOP_LOG.md`, ADR if needed, bump headers, run
   `scripts/check_docs.sh`.
3. **History is append-only.** Never delete changelog/log/ADR entries; supersede instead.

## Relationship to the older `SDLC/` folder

The repository already contains a smaller document set in [`../SDLC/`](../SDLC/)
(13 files, same living-document rule). This folder supersedes it as the complete
system; `SDLC/` remains valid but **this folder is canonical**. Keep both in sync
when you update shared facts, or migrate a fact here first and mirror it there.
`UNVERIFIED:` — whether the team intends to retire `SDLC/` needs a human decision.

## Verification

`scripts/check_docs.sh` checks: required files exist, YAML headers present and sane,
`last_updated` not in the future, relative links resolve, Change History tables present.

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Doc system created (index + map); rule installed in AGENTS.md/CLAUDE.md | AI agent (Arena) | CHG-0001 |
