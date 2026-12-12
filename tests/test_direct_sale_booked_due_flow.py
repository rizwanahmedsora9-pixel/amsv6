"""End-to-end: Sale page → select a client that has a booking → save a
booked + due sale (Mixed Transaction: his booking item + due items) →
edit that sale. Guards the whole create → save → edit cycle for errors.

Every step asserts both the HTTP outcome and the flash messages (success vs
`danger`), then verifies the persisted rows: booking allocation survival on
edit, ledger entries rewritten (no stale rows) and stock rebuilt from entries.

Run:  .venv/bin/python -m pytest tests/test_direct_sale_booked_due_flow.py -q
"""
from __future__ import annotations

from datetime import datetime

import pytest

from app import create_app
from models import (
    Account,
    Booking,
    BookingAllocation,
    BookingItem,
    Client,
    DeliveryPerson,
    DirectSale,
    DirectSaleItem,
    Entry,
    GRN,
    GRNItem,
    Material,
    db,
)

CLIENT_CODE = "FBMCL-9001"
CLIENT_NAME = "Test Booking Client"
BOOKED_MAT = "DG Cement"
DUE_MAT = "Test Bricks"
MANUAL_BILL = "MIX-TEST-0001"


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """Fresh app + database with a booked client, stock and a driver."""
    monkeypatch.setenv('APP_DB_PATH', str(tmp_path / 'sale_flow.db'))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health.json'))
    monkeypatch.setenv('SECRET_KEY', 'sale-flow-test')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'SaleFlowAdmin')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'sale-flow-test-pw')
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
        cement = Material(name=BOOKED_MAT, code='C-DC', unit='Bags',
                          total=500.0, unit_price=1400.0)
        bricks = Material(name=DUE_MAT, code='C-BR', unit='Bricks',
                          total=5000.0, unit_price=15.0)
        driver = DeliveryPerson(name='Test Driver', phone='03001234567')
        cash = Account(name='Cash in Hand', type='cash', category='cash',
                       account_type='Main Cash', balance=0.0, is_active=True)
        db.session.add_all([client, cement, bricks, driver, cash])
        db.session.flush()
        # Stock must be backed by GRN + IN entries: the app recomputes every
        # Material.total from active IN/OUT Entry rows on each sale save.
        grn = GRN(supplier='Test Supplier', auto_bill_no='SB-GRN-9001',
                  manual_bill_no='GRN-9001', costing_mode='LANDED',
                  date_posted=now, created_by='SaleFlowAdmin')
        db.session.add(grn)
        db.session.flush()
        db.session.add_all([
            GRNItem(grn_id=grn.id, mat_name=BOOKED_MAT, qty=500,
                    price_at_time=1200.0),
            GRNItem(grn_id=grn.id, mat_name=DUE_MAT, qty=5000,
                    price_at_time=10.0),
        ])
        date_str = now.strftime('%Y-%m-%d')
        time_str = now.strftime('%H:%M:%S')
        db.session.add_all([
            Entry(date=date_str, time=time_str, type='IN',
                  material=BOOKED_MAT, client='Test Supplier', qty=500,
                  bill_no='GRN-9001', auto_bill_no='SB-GRN-9001',
                  created_by='SaleFlowAdmin'),
            Entry(date=date_str, time=time_str, type='IN',
                  material=DUE_MAT, client='Test Supplier', qty=5000,
                  bill_no='GRN-9001', auto_bill_no='SB-GRN-9001',
                  created_by='SaleFlowAdmin'),
        ])
        booking = Booking(client_name=CLIENT_NAME, amount=140000.0,
                          paid_amount=0.0, auto_bill_no='SB-BK-9001',
                          date_posted=now, is_void=False)
        booking.items = [BookingItem(material_name=BOOKED_MAT, qty=100,
                                     price_at_time=1400.0)]
        db.session.add(booking)
        db.session.commit()
        seeded = {
            'cement_id': cement.id,
            'bricks_id': bricks.id,
            'driver_id': driver.id,
            'cash_id': cash.id,
            'cement_total': float(cement.total or 0),
            'bricks_total': float(bricks.total or 0),
        }

    web = app.test_client()
    web.get('/login')
    with web.session_transaction() as sess:
        csrf = sess.get('_csrf_token')
    response = web.post('/login', data={
        'username': 'SaleFlowAdmin',
        'password': 'sale-flow-test-pw',
        '_csrf_token': csrf,
    })
    assert response.status_code == 302, 'admin login must succeed'
    return app, web, seeded


def _csrf(web):
    with web.session_transaction() as session:
        return session.get('_csrf_token')


def _flashes(web):
    """Consume and return the queued flashes so each step asserts its own."""
    with web.session_transaction() as session:
        out = list(session.get('_flashes') or [])
        session['_flashes'] = []
    return out


def _flash_text(fl):
    return '; '.join(f'({c}) {m}' for c, m in fl) or '<none>'


def _danger_messages(fl):
    return [m for c, m in fl if c == 'danger']


def _sale_rows(app, sale_id):
    """Sale, lines, live booking allocations and live OUT entries for it."""
    with app.app_context():
        sale = db.session.get(DirectSale, sale_id)
        assert sale is not None, f'sale {sale_id} must exist'
        items = DirectSaleItem.query.filter_by(sale_id=sale.id).all()
        allocs = BookingAllocation.query.filter_by(
            sale_id=sale.id, is_void=False).all()
        refs = {r for r in (
            sale.auto_bill_no,
            sale.manual_bill_no,
            sale.invoice.invoice_no if sale.invoice else None,
        ) if r}
        entries = Entry.query.filter(
            Entry.bill_no.in_(refs),
            Entry.nimbus_no == 'Direct Sale',
            Entry.is_void == False,
        ).all() if refs else []
        return sale, items, allocs, entries


def test_booked_due_sale_create_then_edit(desk):
    app, web, seed = desk

    # 1) Go into Sale — the page must offer the client and the sale type.
    page = web.get('/direct_sales')
    html = page.get_data(as_text=True)
    assert page.status_code == 200, 'sale page must load'
    assert CLIENT_NAME in html, 'client with a booking must be selectable'
    assert 'Mixed Transaction' in html, 'Booked + Due sale type must exist'

    # 2) Save: his booking item (rate blank → auto-split against booking)
    #    plus a due item (chargeable @ 15), partial payment.
    now_str = datetime.now().strftime('%Y-%m-%d %H:%M')
    response = web.post('/add_direct_sale', data={
        'category': 'Mixed Transaction',
        'client_code': CLIENT_CODE,
        'client_name': CLIENT_NAME,
        'sale_date': now_str,
        'manual_bill_no': MANUAL_BILL,
        'has_bill': '1',
        'create_invoice': '1',
        'track_as_cash': '0',
        'idempotency_key': 'sale-flow-create-001',
        'payment_method': 'Cash',
        'payment_account_id': str(seed['cash_id']),
        'paid_amount': '2000',
        'discount': '0',
        'discount_reason': '',
        'delivery_rent': '0',
        'note': 'e2e booked + due test',
        'photo_url': '',
        'product_name[]': [BOOKED_MAT, DUE_MAT],
        'material_id[]': [str(seed['cement_id']), str(seed['bricks_id'])],
        'service_id[]': ['', ''],
        'alternate_material[]': ['', ''],
        'alternate_material_id[]': ['', ''],
        'qty[]': ['10', '200'],
        'unit_rate[]': ['', '15'],
        'ignore_booking_item[]': ['0', '0'],
        'grn_item_id[]': ['', ''],
        'keg_qty[]': ['', ''],
        'keg_kg[]': ['', ''],
        'delivery_person_id[]': [str(seed['driver_id'])],
        'delivery_bags[]': ['10'],
        'delivery_rent_amount[]': ['0'],
        '_csrf_token': _csrf(web),
    })
    fl = _flashes(web)
    assert response.status_code == 302, \
        f'create must redirect, got {response.status_code}'
    assert not _danger_messages(fl), \
        f'create flashed an error: {_flash_text(fl)}'
    assert any('added successfully' in m.lower() for _, m in fl), \
        f'missing success flash: {_flash_text(fl)}'

    with app.app_context():
        sale = DirectSale.query.order_by(DirectSale.id.desc()).first()
        assert sale is not None, 'create must persist a DirectSale row'
        sale_id = sale.id
    sale, items, allocs, entries = _sale_rows(app, sale_id)

    assert sale.category == 'Mixed Transaction', sale.category
    assert sale.client_code == CLIENT_CODE, sale.client_code
    assert len(items) == 2, f'expected booking + due line, got {len(items)}'
    booked_line = [i for i in items if i.product_name == BOOKED_MAT]
    due_line = [i for i in items if i.product_name == DUE_MAT]
    assert len(booked_line) == 1, 'booking line must exist'
    assert float(booked_line[0].price_at_time or 0) == 0, \
        'booking line must be rate 0'
    assert float(booked_line[0].qty or 0) == 10.0, \
        f'booking line takes 10 from the booking, got {booked_line[0].qty}'
    assert len(due_line) == 1, 'due line must exist'
    assert float(due_line[0].qty or 0) == 200.0 \
        and float(due_line[0].price_at_time or 0) == 15.0, \
        f'due line must be 200 @ 15, got {due_line[0].qty} @ ' \
        f'{due_line[0].price_at_time}'
    assert abs(float(sale.amount or 0) - 3000.0) < 0.01, \
        f'amount is due portion only, got {sale.amount}'
    assert abs(float(sale.paid_amount or 0) - 2000.0) < 0.01, \
        f'paid amount recorded, got {sale.paid_amount}'
    assert len(allocs) == 1 and abs(float(allocs[0].qty or 0) - 10.0) < 0.01, \
        f'booking allocation must cover the 10 booked bags, got ' \
        f'{[(a.booking_item_id, a.qty) for a in allocs]}'
    out_entries = [e for e in entries if e.type == 'OUT']
    assert len(out_entries) == 2, \
        f'both lines must write ledger entries, got {len(out_entries)}'
    booked_entry = [e for e in out_entries if e.material == BOOKED_MAT]
    due_entry = [e for e in out_entries if e.material == DUE_MAT]
    assert len(booked_entry) == 1 \
        and booked_entry[0].client_category == 'Booking Delivery', \
        'booked line entry must be Booking Delivery'
    assert len(due_entry) == 1 \
        and due_entry[0].client_category == 'Credit Customer', \
        'due line entry must be Credit Customer'
    with app.app_context():
        bricks_after = float(db.session.get(
            Material, seed['bricks_id']).total or 0)
        cement_after = float(db.session.get(
            Material, seed['cement_id']).total or 0)
    assert abs(bricks_after - (seed['bricks_total'] - 200.0)) < 0.01, \
        f'due stock 5000-200=4800, got {bricks_after}'
    assert abs(cement_after - (seed['cement_total'] - 10.0)) < 0.01, \
        f'booked stock 500-10=490, got {cement_after}'

    # 3) Open the edit modal for that sale.
    modal = web.get(f'/direct_sales/{sale_id}/edit-modal')
    assert modal.status_code == 200, 'edit modal must open'
    assert f'/edit_bill/DirectSale/{sale_id}' in modal.get_data(as_text=True), \
        'edit modal must post back to this sale'

    # 4) Edit: booking qty 10 → 25, due qty 200 → 300, paid 2000 → 1500.
    with app.app_context():
        row = db.session.get(DirectSale, sale_id)
        original_date = (row.date_posted or datetime.now()) \
            .strftime('%Y-%m-%d %H:%M')
    response = web.post(f'/edit_bill/DirectSale/{sale_id}', data={
        'category': 'Mixed Transaction',
        'client_code': CLIENT_CODE,
        'client_name': CLIENT_NAME,
        'manual_client_name': '',
        'sale_date': original_date,
        'manual_bill_no': MANUAL_BILL,
        'has_bill': '1',
        'payment_method': 'Cash',
        'payment_account_id': str(seed['cash_id']),
        'paid_amount': '1500',
        'discount': '0',
        'discount_reason': '',
        'note': 'e2e booked + due test (edited)',
        'photo_url': '',
        'amount': '4500',
        'delivery_rent': '0',
        'product_name[]': [BOOKED_MAT, DUE_MAT],
        'material_id[]': [str(seed['cement_id']), str(seed['bricks_id'])],
        'service_id[]': ['', ''],
        'alternate_material[]': ['', ''],
        'alternate_material_id[]': ['', ''],
        'qty[]': ['25', '300'],
        'unit_rate[]': ['0', '15'],
        'ignore_booking_item[]': ['0', '0'],
        'grn_item_id[]': ['', ''],
        'keg_qty[]': ['', ''],
        'keg_kg[]': ['', ''],
        'delivery_person_id[]': [str(seed['driver_id'])],
        'delivery_bags[]': ['25'],
        'delivery_rent_amount[]': ['0'],
        '_csrf_token': _csrf(web),
    })
    fl = _flashes(web)
    assert response.status_code == 302, \
        f'edit must redirect, got {response.status_code}'
    assert not _danger_messages(fl), \
        f'edit flashed an error: {_flash_text(fl)}'
    assert any('updated' in m.lower() for _, m in fl), \
        f'missing success flash: {_flash_text(fl)}'

    # 5) Verify the edited sale end to end.
    sale, items, allocs, entries = _sale_rows(app, sale_id)
    assert len(items) == 2, f'edit must keep 2 lines, got {len(items)}'
    booked_line = [i for i in items if i.product_name == BOOKED_MAT]
    due_line = [i for i in items if i.product_name == DUE_MAT]
    assert len(booked_line) == 1 and float(booked_line[0].qty or 0) == 25.0, \
        f'booking line must be 25 after edit, got ' \
        f'{booked_line[0].qty if booked_line else None}'
    assert float(booked_line[0].price_at_time or 0) == 0, \
        'booking line must stay rate 0 after edit'
    assert len(due_line) == 1 and float(due_line[0].qty or 0) == 300.0 \
        and float(due_line[0].price_at_time or 0) == 15.0, \
        f'due line must be 300 @ 15 after edit, got ' \
        f'{due_line[0].qty if due_line else None} @ ' \
        f'{due_line[0].price_at_time if due_line else None}'
    assert abs(float(sale.amount or 0) - 4500.0) < 0.01, \
        f'amount recomputed after edit, got {sale.amount}'
    assert abs(float(sale.paid_amount or 0) - 1500.0) < 0.01, \
        f'paid amount after edit, got {sale.paid_amount}'
    assert len(allocs) == 1 and abs(float(allocs[0].qty or 0) - 25.0) < 0.01, \
        'booking allocation must survive the edit at the new qty 25, got ' \
        f'{[(a.booking_item_id, a.qty) for a in allocs]}'
    out_entries = [e for e in entries if e.type == 'OUT']
    assert len(out_entries) == 2, \
        'edit must rewrite both entries with no stale rows, got ' \
        f'{len(out_entries)}'
    booked_entry = [e for e in out_entries if e.material == BOOKED_MAT]
    due_entry = [e for e in out_entries if e.material == DUE_MAT]
    assert len(booked_entry) == 1 \
        and float(booked_entry[0].qty or 0) == 25.0, \
        f'booked entry must be qty 25, got ' \
        f'{booked_entry[0].qty if booked_entry else None}'
    assert len(due_entry) == 1 and float(due_entry[0].qty or 0) == 300.0, \
        f'due entry must be qty 300, got ' \
        f'{due_entry[0].qty if due_entry else None}'
    with app.app_context():
        bricks_after = float(db.session.get(
            Material, seed['bricks_id']).total or 0)
        cement_after = float(db.session.get(
            Material, seed['cement_id']).total or 0)
    assert abs(bricks_after - (seed['bricks_total'] - 300.0)) < 0.01, \
        f'due stock after edit must be 5000-300=4700, got {bricks_after}'
    assert abs(cement_after - (seed['cement_total'] - 25.0)) < 0.01, \
        f'booked stock after edit must be 500-25=475, got {cement_after}'

    # 6) The sale page still renders after the edit.
    page = web.get('/direct_sales')
    assert page.status_code == 200, 'sale page must render after the edit'
