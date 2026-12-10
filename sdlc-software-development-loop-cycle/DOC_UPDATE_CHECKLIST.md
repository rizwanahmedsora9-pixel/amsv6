---
title: Doc Update Checklist
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: doc-map change
---

# Doc Update Checklist — "I changed X → update Y"

| If you changed… | Update these docs |
|-----------------|-------------------|
| A feature's behavior/scope | 04_FEATURE_CATALOG, 01_PRD (if scope), 05_SRS (FR row) |
| A route/endpoint (add/change/delete) | 09_API (+ regenerate urlmap), 04 (entry points), `ENDPOINT_PERMISSION_MAP` note in 13 if gated |
| DB schema/table/column | 08_DATA_MODEL, wipe registry note, 05 if requirement, migrations list |
| Business rule / pricing / policy | 02_BRD, 05_SRS, 03 if flow changes |
| UI screen/template/nav/tokens | 10_UI_UX, 04 (screens) |
| Env var / config / flag | 12_CONFIG_ENV |
| Dependency / version | 11_TECH_STACK |
| Auth / permission / security behavior | 13_SECURITY (+ finding rows), 05 NFR |
| Test added/removed/failed | 14_TEST_STRATEGY, REQUIREMENTS_TRACEABILITY |
| Deploy / backup / release process | 15_DEVOPS, 16_OBSERVABILITY |
| Logging / monitoring / runbook | 16_OBSERVABILITY |
| File/folder layout or conventions | 17_ONBOARDING, 18_STANDARDS, 06_ARCHITECTURE |
| Significant technical choice | adr/000N + DECISIONS.md index |
| Bug found/fixed | KNOWN_ISSUES (open→resolved), 21 backlog if deferred |
| Requirement changed | 01_PRD, 05_SRS, REQUIREMENTS_TRACEABILITY |
| AI workflow / tooling for agents | 19_AI_GUIDE, 20_PROMPT_LIBRARY |
| Risks introduced/mitigated | 22_RISK_REGISTER |
| New domain term | 23_GLOSSARY |

**Always (same change):** append `CHANGELOG.md` (newest top) + `SDLC_LOOP_LOG.md`;
bump `doc_version`/`last_updated` in each touched file; run `scripts/check_docs.sh`.

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Checklist created (19 triggers) | AI agent (Arena) | CHG-0001 |
