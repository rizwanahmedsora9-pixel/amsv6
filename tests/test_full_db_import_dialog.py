"""Render the import page and drive its upload dialog in a real DOM.

The Python tests cover the server side of the snapshot import.  The failures
this test guards against are purely client-side and were invisible to them:

* the layout's generic POST handler also submitted the full-DB form, so two
  imports ran at once (one invisible `fetch` plus the real XHR);
* that handler's progress dialog ran a fake 3%/250ms ticker and a 45 second
  watchdog, so it reported 100% and closed itself while the upload — and the
  bytes shown on the page — were still moving.

The check runs in jsdom via node and is skipped when node or jsdom is absent,
so it never breaks a plain `pytest` run.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
HARNESS = REPO / 'tests' / 'js' / 'full_db_import_dialog.js'


def _require_tools():
    node = shutil.which('node')
    if not node:
        pytest.skip('node is not installed')
    probe = subprocess.run([node, '-e', "require.resolve('jsdom')"],
                           cwd=REPO, capture_output=True, text=True)
    if probe.returncode != 0:
        pytest.skip('jsdom is not installed (npm install jsdom)')
    return node


def _render_page(tmp_path, monkeypatch):
    from app import create_app
    from blueprints.import_export import _pages_import_export_page as page

    monkeypatch.setenv('APP_DB_PATH', str(tmp_path / 'current.db'))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health_snapshot.json'))
    monkeypatch.setenv('SECRET_KEY', 'isolated-test-secret')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'RehearsalAdmin')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'Rehearsal-test-only-pass!')
    monkeypatch.setenv('FULL_DB_SYNC_ENABLED', '1')
    monkeypatch.setattr(page, '_validate_pandas_installed', lambda: False)
    app = create_app({'INSTANCE_PATH': tmp_path / 'instance',
                      'ENABLE_BACKGROUND_WORKERS': False,
                      'DAILY_BACKUP_SCHEDULER': False,
                      'SESSION_COOKIE_SECURE': False})
    assert not app.config.get('AMS_BOOTSTRAP_ERROR')
    client = app.test_client()
    assert client.get('/login').status_code == 200
    with client.session_transaction() as sess:
        token = sess['_csrf_token']
    assert client.post('/login', data={
        '_csrf_token': token,
        'username': 'RehearsalAdmin',
        'password': 'Rehearsal-test-only-pass!',
    }).status_code == 302
    response = client.get('/import_export/')
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    out = tmp_path / 'import_page.html'
    out.write_text(html, encoding='utf-8')
    return out, html


def test_import_dialog_uses_measured_progress(tmp_path, monkeypatch):
    page_path, html = _render_page(tmp_path, monkeypatch)

    # The page must not ship the old page-level panel; the dialog owns the UI.
    assert 'fullDbUploadBar' not in html
    assert 'id="taskProgressDetail"' in html

    node = _require_tools()
    result = subprocess.run([node, str(HARNESS), str(page_path)],
                            cwd=REPO, capture_output=True, text=True, timeout=180)
    output = (result.stdout or '') + (result.stderr or '')
    if 'SKIP:' in output and result.returncode == 0:
        pytest.skip(output.strip())
    assert result.returncode == 0, output
    assert '30/30 checks passed' in output, output


def test_status_endpoint_shape(tmp_path, monkeypatch):
    """The dialog's fallback poll relies on this exact payload."""
    from app import create_app
    from blueprints.import_export import _pages_import_export_page as page

    monkeypatch.setenv('APP_DB_PATH', str(tmp_path / 'current.db'))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health_snapshot.json'))
    monkeypatch.setenv('SECRET_KEY', 'isolated-test-secret')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'RehearsalAdmin')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'Rehearsal-test-only-pass!')
    monkeypatch.setenv('FULL_DB_SYNC_ENABLED', '1')
    monkeypatch.setattr(page, '_validate_pandas_installed', lambda: False)
    app = create_app({'INSTANCE_PATH': tmp_path / 'instance',
                      'ENABLE_BACKGROUND_WORKERS': False,
                      'DAILY_BACKUP_SCHEDULER': False,
                      'SESSION_COOKIE_SECURE': False})
    client = app.test_client()
    client.get('/login')
    with client.session_transaction() as sess:
        token = sess['_csrf_token']
    client.post('/login', data={'_csrf_token': token, 'username': 'RehearsalAdmin',
                                'password': 'Rehearsal-test-only-pass!'})
    payload = client.get('/import_export/full_db_import_status').get_json()
    assert payload['ok'] is True
    assert payload['running'] is False
    assert 'latest_report' in payload
    assert json.dumps(payload)  # JSON-serialisable
