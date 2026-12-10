---
title: Roadmap and Backlog
doc_version: 1.0.0
last_updated: 2026-12-10
owner: UNVERIFIED
status: living
update_triggers: TODO/FIXME/backlog/roadmap change
---

# 21 · Roadmap & Backlog

Sources: TODO/FIXME harvest (1 hit: `app/services/wipe.py:364` — "TODO: add further
ledger consistency fixes"), plan docs, audit findings, gaps found in study. Priorities
MoSCoW: **M**ust / **S**hould / **C**ould / **W**on't (this round).

## 1. Inferred roadmap (from plan docs & audit trail)

```mermaid
timeline
    title AMS delivery history (inferred)
    2026-11-16 : v5.2 build : audit started
    2026-11-18 : QR downloads : logs redesign
    2026-11-19 : v6 audit remediation : integrity detectors : /api floor
    2026-11-21-29 : cash-flow & tasker fixes
    2026-12-05 : decision-ledger filters
    2026-12-10 : tracking-DB separation : living SDLC doc system
```

## 2. Backlog (MoSCoW)

| ID | Item | Priority | Evidence / source |
|----|------|:--------:|-------------------|
| BL-001 | Wire `booking_fifo.py` exact per-allocation FIFO + booked-return links (Phases A–D) | M | `BOOKING_FIFO_RATE_AND_RETURNS_PLAN.md` status "partially implemented" |
| BL-002 | Restore test fixture `AMS_FULL_20261116-044312.amsdb` or re-point 2 tests | M | 2026-12-10 suite run |
| BL-003 | CI pipeline running pytest on push | M | no `.github/` (15 §7) |
| BL-004 | Force default-password change on first login | M | SEC-001 |
| BL-005 | Purge + drop `user.password_plain` column | S | SEC-002 |
| BL-006 | Confirm `/debug/*` endpoint gating | S | SEC-006 |
| BL-007 | Pagination/limits on big ledger & P&L queries | S | 07 §5 perf note |
| BL-008 | Accessibility pass (ARIA, keyboard) on core screens | C | 10 §5 |
| BL-009 | Automated coverage reporting | C | 14 §4 |
| BL-010 | Release tooling (`tools/release.py` for manifest + zip) | C | 15 §7 |
| BL-011 | Decide fate of `fbm_rental` module (activate or remove) | S | Open Q7 |
| BL-012 | Decide fate of tenants feature & `SDLC/` folder | S | Open Q1/Q5 |
| BL-013 | Ledger consistency fixes beyond wipe registry (wipe.py TODO) | S | `wipe.py:364` |
| BL-014 | Security headers review (CSP) w/ iframe tradeoff documented | C | SEC-007 |
| BL-015 | Dependency CVE cadence (manual quarterly OK) | C | SEC-009 |

## 3. Recently delivered (context)

Tracking-DB separation (2026-12-10), decision-ledger time filter (12-05), tasker fixes
(11-23/29), cash-flow master-data fixes (11-21/22), v6 audit remediation (11-19).
Full list: root `CHANGELOG_AMSV6.md` + `FIXES-*.md` + [CHANGELOG.md](CHANGELOG.md).

## Change History (append-only)

| Date | Change | By | Related CHANGELOG entry |
|------|--------|----|-------------------------|
| 2026-12-10 | Backlog seeded (15 items) from TODO/audit/plan harvest | AI agent (Arena) | CHG-0001 |
