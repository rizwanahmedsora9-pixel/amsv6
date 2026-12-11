"""Client Ledger → Material Analysis → Print sheet.

The tab's "Print report" button must open a paper document, not print the
dark-themed ledger page (Bootstrap's ``.table-dark`` cell background made the
printed page black-on-black).  These tests pin the printed sheet: it is a
separate route, it uses the same aggregation as the tab, and it renders the
report that was asked for.
"""
import pytest

from app import create_app
from models import Booking, BookingItem, Client, DirectSale, DirectSaleItem, db


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setenv('APP_DB_PATH', str(tmp_path / 'ma-print.db'))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health_snapshot.json'))
    monkeypatch.setenv('SECRET_KEY', 'isolated-ma-print-test')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'MaPrintAdmin')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'ma-print-only-password')
    app = create_app({'TESTING': True, 'INSTANCE_PATH': tmp_path / 'instance',
                      'ENABLE_BACKGROUND_WORKERS': False, 'DAILY_BACKUP_SCHEDULER': False,
                      'SESSION_COOKIE_SECURE': False})
    assert not app.config.get('AMS_BOOTSTRAP_ERROR')
    web = app.test_client()
    assert web.post('/login', data={'username': 'MaPrintAdmin',
                                    'password': 'ma-print-only-password'}).status_code == 302
    return app, web


def _client_with_billed_lines():
    client = Client(code='MAP', name='Material Print Client', category='General')
    db.session.add(client)
    db.session.flush()

    booking = Booking(client_name=client.name, amount=5000, paid_amount=0,
                      manual_bill_no='MB-MAP-1')
    db.session.add(booking)
    db.session.flush()
    db.session.add(BookingItem(booking_id=booking.id, material_name='Cement',
                               qty=10, price_at_time=500))

    sale = DirectSale(client_code='MAP', client_name=client.name, amount=1200)
    db.session.add(sale)
    db.session.flush()
    db.session.add(DirectSaleItem(sale_id=sale.id, product_name='Sand',
                                  qty=4, price_at_time=300))
    db.session.commit()
    return client.id


def test_print_sheet_is_a_white_document_for_the_requested_report(desk):
    app, web = desk
    with app.app_context():
        client_id = _client_with_billed_lines()

    response = web.get(f'/ledger/{client_id}/material-analysis/print?report=material&auto=0')
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    # It is the printed document, not a redirect to the dark ledger page.
    assert 'ma-print-wrapper' in html
    assert 'MATERIAL-WISE REPORT' in html.upper()
    # Both billed lines reach the sheet, with their values.
    assert 'Cement' in html and 'Sand' in html
    assert '5,000.00' in html      # Cement: 10 x 500
    assert '1,200.00' in html      # Sand: 4 x 300
    assert '6,200.00' in html      # grand total
    # No auto-print trigger when auto=0 (the sheet is inspectable/testable);
    # the screen toolbar button is a plain onclick and stays.
    assert 'window.print(); }, 200)' not in html


def test_print_sheet_offers_the_category_report_and_autoprints_by_default(desk):
    app, web = desk
    with app.app_context():
        client_id = _client_with_billed_lines()

    response = web.get(f'/ledger/{client_id}/material-analysis/print?report=category')
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'CATEGORY-WISE REPORT' in html.upper()
    assert 'window.print(); }, 200)' in html
    # A printable document prints today's numbers, never a cached copy.
    assert 'no-store' in (response.headers.get('Cache-Control') or '').lower()


def test_unknown_report_falls_back_to_category_wise(desk):
    app, web = desk
    with app.app_context():
        client_id = _client_with_billed_lines()

    response = web.get(f'/ledger/{client_id}/material-analysis/print?report=../../etc&auto=0')
    assert response.status_code == 200
    assert 'CATEGORY-WISE REPORT' in response.get_data(as_text=True).upper()


def test_material_analysis_tab_links_its_print_button_to_the_sheet(desk):
    app, web = desk
    with app.app_context():
        client_id = _client_with_billed_lines()

    response = web.get(f'/ledger/{client_id}?tab=analysis')
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    # The button is a link to the print route for both report options...
    assert f'/ledger/{client_id}/material-analysis/print?report=category' in html
    assert f'/ledger/{client_id}/material-analysis/print?report=material' in html
    # ...instead of printing the app shell in place.
    assert "printBtn.addEventListener('click', function () { window.print(); })" not in html
