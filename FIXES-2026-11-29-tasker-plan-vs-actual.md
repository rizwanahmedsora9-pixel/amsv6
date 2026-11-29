# Tasker — plan time for Noted / Loaded / Dispatched / Delivered

**Date:** 2026-11-29 · **Scope:** Tasker only — `blueprints/tasker/_common.py`,
`static/tasker.js`, `templates/tasker.html`, `tests/test_tasker.py`.
No schema change, no migration, no other module touched.

## What was asked

> *"Tasker on noted timer stops for noted but for delivery also stops which is
> what we need to see — check and plan time for noted, loaded, dispatched,
> delivered."*

The previous PR already stopped the **note** clock on `NOTED` and the
**delivery** clock on `DELIVERED`, both frozen as "X before/after deadline".
What was missing was a **planned time for every stage**, so `LOADED` and
`DISPATCHED` had nothing to be measured against.

Owner decision (this PR): **derive** the plan from the two admin deadlines —
no extra data entry, and tasks created before today get a plan too. Show it
**both** as a compact strip on each card entry and as a full table in Detail.

## The plan rule

The admin types two times: the **note deadline** ("first look") and the
**delivery deadline** ("time allowed"). Tasker splits that window into three
equal steps:

```
Noted      = note_deadline_at            (admin-set)
Loaded     = note + 1/3 of the window    (derived)
Dispatched = note + 2/3 of the window    (derived)
Delivered  = delivery_deadline_at        (admin-set)
```

A 9-hour window therefore plans Noted → +3h → +6h → +9h. The plan is
**derived on read**, never stored: identical for old and new tasks, and
nothing to backfill.

Guards:

* either deadline missing → only the times that exist are planned, the
  interpolated stages show **no plan** (no fake times);
* delivery deadline ≤ note deadline → no split (no negative plan);
* each stage's clock **stops on its own stamp** and keeps its frozen
  before/after result — `NOTED` never moves once noted, `DELIVERED` never
  moves once delivered, exactly as the last PR established;
* a stage whose planned time has passed **without a stamp** is flagged
  **late** (never silently blank);
* a cancelled task shows the remaining stages as **stopped**, not late.

## Backend — `blueprints/tasker/_common.py`

* `STAGE_PLAN` — the four stages in order (`noted`, `loaded`, `dispatched`,
  `delivered`), one source of truth shared by the API and the UI.
* `plan_times(task)` → `{stage: (planned_datetime|None, derived_bool)}`.
* `stage_plan(task)` → JSON-ready block:
  * `rows[]` — per stage: `key`, `label`, `planned_at`, `plan_derived`,
    `actual_at`, `by_user`, `status`
    (`done` / `pending` / `late` / `stopped` / `no_plan`), `timing` (the
    existing `compute_timing` result: `state`, `diff_seconds`,
    `short_label`, …), `step_seconds` and `step_duration` (this stamp minus
    the previous stage's stamp, starting from `created_at`);
  * `window_seconds` — the admin's note→delivery window;
  * `total_seconds` / `total_duration` — created → delivered.
* `task_to_dict()` now returns `plan` — so **every** Tasker endpoint that
  already returns a task (create, action, reset, detail, board) carries the
  plan with no extra query and no N+1. Read-only computation, zero writes.

The existing `note_timing` / `delivery_timing` fields are unchanged, so the
"clock stopped at Noted / Delivered" behaviour keeps working exactly as
before.

## UI

### Card entries — stage strip (`static/tasker.js`, `templates/tasker.html`)

A four-dot strip under each entry's action row, joined by small connectors:

```
[✓ Noted] — [✓ Loaded] — [! Dispatched] — [○ Delivered]
```

* green = stamped on or before its planned time;
* red = stamped after its planned time, **or** planned time passed and still
  not stamped;
* dashed grey = not reached yet · dotted grey = no plan · faded italic =
  stopped (cancelled).
* Every dot's tooltip carries `plan …, actual …, before/after …, step …`
  (`(derived)` marks the two interpolated stages).

### Detail — "Plan vs actual" table

Inside the existing Detail expansion, above the items, a table:

| Stage | Plan | Actual | Before / after | Step |
|---|---|---|---|---|
| Noted | 2026-11-29 08:11 | 2026-11-29 17:11 · A | 9h after deadline | 0 mins |
| Loaded | 2026-11-29 12:11 `derived` | 2026-11-29 17:11 · A | 5h after deadline | 0 mins |
| Dispatched | 2026-11-29 16:11 `derived` | not yet — plan time passed | late | — |
| Delivered | 2026-11-29 20:11 | — | | — |

Footer line: `Admin window: 12h · Created → delivered: 2h`. A red/green bar on
the first column repeats the strip's state, so the table reads at a glance in
both themes (all colours come from the existing `--tk-*` theme tokens; new
`--tk-plan-bg` / `--tk-plan-line` were added to the dark **and** light blocks).

`tasker.js?v=9` (cache-busted; the page test pins it).

## Evidence

```
python -m pytest tests/test_tasker.py -q  →  39 passed
python -m pytest tests/ -q                →  185 passed
```

Five new tests:

| Test | Proves |
|---|---|
| `test_plan_splits_the_admin_window_into_three_equal_steps` | exact 1/3–2/3 plan, `derived` flags, window, nothing stamped yet |
| `test_plan_freezes_each_stage_against_its_own_planned_time` | notified/loaded/dispatched/delivered each keep their own before/on/after result and their own step duration |
| `test_plan_flags_a_stage_whose_planned_time_passed_unstamped` | `late` status without a stamp; upcoming stages stay `pending` |
| `test_plan_without_deadlines_is_empty_but_never_crashes` | no deadlines → `no_plan`; backwards window → no split; cancelled → `stopped` |
| `test_plan_reaches_the_page_and_the_board_payload` | plan on `/api/board`, markers + `?v=9` on the page |

The pre-existing timer tests still pass unchanged:
`test_delivered_task_stops_timer_and_exposes_before_and_after_deadline` and
`test_compute_timing_formats_before_after_on_time_and_no_deadline`.

The real page was also driven in a headless DOM (`jsdom`) against a live
board payload from a seeded database — strip renders four dots in stage order
with the right red/green state, Detail renders the table with the derived
tags, the "plan time passed" flag and the window footer.

## Deliberately unchanged

* No new columns, no migration: `tasker_*` tables are untouched; the plan is
  computed from `note_deadline_at`, `delivery_deadline_at` and the existing
  stamps.
* Alarm semantics, the global siren, reset/cancel/reopen/delete, cleanup and
  auto-clean, the two-card board, the "Open in Sale" hand-off, permissions and
  the isolation guarantees of `TASKER_PLAN.md` are all untouched.
* `note_deadline_at` / `delivery_deadline_at` remain, and still drive the red
  row + alarm. The plan only *reads* them.
