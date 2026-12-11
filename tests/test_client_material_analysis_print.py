"""Client Ledger → Material Analysis → Print report.

The tab's "Print report" button must open a paper document, not print the
dark-themed ledger page (Bootstrap's ``.table-dark`` cell background made the
printed page black-on-black).

By default that document is the **approved Urdu bill sheet** the shop already
prints for a sale (``?lang=ur``): same letterhead, QR, navy table header, zebra
rows, summary box and signature rule.  ``?lang=en`` keeps the plain English A4
sheet for internal use.  Both read the same aggregation the tab shows, so the
paper and the screen can never disagree.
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


# ---------------------------------------------------------------------------
# The default: the Urdu bill sheet
# ---------------------------------------------------------------------------

def test_print_report_is_the_urdu_bill_sheet_by_default(desk):
    app, web = desk
    with app.app_context():
        client_id = _client_with_billed_lines()

    # format=html pins the browser print page, so the test does not depend on
    # the optional ReportLab/Nastaleeq stack being installed on the runner.
    response = web.get(f'/ledger/{client_id}/material-analysis/print'
                       f'?report=material&auto=0&format=html')
    assert response.status_code == 200
    assert (response.headers.get('Content-Type') or '').startswith('text/html')
    html = response.get_data(as_text=True)

    # The approved Urdu sheet: embedded Nastaleeq face, A5 page, RTL document.
    assert 'JameelNooriNastaleeq.ttf' in html
    assert '<html lang="ur" dir="rtl">' in html
    assert '419.5276pt 595.2756pt' in html
    # Header / panels / table / summary, in the bill's own words.
    assert 'کلائنٹ' in html            # party panel
    assert 'مال / آئٹم' in html        # material column
    assert 'مال کی تفصیلات' in html    # item section title
    assert 'کل بل رقم' in html         # summary total
    assert 'حساب کی بنیاد' in html     # calculation note band
    assert 'مجاز دستخط' in html        # signature rule
    # The billed lines and their money (5,000 cement + 1,200 sand).
    assert 'سیمنٹ' in html
    assert '5,000' in html and '1,200' in html and '6,200' in html
    # It is a printed document, not the dark ledger page.
    assert 'ma-print-wrapper' not in html
    assert 'table-dark' not in html
    # auto=0 keeps the browser print dialog closed.
    assert 'id="auto-print"' not in html


def test_urdu_sheet_offers_the_category_report_and_autoprints(desk):
    app, web = desk
    with app.app_context():
        client_id = _client_with_billed_lines()

    response = web.get(f'/ledger/{client_id}/material-analysis/print'
                       f'?report=category&format=html')
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'اقسام کی تفصیلات' in html
    assert 'کل اقسام' in html
    # The sheet prints today's figures, never a cached copy.
    assert 'no-store' in (response.headers.get('Cache-Control') or '').lower()
    # The print page opens the browser dialog once the Urdu face is ready.
    assert 'id="auto-print"' in html
    assert 'document.fonts.ready' in html


def test_urdu_sheet_paginates_a_long_material_list(desk):
    app, web = desk
    with app.app_context():
        client = Client(code='BIG', name='Big Material Client', category='General')
        db.session.add(client)
        db.session.flush()
        sale = DirectSale(client_code='BIG', client_name=client.name, amount=100)
        db.session.add(sale)
        db.session.flush()
        for index in range(40):
            db.session.add(DirectSaleItem(sale_id=sale.id,
                                          product_name='Material %02d' % index,
                                          qty=1, price_at_time=10))
        db.session.commit()
        client_id = client.id

    response = web.get(f'/ledger/{client_id}/material-analysis/print'
                       f'?report=material&auto=0&format=html')
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    # 40 materials cannot fit on one A5 sheet: a continuation page is drawn
    # (the bill's own multi-page rule), with the "جاری" header.
    assert html.count('class="pg"') >= 2
    assert 'جاری' in html


def test_unknown_report_falls_back_to_category_wise(desk):
    app, web = desk
    with app.app_context():
        client_id = _client_with_billed_lines()

    response = web.get(f'/ledger/{client_id}/material-analysis/print'
                       f'?report=../../etc&format=html')
    assert response.status_code == 200
    assert 'اقسام کی تفصیلات' in response.get_data(as_text=True)


# ---------------------------------------------------------------------------
# The English A4 sheet stays available (?lang=en)
# ---------------------------------------------------------------------------

def test_english_sheet_is_still_a_white_document_for_the_requested_report(desk):
    app, web = desk
    with app.app_context():
        client_id = _client_with_billed_lines()

    response = web.get(f'/ledger/{client_id}/material-analysis/print'
                       f'?report=material&auto=0&lang=en')
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    assert 'ma-print-wrapper' in html
    assert 'MATERIAL-WISE REPORT' in html.upper()
    assert 'Cement' in html and 'Sand' in html
    assert '5,000.00' in html      # Cement: 10 x 500
    assert '1,200.00' in html      # Sand: 4 x 300
    assert '6,200.00' in html      # grand total
    assert 'window.print(); }, 200)' not in html


# ---------------------------------------------------------------------------
# The tab wires its button to the sheet
# ---------------------------------------------------------------------------

def test_material_analysis_tab_links_its_print_button_to_the_sheet(desk):
    app, web = desk
    with app.app_context():
        client_id = _client_with_billed_lines()

    response = web.get(f'/ledger/{client_id}?tab=analysis')
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    # Both report options link to the Urdu sheet...
    assert f'/ledger/{client_id}/material-analysis/print?report=category&amp;lang=ur' in html
    assert f'/ledger/{client_id}/material-analysis/print?report=material&amp;lang=ur' in html
    # ...with the English A4 sheet kept as a secondary link.
    assert f'/ledger/{client_id}/material-analysis/print?report=category&amp;lang=en' in html
    # ...instead of printing the app shell in place.
    assert "printBtn.addEventListener('click', function () { window.print(); })" not in html


# ---------------------------------------------------------------------------
# Layout of the Urdu sheet
# ---------------------------------------------------------------------------

def test_urdu_sheet_runs_stay_inside_the_paper():
    """Every drawn run must sit on the sheet, for both reports.

    The sheet positions text by baseline, so a column that is too narrow (or a
    value that is too long) silently runs off the paper instead of wrapping —
    the browser print then clips it.  This measures every run the way the
    renderer does and fails if any of them leaves the page.
    """
    from datetime import datetime

    from app.services import urdu_material_analysis as ma
    from app.services import urdu_receipt as R

    rows = [{'material': 'Tractor Trolley Rent With Driver Included',
             'category': 'Rental / Services', 'qty': 1234.5,
             'amount': 1234567.89, 'rent': 1234567.89},
            {'material': 'Cement', 'name_ur': 'سیمنٹ', 'category': 'Construction',
             'qty': 10, 'amount': 5000, 'rent': 0}]
    rows += [{'material': 'Material %02d' % index, 'category': 'General',
              'qty': index, 'amount': index * 100, 'rent': 0} for index in range(30)]
    cats = [{'category': 'Rental / Services', 'materials': 1, 'qty': 1,
             'payment': 100, 'rent': 100, 'share': 12.5},
            {'category': 'Construction Material And Hardware Supplies',
             'materials': 32, 'qty': 99, 'payment': 99999, 'rent': 5,
             'share': 87.5}]
    grand = {'qty': 99, 'amount': 99999, 'rent': 500, 'materials': 32,
             'categories': 2, 'lines': 40}
    category_grand = dict(grand, payment=99999)

    for report in ('material', 'category'):
        document = ma.build_document(
            client_name='A Very Long Client Name Trading Company (Pvt) Ltd',
            client_code='CL-1001', client_phone='0300-1234567',
            client_category='Contractor', report=report,
            material_rows=rows, category_rows=cats,
            material_grand=grand, category_grand=category_grand,
            generated_at=datetime(2026, 12, 11, 15, 30),
        )
        pages = R.layout_document(document)
        assert pages, 'the sheet must have at least one page'
        for page in pages:
            for op in page.ops:
                if op['op'] != 'text':
                    continue
                if op['urdu']:
                    width = R._urdu_width(op['text'], op['size'])
                else:
                    width = R._latin_width(op['text'], op['font'], op['size'])
                if op['align'] == 'right':
                    left = op['x'] - width
                elif op['align'] == 'center':
                    left = op['x'] - width / 2.0
                else:
                    left = op['x']
                assert left >= 8.0 and left + width <= page.w - 8.0, (
                    f'{report}: run {op["text"]!r} leaves the paper '
                    f'({left:.1f}..{left + width:.1f} of {page.w:.1f})')


def test_urdu_sheet_paginates_long_reports_and_repeats_the_header():
    from datetime import datetime

    from app.services import urdu_material_analysis as ma
    from app.services import urdu_receipt as R

    rows = [{'material': 'Material %02d' % index, 'category': 'General',
             'qty': 1, 'amount': 10, 'rent': 0} for index in range(45)]
    grand = {'qty': 45, 'amount': 450, 'rent': 0, 'materials': 45,
             'categories': 1, 'lines': 45}
    document = ma.build_document(client_name='Long List Client', client_code='LL',
                                 report='material', material_rows=rows,
                                 category_rows=[], material_grand=grand,
                                 category_grand=dict(grand, payment=450),
                                 generated_at=datetime(2026, 12, 11, 15, 30))
    pages = R.layout_document(document)
    assert len(pages) >= 2
    # The bill's continuation header carries the "جاری" mark on later pages.
    second_page_text = [op['text'] for op in pages[1].ops if op['op'] == 'text']
    assert 'جاری' in second_page_text
    # ...and every row is on exactly one page (nothing is dropped): the sheet
    # numbers them 1..45, once each, in the index column.
    index_column = next(c for c in ma.material_columns() if c['key'] == 'index')
    drawn = [op['text'] for page in pages for op in page.ops
             if op['op'] == 'text' and op['text'].isdigit()
             and op['x'] >= index_column['x0'] - 1]
    assert drawn == [str(number) for number in range(1, 46)]
