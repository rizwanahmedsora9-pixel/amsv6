# Decision Ledger — time (From / To) filter

Date: 2026-12-05
Area: Decision Ledger (`/decision_ledger`)
Files touched: `app/blueprints/ledgers/other.py`, `templates/decision_ledger.html`,
`tests/test_decision_ledger_time_filter.py` (new)

## What was there

The page had four filters — `q` (name/code), `category`, `balance`, `per_page` —
and **no time dimension**. The Overall Material Summary card said, in plain
text, *"All active clients · unaffected by filters or pagination"* because every
figure was computed over the whole history.

## Datetime reality in this database (checked before designing)

| Source | Column | Type | Note |
|---|---|---|---|
| Booking | `date_posted` | `DateTime` | clean |
| Payment | `date_posted` | `DateTime` | clean |
| DirectSale | `date_posted` | `DateTime` | clean |
| WaiveOff | `date_posted` | `DateTime` | clean |
| Client opening | `opening_balance_date` | `DateTime` | can be NULL on legacy rows |
| Stock `Entry` | `date` | **`String(20)`** | mostly `YYYY-MM-DD`, legacy rows can be `DD-MM-YYYY` |
| BookingItem | — | — | **no date of its own**; must join Booking |
| BookingAllocation | — | — | **no date**; delivery timing lives on the `Entry` OUT rows |

**Consequence:** `Entry.date >= '2026-11-01'` is not safe — a legacy
`15-11-2026` row sorts *after* it as text and would silently leak into the
window (or drop out of it). Entry dates are therefore compared **in Python**
with the repo's existing tolerant parser, never as SQL string comparisons.

## Chosen semantics: as-of snapshot

Confirmed with the owner. A date range means *"what did the ledger look like on
the End date, and what moved during the range"*:

* **End date (`date_to`)** — the as-of date. Booked value is every booking line
  posted on or before it; delivered is every dispatch on or before it, net of
  returns on or before it. Remaining therefore stays non-negative and means
  *"still owed on that date"*.
* **Start date (`date_from`)** — optional. It adds an *opening* figure (the same
  snapshot taken the day before) so the page reads
  `Opening + period movement = Closing`.

Rejected alternative: filtering booked **and** delivered to the same window.
A booking made in October with a delivery in November would then print a
negative remaining. The existing return-netting tests exist precisely to kill
that class of bug.

## Why this is safe

1. **One code path.** The whole per-client body is extracted into
   `_client_snapshot(client, cutoff_dt)`. All-time is literally
   `cutoff_dt=None`, so today's numbers are unchanged by construction — not by
   re-deriving them.
2. **The identity is structural, not hoped for.** With a Start date the page
   renders `snapshot(to)` and `snapshot(from − 1 day)`; the movement is their
   difference. So `opening + movement == closing` cannot drift. A test pins it
   per field.
3. **Undated legacy rows are always included**, matching
   `financial_ledgers.filter_ledger_rows` (which returns `True` for
   `datetime.min`). Dropping un-dateable rows from an ERP ledger would
   understate what is owed; including them is the conservative direction.
4. **NULL `Booking.date_posted`** is kept in scope via
   `or_(date_posted <= cutoff, date_posted IS NULL)` — same reasoning.
5. **No column changes on the material table.** Its JS card-swap reads
   `row.cells[2] / [4] / [6]`; inserting columns would silently break it. The
   period movement is rendered as a note under the cards instead.
6. **No writes, no schema change, no migration.** The route stays GET-only and
   read-only.
7. **Invalid input is inert.** An unparseable date is ignored (and flagged in
   the UI), and `from > to` is swapped — the same rule
   `profit_loss.resolve_report_period` uses.

## Not changed

* Permission map, sidebar entry, login wall (`can_view_decision_ledger`).
* `build_category_summary` / `_material_values` — pure presentation and
  valuation helpers, untouched.
* The `q` / `category` / `balance` client filters and pagination.
* Overall summary still ignores the *client* filters (search, category,
  pending) — it is a whole-business figure. It now honours the *dates*, and the
  subtitle says so explicitly instead of claiming to be unfiltered.

## Two bugs the tests caught (both fixed)

1. **The shared parser silently ate legacy dates.** `_parse_ledger_entry_dt`
   (used by the client financial ledger) only understands `YYYY-MM-DD`. A
   `15-11-2026` dispatch came back as `datetime.min` — and since undated rows
   are deliberately always included, that legacy dispatch would have been
   counted in **every** window, including ones before it happened. Fixed with a
   dedicated `parse_entry_dt` in `app/services/decision_ledger.py` that reads
   every format the data uses and returns `None` only when genuinely unreadable.
   The shared helper was left alone so no other ledger's behaviour changes.

2. **A From-only request crashed the page.** The closing cell called
   `period.date_to.isoformat()` with no `date_to`. Now falls back to "today".

Also corrected mid-implementation: the first version dropped clients whose
`created_at` was after the as-of date. That is wrong in the real world — a
client added today routinely holds backdated bookings — so the roster is now
independent of the dates (a dated request just lifts the active-only filter).

## Tests

`tests/test_decision_ledger_time_filter.py` — 15 tests.

* all-time numbers identical to the unfiltered page (`cutoff=None` guarantee);
* end date excludes later bookings and later dispatches independently;
* a booking before the window with a delivery inside it never shows negative
  remaining;
* legacy `DD-MM-YYYY` `Entry` rows land in the right window (regression test
  for bug 1 above);
* undated rows stay visible in every window;
* `opening + movement == closing`, per client and per field, with closing equal
  to the figure actually on screen;
* financial balance is as-of (a receipt after the cutoff does not count yet);
* balance filter uses the as-of balance, not the all-time one;
* client filters and pagination carry the dates through;
* `from > to` is swapped and flagged; garbage dates are ignored, not fatal;
* From-only renders (regression test for bug 2);
* the material table keeps 7 columns and the JS cell indexes stay valid.

Full suite: **247 passed, 4 skipped**.

## Rollback

Delete the two new files and `git checkout` the three edited ones. No data,
schema or migration is involved, so nothing needs rebuilding.
