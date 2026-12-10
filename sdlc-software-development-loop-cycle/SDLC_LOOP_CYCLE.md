---
title: SDLC Loop Cycle — Master Process
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: process/workflow change
---

# SDLC_LOOP_CYCLE — the master loop for AMS v6

```mermaid
flowchart LR
    D[Discover] --> P[Plan]
    P --> DE[Design]
    DE --> B[Build]
    B --> T[Test]
    T --> R[Review]
    R --> RE[Release]
    RE --> O[Operate / Monitor]
    O --> L[Learn]
    L --> D
```

## Phases

| Phase | Purpose | Inputs | Activities (this repo) | Outputs | Exit criteria (DoD) | Docs read → updated | Actors | Tools |
|-------|---------|--------|------------------------|---------|---------------------|---------------------|--------|-------|
| **Discover** | find what's needed/true | user request, bug report, `/system_report`, backlog | read docs+code, grep routes, measure | findings, UNVERIFIED list | root cause or requirement stated w/ `file:line` | README, 01, area docs → 21 backlog | human + AI | grep, `urlmap`, suite |
| **Plan** | decide scope | findings | MoSCoW, sketch approach, pick ADR if new choice | plan note, BL item | scope + constraints agreed | 05 SRS, 02 rules → 05/21 | human + AI | — |
| **Design** | shape the change | plan | ERD/sequence sketches, affected-doc list, ADR if architectural | ADR draft, doc stubs | design reviewed | 06/07/08/09 → those + adr/ | AI drafts, human approves | Mermaid |
| **Build** | implement | design | edit code per 18 standards, minimal diffs | code + tests | tests written, no drive-by changes | 18, 19 → — | AI/human | editor, git |
| **Test** | prove behavior | code | targeted pytest → full suite → manual smoke | green run (note known reds) | suite status recorded (269/2/7 baseline) | 14 → 14 | AI/human | `pytest` |
| **Review** | catch drift | diff | review checklist below; verify no secrets | review notes | checklist all ✔ | all touched → fix | human (or AI reviewer) | `check_docs.sh` |
| **Release** | ship | green review | bump VERSION/metadata, zip+manifest, deploy PA | release artifact | sha256 verify + login smoke | 15 → 15, CHANGELOG | human | `sha256sum`, PA |
| **Operate/Monitor** | keep alive | production | watch `/logs`, backup history, recon board, alarms | incident notes | runbooks followed | 16 → 16, KNOWN_ISSUES | human | `/logs`, tools |
| **Learn** | feed next loop | incidents/feedback | append root FIXES-*.md, backlog items, ADRs | knowledge | CHANGELOG+LOOP_LOG appended | 21, KNOWN_ISSUES, DECISIONS | human + AI | — |

## Definition of Ready (this app)

- [ ] Request cites real screen/route/table or clear business outcome
- [ ] Affected area docs identified via [README doc map](README.md)
- [ ] Constraints known (single-writer SQLite, no CI, PA limits)
- [ ] Not blocked on an `UNVERIFIED` fact that changes design (ask human)

## Definition of Done (this app)

- [ ] Behavior changed as planned; targeted + full `pytest` run recorded
- [ ] Permission map / wipe registry / env list updated if applicable
- [ ] Affected docs in this folder updated (headers bumped)
- [ ] `CHANGELOG.md` + `SDLC_LOOP_LOG.md` appended
- [ ] ADR added if a significant technical choice was made
- [ ] `KNOWN_ISSUES_AND_TECH_DEBT.md` updated if bugs found/fixed
- [ ] `scripts/check_docs.sh` passes
- [ ] No secrets in any artifact; history append-only

## Branching & PR workflow (current practice)

- `main` + topic branches (`arena/*`, feature branches); PRs on GitHub (e.g. #43 merged).
- **Recommendation (gap):** required CI check + 1 review — none configured in repo (`15_DEVOPS`).
- **Hotfix:** fix → `FIXES-YYYY-MM-DD-*.md` evidence → suite → zip (see `CHANGELOG_AMSV6.md` pattern).

## Review checklist (PR)

1. Tests green (or known-red explained: KI-001)
2. New routes → `ENDPOINT_PERMISSION_MAP` if protected; 09 updated
3. New tables → wipe registry + 08 updated
4. No secrets; no history rewrites
5. Docs + CHANGELOG + LOOP_LOG appended; `check_docs.sh` green

## Release & rollback

- Release: `VERSION` + `RELEASE_METADATA.json` + zip + `MANIFEST_SHA256.txt` (ADR-0003).
- Rollback: redeploy previous zip + restore DB snapshot (`tools/restore_drill.py` verified first).
- **Hotfix path:** same as release but expedited; still requires docs per the rule.

## Change Intake Protocol (request → merged & documented)

1. **Log** the request (backlog ID in 21 or fix note).
2. **Read** README + 01_PRD + area docs (the rule).
3. **Plan/Design** (phases above); ADR if architectural.
4. **Build** on a topic branch; tests alongside.
5. **Test** full suite; record numbers.
6. **Update docs** for everything affected ([DOC_UPDATE_CHECKLIST](DOC_UPDATE_CHECKLIST.md)).
7. **Append** `CHANGELOG.md` (newest top) + `SDLC_LOOP_LOG.md`.
8. **Verify** `scripts/check_docs.sh`; PR with review checklist.
9. **Release** per 15; **Monitor** per 16; **Learn** → backlog/ADRs.

## AI Agent Loop

```mermaid
flowchart LR
    T[Task] --> R1[Read README + 01_PRD + area docs]
    R1 --> P[Plan with file:line evidence]
    P --> I[Implement small diffs]
    I --> X[Test: targeted then full suite]
    X --> U[Update affected docs + CHANGELOG + LOOP_LOG]
    U --> V[Run scripts/check_docs.sh]
    V --> H[Hand off: summary + suite status + doc-check output]
```

Never skip R1 or U/V. If unsure a doc is affected — assume it is.

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Master loop document created | AI agent (Arena) | CHG-0001 |
