"""Characterization tests for booking rate lookup.

`latest_booking_rates()` remains a legacy helper (latest-dated). The
booking-status API and internal booking-rate map use FIFO-next remaining lot
(oldest booking first) so the rate matches the lot that will actually be
consumed.
"""
from datetime import datetime
from types import SimpleNamespace
import re

from app.services.booking_rates import latest_booking_rates


def _key(value):
    return re.sub(r'[^a-z0-9]+', '', value.strip().lower())


def _item(name, rate, date):
    return SimpleNamespace(material_name=name, price_at_time=rate,
                           booking=SimpleNamespace(date_posted=date))


def test_latest_rate_preserves_normalization_null_dates_and_ties():
    first = datetime(2026, 1, 1)
    later = datetime(2026, 1, 2)
    items = [
        _item(' Cement-Bag ', 100, None),
        _item('cement bag', 1480, first),
        _item('CEMENT BAG', 1490, first),  # existing behaviour: first tie wins
        _item('cement bag', 1530, later),
        _item('cement bag', 1550, None),
        _item('Steel', None, None),
        _item('  ', 123, later),
    ]
    assert latest_booking_rates(items, _key) == {'cementbag': 1530.0, 'steel': 0.0}
    assert latest_booking_rates(items[1:3], _key) == {'cementbag': 1480.0}
    assert latest_booking_rates([], _key) == {}


def test_booking_status_and_internal_lookup_use_fifo_next_remaining_rate(tmp_path, monkeypatch):
    from app import create_app
    from app.services.sales_core import _client_booking_unit_price_map
    from models import Booking, BookingItem, Client, Entry, db

    monkeypatch.setenv('APP_DB_PATH', str(tmp_path / 'rates.db'))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health.json'))
    monkeypatch.setenv('SECRET_KEY', 'rate-test-secret')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'RateTestAdmin')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'rate-test-password')
    app = create_app({'TESTING': True, 'INSTANCE_PATH': tmp_path / 'instance',
                      'ENABLE_BACKGROUND_WORKERS': False, 'DAILY_BACKUP_SCHEDULER': False,
                      'SESSION_COOKIE_SECURE': False})
    assert not app.config.get('AMS_BOOTSTRAP_ERROR')
    web = app.test_client()
    assert web.post('/login', data={'username': 'RateTestAdmin',
                                    'password': 'rate-test-password'}).status_code == 302
    with app.app_context():
        client = Client(code='RATE01', name='Rate Customer', category='General')
        old = Booking(client_name=client.name, is_void=False, date_posted=datetime(2026, 1, 1))
        old.items = [BookingItem(material_name='Cement Bag', qty=10, price_at_time=1480)]
        new = Booking(client_name=client.name, is_void=False, date_posted=datetime(2026, 1, 2))
        new.items = [BookingItem(material_name='Cement Bag', qty=20, price_at_time=1530)]
        void = Booking(client_name=client.name, is_void=True, date_posted=datetime(2026, 1, 3))
        void.items = [BookingItem(material_name='Cement Bag', qty=5, price_at_time=1700)]
        db.session.add_all([client, old, new, void, Entry(
            type='OUT', material='Cement Bag', client='Rate Customer', client_code='RATE01',
            client_category='Booking Delivery', nimbus_no='Direct Sale', qty=10,
            is_void=False, date='2026-01-02', time='12:00:00')])
        db.session.commit()
        new_id = new.id
        new_item_id = new.items[0].id
        # FIFO: old lot (10) fully consumed by the 10 delivered; next remaining
        # lot is the new booking @ 1530.
        assert _client_booking_unit_price_map(client_code='RATE01') == {'cementbag': 1530.0}
    response = web.get('/api/client_booking_status/RATE01')
    assert response.status_code == 200
    assert response.get_json() == [{
        'material': 'Cement Bag',
        'booked': 30.0,
        'delivered': 10.0,
        'returned': 0,
        'balance': 20.0,
        'unit_price': 1530.0,
        'fifo_next_rate': 1530.0,
        'lots': [{
            'bill_no': f'BK-{new_id}',
            'booked_qty': 20.0,
            'booking_date': '2026-01-02',
            'booking_id': new_id,
            'booking_item_id': new_item_id,
            'rate': 1530.0,
            'remaining_qty': 20.0,
        }],
    }]
