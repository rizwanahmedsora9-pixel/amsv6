"""All Entries Register: unified source / party / posting / projection view."""
import csv
import io
from contextlib import contextmanager
from datetime import date, datetime

from flask import template_rendered
import pytest

from app import create_app
from models import (
    Account,
    AccountTransaction,
    AccountingAuditLog,
    AuditLog,
    Client,
    DeliveryPerson,
    DeliveryPersonPayment,
    DirectSale,
    FBMRental,
    FBMClient,
    FBMRentalItem,
    GRN,
    LoanMovement,
    LoanParty,
    Payment,
    PendingBill,
    Supplier,
    SupplierPayment,
    db,
)


@pytest.fixture
def register_desk(tmp_path, monkeypatch):
    monkeypatch.setenv('APP_DB_PATH', str(tmp_path / 'register-test.db'))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health_snapshot.json'))
    monkeypatch.setenv('SECRET_KEY', 'isolated-register-test')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'RegisterAdmin')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'register-test-password')
    app = create_app({'TESTING': True, 'INSTANCE_PATH': tmp_path / 'instance',
                      'ENABLE_BACKGROUND_WORKERS': False,
                      'DAILY_BACKUP_SCHEDULER': False,
                      'SESSION_COOKIE_SECURE': False})
    assert not app.config.get('AMS_BOOTSTRAP_ERROR')
    web = app.test_client()
    assert web.post('/login', data={
        'username': 'RegisterAdmin', 'password': 'register-test-password',
    }).status_code == 302
    return app, web


@contextmanager
def _views(app):
    views = {}

    def rendered(sender, template, context, **extra):
        views[template.name] = context

    with template_rendered.connected_to(rendered, app):
        yield views


def _accounts():
    cash = Account(name='Register Cash', type='cash', account_type='company',
                   category='cash', balance=0)
    bank = Account(name='Register Bank', type='bank', account_type='company',
                   category='bank', balance=0)
    counter = Account(name='Recon Counter', type='recon_counter',
                      account_type='recon_counter', category='recon', balance=0)
    db.session.add_all([cash, bank, counter])
    db.session.flush()
    return cash, bank, counter


def _client_and_supplier():
    client = Client(code='REG-C1', name='Register Client', category='General')
    supplier = Supplier(name='Register Supplier')
    db.session.add_all([client, supplier])
    db.session.flush()
    return client, supplier


def test_register_separates_sources_parties_postings_and_projections(register_desk):
    app, web = register_desk
    with app.app_context():
        cash, bank, _counter = _accounts()
        client, supplier = _client_and_supplier()

        receipt = Payment(
            client_id=client.id, client_name=client.name, amount=1000, discount=50,
            discount_reason='goodwill', method='Cash', payment_type='Receipt',
            payment_account_id=cash.id, manual_bill_no='REG-R-1',
            date_posted=datetime(2026, 1, 5, 10, 0),
        )
        db.session.add(receipt)
        db.session.flush()
        from app.services.accounting import _sync_payment_accounting
        _sync_payment_accounting(receipt)

        sale = DirectSale(
            client_name=client.name, client_code=client.code, amount=2000,
            paid_amount=1500, discount=100, payment_method='Cash',
            payment_account_id=cash.id, manual_bill_no='REG-S-1',
            date_posted=datetime(2026, 1, 6, 10, 0),
        )
        db.session.add(sale)
        db.session.flush()
        from app.services.accounting import _sync_direct_sale_accounting
        _sync_direct_sale_accounting(sale)

        sp = SupplierPayment(
            supplier_id=supplier.id, amount=300, method='Cash',
            payment_account_id=cash.id, source_type='SupplierPayment',
            manual_bill_no='REG-SP-1', date_posted=datetime(2026, 1, 7, 10, 0),
        )
        db.session.add(sp)
        db.session.flush()
        sp.source_id = sp.id
        from app.services.accounting import _sync_supplier_payment_accounting
        _sync_supplier_payment_accounting(sp)

        db.session.add(PendingBill(
            client_name=client.name, bill_no='REG-PB-1', amount=500,
            source_table='direct_sale', source_id=sale.id,
        ))
        # Internal cash -> bank transfer is neutral at business level.
        transfer = AccountTransaction(
            from_account_id=cash.id, to_account_id=bank.id,
            amount=250, amount_minor=25000, transaction_type='Transfer',
            source_type='Account', source_id=cash.id,
            date_posted=datetime(2026, 1, 8, 10, 0),
        )
        db.session.add(transfer)
        db.session.commit()

        from app.services.entries_register import (
            ROLE_ACCOUNT, ROLE_PARTY, ROLE_PROJECTION, ROLE_SOURCE,
            build_register, collect_entries,
        )
        rows = collect_entries()
        by_key = {r.key: r for r in rows}
        assert f'payment:{receipt.id}' in by_key
        assert by_key[f'payment:{receipt.id}'].role == ROLE_PARTY
        assert by_key[f'direct_sale:{sale.id}'].role == ROLE_SOURCE
        assert by_key[f'account_tx:{transfer.id}'].direction == 'transfer'
        assert by_key[f'account_tx:{transfer.id}'].money_in == 0
        assert by_key[f'account_tx:{transfer.id}'].money_out == 0
        assert any(r.role == ROLE_ACCOUNT for r in rows)
        assert any(r.role == ROLE_PROJECTION for r in rows)
        # One source + one party + one posting for the client receipt.
        assert len([r for r in rows if r.linked_tx_id == receipt.id and r.role != ROLE_ACCOUNT]) >= 1

        result = build_register()
        totals = result['totals']
        assert totals['money_in'] == 2500.0
        assert totals['money_out'] == 300.0
        assert totals['net'] == 2200.0
        assert totals['exceptions'] == 0


def test_register_exposes_unposted_orphans_and_voided_rows(register_desk):
    app, _web = register_desk
    with app.app_context():
        cash, _bank, _counter = _accounts()
        client, _supplier = _client_and_supplier()
        orphan = Payment(
            client_id=client.id, client_name=client.name, amount=750,
            method='Cash', payment_type='Receipt', manual_bill_no='REG-ORPHAN',
            date_posted=datetime(2026, 2, 1, 9, 0),
        )
        orphan_tx = AccountTransaction(
            to_account_id=cash.id, amount=500, amount_minor=50000,
            transaction_type='Receipt', source_type='Payment', source_id=987654,
            date_posted=datetime(2026, 2, 2, 9, 0),
        )
        db.session.add_all([orphan, orphan_tx])
        db.session.commit()

        from app.services.entries_register import (
            STATUS_ORPHAN, STATUS_UNPOSTED, build_register,
        )
        rows = {r.key: r for r in build_register()['all_rows']}
        assert rows[f'payment:{orphan.id}'].status == STATUS_UNPOSTED
        assert rows[f'account_tx:{orphan_tx.id}'].status == STATUS_ORPHAN
        assert 'orphan_source' in rows[f'account_tx:{orphan_tx.id}'].flags
        assert build_register()['totals']['unposted_in'] == 750.0

        result = build_register(include_voided=True)
        orphan.is_void = True
        db.session.commit()
        with_void = build_register(include_voided=True)
        assert with_void['totals']['money_in'] == 500.0
        without_void = build_register(include_voided=False)
        assert all(r.key != f'payment:{orphan.id}' for r in without_void['all_rows'])


def test_register_preserves_deleted_account_names_and_tombstones(register_desk):
    app, _web = register_desk
    with app.app_context():
        cash, _bank, _counter = _accounts()
        client, _supplier = _client_and_supplier()
        snapshot_account = Account(
            name='Original Account Name', type='bank', account_type='company',
            category='bank', balance=0,
        )
        db.session.add(snapshot_account)
        db.session.flush()
        payment = Payment(
            client_id=client.id, client_name=client.name, amount=400,
            method='Bank', account_name='Deleted Bank Snapshot',
            payment_type='Receipt', payment_account_id=snapshot_account.id,
            date_posted=datetime(2026, 3, 1, 9, 0),
        )
        db.session.add(payment)
        tomb = AuditLog(
            username='RegisterAdmin', action='payment.hard_delete',
            details='{"amount": 125.5, "bill": "OLD-1"}',
        )
        db.session.add(tomb)
        db.session.add(AccountingAuditLog(
            module='accounts', action='HardDelete', entity_type='SupplierPayment',
            entity_id=555, username='RegisterAdmin', amount_before_minor=12345,
            before_json='{"amount": 123.45}', after_json='{}',
        ))
        db.session.commit()

        from app.services.entries_register import build_register
        rows = {r.key: r for r in build_register()['all_rows']}
        assert rows[f'payment:{payment.id}'].account_name == 'Original Account Name'
        tomb_rows = [r for r in rows.values() if r.status == 'deleted']
        assert len(tomb_rows) == 2
        amounts = sorted(r.amount for r in tomb_rows)
        assert amounts == [123.45, 125.5]
        assert all(r.status == 'deleted' for r in tomb_rows)


def test_register_grn_auto_payment_and_unrepresented_legacy_paid(register_desk):
    app, _web = register_desk
    with app.app_context():
        cash, _bank, _counter = _accounts()
        _client, supplier = _client_and_supplier()
        grn = GRN(
            supplier_id=supplier.id, supplier=supplier.name,
            manual_bill_no='REG-GRN-1', auto_bill_no='REG-GRN-1',
            paid_amount=500, payment_account_id=cash.id,
            date_posted=datetime(2026, 4, 1, 10, 0),
            costing_mode='LEGACY', supplier_material_amount=2000,
        )
        db.session.add(grn)
        db.session.flush()
        from app.services.grn_svc import _sync_grn_auto_supplier_payment
        _sync_grn_auto_supplier_payment(grn)
        db.session.commit()

        from app.services.entries_register import build_register
        rows = build_register()['all_rows']
        grn_row = next(r for r in rows if r.key == f'grn:{grn.id}')
        auto_sp = next(r for r in rows if r.entry_type == 'SupplierPayment')
        assert auto_sp.linked_source_type == 'GRN'
        assert auto_sp.linked_source_id == grn.id
        # Auto-GRN row is the actual payment; no extra legacy paid row.
        assert not any(r.entry_type == 'Legacy GRN Payment' for r in rows)
        assert grn_row.amount == 2000.0


def test_register_html_csv_filters_and_pagination(register_desk):
    app, web = register_desk
    with app.app_context():
        _accounts()
        client, _supplier = _client_and_supplier()
        for i in range(3):
            db.session.add(Payment(
                client_id=client.id, client_name=client.name, amount=100 + i,
                method='Cash', payment_type='Receipt',
                manual_bill_no=f'REG-BULK-{i}', date_posted=datetime(2026, 5, i + 1, 9, 0),
            ))
        db.session.commit()

    with _views(app) as views:
        response = web.get('/accounts/register?from=2026-05-01&to=2026-05-02&per_page=1&page=2&q=REG-BULK')
        assert response.status_code == 200
        ctx = views['accounts/register.html']
        assert ctx['result']['total'] == 2
        assert ctx['result']['page'] == 1
        assert len(ctx['rows']) == 2
        assert ctx['result']['totals']['unposted_in'] == 201.0
        assert ctx['export_url'].startswith('/accounts/register/export.csv?')
        assert '&page=' not in ctx['export_url'] and not ctx['export_url'].endswith('?page=2')
        assert 'from=2026-05-01' in ctx['export_url']

    response = web.get('/accounts/register/export.csv?from=2026-05-01&to=2026-05-02&q=REG-BULK')
    assert response.status_code == 200
    assert response.headers['Content-Type'].startswith('text/csv')
    text = response.data.decode('utf-8-sig')
    rows = list(csv.DictReader(io.StringIO(text)))
    assert len([r for r in rows if r['Reference'].endswith(('REG-BULK-0', 'REG-BULK-1'))]) == 2

    with _views(app) as views:
        web.get('/accounts/register?type=unposted')
        assert all(r.status == 'unposted' for r in views['accounts/register.html']['rows'])
        web.get('/accounts/register?role=account_posting')
        assert all(r.role == 'account_posting' for r in views['accounts/register.html']['rows'])

def test_register_links_auto_recon_and_cash_flow_projections(register_desk):
    app, _web = register_desk
    with app.app_context():
        cash, bank, _counter = _accounts()
        auto_recon = AccountTransaction(
            to_account_id=cash.id, amount=75, amount_minor=7500,
            transaction_type='Receipt', note='[RECON:ACCOUNT:%s] balance bridge' % cash.id,
            date_posted=datetime(2026, 6, 1, 8, 0),
        )
        db.session.add(auto_recon)
        from models import CashFlowEntry
        cf = CashFlowEntry(
            direction='in', amount=50, amount_minor=5000, account_id=cash.id,
            description='Manual CF', source_type='ACCOUNT_RECEIPT',
            date_posted=datetime(2026, 6, 2, 8, 0),
        )
        db.session.add(cf)
        db.session.flush()
        cf_tx = AccountTransaction(
            to_account_id=cash.id, amount=50, amount_minor=5000,
            transaction_type='Receipt', source_type='CashFlowEntry', source_id=cf.id,
            note='[SRC:CashFlow:%s]' % cf.id, date_posted=datetime(2026, 6, 2, 8, 0),
        )
        db.session.add(cf_tx)
        db.session.flush()
        cf.account_tx_id = cf_tx.id
        db.session.commit()

        from app.services.entries_register import build_register
        rows = {r.key: r for r in build_register()['all_rows']}
        recon_row = rows[f'account_tx:{auto_recon.id}']
        assert recon_row.linked_source_type == 'Account'
        assert recon_row.linked_source_id == cash.id
        assert 'orphan_source' not in recon_row.flags
        cf_row = rows[f'cash_flow_entry:{cf.id}']
        assert cf_row.linked_tx_id == cf_tx.id
        assert cf_row.role == 'projection'
        assert cf_row.money_in == 0 and cf_row.money_out == 0


def test_register_projection_links_and_recon_counter_money(register_desk):
    app, _web = register_desk
    with app.app_context():
        cash, bank, counter = _accounts()
        client, _supplier = _client_and_supplier()
        from models import (
            CashDayDifference, CashFlowEntry, LoanMovement, LoanParty,
            DeliveryPerson,
        )
        party = LoanParty(name='Register Lender')
        driver = DeliveryPerson(name='Register Driver')
        db.session.add_all([party, driver])
        db.session.flush()

        loan = LoanMovement(
            loan_party_id=party.id, movement_type='received', amount_minor=10000,
            cash_account_id=bank.id, date_posted=datetime(2026, 7, 1, 9, 0),
        )
        db.session.add(loan)
        db.session.flush()
        loan_tx = AccountTransaction(
            to_account_id=bank.id, amount=100, amount_minor=10000,
            transaction_type='Receipt', source_type='LoanPrincipal', source_id=loan.id,
            date_posted=datetime(2026, 7, 1, 9, 0),
        )
        db.session.add(loan_tx)
        db.session.flush()
        loan.account_tx_id = loan_tx.id

        driver_payment = DeliveryPersonPayment(
            delivery_person_id=driver.id, amount_paid=20, waive_off_amount=2,
            method='Cash', payment_account_id=cash.id,
            date_posted=datetime(2026, 7, 2, 9, 0),
        )
        db.session.add(driver_payment)
        db.session.flush()
        from app.services.accounting import _sync_delivery_person_payment_accounting
        _sync_delivery_person_payment_accounting(driver_payment)

        cf = CashFlowEntry(
            direction='out', amount=30, amount_minor=3000, account_id=cash.id,
            description='Misc expense', source_type='ACCOUNT_EXPENSE',
            date_posted=datetime(2026, 7, 3, 9, 0),
        )
        db.session.add(cf)
        db.session.flush()
        cf_tx = AccountTransaction(
            from_account_id=cash.id, amount=30, amount_minor=3000,
            transaction_type='Expense', source_type='CashFlowEntry', source_id=cf.id,
            note='[SRC:CashFlow:%s]' % cf.id, date_posted=datetime(2026, 7, 3, 9, 0),
        )
        db.session.add(cf_tx)
        db.session.flush()
        cf.account_tx_id = cf_tx.id

        diff = CashDayDifference(
            position_date=date(2026, 7, 4), account_id=cash.id,
            account_name=cash.name, kind='less', expected=100, counted=90,
            difference=-10, status='open', posted_status='posted',
        )
        db.session.add(diff)
        db.session.flush()
        from app.services.recon_counter import post_difference
        ok, _message = post_difference(diff)
        assert ok
        db.session.commit()

        from app.services.entries_register import build_register
        result = build_register()
        rows = {r.key: r for r in result['all_rows']}
        assert rows[f'loan_movement:{loan.id}'].linked_tx_id == loan_tx.id
        assert rows[f'loan_movement:{loan.id}'].money_in == 0
        assert rows[f'account_tx:{loan_tx.id}'].money_in == 100

        assert rows[f'driver_payment:{driver_payment.id}'].money_out == 20
        loss_rows = [
            r for r in result['all_rows']
            if r.role == 'account_posting' and r.linked_source_id == driver_payment.id
            and 'event_loss' in r.flags
        ]
        assert len(loss_rows) == 1
        assert loss_rows[0].money_out == 0

        assert rows[f'cash_flow_entry:{cf.id}'].linked_tx_id == cf_tx.id
        assert rows[f'cash_flow_entry:{cf.id}'].money_out == 0
        assert rows[f'cash_flow_entry:{cf.id}'].role == 'projection'

        diff_rows = [
            r for r in result['all_rows']
            if r.role == 'account_posting' and r.linked_source_type == 'CashDayDifference'
        ]
        assert len(diff_rows) == 2
        assert sum(r.money_out for r in diff_rows) == 10
        assert sum(r.money_in for r in diff_rows) == 0
        assert all('counter_posting' in r.flags for r in diff_rows)
        # The counter account is non-money, so this is a genuine cash shortage
        # in business money terms and must not be treated as a cash transfer.
        out_row = next(r for r in diff_rows if r.money_out == 10)
        assert out_row.direction == 'out'
        assert out_row.account_name == cash.name
        assert out_row.account_to_name == ''
        counter_leg = next(r for r in diff_rows if r.account_id != cash.id)
        assert 'counter' in counter_leg.account_name.lower()
        assert counter_leg.direction == 'none'


def test_sidebar_exposes_register_to_accounts_users(register_desk):
    app, _web = register_desk
    with app.app_context():
        from app.services.sidebar_nav import LINK_BY_KEY, build_nav
        from flask_login import login_user
        from models import User
        link = LINK_BY_KEY['entries_register']
        assert link.endpoint == 'accounts.all_entries_register'
        admin = User.query.filter_by(username='RegisterAdmin').first()
        with app.test_request_context('/accounts/register'):
            login_user(admin)
            nav = build_nav(admin)
        labels = [item['label'] for group in nav['categories'] for item in group['items']]
        assert 'All Entries Register' in labels


def test_register_screen_and_export_are_chronological(register_desk):
    from app.services.entries_register import build_register, build_register_export
    app, _web = register_desk
    with app.app_context():
        client = Client(code='ORDER-REGISTER', name='Order Register', category='General')
        db.session.add(client)
        db.session.add_all([
            Payment(client_name=client.name, amount=5, date_posted=datetime(2026, 2, 3), is_void=False),
            Payment(client_name=client.name, amount=4, date_posted=datetime(2026, 1, 3), is_void=False),
        ])
        db.session.commit()
        result = build_register(per_page=200)
        export = build_register_export()
        for rows in (result['rows'], export):
            dates = [r.sort_date for r in rows]
            assert len(dates) >= 2
            assert dates == sorted(dates)
