---
title: PR Checklist template
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: template
update_triggers: n/a
---

# PR checklist (copy into PR body)

- [ ] Full `pytest` run pasted (status + counts)
- [ ] New/changed routes in 09_API; permission map if protected
- [ ] New tables in 08_DATA_MODEL + full_wipe classification
- [ ] Affected docs updated; CHANGELOG + SDLC_LOOP_LOG appended
- [ ] ADR added if significant choice; KNOWN_ISSUES updated if bug
- [ ] No secrets; no history rewrites; `scripts/check_docs.sh` green

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
