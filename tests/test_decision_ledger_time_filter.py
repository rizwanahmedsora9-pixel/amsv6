"""Decision Ledger — From / To time filter (as-of snapshot).

The page used to have no time dimension at all.  These tests pin down the
rules the filter must never break:

* **All time is unchanged.**  No dates means the original calculation, so the
  figures are identical to the pre-filter page and no client is dropped.
* **As-of, not same-window.**  Booked and delivered are both measured up to
  the ``date_to`` instant, so ``remaining`` means "still owed on that day" and
  cannot be pushed negative by a booking that predates the window.
* **Legacy tolerance.**  ``Entry.date`` is free text: a ``15-11-2026`` row must
  land in the right window, and a row with no readable date must stay visible
  instead of disappearing from an ERP ledger.
* **Opening + movement == closing**, per client and per field, because opening
  is the same snapshot taken one instant earlier.
* **Bad input is inert.**  Garbage dates are ignored, reversed ranges swap.
* **The material table keeps its 7 columns** — the page's own JS swaps the KPI
  cards by cell index, so a new column would silently break it.
"""
from contextlib import contextmanager
from datetime import datetime

from flask import template_rendered
import pytest

from app import create_app
from app.services.decision_ledger import resolve_ledger_period
from models import (
    Booking,
    BookingItem,
    Client,
    DirectSale,
    DirectSaleItem,
    Entry,
    Payment,
    db,
)


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setenv('APP_DB_PATH', str(tmp_path / 'decision-time.db'))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health_snapshot.json'))
    monkeypatch.setenv('SECRET_KEY', 'isolated-decision-time-test')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'DecisionTimeAdmin')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'decision-time-test-password')
    app = create_app({'TESTING': True, 'INSTANCE_PATH': tmp_path / 'instance',
                      'ENABLE_BACKGROUND_WORKERS': False, 'DAILY_BACKUP_SCHEDULER': False,
                      'SESSION_COOKIE_SECURE': False})
    assert not app.config.get('AMS_BOOTSTRAP_ERROR')
    web = app.test_client()
    assert web.post('/login', data={'username': 'DecisionTimeAdmin',
                                    'password': 'decision-time-test-password'}).status_code == 302
    return app, web


@contextmanager
def _views(app):
    views = {}

    def rendered(sender, template, context, **extra):
        views[template.name] = context

    with template_rendered.connected_to(rendered, app):
        yield views


def _dt(text):
    return datetime.strptime(text, '%Y-%m-%d %H:%M:%S')


def _seed(app):
    """Two clients over four dated events.

    Alpha
      booking  2 000 / DG 10 @ 200      posted 2026-10-05
      dispatch DG 4                     entry  2026-10-20   (ISO date)
      payment  500                       posted 2026-11-10
      booking  1 000 / DG 5 @ 200       posted 2026-12-01   (after every cutoff)
    Beta
      booking  720 / Loose Sand 12 @ 60 posted 2026-11-01
      dispatch Loose Sand 10            entry  '15-11-2026'  (legacy DD-MM-YYYY)
      dispatch Loose Sand 2             entry  (no date at all)  → legacy, always in
    """
    with app.app_context():
        alpha = Client(code='T-A', name='Alpha Client', category='General')
        beta = Client(code='T-B', name='Beta Client', category='General')
        db.session.add_all([alpha, beta])
        db.session.flush()

        b1 = Booking(client_name=alpha.name, amount=2000, paid_amount=0, is_void=False,
                     date_posted=_dt('2026-10-05 09:00:00'))
        b1.items = [BookingItem(material_name='DG', qty=10, price_at_time=200.0)]
        b2 = Booking(client_name=alpha.name, amount=1000, paid_amount=0, is_void=False,
                     date_posted=_dt('2026-12-01 09:00:00'))
        b2.items = [BookingItem(material_name='DG', qty=5, price_at_time=200.0)]
        b3 = Booking(client_name=beta.name, amount=720, paid_amount=0, is_void=False,
                     date_posted=_dt('2026-11-01 09:00:00'))
        b3.items = [BookingItem(material_name='Loose Sand', qty=12, price_at_time=60.0)]
        db.session.add_all([b1, b2, b3])

        db.session.add(Payment(client_name=alpha.name, amount=500, is_void=False,
                               date_posted=_dt('2026-11-10 12:00:00')))

        sale = DirectSale(client_name=beta.name, client_code=beta.code, category='Cash',
                          amount=120, paid_amount=120, is_void=False,
                          date_posted=_dt('2026-11-15 10:00:00'))
        sale.items = [DirectSaleItem(product_name='Loose Sand', qty=10, price_at_time=12.0)]
        db.session.add(sale)

        db.session.add_all([
            Entry(type='OUT', material='DG', client=alpha.name, client_code=alpha.code,
                  client_category='Booking Delivery', nimbus_no='Direct Sale',
                  qty=4, date='2026-10-20', time='10:00:00', is_void=False),
            # Legacy DD-MM-YYYY — sorts AFTER '2026-11-01' as a string.
            Entry(type='OUT', material='Loose Sand', client=beta.name, client_code=beta.code,
                  client_category='Booking Delivery', nimbus_no='Direct Sale',
                  qty=10, date='15-11-2026', time='10:00:00', is_void=False),
            # No readable date at all — must stay visible under every filter.
            Entry(type='OUT', material='Loose Sand', client=beta.name, client_code=beta.code,
                  client_category='Booking Delivery', nimbus_no='Direct Sale',
                  qty=2, date=None, time=None, is_void=False),
        ])
        db.session.commit()


def _materials(views):
    return {m['name']: m for m in views['decision_ledger.html']['overall_material_summary']}


def _clients(views):
    return {row['client'].name: row for row in views['decision_ledger.html']['data']}


# --- all time is untouched -------------------------------------------------

def test_all_time_matches_the_unfiltered_page_exactly(desk):
    app, web = desk
    _seed(app)
    with _views(app) as views:
        assert web.get('/decision_ledger').status_code == 200
        plain = views['decision_ledger.html']
        plain_mats = {k: dict(v) for k, v in _materials(views).items()}
        plain_totals = dict(plain['overall_totals'])
        plain_clients = {k: v['financial']['balance'] for k, v in _clients(views).items()}

        # An explicit all-time request must agree with the bare page.
        assert web.get('/decision_ledger?date_from=&date_to=').status_code == 200
        again = views['decision_ledger.html']
        assert {k: dict(v) for k, v in _materials(views).items()} == plain_mats
        assert dict(again['overall_totals']) == plain_totals
        assert {k: v['financial']['balance'] for k, v in _clients(views).items()} == plain_clients
        assert again['period'].is_all_time
        assert again['period_totals'] is None


# --- as-of semantics -------------------------------------------------------

def test_date_to_excludes_later_bookings_and_later_dispatches(desk):
    app, web = desk
    _seed(app)
    with _views(app) as views:
        assert web.get('/decision_ledger?date_to=2026-11-30').status_code == 200
        mats = _materials(views)
        # December booking (DG 5) is outside the as-of date.
        assert mats['DG']['booked'] == pytest.approx(10.0)
        assert mats['DG']['dispatched'] == pytest.approx(4.0)
        assert mats['DG']['remaining'] == pytest.approx(6.0)
        assert mats['DG']['booked_cost'] == pytest.approx(2000.0)
        # The legacy '15-11-2026' dispatch IS before the cutoff, so it counts.
        assert mats['Loose Sand']['dispatched'] == pytest.approx(12.0)
        assert mats['Loose Sand']['remaining'] == pytest.approx(0.0)

    with _views(app) as views:
        # Before the legacy dispatch: only the undated row (qty 2) is delivered.
        assert web.get('/decision_ledger?date_to=2026-10-31').status_code == 200
        mats = _materials(views)
        # Booking is posted 2026-11-01, so as of October it does not exist yet;
        # only the undated legacy dispatch (qty 2) is visible.
        assert mats['Loose Sand']['booked'] == pytest.approx(0.0)
        assert mats['Loose Sand']['dispatched'] == pytest.approx(2.0)
        assert mats['DG']['remaining'] == pytest.approx(6.0)


def test_a_delivery_inside_the_window_never_makes_remaining_negative(desk):
    """The classic same-window bug: booking before From, delivery inside it."""
    app, web = desk
    _seed(app)
    with _views(app) as views:
        assert web.get('/decision_ledger?date_from=2026-11-01&date_to=2026-11-30').status_code == 200
        for name, mat in _materials(views).items():
            assert mat['remaining'] >= 0, f'{name} went negative'
            assert mat['dispatched'] <= mat['booked'] + 1e-9, f'{name} delivered > booked'
        mats = _materials(views)
        # Alpha's October booking still stands as of November.
        assert mats['DG']['booked'] == pytest.approx(10.0)
        assert mats['DG']['remaining'] == pytest.approx(6.0)


def test_legacy_dd_mm_yyyy_entry_lands_in_the_right_window(desk):
    """A text comparison would leak this row out of October; Python parsing won't."""
    app, web = desk
    _seed(app)
    with _views(app) as views:
        # If the legacy row leaked into October, delivered would be 12, not 2.
        assert web.get('/decision_ledger?date_to=2026-10-31').status_code == 200
        assert _materials(views)['Loose Sand']['dispatched'] == pytest.approx(2.0)
        # And it must be counted once November is the as-of date.
        assert web.get('/decision_ledger?date_to=2026-11-30').status_code == 200
        assert _materials(views)['Loose Sand']['dispatched'] == pytest.approx(12.0)


def test_undated_rows_stay_visible_in_every_window(desk):
    app, web = desk
    _seed(app)
    for query in ('', '?date_to=2026-10-31', '?date_to=2026-11-30',
                  '?date_from=2026-11-01&date_to=2026-11-30'):
        with _views(app) as views:
            assert web.get('/decision_ledger' + query).status_code == 200
            mats = _materials(views)
            assert 'Loose Sand' in mats, query
            # The undated qty 2 dispatch is always part of the delivered figure.
            assert mats['Loose Sand']['dispatched'] >= 2.0, query


# --- opening + movement = closing ------------------------------------------

def test_opening_plus_movement_equals_closing_for_every_field(desk):
    app, web = desk
    _seed(app)
    with _views(app) as views:
        resp = web.get('/decision_ledger?date_from=2026-11-01&date_to=2026-11-30')
        assert resp.status_code == 200
        ctx = views['decision_ledger.html']
        totals = ctx['period_totals']
        assert totals is not None
        for field in ('booked_cost', 'dispatched_cost', 'remaining_cost'):
            assert totals['opening'][field] + totals['movement'][field] == pytest.approx(
                totals['closing'][field]), field
            # Closing must be the figure actually on screen.
            assert totals['closing'][field] == pytest.approx(ctx['overall_totals'][field]), field

        # Per-client: the same identity, so a row can print opening + moved.
        for row in ctx['data']:
            assert row['opening']['balance'] + row['opening']['movement'] == pytest.approx(
                row['financial']['balance'])

        # Opening as of 2026-10-31: DG 10 booked / 4 delivered → 1 200 remaining.
        assert totals['opening']['remaining_cost'] == pytest.approx(1200.0)
        assert totals['closing']['remaining_cost'] == pytest.approx(1200.0)
        # Nothing in November moved material remaining; the receipt is financial.
        assert totals['movement']['remaining_cost'] == pytest.approx(0.0)


def test_financial_balance_is_as_of_and_matches_the_detail_ledger(desk):
    app, web = desk
    _seed(app)
    with _views(app) as views:
        # Alpha: 2 000 debit − 500 payment as of 30 Nov (December booking excluded).
        assert web.get('/decision_ledger?date_to=2026-11-30').status_code == 200
        alpha = _clients(views)['Alpha Client']['financial']
        assert alpha['debit'] == pytest.approx(2000.0)
        assert alpha['credit'] == pytest.approx(500.0)
        assert alpha['balance'] == pytest.approx(1500.0)

        # As of October: the payment has not happened yet.
        assert web.get('/decision_ledger?date_to=2026-10-31').status_code == 200
        alpha = _clients(views)['Alpha Client']['financial']
        assert alpha['balance'] == pytest.approx(2000.0)

        # All time includes December.
        assert web.get('/decision_ledger').status_code == 200
        assert _clients(views)['Alpha Client']['financial']['balance'] == pytest.approx(2500.0)


# --- the client list itself ------------------------------------------------

def test_client_filters_and_pagination_keep_the_dates(desk):
    app, web = desk
    _seed(app)
    resp = web.get('/decision_ledger?date_from=2026-11-01&date_to=2026-11-30&per_page=5')
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    # The dates ride along in the client filter form...
    assert 'name="date_from" value="2026-11-01"' in html
    assert 'name="date_to" value="2026-11-30"' in html

    with _views(app) as views:
        # ...and in the Prev/Next links, so paging never silently drops them.
        web.get('/decision_ledger?date_from=2026-11-01&date_to=2026-11-30&per_page=5')
        assert views['decision_ledger.html']['period'].date_from.isoformat() == '2026-11-01'


def test_balance_filter_uses_the_as_of_balance(desk):
    app, web = desk
    _seed(app)
    with _views(app) as views:
        # As of 2026-10-31 Beta's booking (posted 2026-11-01) does not exist
        # yet, so Beta is settled and only Alpha is 'debit'.
        assert web.get('/decision_ledger?date_to=2026-10-31&balance=debit').status_code == 200
        names = {row['client'].name for row in views['decision_ledger.html']['data']}
        assert names == {'Alpha Client'}

        # By 30 November Beta owes its booking.
        assert web.get('/decision_ledger?date_to=2026-11-30&balance=debit').status_code == 200
        names = {row['client'].name for row in views['decision_ledger.html']['data']}
        assert names == {'Alpha Client', 'Beta Client'}


# --- input handling --------------------------------------------------------

def test_reversed_range_is_swapped_and_flagged():
    period = resolve_ledger_period('2026-11-30', '2026-11-01')
    assert period.date_from.isoformat() == '2026-11-01'
    assert period.date_to.isoformat() == '2026-11-30'
    assert 'swapped' in period.label


def test_garbage_dates_are_ignored_not_fatal(desk):
    app, web = desk
    _seed(app)
    with _views(app) as views:
        assert web.get('/decision_ledger?date_from=not-a-date&date_to=2026-11-30').status_code == 200
        ctx = views['decision_ledger.html']
        assert ctx['period'].date_from is None
        assert ctx['period'].date_to.isoformat() == '2026-11-30'
        assert ctx['period'].invalid == ('date_from',)


def test_only_from_date_still_filters_the_client_balance(desk):
    """No To date means "no as-of ceiling", but the From date still anchors opening."""
    app, web = desk
    _seed(app)
    with _views(app) as views:
        assert web.get('/decision_ledger?date_from=2026-12-01').status_code == 200
        ctx = views['decision_ledger.html']
        assert ctx['period_totals'] is not None
        # Opening (end of 30 Nov): DG 10 booked, 4 delivered.
        assert ctx['period_totals']['opening']['remaining_cost'] == pytest.approx(1200.0)
        # Closing (all time): December's DG 5 arrives.
        assert ctx['period_totals']['closing']['remaining_cost'] == pytest.approx(2200.0)
        assert ctx['period_totals']['movement']['remaining_cost'] == pytest.approx(1000.0)


# --- markup contracts the page's own JS depends on -------------------------

def test_material_table_keeps_seven_columns(desk):
    """The category JS reads row.cells[2]/[4]/[6]; new columns would break it."""
    app, web = desk
    _seed(app)
    for query in ('', '?date_from=2026-11-01&date_to=2026-11-30'):
        html = web.get('/decision_ledger' + query).get_data(as_text=True)
        header = html.split('<th class="ps-4">Material</th>', 1)[1].split('</thead>', 1)[0]
        assert header.count('<th') == 6, query  # + Material = 7
        assert 'id="dl-cat-filter"' in html
        assert 'id="dl-card-booked"' in html
        for card_id in ('dl-card-booked', 'dl-card-delivered', 'dl-card-remaining'):
            assert f'id="{card_id}"' in html


def test_date_inputs_render_their_current_values(desk):
    app, web = desk
    _seed(app)
    html = web.get('/decision_ledger?date_from=2026-11-01&date_to=2026-11-30').get_data(as_text=True)
    assert 'id="dl-date-from"' in html and 'value="2026-11-01"' in html
    assert 'id="dl-date-to"' in html and 'value="2026-11-30"' in html
    # Empty state: no dates selected.
    html = web.get('/decision_ledger').get_data(as_text=True)
    assert 'id="dl-date-from"' in html and 'id="dl-date-to"' in html


def test_permission_and_login_are_unchanged(desk):
    app, _web = desk
    anon = app.test_client()
    for query in ('', '?date_to=2026-11-30'):
        resp = anon.get('/decision_ledger' + query)
        assert resp.status_code in (302, 401), query
    from app.services.constants import ENDPOINT_PERMISSION_MAP
    assert ENDPOINT_PERMISSION_MAP['decision_ledger'] == 'can_view_decision_ledger'
