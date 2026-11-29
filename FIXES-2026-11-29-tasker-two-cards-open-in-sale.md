# Tasker — two-card board + "Open in Sale" hand-off

**Date:** 2026-11-29 · **Scope:** Tasker isolated tracking board only
(`blueprints/tasker/{_common,api}.py`, `templates/tasker.html`,
`static/tasker.js`, `tests/test_tasker.py`) plus **one additive read-only hook**
in the Sales page (`app/blueprints/sales/_direct_sales_direct_sales_page.py`).

## What was asked

> *"two big cards with entries — 1 all pending, 1 completed; when any pending
> is delivered it shifts to the completed card"* and *"cancelled stays in
> pending, greyed out, and can be deleted"*.

> *"when delivered done a button appear along side to open this in sale and ask
> sale type first either this delivery is cash due or booking or booking + due
> as per sales transaction types — ok so tasker will remain isolated."*

Two changes, exactly as specified:

1. **Part A** — replace the single board table with **two big cards**
   (`ALL PENDING` / `COMPLETED`); a delivered task moves to Completed with a
   green flash, `CANCELLED` stays inside Pending greyed out with reopen/delete
   only.
2. **Part B** — **Open in Sale** on delivered entries: ask the sale type
   (Cash / Due / Booking / Booking + Due / Open Khata — the real
   `DirectSale.category` values), then open the **existing Sales screen** with
   the New Sale sheet prefilled.  Tasker remains isolated.

## Part A — two-card board

### Layout (`templates/tasker.html`)

* The `<table id="tkBoardBody">` block is **gone**.  In its place a Bootstrap
  row `#tkCards` with two full-height cards:
  * **Card 1 — ALL PENDING** (amber border): `#tkPendingCard` →
    `#tkPendingCount` → `#tkPendingBody`, sub-line `#tkPendingSub`.
  * **Card 2 — COMPLETED** (green border): `#tkCompletedCard` →
    `#tkCompletedCount` → `#tkCompletedBody`.
* Each card has a title, a one-line sub-line, a big count badge, independent
  scroll (`max-height: calc(100vh - 300px)`, uncapped below 992 px) and a
  card-local empty state (`No pending tasks — the floor is clear.` /
  `Nothing completed yet.`, or `No … match this filter.` when a filter/search
  is active).
* The header buttons (Clean up / Test siren / New Task) and the five counter
  tiles are untouched.
* The admin **Select all** checkbox + **Delete selected** button moved into
  the toolbar row and are rendered **only for admins** (`{% if tasker_is_admin %}`).
* New styles: `.tk-card*`, `.tk-entry*`, `.tk-entry-overdue` (red pulsing),
  `.tk-entry-cancelled` (55 % opacity + grayscale), `.tk-entry-moved`
  (green flash), `.tk-selall`, `.tk-card-has-alarm`, `.tk-sale-type*`.

### Rendering (`static/tasker.js`)

* Every render splits the payload:
  `pending = tasks.filter(t => t.status !== 'DELIVERED')`,
  `completed = tasks.filter(t => t.status === 'DELIVERED')` — so `NEW`,
  `NOTED`, `LOADED`, `DISPATCHED` **and `CANCELLED`** are pending, and only
  `DELIVERED` is completed.
* Sorting — pending: cancelled last → overdue first → nearest
  `delivery_deadline_at` (nulls last) → newest id.  Completed: newest
  `stamps.delivered_at` first → newest id.
* An entry keeps `data-row`/`data-id` for the delegated handlers and carries:
  admin checkbox → `TK-0001` (click = Detail) → status chips
  (`NOTE LATE` / `DELIVERY LATE`) → client + code → action buttons (right) →
  item summary (`Cement ×20 bag (wty: n/a) +1 more`) → footer with **both live
  countdowns** (`.tk-count[data-dl]`, `data-live-alarm` exactly as before),
  reset count, last action (who · when) and the sale mark.  **Detail expands
  inside the entry** (`.tk-detail-box`), not as a table row.
* After a successful `delivered` action: `movedId = id`, that detail collapses,
  the board reloads and the entry renders at the top of Completed with
  `tk-entry-moved` (cleared after ~2.6 s).  Both badges and the header tiles
  update in the same render.
* The pending card gets `tk-card-has-alarm` while any alarm is on; its
  sub-line reads e.g. `2 open · 1 cancelled · 1 overdue`.
* `updateSelectionUI()` is **null-safe** (the delete chrome does not exist in
  the DOM for non-admins) and the delegated click/change handlers are on
  `#tkCards` instead of `#tkBoardBody`.
* Kept exactly as they were: 1 s countdown tick, 10 s board poll, 60 s page
  auto-refresh (deferred while a modal is open), siren behaviour, filters,
  search, all modals, cleanup/auto-clean.

### Behaviour preserved

Overdue entries still pulse red and raise the siren; a cancelled entry shows
its reason in Detail and offers **Reopen** + **Delete** (admin) but **no
forward stage button**; nothing else in the module changed.

## Part B — "Open in Sale" hand-off

**Design rule:** Tasker asks the type, then opens the **existing Sales
screen** with the New Sale sheet prefilled.  Tasker never writes sales data;
its only write is one `tasker_event('SALE_OPEN')` row.

### `blueprints/tasker/_common.py`

* `SaleType(NamedTuple)` + `SALE_TYPES` / `SALE_TYPE_BY_KEY` — the single
  source of truth for the five types (Tasker key → real `DirectSale.category`
  text is a plain string; nothing from the sales package is imported).
* `can_open_sale()` — `bool(_user_can('can_manage_sales'))` from
  `app.services.permissions`, falling back to `is_admin()` if that import
  fails (the same gate the Sales sidebar link uses).
* `sale_payload(task)` — `[{name, qty, unit}]`, max 25 lines, blank names
  skipped, name ≤160 / unit ≤20.
* `build_sale_url(task, sale_type)` — deep link via
  `url_for('direct_sales_page')` (fallback `/direct_sales`).  The client
  **code** is resolved from the `Client` master by name only when the task
  snapshot has no code (`order_by(Client.is_active.desc(), Client.id.asc())`,
  read-only SELECT).

### `blueprints/tasker/api.py`

* `POST /tasker/api/tasks/<id>/open_sale` (body `{"sale_type": "cash"}`):
  403 `You cannot open Sales.` without `can_manage_sales`; 404 unknown task;
  400 `Only a DELIVERED task can be opened in Sale.`; 400
  `Choose a sale type: cash, due, booking, booking + due, open khata.` for a
  missing/unknown key; success → `log_event(task, 'SALE_OPEN', label)`,
  commit, `{success, sale_type, label, category, url, task}`.
* `GET /tasker/api/board` now also returns `can_open_sale`, `sale_types`
  (`[{key,label,hint,paid}]`) and per task `sale_open`
  (`{label, by_user, at}`) — the **latest** `SALE_OPEN` event, fetched with
  **one** grouped query for the visible ids (no N+1).

### UI

* On **DELIVERED** entries only, beside `Detail`, and only when
  `board.can_open_sale`: `Open in Sale` → after a hand-off the label becomes
  `Sale again`; the entry footer shows `Sale: Cash · Admin · 2026-11-28 20:26`.
* `#tkSaleModal`: task no, client, item lines, previous hand-off (if any), the
  five sale types rendered from `board.sale_types` as selectable rows
  (label + hint, `paid now` badge for Cash), **Open in Sales disabled until a
  type is chosen**, an error slot and the sentence *"Tasker stays isolated —
  this only opens the Sales screen prefilled; nothing is written to any sales,
  stock or ledger table."*
* On confirm: `POST …/open_sale` → `window.location.assign(url)` (**same
  tab**; a new tab is blocked inside the sandboxed preview iframe).  API
  errors show in the modal.

### Sales side — the only permitted core edit

`app/blueprints/sales/_direct_sales_direct_sales_page.py` gets one
module-level helper `_sale_prefill_from_args(args)` and four lines in
`direct_sales_page()`:

```python
handoff_draft = _sale_prefill_from_args(request.args)   # NEW
if handoff_draft:                                       # NEW
    sale_form_draft = handoff_draft                     # NEW
    resume_mode = 'add'                                 # NEW
```

The helper returns `None` unless `new_sale` is truthy **and** `sale_type`
resolves (exact `SALE_CATEGORY_CHOICES` match, else the
`_SALE_CATEGORY_ALIASES` table, imported lazily because it is not in this
module's import bundle) **and** a `client_code`/`client_name` is present.  It
builds the exact dict shape `_collect_direct_sale_form_draft()` produces, with
`sale_date = datetime.now(PK_TZ).strftime('%Y-%m-%d %H:%M')`,
`paid_amount='0'`, `discount='0'`, `note='Tasker <task_no>'`; `items` parsed
from JSON, capped at 25, `product_name` ≤160 and `qty` text (default `'1'`),
`unit_rate` left empty.  It never touches the database or the session — it
deliberately reuses the page's existing `applyAddSaleDraft()` + `modal.show()`
resume path, so **no JavaScript was added to the Sales page**.

**Prefilled in Sales:** client, sale type, sale date, item names + qty,
`Tasker TK-xxxx` note.  **Not prefilled:** rates, GRN lot, alternate material,
delivery persons/rent, discount, paid amount, bill number.

## Evidence

`tests/test_tasker.py` — the 23 existing tests stay green (the page test now
asserts `#tkPendingBody` / `#tkCompletedBody` exist and `tkBoardBody` is gone;
a new admin test pins the selection chrome), plus 7 new tests:

| Test | Proves |
|---|---|
| `test_open_in_sale_only_after_delivery` | pending → 400, bad/missing type → 400 with the exact message |
| `test_open_in_sale_builds_a_prefilled_link_for_every_sale_type` | all five keys → the right `category`; URL has `new_sale=1`, `task_no=`, client code; one `SALE_OPEN` row each |
| `test_open_in_sale_writes_no_sales_data` | `DirectSale` / `DirectSaleItem` counts unchanged; the only write is the Tasker event |
| `test_board_exposes_sale_types_and_the_opened_mark` | `can_open_sale`, five types in order, `sale_open` mark with `by_user`, latest hand-off wins |
| `test_open_in_sale_follows_the_sales_permission` | `can_manage_sales=False` → 403, no mark, `can_open_sale: false` |
| `test_sales_screen_accepts_the_hand_off_link` | the generated URL is 200 and the page carries `"category": "Cash"`, `Tasker TK-…`, an item name, `"mode": "add"` |
| `test_sales_page_ignores_a_broken_hand_off` | bad type / no client / junk `items` / `new_sale=0` all 200 with no draft; junk lines dropped silently; an alias (`credit`) still resolves |

```
python -m pytest tests/test_tasker.py -q  →  31 passed
python -m pytest tests/ -q                →  172 passed, 5 skipped
```

Manual checks on a fresh database through the real HTTP routes with CSRF:

* `/tasker` renders 200 with two cards, `tkBoardBody` absent, `tasker.js?v=7`.
* Seeded 6 tasks (dispatched / loaded / overdue / 2 delivered / cancelled):
  pending badge 4, completed badge 2, sub-line
  `3 open · 1 cancelled · 1 overdue`, cancelled sorted last and greyed with
  Reopen + Delete only, overdue first, completed newest-delivered first.
* `open_sale` on a pending task → 400; on a delivered task → 200 with a
  `/direct_sales?new_sale=1&sale_type=Mixed+Transaction&client_code=C-77&…`
  link; opening that URL renders 200 with the draft
  (`"category": "Mixed Transaction"`, `Tasker TK-0001`, the item names).
* Broken links (`sale_type=nope`, no client, `items=junk`) all render 200 as
  an ordinary Sales page, and `DirectSale.query.count()` stays 0.
* The page script was exercised against the live board payload with a fake
  DOM: entries render in the right cards/order, Detail expands inside the
  entry, the sale modal lists the 5 types, stays disabled until one is picked,
  POSTs `{"sale_type": …}` and navigates in the same tab.

## Deliberately not changed

* **No schema change, no migration** — Tasker still owns only its six
  `tasker_*` tables; no new column was needed (the sale mark is read from the
  existing `tasker_event` rows).
* **No foreign keys** added anywhere; no import from the sales package inside
  Tasker.
* Sales business logic, bill numbering, stock posting, pricing,
  reconciliation, backups, the Activity-Log registry, `TASKER_PLAN.md`'s
  isolation guarantees, the alarm semantics, the `Type YES` cancel prompt,
  the `request_id` de-dupe and the cleanup rules are untouched.
* Permissions unchanged: create / reset / cancel / reopen / delete / cleanup /
  settings stay admin-only, the stage buttons stay open to any signed-in user,
  the board stays visible to everyone.  The new sale hand-off is gated by the
  existing `can_manage_sales` flag only.
* No "create sale from task" endpoint, no `window.open` / `target=_blank`.

`git diff --stat` (this change):

```
 app/blueprints/sales/_direct_sales_direct_sales_page.py | 101 +++++
 blueprints/tasker/_common.py                            | 109 +++++-
 blueprints/tasker/api.py                                |  97 ++++-
 static/tasker.js                                        | 434 +++++++++++++---
 templates/tasker.html                                   | 172 +++++++--
 tests/test_tasker.py                                    | 235 +++++++++-
 6 files changed, 1024 insertions(+), 124 deletions(-)   (plus this note)
```
