"""Edit sheet: the Manual Bill No field must stay editable after first save.

The owner reported (2026-12-12): *"manual book no field seems uneditible
when we try to edit after first save"*.  Root cause: the edit modal locked
the input with ``readOnly`` whenever the sale had been saved without a
manual bill — the "This transaction has a Bill No" checkbox acted as a
gate, not an indicator.  Sales are created with an auto invoice and no
manual bill all the time, so opening Edit showed a dead field exactly when
the server demands a manual bill for credit-style saves (the operator could
read the requirement but could not type the number).

Pins down:

* the rendered edit modal NEVER carries ``readonly``/``disabled`` on the
  manual bill input — for a sale with a bill and for one without;
* the checkbox mirrors the field content (checked iff a bill is present);
* a jsdom run (when node + jsdom are installed) proves the runtime
  behaviour against the page's own inline code: the field accepts typing on
  a bill-less sale, typing ticks the box, unticking clears it, re-typing
  works again (the old lock trapped operators here), and a restored draft
  re-syncs the toggle.

Run:  .venv/bin/python -m pytest tests/test_edit_manual_bill_field.py -q
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from app import create_app
from models import (
    Account,
    Client,
    DeliveryPerson,
    DirectSale,
    Entry,
    GRN,
    GRNItem,
    Material,
    db,
)

CLIENT_CODE = "FBMCL-9003"
CLIENT_NAME = "Manual Bill Client"
MATERIAL = "DG Cement"
BILL_WITH = "BILL-A-1001"


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """Fresh app + database with stock and a registered client."""
    monkeypatch.setenv('APP_DB_PATH', str(tmp_path / 'manual_bill.db'))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health.json'))
    monkeypatch.setenv('SECRET_KEY', 'manual-bill-test')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'ManualBillAdmin')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'manual-bill-test-pw')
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
        mat = Material(name=MATERIAL, code='C-DC', unit='Bags',
                       total=1000.0, unit_price=5.0)
        driver = DeliveryPerson(name='Test Driver', phone='03001234567')
        cash = Account(name='Cash in Hand', type='cash', category='cash',
                       account_type='Main Cash', balance=0.0, is_active=True)
        db.session.add_all([client, mat, driver, cash])
        db.session.flush()
        # Stock backed by GRN + IN entries (totals are rebuilt from entries).
        grn = GRN(supplier='Test Supplier', auto_bill_no='SB-GRN-9003',
                  manual_bill_no='GRN-9003', costing_mode='LANDED',
                  date_posted=now, created_by='ManualBillAdmin')
        db.session.add(grn)
        db.session.flush()
        db.session.add(GRNItem(grn_id=grn.id, mat_name=MATERIAL, qty=1000,
                               price_at_time=3.0))
        db.session.add_all([
            Entry(date=now.strftime('%Y-%m-%d'), time=now.strftime('%H:%M:%S'),
                  type='IN', material=MATERIAL, client='Test Supplier',
                  qty=1000, bill_no='GRN-9003',
                  auto_bill_no='SB-GRN-9003', created_by='ManualBillAdmin'),
        ])
        db.session.commit()
        seeded = {'mat_id': mat.id, 'driver_id': driver.id,
                  'cash_id': cash.id}

    web = app.test_client()
    web.get('/login')
    with web.session_transaction() as sess:
        csrf = sess.get('_csrf_token')
    response = web.post('/login', data={
        'username': 'ManualBillAdmin',
        'password': 'manual-bill-test-pw',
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


def _save_cash_sale(web, seed, *, manual_bill_no, idem_key):
    """One cash sale; with or without a manual bill number."""
    data = {
        'category': 'Cash',
        'client_code': CLIENT_CODE,
        'client_name': CLIENT_NAME,
        'sale_date': datetime.now().strftime('%Y-%m-%d %H:%M'),
        'has_bill': '1',
        'create_invoice': '0',
        'track_as_cash': '1',
        'idempotency_key': idem_key,
        'payment_method': 'Cash',
        'payment_account_id': str(seed['cash_id']),
        'paid_amount': '1000',
        'discount': '0',
        'delivery_rent': '0',
        'note': '',
        'photo_url': '',
        'product_name[]': [MATERIAL],
        'material_id[]': [str(seed['mat_id'])],
        'service_id[]': [''],
        'alternate_material[]': [''],
        'alternate_material_id[]': [''],
        'qty[]': ['200'],
        'unit_rate[]': ['5'],
        'ignore_booking_item[]': ['0'],
        'grn_item_id[]': [''],
        'delivery_person_id[]': [str(seed['driver_id'])],
        'delivery_bags[]': ['200'],
        'delivery_rent_amount[]': ['0'],
        '_csrf_token': _csrf(web),
    }
    if manual_bill_no:
        data['manual_bill_no'] = manual_bill_no
    response = web.post('/add_direct_sale', data=data)
    fl = _flashes(web)
    assert response.status_code == 302, \
        f'create must redirect, got {response.status_code}'
    assert not [m for c, m in fl if c == 'danger'], \
        f'create flashed an error: {fl}'
    return response


def _sale_ids(app):
    with app.app_context():
        sales = DirectSale.query.order_by(DirectSale.id).all()
        with_bill = next(s for s in sales if s.manual_bill_no)
        without_bill = next(s for s in sales if not s.manual_bill_no)
        return with_bill.id, without_bill.id


def _manual_bill_input_tag(html):
    match = re.search(r'<input[^>]*name="manual_bill_no"[^>]*>', html)
    assert match, 'edit modal must render the manual bill input'
    return match.group(0)


def _has_bill_checkbox_tag(html):
    match = re.search(r'<input[^>]*edit-has-bill-checkbox[^>]*>', html)
    assert match, 'edit modal must render the has-bill checkbox'
    return match.group(0)


def test_edit_modal_manual_bill_field_is_never_locked(desk):
    """Markup contract: no readonly/disabled on the field, box mirrors value."""
    app, web, seed = desk
    _save_cash_sale(web, seed, manual_bill_no=BILL_WITH,
                    idem_key='manual-bill-with-001')
    _save_cash_sale(web, seed, manual_bill_no=None,
                    idem_key='manual-bill-without-001')
    with_bill_id, without_bill_id = _sale_ids(app)

    # Sale WITH a manual bill: editable, checkbox ticked.
    html = web.get(f'/direct_sales/{with_bill_id}/edit-modal') \
        .get_data(as_text=True)
    tag = _manual_bill_input_tag(html)
    assert 'readonly' not in tag.lower(), \
        f'manual bill input must not be readonly: {tag}'
    assert 'disabled' not in tag.lower(), \
        f'manual bill input must not be disabled: {tag}'
    assert BILL_WITH in tag, f'existing bill must prefill the field: {tag}'
    box = _has_bill_checkbox_tag(html)
    assert 'checked' in box, \
        f'checkbox must be ticked when a bill exists: {box}'

    # Sale WITHOUT a manual bill: STILL editable (the reported bug), box
    # unticked, and the value must be empty — never the literal "None" this
    # Jinja renders for a null column.
    html = web.get(f'/direct_sales/{without_bill_id}/edit-modal') \
        .get_data(as_text=True)
    tag = _manual_bill_input_tag(html)
    assert 'readonly' not in tag.lower(), \
        f'bill-less sale: manual bill input must not be readonly: {tag}'
    assert 'disabled' not in tag.lower(), \
        f'bill-less sale: manual bill input must not be disabled: {tag}'
    assert 'value="None"' not in tag, \
        f'bill-less sale must render an empty value, not "None": {tag}'
    box = _has_bill_checkbox_tag(html)
    assert 'checked' not in box, \
        f'checkbox must be unticked when no bill exists: {box}'


def test_manual_bill_toggle_behaviour_in_jsdom(desk, tmp_path):
    """Drive the rendered page + modal: type → tick, untick → clear, draft sync."""
    node = shutil.which('node')
    if not node:
        pytest.skip('node is not installed')
    repo = Path(__file__).resolve().parents[1]
    probe = subprocess.run([node, '-e', "require.resolve('jsdom')"],
                           cwd=repo, capture_output=True, text=True,
                           env=os.environ.copy())
    if probe.returncode != 0:
        pytest.skip('jsdom is not installed (npm install jsdom)')

    app, web, seed = desk
    _save_cash_sale(web, seed, manual_bill_no=BILL_WITH,
                    idem_key='manual-bill-jsdom-with')
    _save_cash_sale(web, seed, manual_bill_no=None,
                    idem_key='manual-bill-jsdom-without')
    _with_bill_id, without_bill_id = _sale_ids(app)

    page = tmp_path / 'direct_sales.html'
    page.write_text(web.get('/direct_sales').get_data(as_text=True),
                    encoding='utf-8')
    modal = tmp_path / 'edit_modal.html'
    modal.write_text(
        web.get(f'/direct_sales/{without_bill_id}/edit-modal')
        .get_data(as_text=True),
        encoding='utf-8')
    script = repo / 'tests' / 'js' / 'edit_manual_bill_toggle.js'
    proc = subprocess.run(
        [node, str(script), str(page), str(modal), str(without_bill_id)],
        cwd=repo, capture_output=True, text=True, timeout=120,
        env=os.environ.copy())
    output = (proc.stdout or '') + (proc.stderr or '')
    if 'SKIP:' in output and proc.returncode == 0:
        pytest.skip(output.strip())
    assert proc.returncode == 0, output
    assert 'ALL CHECKS PASSED' in output, output
