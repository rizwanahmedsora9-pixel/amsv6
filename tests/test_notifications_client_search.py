"""Notifications → Search field is a searchable, list-style client combobox.

The owner asked (2026-12-11) that the free-text ``Search`` box on
``/notifications`` suggest clients as you type, "same like already working in
the app" (Tracking / Client Ledger use the shared combobox in ``layout.html``).

Pins down:

* the search input carries the shared combobox contract
  (``data-combo-list`` / ``data-combo-display`` + ``role="combobox"``), so the
  global focus/type/arrow/enter/click handlers in ``layout.html`` work on it;
* every active client is rendered as a suggestion with its **code** and
  **name**, matching the Tracking page's markup;
* the input keeps its ``name="q"`` inside the GET filter form, so picking a
  suggestion filters the queue through the same server-side search
  (client name / code / bill no / reason) — and typing a free term (bill or
  reason) still works untouched;
* the dropdown is not clipped: it uses the app-wide fixed-position
  ``.combobox-list`` style rather than a local absolute list.

A jsdom run (when node + jsdom are installed) drives the real rendered page
and proves typing narrows the list and clicking a row fills the box.
"""
import re
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from models import Client, PendingBill, User, db

PAGE = '/notifications'


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setenv('APP_DB_PATH', str(tmp_path / 'notif.db'))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health.json'))
    monkeypatch.setenv('SECRET_KEY', 'notif-search-tests')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'NotifAdmin')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'notif-admin-pass-1')
    app = create_app({'TESTING': True, 'INSTANCE_PATH': tmp_path / 'instance',
                      'ENABLE_BACKGROUND_WORKERS': False, 'DAILY_BACKUP_SCHEDULER': False,
                      'SESSION_COOKIE_SECURE': False})
    assert not app.config.get('AMS_BOOTSTRAP_ERROR')
    with app.app_context():
        db.session.add(User(username='NotifClerk',
                            password_hash=generate_password_hash('clerk-pass-1'),
                            role='user', status='active'))
        for code, name in (('C-101', 'Ali Traders'),
                           ('C-102', 'Ahmed Construction'),
                           ('C-103', 'Bilal Builders')):
            db.session.add(Client(code=code, name=name, is_active=True))
            db.session.add(PendingBill(client_code=code, client_name=name,
                                       bill_no=f'BILL-{code}', amount=25000,
                                       reason='Credit sale', is_paid=False))
        # A suspended client must not clutter the suggestion list.
        db.session.add(Client(code='C-199', name='Suspended Party', is_active=False))
        db.session.commit()
    admin = app.test_client()
    clerk = app.test_client()
    admin.post('/login', data={'username': 'NotifAdmin', 'password': 'notif-admin-pass-1'})
    clerk.post('/login', data={'username': 'NotifClerk', 'password': 'clerk-pass-1'})
    return app, admin, clerk


def _search_form(html):
    start = html.index('<form method="GET" class="row g-2 align-items-end">')
    end = html.index('</form>', start)
    return html[start:end]


def _combobox_items(html):
    list_start = html.index('id="notifClientCombobox"')
    list_end = html.index('id="notifClientDisplay"', list_start)
    return re.findall(r'<div class="combobox-item".*?</div>', html[list_start:list_end], re.S)


def test_search_box_is_a_list_style_client_combobox(desk):
    app, admin, _clerk = desk
    resp = admin.get(PAGE)
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    form = _search_form(html)

    # Shared-combobox contract on the input (what layout.html's global JS binds).
    assert 'id="notifClientSearch"' in form
    assert 'name="q"' in form                                     # still the GET filter field
    assert 'data-combo-list="notifClientCombobox"' in form
    assert 'data-combo-display="notifClientDisplay"' in form
    assert 'role="combobox"' in form
    assert 'aria-controls="notifClientCombobox"' in form
    assert 'autocomplete="off"' in form
    assert "showCombobox('notifClientSearch', 'notifClientCombobox')" in form
    assert "filterCombobox('notifClientSearch', 'notifClientCombobox', 'notifClientDisplay')" in form
    assert "toggleCombobox('notifClientSearch', 'notifClientCombobox')" in form

    # Rendered list, drawn with the app-wide fixed-position combobox style.
    assert re.search(r'<div id="notifClientCombobox" class="combobox-list[^"]*"', form)
    assert 'id="notifClientDisplay"' in form

    items = _combobox_items(html)
    names = [re.search(r'data-combo-name="([^"]*)"', i).group(1) for i in items]
    codes = [re.search(r'data-combo-code="([^"]*)"', i).group(1) for i in items]
    assert names == ['Ahmed Construction', 'Ali Traders', 'Bilal Builders']
    assert codes == names                                            # typing filters on what is shown
    assert 'Suspended Party' not in names                            # only active clients suggested
    # Each row shows code + name, exactly like the Tracking page.
    assert 'C-101' in items[1] and 'Ali Traders' in items[1]
    for item in items:
        assert 'data-combo-input="notifClientSearch"' in item
        assert 'data-combo-display="notifClientDisplay"' in item
        assert 'role="option"' in item

    # The list is the last element before the hint; nothing is nested in a second form.
    assert form.count('<form') == 1


def test_picking_a_client_filters_the_queue(desk):
    app, admin, _clerk = desk
    # What the combobox writes into the box is the client name -> server search.
    for query, expected in (('Ali Traders', 'Ali Traders'),
                            ('Ahmed Construction', 'Ahmed Construction'),
                            ('C-103', 'Bilal Builders')):
        resp = admin.get(PAGE, query_string={'q': query})
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        queue = html[html.index('Due Follow-up Queue'):html.index('Completed Reminders')]
        assert queue.count('class="fw-bold text-warning text-decoration-none"') == 1, query
        assert expected in queue
        # The typed query survives the round trip into the combobox input.
        assert f'value="{query}"' in html

    # A free-text bill/reason term still works (the field is not client-only).
    html = admin.get(PAGE, query_string={'q': 'BILL-C-102'}).get_data(as_text=True)
    queue = html[html.index('Due Follow-up Queue'):html.index('Completed Reminders')]
    assert 'Ahmed Construction' in queue
    assert 'Ali Traders' not in queue

    # No match -> empty queue, and page still renders (no 500).
    html = admin.get(PAGE, query_string={'q': 'zzz-no-match'}).get_data(as_text=True)
    queue = html[html.index('Due Follow-up Queue'):html.index('Completed Reminders')]
    assert 'Ali Traders' not in queue and 'Ahmed Construction' not in queue


def test_anonymous_is_redirected(desk):
    app, _admin, _clerk = desk
    resp = app.test_client().get(PAGE)
    assert resp.status_code in (302, 401)


def test_combobox_behaviour_in_jsdom(desk, tmp_path):
    """Drive the rendered page: type -> narrow, click -> fill, clear -> all rows."""
    node = shutil.which('node')
    if not node:
        pytest.skip('node is not installed')
    repo = Path(__file__).resolve().parents[1]
    probe = subprocess.run([node, '-e', "require.resolve('jsdom')"],
                           cwd=repo, capture_output=True, text=True,
                           env=os.environ.copy())
    if probe.returncode != 0:
        pytest.skip('jsdom is not installed (npm install jsdom)')

    app, admin, _clerk = desk
    page = tmp_path / 'notifications.html'
    page.write_text(admin.get(PAGE).get_data(as_text=True), encoding='utf-8')
    script = repo / 'tests' / 'js' / 'notifications_client_combobox.js'
    proc = subprocess.run([node, str(script), str(page)], cwd=repo,
                          capture_output=True, text=True, timeout=120,
                          env=os.environ.copy())
    output = (proc.stdout or '') + (proc.stderr or '')
    if 'SKIP:' in output and proc.returncode == 0:
        pytest.skip(output.strip())
    assert proc.returncode == 0, output
    assert 'ALL CHECKS PASSED' in output, output
