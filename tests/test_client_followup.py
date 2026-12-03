"""Client Follow Up — strictly private board (owner rules 2026-12-03).

Pins down:

* ONLY the allowlisted user "Adnan Ahmed" (case + ``ahmed``/``ahmad``
  spelling tolerant) ever sees or uses the feature — page, sidebar, sidebar
  settings metadata and EVERY API return 403 / stay hidden for everyone
  else;
* the sidebar option sits directly below Payment Promises (default and
  customised layouts);
* notes carry a follow-up time: snooze reschedules, mark done moves the
  note to the Completed card, and an overdue note raises the alarm until
  snoozed or done;
* full isolation: a full note lifecycle never touches any non
  ``client_followup_*`` table.
"""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from app.services.followup_access import is_followup_user
from app.services.sidebar_nav import effective_layout, layout_payload, save_layout
from models import ClientFollowupEvent, ClientFollowupNote, User, db, pk_model_now


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setenv('APP_DB_PATH', str(tmp_path / 'followup.db'))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health.json'))
    monkeypatch.setenv('SECRET_KEY', 'followup-tests')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'ADNAN AHMED')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'adnan-pass-1')
    app = create_app({'TESTING': True, 'INSTANCE_PATH': tmp_path / 'instance',
                      'ENABLE_BACKGROUND_WORKERS': False, 'DAILY_BACKUP_SCHEDULER': False,
                      'SESSION_COOKIE_SECURE': False})
    assert not app.config.get('AMS_BOOTSTRAP_ERROR')
    with app.app_context():
        db.session.add(User(username='OtherClerk',
                            password_hash=generate_password_hash('clerk-pass-1'),
                            role='user', status='active'))
        db.session.add(User(username='OtherAdmin',
                            password_hash=generate_password_hash('admin-pass-2'),
                            role='admin', status='active'))
        db.session.commit()
    adnan = app.test_client()
    clerk = app.test_client()
    other_admin = app.test_client()
    assert adnan.post('/login', data={'username': 'ADNAN AHMED',
                                      'password': 'adnan-pass-1'}).status_code == 302
    assert clerk.post('/login', data={'username': 'OtherClerk',
                                      'password': 'clerk-pass-1'}).status_code == 302
    assert other_admin.post('/login', data={'username': 'OtherAdmin',
                                            'password': 'admin-pass-2'}).status_code == 302
    return app, adnan, clerk, other_admin


def _user(name, auth=True):
    return SimpleNamespace(username=name, is_authenticated=auth)


def payload(**kw):
    data = {'client_name': 'Bilal Traders',
            'subject': 'Quoted 500 bags cement for Friday',
            'details': 'Wants rate confirmation before coming back',
            'follow_up_at': (pk_model_now() + timedelta(hours=2)).isoformat()}
    data.update(kw)
    return data


# ---------------------------------------------------------------------------
# The gate — only Adnan Ahmed, tolerant of case / spelling
# ---------------------------------------------------------------------------
def test_gate_matches_only_adnan_ahmed():
    for name in ('ADNAN AHMED', 'adnan ahmed', 'Adnan Ahmad', 'ADNAN AHMAD',
                 '  adnan   AHMED  ', 'adnan.ahmed', 'Adnan-Ahmed'):
        assert is_followup_user(_user(name)), name
    for name in ('adnan ali', 'ahmed adnan', 'adnan', 'ahmed',
                 'rizwan ahmed', 'adnan ahmed khan', 'Ahmed', 'admin', ''):
        assert not is_followup_user(_user(name)), name
    assert not is_followup_user(_user('ADNAN AHMED', auth=False))
    assert not is_followup_user(None)


# ---------------------------------------------------------------------------
# Access — page, sidebar, sidebar settings and every API
# ---------------------------------------------------------------------------
def test_only_adnan_sees_page_sidebar_and_api(desk):
    app, adnan, clerk, other_admin = desk

    # The allowlisted user gets the board and the link.
    page = adnan.get('/client-follow-up')
    assert page.status_code == 200
    assert 'Client Follow Up' in page.data.decode()
    home = adnan.get('/').data.decode()
    assert 'Client Follow Up' in home
    assert 'Client Follow Up' in adnan.get('/settings/sidebar').data.decode()

    # Nobody else — not a plain user, not even ANOTHER admin.
    for stranger in (clerk, other_admin):
        assert stranger.get('/client-follow-up').status_code == 403
        assert 'Client Follow Up' not in stranger.get('/').data.decode()
        assert 'Client Follow Up' not in stranger.get('/settings/sidebar').data.decode()

    denied_json = ('/client-follow-up/api/board',
                   '/client-follow-up/api/alarm_state',
                   '/client-follow-up/api/clients/search?q=a')
    for url in denied_json:
        assert clerk.get(url).status_code == 403, url
        assert other_admin.get(url).status_code == 403, url

    body = payload()
    for url in ('/client-follow-up/api/notes',
                '/client-follow-up/api/notes/1/snooze',
                '/client-follow-up/api/notes/1/done',
                '/client-follow-up/api/notes/1/reopen',
                '/client-follow-up/api/notes/1/delete'):
        assert clerk.post(url, json=body).status_code == 403, url
        assert other_admin.post(url, json=body).status_code == 403, url

    # Adnan's API works.
    assert adnan.get('/client-follow-up/api/board').status_code == 200
    created = adnan.post('/client-follow-up/api/notes', json=body)
    assert created.status_code == 201


# ---------------------------------------------------------------------------
# Sidebar placement — directly below Payment Promises, always
# ---------------------------------------------------------------------------
def test_sidebar_placement_below_payment_promises(desk):
    app, *_ = desk
    with app.app_context():
        keys = [i['key'] for i in effective_layout()['items']]
        assert keys.index('client_followup') == keys.index('payment_promises') + 1

        # A customised layout saved before this feature existed (no
        # client_followup row): the option must be re-inserted directly
        # below Payment Promises and must NOT be force-hidden.
        snapshot = layout_payload()
        snapshot['items'] = [i for i in snapshot['items'] if i['key'] != 'client_followup']
        save_layout(snapshot)

        layout = effective_layout()
        keys = [i['key'] for i in layout['items']]
        assert keys.index('client_followup') == keys.index('payment_promises') + 1
        item = next(i for i in layout['items'] if i['key'] == 'client_followup')
        assert not item['hidden']


# ---------------------------------------------------------------------------
# Lifecycle — create, overdue alarm, snooze, done, reopen, delete
# ---------------------------------------------------------------------------
def test_lifecycle_snooze_done_and_full_isolation(desk):
    app, adnan, clerk, _ = desk
    with app.app_context():
        # Snapshot every non-follow-up domain table (audit_log records the
        # app-wide HTTP audit trail and is expected to grow).
        tables = [t for t in db.metadata.sorted_tables
                  if not t.name.startswith('client_followup') and t.name != 'audit_log']
        before = {t.name: db.session.execute(
            db.select(db.func.count()).select_from(t)).scalar() for t in tables}

    created = adnan.post('/client-follow-up/api/notes', json=payload()).get_json()['note']
    assert created['note_no'].startswith('FU-')
    assert created['status'] == 'OPEN'
    note_id = created['id']
    base = f'/client-follow-up/api/notes/{note_id}'

    board = adnan.get('/client-follow-up/api/board').get_json()
    assert board['counts'] == {'pending': 1, 'done': 0, 'overdue': 0, 'total': 1}
    assert board['overdue'] == []
    with app.app_context():
        row = db.session.get(ClientFollowupNote, note_id)
        assert [e.event for e in row.events] == ['CREATED']

    # Push the follow-up time into the past -> blocking alarm.
    with app.app_context():
        row = db.session.get(ClientFollowupNote, note_id)
        row.follow_up_at = pk_model_now() - timedelta(minutes=5)
        db.session.commit()
    alarm = adnan.get('/client-follow-up/api/alarm_state').get_json()
    assert alarm['overdue_count'] == 1
    assert alarm['notes'][0]['note_no'] == created['note_no']
    board = adnan.get('/client-follow-up/api/board').get_json()
    assert board['counts']['overdue'] == 1
    assert board['overdue'][0]['id'] == note_id

    # Snooze must be in the future (a past time would keep the alarm on).
    past = (pk_model_now() - timedelta(minutes=1)).isoformat()
    assert adnan.post(base + '/snooze',
                      json={'follow_up_at': past}).status_code == 400

    # Snooze to the future clears the alarm and bumps the snooze counter.
    future = (pk_model_now() + timedelta(hours=3)).replace(microsecond=0)
    snoozed = adnan.post(base + '/snooze',
                         json={'follow_up_at': future.isoformat()}).get_json()['note']
    assert snoozed['snooze_count'] == 1
    assert snoozed['follow_up_at'] == future.isoformat(timespec='seconds')
    assert adnan.get('/client-follow-up/api/alarm_state').get_json()['overdue_count'] == 0

    # Mark done -> Completed card; the alarm can never come back for it.
    assert adnan.post(base + '/done').status_code == 200
    board = adnan.get('/client-follow-up/api/board').get_json()
    assert board['counts'] == {'pending': 0, 'done': 1, 'overdue': 0, 'total': 1}
    assert adnan.get('/client-follow-up/api/alarm_state').get_json()['overdue_count'] == 0

    # Reopen -> back to Pending.
    assert adnan.post(base + '/reopen').status_code == 200
    board = adnan.get('/client-follow-up/api/board').get_json()
    assert board['counts']['pending'] == 1
    assert board['counts']['done'] == 0

    with app.app_context():
        row = db.session.get(ClientFollowupNote, note_id)
        events = [e.event for e in row.events]
    assert 'SNOOZED' in events and 'DONE' in events and 'REOPENED' in events

    # Delete is permanent (events cascade with the note).
    assert adnan.post(base + '/delete').status_code == 200
    assert adnan.get('/client-follow-up/api/board').get_json()['counts']['total'] == 0

    # Isolation: not a single non-follow-up row changed during the lifecycle.
    with app.app_context():
        after = {t.name: db.session.execute(
            db.select(db.func.count()).select_from(t)).scalar() for t in tables}
    assert after == before


# ---------------------------------------------------------------------------
# Read-only client suggestions — free text for new prospects stays possible
# ---------------------------------------------------------------------------
def test_client_search_is_read_only_and_free_text_allowed(desk):
    app, adnan, clerk, _ = desk
    with app.app_context():
        from models import Client
        db.session.add(Client(name='Zia Cement House', code='C-77'))
        db.session.commit()
    found = adnan.get('/client-follow-up/api/clients/search?q=zia').get_json()['clients']
    assert [c['name'] for c in found] == ['Zia Cement House']

    # A brand-new prospect (not in the master list) is accepted as free text.
    created = adnan.post('/client-follow-up/api/notes',
                         json=payload(client_name='Walk-in Prospect 123')).get_json()
    assert created['note']['client_name'] == 'Walk-in Prospect 123'
    # The master row was only read, never written.
    with app.app_context():
        from models import Client
        assert Client.query.filter_by(name='Zia Cement House').count() == 1
