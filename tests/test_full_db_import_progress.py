"""Browser-flow guarantees for the full-DB import upload.

Covers the two "file is on the server but the page showed nothing" defects:

* ``include_users=True`` replaces the ``user`` table, so the session used to
  be invalidated and the success flash was lost on the next request.
* The view answers JSON to the XHR uploader (real byte progress), so the
  result must be machine-readable and the status probe must report the
  newest verified report even after the POST response is thrown away.
"""
import json
import shutil
import sqlite3
from pathlib import Path

from full_db_sync.engine import verify_snapshot

REPO = Path(__file__).resolve().parents[1]
LEGACY = (REPO / 'OLD DATABASES WHICH WE NEED TO MIGRATE SAFELY IN NEW SCHEMA'
          / 'AMS_FULL_20261116-044312.amsdb')


def _shifted_snapshot(tmp_path):
    """Copy of the legacy snapshot whose user ids differ from the live DB.

    The default rehearsal snapshot happens to keep ``user.id = 1``, which is
    also the fresh install's admin id, so a stale session accidentally stayed
    valid. Shifting the ids reproduces the real-world case (snapshot taken on
    another machine) where the session's user id no longer exists after
    ``clean_replace``.
    """
    src = tmp_path / 'shifted.amsdb'
    shutil.copy(LEGACY, src)
    con = sqlite3.connect(src)
    con.execute('PRAGMA foreign_keys=OFF')
    con.execute('UPDATE user SET id = id + 100')
    con.execute('UPDATE import_upload SET uploaded_by = uploaded_by + 100 '
                'WHERE uploaded_by IS NOT NULL')
    con.execute('UPDATE import_job SET initiated_by = initiated_by + 100 '
                'WHERE initiated_by IS NOT NULL')
    con.commit()
    con.close()
    return src


def _app(tmp_path, monkeypatch):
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
    config = {'INSTANCE_PATH': tmp_path / 'instance', 'ENABLE_BACKGROUND_WORKERS': False,
              'DAILY_BACKUP_SCHEDULER': False, 'SESSION_COOKIE_SECURE': False}
    app = create_app(config)
    assert not app.config.get('AMS_BOOTSTRAP_ERROR')
    return app


def _csrf(client):
    with client.session_transaction() as sess:
        return sess['_csrf_token']


def _login(app):
    client = app.test_client()
    assert client.get('/login').status_code == 200
    response = client.post('/login', data={
        '_csrf_token': _csrf(client),
        'username': 'RehearsalAdmin',
        'password': 'Rehearsal-test-only-pass!',
    })
    assert response.status_code == 302
    return client


def test_json_upload_keeps_session_and_returns_report(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    snapshot = _shifted_snapshot(tmp_path)
    assert verify_snapshot(snapshot)['ok']
    client = _login(app)
    with client.session_transaction() as sess:
        old_user_id = int(sess.get('_user_id'))

    with snapshot.open('rb') as upload:
        response = client.post(
            '/import_export/full_db_import',
            data={'_csrf_token': _csrf(client), 'mode': 'clean_replace',
                  'file': (upload, snapshot.name)},
            headers={'X-Requested-With': 'fetch', 'Accept': 'application/json'},
        )

    assert response.status_code == 200, response.data[:500]
    payload = response.get_json()
    assert payload and payload['ok'] is True, payload
    assert payload['report_name'].startswith('full_db_import_report_')
    assert payload['inserted'] > 0

    # The import replaced the user table. The session must have been
    # re-bound, otherwise this redirects to /login (302) instead of 200.
    page = client.get('/import_export/')
    assert page.status_code == 200
    assert b'Import succeeded' in page.data
    assert payload['report_name'].encode() in page.data

    # Status probe reports the finished import for the browser fallback.
    status = client.get('/import_export/full_db_import_status'
                        f'?since=1').get_json()
    assert status['ok'] is True
    assert status['running'] is False
    assert status['latest_report']['name'] == payload['report_name']
    assert status['latest_report']['status'] == 'PASS'
    assert status['finished'] is True

    report = json.loads((Path(app.config['IMPORT_REPORTS_DIR'])
                         / payload['report_name']).read_text())
    assert report['verification'] == 'PASS'

    # The session must have been re-bound to an imported admin: the old id
    # belongs to nobody in the new user table.
    with client.session_transaction() as sess:
        new_user_id = int(sess.get('_user_id'))
    assert new_user_id >= 100 and new_user_id != old_user_id
    con = sqlite3.connect(app.config['APP_DB_PATH'])
    row = con.execute('SELECT username, role, status FROM user WHERE id = ?',
                      (new_user_id,)).fetchone()
    con.close()
    assert row is not None, 'session points at a user that does not exist'
    assert row[0] in ('Admin', 'Ihtisham', 'Shujaat')
    assert row[1] in ('admin', 'root') and row[2] == 'active'


def test_status_probe_before_any_import(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    client = _login(app)
    status = client.get('/import_export/full_db_import_status').get_json()
    assert status['ok'] is True
    assert status['running'] is False
    assert status['latest_report'] is None
