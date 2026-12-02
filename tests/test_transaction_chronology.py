"""Backdated entries sort by transaction time before sequence, even across pages."""
from datetime import datetime, timedelta

import pytest
from flask import template_rendered
from app import create_app
from models import Booking, Client, DirectSale, Entry, GRN, MaterialReturn, Payment, PendingBill, Supplier, SupplierPayment, db


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setenv('APP_DB_PATH', str(tmp_path / 'order.db'))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health.json'))
    monkeypatch.setenv('SECRET_KEY', 'test')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'OrderAdmin')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'order-test-password')
    app = create_app({'TESTING': True, 'INSTANCE_PATH': tmp_path / 'instance',
                      'ENABLE_BACKGROUND_WORKERS': False, 'DAILY_BACKUP_SCHEDULER': False,
                      'SESSION_COOKIE_SECURE': False})
    web = app.test_client()
    assert web.post('/login', data={'username': 'OrderAdmin', 'password': 'order-test-password'}).status_code == 302
    with app.app_context():
        client = Client(name='Order Client', code='ORDER-1', category='General')
        supplier = Supplier(name='Order Supplier')
        db.session.add_all([client, supplier]); db.session.flush()
        # Insert newest first, so permanent entry sequence conflicts with date.
        for i in range(16, 0, -1):
            dt = datetime(2026, 1, 1) + timedelta(days=i)
            db.session.add_all([
                Booking(client_name=client.name, date_posted=dt, amount=1, is_void=False),
                DirectSale(client_name=client.name, client_code=client.code, category='Cash', date_posted=dt, amount=1, is_void=False),
                GRN(supplier=supplier.name, supplier_id=supplier.id, date_posted=dt, is_void=False),
                MaterialReturn(client_name=client.name, date_posted=dt, is_void=False),
                Payment(client_name=client.name, client_id=client.id, date_posted=dt, amount=1, is_void=False),
                SupplierPayment(supplier_id=supplier.id, date_posted=dt, amount=1, is_void=False),
                PendingBill(client_name=client.name, client_code=client.code, created_at=dt.strftime('%Y-%m-%d %H:%M'), amount=1, is_void=False),
            ])
        db.session.commit()
    return app, web


@pytest.mark.parametrize('path,template,key,date_attr', [
    ('/bookings?per_page=10', 'bookings.html', 'bookings', 'date_posted'),
    ('/direct_sales?per_page=10', 'direct_sales.html', 'sales', 'date_posted'),
    ('/grn?per_page=25', 'grn_wizard.html', 'grns', 'date_posted'),
    ('/material_returns?per_page=10', 'material_returns.html', 'returns', 'date_posted'),
    ('/payments?party=all', 'payments.html', 'payments', 'date_posted'),
    ('/payments?party=all', 'payments.html', 'supplier_payments', 'date_posted'),
    ('/pending_bills', 'pending_bills.html', 'bills', 'created_at'),
])
def test_transaction_lists_order_before_pagination(desk, path, template, key, date_attr):
    app, web = desk
    captured = {}
    def capture(sender, template, context, **kwargs):
        captured[template.name] = context
    with template_rendered.connected_to(capture, app):
        response = web.get(path)
    assert response.status_code == 200
    rows = captured[template][key]
    assert len(rows) >= 10
    dates = [str(getattr(row, date_attr)) for row in rows]
    assert dates == sorted(dates)
    assert dates[0].startswith('2026-01-02')


def test_backdated_sales_paginate_in_chronological_order(desk):
    app, web = desk
    captured = {}
    def capture(sender, template, context, **kwargs):
        if template.name == 'direct_sales.html':
            captured['sales'] = [s.date_posted for s in context['sales']]
    with template_rendered.connected_to(capture, app):
        assert web.get('/direct_sales?per_page=10&page=1').status_code == 200
        first = captured['sales'][:]
        assert web.get('/direct_sales?per_page=10&page=2').status_code == 200
        second = captured['sales'][:]
    assert len(first) == 10 and len(second) == 6
    assert first + second == sorted(first + second)
    assert first[-1] < second[0]


@pytest.mark.parametrize('path,template', [
    ('/accounts/payments/clients', 'accounts/client_payments.html'),
    ('/accounts/payments/suppliers', 'accounts/supplier_payments.html'),
])
def test_account_payment_lists_sort_by_date(desk, path, template):
    app, web = desk
    captured = {}
    def capture(sender, template, context, **kwargs):
        captured[template.name] = context
    with template_rendered.connected_to(capture, app):
        response = web.get(path + '?from=2026-01-01&to=2026-02-28&per_page=10')
    assert response.status_code == 200
    dates = [row.date_posted for row in captured[template]['payments'].items]
    assert len(dates) == 10
    assert dates == sorted(dates)
    assert dates[0] == datetime(2026, 1, 2)


def test_material_and_tracking_lists_sort_by_date(desk):
    app, web = desk
    with app.app_context():
        client = Client.query.filter_by(code='ORDER-1').one()
        client_id = client.id
        for day in (3, 1, 2):
            db.session.add(Entry(client=client.name, client_code=client.code, material='Cement',
                                 date=f'2026-01-0{day}', time='09:00:00', type='OUT', qty=1, is_void=False))
        db.session.commit()
    captured = {}
    def capture(sender, template, context, **kwargs):
        captured[template.name] = context
    with template_rendered.connected_to(capture, app):
        for url, template in [
            (f'/client_ledger/{client_id}', 'ledger.html'),
            ('/tracking?client=Order+Client&type=OUT', 'tracking.html'),
            ('/inventory/daily_transactions?date_from=2026-01-01&date_to=2026-01-03&client=Order+Client', 'daily_transactions.html'),
        ]:
            assert web.get(url).status_code == 200
            dates = [row.date for row in captured[template]['entries'] if getattr(row, 'type', '') == 'OUT']
            assert dates == ['2026-01-01', '2026-01-02', '2026-01-03']
