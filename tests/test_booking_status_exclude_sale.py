"""Edit-time booking status must exclude the sale being edited.

Re-opening a sale that consumed the client's whole booking used to show
balance 0 in ``/api/client_booking_status`` (the edited sale's own delivery
still counted), so the edit sheet marked the booked rows NON-BOOKED and the
pre-save validation demanded a rate for fulfilment the server still treats
as rate-0 — a false "Rate is required for the non-booked qty" block.

The edit handler already recomputes balances with the edited sale's own
entries/allocations excluded; the API now mirrors that behind
``?exclude_sale_id=``, and the edit modal carries ``data-exclude-sale-id``
so the browser passes it automatically.

Run:  .venv/bin/python -m pytest tests/test_booking_status_exclude_sale.py -q
"""
from __future__ import annotations

import re
from datetime import datetime

import pytest

from app import create_app
from models import (
    Booking,
    BookingAllocation,
    BookingItem,
    Client,
    DeliveryPerson,
    DirectSale,
    DirectSaleItem,
    Entry,
    Material,
    db,
)

CLIENT_CODE = "FBMCL-9002"
CLIENT_NAME = "Full Consumption Client"
BOOKED_MAT = "DG Cement"
BOOKED_QTY = 10.0
BOOKED_RATE = 1400.0


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """Fresh app + database: client whose booking exactly matches one sale."""
    monkeypatch.setenv('APP_DB_PATH', str(tmp_path / 'exclude_sale.db'))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health.json'))
    monkeypatch.setenv('SECRET_KEY', 'exclude-sale-test')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'ExcludeSaleAdmin')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'exclude-sale-test-pw')
    app = create_app({
        'TESTING': True,
        'INSTANCE_PATH': tmp_path / 'instance',
        'ENABLE_BACKGROUND_WORKERS': False,
        'DAILY_BACKUP_SCHEDULER': False,
        'SESSION_COOKIE_SECURE': False,
    })
    assert not app.config.get('AMS_BOOTSTRAP_ERROR')

    with app.app_context():
        now = datetime.now()
        client = Client(code=CLIENT_CODE, name=CLIENT_NAME, category='General')
        mat = Material(name=BOOKED_MAT, code='C-DC', unit='Bags',
                       total=0.0, unit_price=BOOKED_RATE)
        driver = DeliveryPerson(name='Test Driver', phone='03001234567')
        db.session.add_all([client, mat, driver])
        db.session.flush()
        booking = Booking(client_name=CLIENT_NAME, amount=14000.0,
                          paid_amount=0.0, auto_bill_no='SB-BK-9002',
                          date_posted=now, is_void=False)
        booking.items = [BookingItem(material_name=BOOKED_MAT,
                                     qty=BOOKED_QTY,
                                     price_at_time=BOOKED_RATE)]
        db.session.add(booking)
        db.session.commit()
        seeded = {'mat_id': mat.id, 'driver_id': driver.id}

    web = app.test_client()
    web.get('/login')
    with web.session_transaction() as sess:
        csrf = sess.get('_csrf_token')
    response = web.post('/login', data={
        'username': 'ExcludeSaleAdmin',
        'password': 'exclude-sale-test-pw',
        '_csrf_token': csrf,
    })
    assert response.status_code == 302, 'admin login must succeed'
    return app, web, seeded


def _csrf(web):
    with web.session_transaction() as session:
        return session.get('_csrf_token')


def _flashes(web):
    with web.session_transaction() as session:
        out = list(session.get('_flashes') or [])
        session['_flashes'] = []
    return out


def _booking_row(web, code, exclude_sale_id=None):
    url = f'/api/client_booking_status/{code}'
    if exclude_sale_id is not None:
        url += f'?exclude_sale_id={exclude_sale_id}'
    response = web.get(url)
    assert response.status_code == 200, f'{url} -> {response.status_code}'
    rows = response.get_json()
    row = next((r for r in rows if r.get('material') == BOOKED_MAT), None)
    assert row is not None, f'booking row for {BOOKED_MAT} missing: {rows}'
    return row


def test_booking_status_excludes_the_edited_sale(desk):
    app, web, seed = desk

    # 1) Save a booked sale that consumes the client's ENTIRE booking.
    now_str = datetime.now().strftime('%Y-%m-%d %H:%M')
    response = web.post('/add_direct_sale', data={
        'category': 'Booking Delivery',
        'client_code': CLIENT_CODE,
        'client_name': CLIENT_NAME,
        'sale_date': now_str,
        'has_bill': '1',
        'create_invoice': '1',
        'track_as_cash': '0',
        'idempotency_key': 'exclude-sale-create-001',
        'payment_method': 'Cash',
        'paid_amount': '0',
        'discount': '0',
        'delivery_rent': '0',
        'note': 'consumes full booking',
        'product_name[]': [BOOKED_MAT],
        'material_id[]': [str(seed['mat_id'])],
        'service_id[]': [''],
        'alternate_material[]': [''],
        'alternate_material_id[]': [''],
        'qty[]': [str(int(BOOKED_QTY))],
        'unit_rate[]': [''],
        'ignore_booking_item[]': ['0'],
        'grn_item_id[]': [''],
        'delivery_person_id[]': [str(seed['driver_id'])],
        'delivery_bags[]': [str(int(BOOKED_QTY))],
        'delivery_rent_amount[]': ['0'],
        '_csrf_token': _csrf(web),
    })
    fl = _flashes(web)
    assert response.status_code == 302, \
        f'create must redirect, got {response.status_code}'
    assert not [m for c, m in fl if c == 'danger'], \
        f'create flashed an error: {fl}'
    with app.app_context():
        sale = DirectSale.query.order_by(DirectSale.id.desc()).first()
        assert sale is not None, 'sale must be saved'
        sale_id = sale.id
        allocs = BookingAllocation.query.filter_by(
            sale_id=sale_id, is_void=False).all()
        assert len(allocs) == 1 and float(allocs[0].qty or 0) == BOOKED_QTY, \
            f'full booking allocated, got {[(a.qty) for a in allocs]}'

    # 2) BUG CONDITION: without the parameter the API counts the sale's own
    #    delivery, so the whole booking looks consumed (balance 0, no lots).
    row = _booking_row(web, CLIENT_CODE)
    assert float(row['balance'] or 0) == 0.0, \
        f'without exclude the balance is consumed, got {row["balance"]}'
    assert row['lots'] == [], \
        f'without exclude no lot remaining, got {row["lots"]}'

    # 3) FIX: excluding the sale restores the pre-sale view the edit handler
    #    computes — balance, lot remaining and FIFO rate all come back.
    row = _booking_row(web, CLIENT_CODE, exclude_sale_id=sale_id)
    assert float(row['balance'] or 0) == BOOKED_QTY, \
        f'with exclude balance must be {BOOKED_QTY}, got {row["balance"]}'
    assert row['lots'], 'with exclude the lot must be available again'
    assert float(row['lots'][0]['remaining_qty'] or 0) == BOOKED_QTY, \
        f'lot remaining must be {BOOKED_QTY}, got {row["lots"]}'
    assert float(row['lots'][0]['rate'] or 0) == BOOKED_RATE, \
        f'FIFO rate must be the booking rate, got {row["lots"][0]}'

    # 4) Markup contract: the edit modal carries the exclude id; the add
    #    form (rendered inline on the sale page) never does.
    modal = web.get(f'/direct_sales/{sale_id}/edit-modal')
    assert modal.status_code == 200, 'edit modal must open'
    modal_html = modal.get_data(as_text=True)
    assert f'data-exclude-sale-id="{sale_id}"' in modal_html, \
        'edit modal must carry data-exclude-sale-id so the browser passes it'
    page = web.get('/direct_sales').get_data(as_text=True)
    add_form_tag = re.search(r'<form[^>]*action="/add_direct_sale"[^>]*>',
                             page)
    assert add_form_tag, 'add-sale form must be on the page'
    assert 'data-exclude-sale-id' not in add_form_tag.group(0), \
        'add form must NOT exclude any sale'

    # 5) A no-op edit of the fully consumed booking must save and keep the
    #    allocation (the server-side exclusion this test mirrors).
    with app.app_context():
        sale = db.session.get(DirectSale, sale_id)
        original_date = (sale.date_posted or datetime.now()) \
            .strftime('%Y-%m-%d %H:%M')
    response = web.post(f'/edit_bill/DirectSale/{sale_id}', data={
        'category': 'Booking Delivery',
        'client_code': CLIENT_CODE,
        'client_name': CLIENT_NAME,
        'sale_date': original_date,
        'manual_bill_no': '',
        'has_bill': '0',
        'payment_method': 'Cash',
        'paid_amount': '0',
        'discount': '0',
        'note': 'consumes full booking',
        'amount': '0',
        'delivery_rent': '0',
        'product_name[]': [BOOKED_MAT],
        'material_id[]': [str(seed['mat_id'])],
        'service_id[]': [''],
        'alternate_material[]': [''],
        'alternate_material_id[]': [''],
        'qty[]': [str(int(BOOKED_QTY))],
        'unit_rate[]': ['0'],
        'ignore_booking_item[]': ['0'],
        'delivery_person_id[]': [str(seed['driver_id'])],
        'delivery_bags[]': [str(int(BOOKED_QTY))],
        'delivery_rent_amount[]': ['0'],
        '_csrf_token': _csrf(web),
    })
    fl = _flashes(web)
    assert response.status_code == 302, \
        f'edit must redirect, got {response.status_code}'
    assert not [m for c, m in fl if c == 'danger'], \
        f'no-op edit of a fully consumed booking flashed an error: {fl}'
    assert any('updated' in m.lower() for _, m in fl), \
        f'missing success flash: {fl}'
    with app.app_context():
        allocs = BookingAllocation.query.filter_by(
            sale_id=sale_id, is_void=False).all()
        assert len(allocs) == 1 and float(allocs[0].qty or 0) == BOOKED_QTY, \
            'no-op edit must keep the booking allocation at full qty, got ' \
            f'{[(a.qty, a.is_void) for a in allocs]}'
        items = DirectSaleItem.query.filter_by(sale_id=sale_id).all()
        assert len(items) == 1 \
            and float(items[0].price_at_time or 0) == 0, \
            'booked line must stay rate 0 after the no-op edit'
        entries = Entry.query.filter(
            Entry.nimbus_no == 'Direct Sale',
            Entry.is_void == False,
            Entry.source_id == sale_id,
        ).all()
        assert len(entries) == 1 \
            and float(entries[0].qty or 0) == BOOKED_QTY, \
            f'exactly one live entry for the sale, got {len(entries)}'
