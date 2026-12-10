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
