"""Client financial ledger row order on screen (oldest first).

The statement reads Opening Balance first, then movements in chronological
order, so the running balance is meaningful from top to bottom.  A booking and
the "Undelivered balance" note it generates carry the same timestamp; they must
keep their relative order (booking first, note directly underneath), with any
discount / waive-off credit after them.
"""
from contextlib import contextmanager
from datetime import date, datetime

import pytest
from flask import template_rendered

from app import create_app
from app.blueprints.ledgers._client_financial_ledger import (
    _financial_row_sort_priority,
    _finalise_financial_history,
)
from models import Booking, BookingItem, Client, Entry, Payment, db


def _parse_dt(dt_val):
    """Mirror of the view's timestamp coercion (datetime/date/str)."""
    if isinstance(dt_val, datetime):
        return dt_val
    if isinstance(dt_val, date):
        return datetime.combine(dt_val, datetime.min.time())
    if isinstance(dt_val, str):
        for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d'):
            try:
                return datetime.strptime(dt_val, fmt)
            except ValueError:
                continue
    return datetime.min


def _display_order(rows):
    """What the paged ledger table receives: ordered, balanced, oldest-first."""
    return _finalise_financial_history(rows, _parse_dt)


def _descriptions(rows):
    return [r['description'] for r in rows]


def test_booking_shows_above_its_undelivered_note():
    ts = datetime(2026, 11, 15, 19, 13)
    rows = [
        {'date': ts, 'description': 'Booking', 'bill_no': 'MB NO.None',
         'debit': 189467.93, 'credit': 0, 'type': 'Booking', 'id': 16},
        {'date': ts, 'description': 'Undelivered balance — 873.3 qty',
         'bill_no': 'MB NO.None', 'debit': 0, 'credit': 0, 'type': None,
         'id': None, 'is_undelivered_note': True, 'undelivered_amount': 158225.43},
    ]

    page = _display_order(rows)

    assert _descriptions(page) == ['Booking', 'Undelivered balance — 873.3 qty']
    # Both rows are stamped with the same running balance: the note has no
    # effect on the balance, it just reports what is still to be delivered.
    assert page[0]['balance'] == page[1]['balance'] == 189467.93


def test_undelivered_note_sits_directly_under_booking_before_discount():
    ts = datetime(2026, 11, 15, 19, 13)
    rows = [
        {'date': ts, 'description': 'Booking', 'bill_no': 'BK-16',
         'debit': 100000, 'credit': 0, 'type': 'Booking', 'id': 16},
        {'date': ts, 'description': 'DISCOUNT WAIVE OFF', 'bill_no': 'BK-16',
         'debit': 0, 'credit': 5000, 'type': None, 'id': None},
        {'date': ts, 'description': 'Undelivered balance — 873.3 qty',
         'bill_no': 'BK-16', 'debit': 0, 'credit': 0, 'type': None,
         'id': None, 'is_undelivered_note': True},
    ]

    page = _display_order(rows)

    assert _descriptions(page) == [
        'Booking',
        'Undelivered balance — 873.3 qty',
        'DISCOUNT WAIVE OFF',
    ]
    # Debit is posted before the credit so the balance never dips.
    assert page[0]['balance'] == 100000
    assert page[1]['balance'] == 100000
    assert page[2]['balance'] == 95000


def test_sort_priority_orders_booking_then_note_then_discount():
    assert _financial_row_sort_priority({'description': 'Booking', 'type': 'Booking'}) == 0
    assert _financial_row_sort_priority({'description': 'Payment', 'type': 'Payment'}) == 0
    assert _financial_row_sort_priority(
        {'description': 'Undelivered balance — 873.3 qty', 'type': None,
         'is_undelivered_note': True}) == 1
    assert _financial_row_sort_priority(
        {'description': 'DISCOUNT WAIVE OFF (goodwill)', 'type': None}) == 2
    assert _financial_row_sort_priority(
        {'description': 'Waive-Off', 'type': 'WaiveOff'}) == 2


def test_older_movements_appear_first_and_newer_blocks_follow():
    booking_ts = datetime(2026, 11, 15, 19, 13)
    later_ts = datetime(2026, 11, 16, 9, 5)
    rows = [
        {'date': later_ts, 'description': 'Payment', 'bill_no': 'SB-CP-0001',
         'debit': 0, 'credit': 20000, 'type': 'Payment', 'id': 7},
        {'date': booking_ts, 'description': 'Booking', 'bill_no': 'BK-16',
         'debit': 100000, 'credit': 0, 'type': 'Booking', 'id': 16},
        {'date': booking_ts, 'description': 'Undelivered balance — 873.3 qty',
         'bill_no': 'BK-16', 'debit': 0, 'credit': 0, 'type': None,
         'id': None, 'is_undelivered_note': True},
    ]

    page = _display_order(rows)

    assert _descriptions(page) == [
        'Booking',
        'Undelivered balance — 873.3 qty',
        'Payment',
    ]
    assert [r['balance'] for r in page] == [100000, 100000, 80000]


def test_display_order_is_chronological_and_balances_align():
    ts = datetime(2026, 11, 15, 19, 13)
    older = datetime(2026, 11, 1, 10, 0)
    rows = [
        {'bill_no': 'OPENING', 'date': older, 'description': 'Opening Balance',
         'debit': 0, 'credit': 0, 'type': None, 'id': None},
        {'date': older, 'description': 'Booking', 'bill_no': 'BK-2',
         'debit': 50000, 'credit': 0, 'type': 'Booking', 'id': 2},
        {'date': ts, 'description': 'Booking', 'bill_no': 'BK-16',
         'debit': 189467.93, 'credit': 0, 'type': 'Booking', 'id': 16},
        {'date': ts, 'description': 'Undelivered balance — 873.3 qty',
         'bill_no': 'BK-16', 'debit': 0, 'credit': 0, 'type': None,
         'id': None, 'is_undelivered_note': True},
    ]

    ordered = _finalise_financial_history(rows, _parse_dt)

    # Opening leads; movements follow oldest-first and the running balance
    # rises in the same order the rows are displayed.
    assert _descriptions(ordered) == [
        'Opening Balance', 'Booking', 'Booking',
        'Undelivered balance — 873.3 qty',
    ]
    assert [r['balance'] for r in ordered] == [0, 50000, 239467.93, 239467.93]

    page = _display_order(rows)
    assert _descriptions(page) == _descriptions(ordered)
    assert [r['balance'] for r in page] == [r['balance'] for r in ordered]


def test_mixed_date_types_group_by_timestamp():
    # Bookings use datetime ``date_posted``; other rows may carry a plain
    # date or string. Rows for one day must still move as a block.
    rows = [
        {'date': date(2026, 11, 15), 'description': 'Booking', 'bill_no': 'BK-3',
         'debit': 1000, 'credit': 0, 'type': 'Booking', 'id': 3},
        {'date': '2026-11-15', 'description': 'Undelivered balance — 10 qty',
         'bill_no': 'BK-3', 'debit': 0, 'credit': 0, 'type': None,
         'id': None, 'is_undelivered_note': True},
        {'date': datetime(2026, 11, 16, 8, 0), 'description': 'Payment',
         'bill_no': 'SB-CP-1', 'debit': 0, 'credit': 1000, 'type': 'Payment', 'id': 1},
    ]

    page = _display_order(rows)

    assert _descriptions(page) == [
        'Booking',
        'Undelivered balance — 10 qty',
        'Payment',
    ]


# ---------------------------------------------------------------------------
# End-to-end: render the real client ledger page with a partially delivered
# booking and check the order the operator actually sees.
# ---------------------------------------------------------------------------
@pytest.fixture
def ledger_desk(tmp_path, monkeypatch):
    monkeypatch.setenv('APP_DB_PATH', str(tmp_path / 'ledger-row-order-test.db'))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health_snapshot.json'))
    monkeypatch.setenv('SECRET_KEY', 'ledger-row-order-test')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'LedgerTestAdmin')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'ledger-test-only-password')
    app = create_app({
        'TESTING': True,
        'INSTANCE_PATH': tmp_path / 'instance',
        'ENABLE_BACKGROUND_WORKERS': False,
        'DAILY_BACKUP_SCHEDULER': False,
        'SESSION_COOKIE_SECURE': False,
    })
    assert not app.config.get('AMS_BOOTSTRAP_ERROR')
    web = app.test_client()
    assert web.post('/login', data={
        'username': 'LedgerTestAdmin',
        'password': 'ledger-test-only-password',
    }).status_code == 302
    return app, web


@contextmanager
def _rendered_context(app):
    captured = {}

    def record(sender, template, context, **extra):
        captured[template.name] = context

    with template_rendered.connected_to(record, app):
        yield captured


def test_rendered_client_ledger_lists_booking_above_undelivered_note(ledger_desk):
    app, web = ledger_desk
    with app.app_context():
        client = Client(
            code='ORD-00001',
            name='Row Order Client',
            category='General',
            opening_balance=0,
            opening_balance_date=datetime(2026, 11, 15, 19, 13),
        )
        booking = Booking(
            client_name=client.name,
            amount=100000,
            paid_amount=0,
            auto_bill_no='SB-BK-9001',
            date_posted=datetime(2026, 11, 15, 19, 13),
            is_void=False,
        )
        booking.items = [BookingItem(material_name='Kohat', qty=100, price_at_time=1000)]
        db.session.add_all([client, booking])
        db.session.flush()
        # 12 bags delivered against the booking -> 88 bags still to deliver,
        # which is what produces the "Undelivered balance" row.
        db.session.add(Entry(
            client_code=client.code, client=client.name, type='OUT', material='Kohat',
            qty=12, bill_no='SB-SL-9001', nimbus_no='Direct Sale',
            client_category='Booking Delivery', is_void=False,
        ))
        client_id = client.id
        db.session.commit()

    with _rendered_context(app) as views:
        response = web.get(f'/ledger/{client_id}')
    assert response.status_code == 200

    ledger = views['client_ledger.html']
    movements = [r for r in ledger['financial_history'] if r.get('bill_no') != 'OPENING']
    assert [r['description'] for r in movements] == [
        'Booking',
        'Undelivered balance — 88 qty',
    ]
    assert ledger['undelivered_total'] == 88000

    # Same order in the HTML the browser receives: the Booking link row is
    # emitted before the undelivered-note row.
    html = response.data
    booking_pos = html.find(b'view_bill_detail/Booking/')
    note_pos = html.find(b'text-warning fw-bold">Undelivered balance')
    assert booking_pos != -1, 'booking row missing from rendered page'
    assert note_pos != -1, 'undelivered note missing from rendered page'
    assert booking_pos < note_pos


def test_rendered_ledger_opening_first_then_oldest_to_newest(ledger_desk):
    app, web = ledger_desk
    with app.app_context():
        client = Client(
            code='ORD-00002',
            name='Chronological Client',
            category='General',
            opening_balance=1000,
            opening_balance_date=datetime(2026, 11, 15, 0, 0),
        )
        booking = Booking(
            client_name=client.name,
            amount=100000,
            paid_amount=0,
            auto_bill_no='SB-BK-9002',
            date_posted=datetime(2026, 11, 15, 19, 13),
            is_void=False,
        )
        booking.items = [BookingItem(material_name='Kohat', qty=100, price_at_time=1000)]
        db.session.add_all([client, booking])
        db.session.flush()
        db.session.add_all([
            Entry(
                client_code=client.code, client=client.name, type='OUT', material='Kohat',
                qty=12, bill_no='SB-SL-9002', nimbus_no='Direct Sale',
                client_category='Booking Delivery', is_void=False,
            ),
            Payment(
                client_id=client.id,
                client_name=client.name,
                amount=20000,
                method='Cash',
                payment_type='Receipt',
                auto_bill_no='SB-CP-9002',
                date_posted=datetime(2026, 11, 18, 16, 32),
                is_void=False,
            ),
        ])
        client_id = client.id
        db.session.commit()

    with _rendered_context(app) as views:
        response = web.get(f'/ledger/{client_id}')
    assert response.status_code == 200

    ledger = views['client_ledger.html']
    rows = ledger['financial_history']
    assert [r['description'] for r in rows] == [
        'Opening Balance',
        'Booking',
        'Undelivered balance — 88 qty',
        'Payment (Cash)',
    ]
    # Running balance is meaningful top-to-bottom in the displayed order.
    assert [r['balance'] for r in rows] == [1000, 101000, 101000, 81000]
    assert [r['date_display'] for r in rows] == [
        '2026-11-15 00:00',
        '2026-11-15 19:13',
        '2026-11-15 19:13',
        '2026-11-18 16:32',
    ]