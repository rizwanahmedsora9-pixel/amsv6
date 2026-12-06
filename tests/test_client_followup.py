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
import sqlite3
from types import SimpleNamespace

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from app.services.followup_access import is_followup_user
from app.services.sidebar_nav import effective_layout, layout_payload, save_layout
from models import (
    ClientFollowupEvent,
    ClientFollowupNote,
    ClientFollowupTab,
    User,
    db,
    pk_model_now,
)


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

    denied_json = ('/client-follow-up/api/tabs',
                   '/client-follow-up/api/board',
                   '/client-follow-up/api/alarm_state',
                   '/client-follow-up/api/clients/search?q=a')
    for url in denied_json:
        assert clerk.get(url).status_code == 403, url
        assert other_admin.get(url).status_code == 403, url

    body = payload()
    for url in ('/client-follow-up/api/tabs',
                '/client-follow-up/api/tabs/1/update',
                '/client-follow-up/api/tabs/1/delete',
                '/client-follow-up/api/notes',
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


# ---------------------------------------------------------------------------
# Tabs — default seeding, custom creation, rename/mode, delete & validation
# ---------------------------------------------------------------------------
def test_default_tabs_seeded_and_custom_tab_crud(desk):
    app, adnan, _, _ = desk

    resp = adnan.get('/client-follow-up/api/tabs')
    assert resp.status_code == 200
    tabs = resp.get_json()['tabs']
    assert [(t['name'], t['slug'], t['entry_mode']) for t in tabs] == [
        ('Clients', 'clients', 'list'),
        ('Contractors', 'contractors', 'free'),
        ('New Clients', 'new-clients', 'free'),
    ]

    # Validation guards on create.
    assert adnan.post('/client-follow-up/api/tabs', json={'name': ''}).status_code == 400
    assert adnan.post('/client-follow-up/api/tabs', json={'name': '   '}).status_code == 400
    assert adnan.post('/client-follow-up/api/tabs', json={'name': 'x' * 61}).status_code == 400
    assert adnan.post('/client-follow-up/api/tabs',
                      json={'name': '  new   CLIENTS '}).status_code == 400
    assert adnan.post('/client-follow-up/api/tabs',
                      json={'name': 'Valid', 'entry_mode': 'invalid'}).status_code == 400
    # Malformed non-dict JSON body must not 500.
    assert adnan.post('/client-follow-up/api/tabs', json=['not-a-dict']).status_code == 400

    # Create custom tabs (including Unicode / Urdu name fallback slug).
    created = adnan.post('/client-follow-up/api/tabs',
                         json={'name': '  VIP   Dealers ', 'entry_mode': 'list'})
    assert created.status_code == 201
    vip = created.get_json()['tab']
    assert vip['name'] == 'VIP Dealers'
    assert vip['slug'] == 'vip-dealers'
    assert vip['entry_mode'] == 'list'
    assert vip['is_default'] is False

    urdu = adnan.post('/client-follow-up/api/tabs', json={'name': 'ٹھیکیدار'})
    assert urdu.status_code == 201
    assert urdu.get_json()['tab']['slug'] == 'tab'
    assert urdu.get_json()['tab']['entry_mode'] == 'free'

    # Rename & duplicate protection.
    assert adnan.post(f"/client-follow-up/api/tabs/{vip['id']}/update",
                      json={'name': 'contractors'}).status_code == 400
    case_only = adnan.post(f"/client-follow-up/api/tabs/{vip['id']}/update",
                           json={'name': 'Vip Dealers'})
    assert case_only.status_code == 200
    assert case_only.get_json()['tab']['slug'] == 'vip-dealers'

    renamed = adnan.post(f"/client-follow-up/api/tabs/{vip['id']}/update",
                         json={'name': 'Architects', 'entry_mode': 'free'})
    assert renamed.status_code == 200
    assert renamed.get_json()['tab']['name'] == 'Architects'
    assert renamed.get_json()['tab']['slug'] == 'architects'
    assert renamed.get_json()['tab']['entry_mode'] == 'free'

    # Deleting a starter tab must NOT resurrect it on later reads.
    contractors_id = tabs[1]['id']
    assert adnan.post(f'/client-follow-up/api/tabs/{contractors_id}/delete').status_code == 200
    remaining_names = [t['name'] for t in adnan.get('/client-follow-up/api/tabs').get_json()['tabs']]
    assert 'Contractors' not in remaining_names

    # Unknown / malformed tab IDs return 404 (never silently fall back).
    assert adnan.get('/client-follow-up/api/board?tab_id=99999').status_code == 404
    assert adnan.get('/client-follow-up/api/board?tab_id=abc').status_code == 404
    assert adnan.get('/client-follow-up/api/board?tab=does-not-exist').status_code == 404
    assert adnan.get('/client-follow-up/api/alarm_state?tab_id=99999').status_code == 404
    assert adnan.post('/client-follow-up/api/notes',
                      json=payload(tab_id=99999)).status_code == 404
    assert adnan.post('/client-follow-up/api/notes',
                      json=payload(tab_id=True)).status_code == 404
    assert adnan.post('/client-follow-up/api/tabs/99999/update',
                      json={'name': 'Ghost'}).status_code == 404
    assert adnan.post('/client-follow-up/api/tabs/99999/delete').status_code == 404

    # Delete down to the final tab, then confirm the last tab cannot be deleted.
    current_tabs = adnan.get('/client-follow-up/api/tabs').get_json()['tabs']
    for t in current_tabs[1:]:
        assert adnan.post(f"/client-follow-up/api/tabs/{t['id']}/delete").status_code == 200
    last_id = current_tabs[0]['id']
    res = adnan.post(f'/client-follow-up/api/tabs/{last_id}/delete')
    assert res.status_code == 400
    assert 'last remaining' in res.get_json()['error'].lower()


# ---------------------------------------------------------------------------
# Strict isolation between tabs — boards, counts, search, alarms, mutations
# ---------------------------------------------------------------------------
def test_tabs_are_strictly_isolated_end_to_end(desk):
    app, adnan, _, _ = desk
    with app.app_context():
        tables = [t for t in db.metadata.sorted_tables
                  if not t.name.startswith('client_followup') and t.name != 'audit_log']
        before = {t.name: db.session.execute(
            db.select(db.func.count()).select_from(t)).scalar() for t in tables}

    starter = {t['slug']: t for t in adnan.get('/client-follow-up/api/tabs').get_json()['tabs']}
    clients_id = starter['clients']['id']
    contractors_id = starter['contractors']['id']
    new_clients_id = starter['new-clients']['id']
    dealers = adnan.post('/client-follow-up/api/tabs',
                         json={'name': 'Dealers', 'entry_mode': 'free'}).get_json()['tab']
    dealers_id = dealers['id']

    n_client = adnan.post('/client-follow-up/api/notes', json=payload(
        tab_id=clients_id, client_name='Alpha Client', subject='SharedKeyword steel'
    )).get_json()['note']
    n_contractor = adnan.post('/client-follow-up/api/notes', json=payload(
        tab_id=contractors_id, client_name='Bravo Contractor', subject='SharedKeyword bricks'
    )).get_json()['note']
    n_new = adnan.post('/client-follow-up/api/notes', json=payload(
        tab='new-clients', client_name='Charlie Prospect', subject='Wants quotation'
    )).get_json()['note']
    n_dealer = adnan.post('/client-follow-up/api/notes', json=payload(
        tab_id=dealers_id, client_name='Delta Dealer', subject='Bulk cement'
    )).get_json()['note']

    assert n_client['tab_id'] == clients_id
    assert n_contractor['tab_id'] == contractors_id
    assert n_new['tab_id'] == new_clients_id
    assert n_dealer['tab_id'] == dealers_id

    # Mark New Clients note done; must only affect New Clients counters.
    assert adnan.post(f"/client-follow-up/api/notes/{n_new['id']}/done",
                      json={'tab_id': new_clients_id}).status_code == 200

    # Push Contractor note into the past -> overdue ONLY inside Contractors.
    with app.app_context():
        row = db.session.get(ClientFollowupNote, n_contractor['id'])
        row.follow_up_at = pk_model_now() - timedelta(minutes=10)
        db.session.commit()

    # Clients board sees ONLY Alpha Client and zero overdue alarms; badge for
    # Contractors accurately shows 1 pending / 1 overdue.
    b_clients = adnan.get(f'/client-follow-up/api/board?tab_id={clients_id}').get_json()
    assert b_clients['active_tab']['id'] == clients_id
    assert [n['client_name'] for n in b_clients['pending']] == ['Alpha Client']
    assert b_clients['done'] == []
    assert b_clients['overdue'] == []
    assert b_clients['counts'] == {'pending': 1, 'done': 0, 'overdue': 0, 'total': 1}
    badges = {t['id']: t['counts'] for t in b_clients['tabs']}
    assert badges[clients_id] == {'pending': 1, 'done': 0, 'overdue': 0, 'total': 1}
    assert badges[contractors_id] == {'pending': 1, 'done': 0, 'overdue': 1, 'total': 1}
    assert badges[new_clients_id] == {'pending': 0, 'done': 1, 'overdue': 0, 'total': 1}
    assert badges[dealers_id] == {'pending': 1, 'done': 0, 'overdue': 0, 'total': 1}

    # Reading Clients board did NOT mutate Contractors's note events.
    with app.app_context():
        c_row = db.session.get(ClientFollowupNote, n_contractor['id'])
        assert [e.event for e in c_row.events] == ['CREATED']

    # Server-side search stays strictly within the active tab.
    search_res = adnan.get(
        f'/client-follow-up/api/board?tab_id={clients_id}&q=SharedKeyword'
    ).get_json()
    assert [n['client_name'] for n in search_res['pending']] == ['Alpha Client']
    search_miss = adnan.get(
        f'/client-follow-up/api/board?tab_id={clients_id}&q=Bravo'
    ).get_json()
    assert search_miss['pending'] == []

    # Per-tab alarm_state vs global alarm_state.
    assert adnan.get(
        f'/client-follow-up/api/alarm_state?tab_id={clients_id}'
    ).get_json()['overdue_count'] == 0
    a_con = adnan.get(f'/client-follow-up/api/alarm_state?tab_id={contractors_id}').get_json()
    assert a_con['overdue_count'] == 1
    assert a_con['notes'][0]['id'] == n_contractor['id']
    assert a_con['notes'][0]['tab_name'] == 'Contractors'
    a_all = adnan.get('/client-follow-up/api/alarm_state').get_json()
    assert a_all['overdue_count'] == 1
    assert a_all['notes'][0]['tab_id'] == contractors_id

    # Contractors board by slug sees ONLY Bravo Contractor + its overdue alarm.
    b_con = adnan.get('/client-follow-up/api/board?tab=contractors').get_json()
    assert [n['client_name'] for n in b_con['pending']] == ['Bravo Contractor']
    assert len(b_con['overdue']) == 1 and b_con['overdue'][0]['id'] == n_contractor['id']

    # Cross-tab note mutations are rejected (404) and leave the target note untouched.
    future = (pk_model_now() + timedelta(hours=4)).isoformat()
    c_base = f"/client-follow-up/api/notes/{n_contractor['id']}"
    assert adnan.post(c_base + '/snooze',
                      json={'tab_id': clients_id, 'follow_up_at': future}).status_code == 404
    assert adnan.post(c_base + '/done', json={'tab_id': clients_id}).status_code == 404
    assert adnan.post(c_base + '/delete', json={'tab_id': clients_id}).status_code == 404
    assert adnan.post(c_base + '/done', json={'tab_id': True}).status_code == 404
    assert adnan.post(c_base + '/done', json={'tab_id': 'bad'}).status_code == 404
    assert adnan.post(f"/client-follow-up/api/notes/{n_new['id']}/reopen",
                      json={'tab_id': clients_id}).status_code == 404
    with app.app_context():
        assert db.session.get(ClientFollowupNote, n_contractor['id']).status == 'OPEN'
        assert db.session.get(ClientFollowupNote, n_new['id']).status == 'DONE'

    # Deleting a non-empty tab requires explicit force=True boolean, and only
    # deletes that tab's notes/events.
    no_force = adnan.post(f'/client-follow-up/api/tabs/{dealers_id}/delete')
    assert no_force.status_code == 400
    assert no_force.get_json()['requires_force'] is True
    assert no_force.get_json()['note_count'] == 1
    # Truthy string must NOT count as force=True.
    assert adnan.post(f'/client-follow-up/api/tabs/{dealers_id}/delete',
                      json={'force': 'true'}).status_code == 400
    with app.app_context():
        assert db.session.get(ClientFollowupNote, n_dealer['id']) is not None

    forced = adnan.post(f'/client-follow-up/api/tabs/{dealers_id}/delete',
                        json={'force': True})
    assert forced.status_code == 200
    assert forced.get_json()['deleted']['deleted_notes'] == 1
    with app.app_context():
        assert db.session.get(ClientFollowupTab, dealers_id) is None
        assert db.session.get(ClientFollowupNote, n_dealer['id']) is None
        assert ClientFollowupEvent.query.filter_by(note_id=n_dealer['id']).count() == 0
        # Other tabs' notes remain intact!
        assert db.session.get(ClientFollowupNote, n_client['id']) is not None
        assert db.session.get(ClientFollowupNote, n_contractor['id']) is not None
        assert db.session.get(ClientFollowupNote, n_new['id']) is not None
        after = {t.name: db.session.execute(
            db.select(db.func.count()).select_from(t)).scalar() for t in tables}
    assert after == before


# ---------------------------------------------------------------------------
# Safe upgrade of a pre-tabs database (zero data loss; legacy notes -> Clients)
# ---------------------------------------------------------------------------
def test_legacy_database_without_tabs_upgrades_safely(tmp_path, monkeypatch):
    db_file = tmp_path / 'legacy_followup.db'
    monkeypatch.setenv('APP_DB_PATH', str(db_file))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health.json'))
    monkeypatch.setenv('SECRET_KEY', 'followup-upgrade')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'ADNAN AHMED')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'adnan-pass-1')

    # Bootstrap once, then downgrade client_followup_* to the exact PR #33/34 shape.
    app1 = create_app({'TESTING': True, 'INSTANCE_PATH': tmp_path / 'instance',
                       'ENABLE_BACKGROUND_WORKERS': False, 'DAILY_BACKUP_SCHEDULER': False,
                       'SESSION_COOKIE_SECURE': False})
    with app1.app_context():
        db.session.remove()
        db.engine.dispose()

    future_str = (pk_model_now() + timedelta(hours=5)).strftime('%Y-%m-%d %H:%M:%S')
    now_str = pk_model_now().strftime('%Y-%m-%d %H:%M:%S')
    con = sqlite3.connect(str(db_file))
    try:
        con.execute('DROP TABLE IF EXISTS client_followup_event')
        con.execute('DROP TABLE IF EXISTS client_followup_note')
        con.execute('DROP TABLE IF EXISTS client_followup_tab')
        con.execute('''
            CREATE TABLE client_followup_note (
                id INTEGER PRIMARY KEY,
                note_no VARCHAR(20) NOT NULL UNIQUE,
                client_ref_id INTEGER,
                client_code VARCHAR(50),
                client_name VARCHAR(160) NOT NULL,
                subject VARCHAR(300) NOT NULL,
                details VARCHAR(1000),
                follow_up_at DATETIME NOT NULL,
                status VARCHAR(20) NOT NULL DEFAULT 'OPEN',
                alarm_on BOOLEAN NOT NULL DEFAULT 0,
                overdue_since DATETIME,
                snooze_count INTEGER NOT NULL DEFAULT 0,
                created_by VARCHAR(80),
                created_at DATETIME,
                updated_at DATETIME,
                done_by VARCHAR(80),
                done_at DATETIME
            )
        ''')
        con.execute('''
            CREATE TABLE client_followup_event (
                id INTEGER PRIMARY KEY,
                note_id INTEGER NOT NULL,
                event VARCHAR(30) NOT NULL,
                by_user VARCHAR(80),
                at DATETIME,
                detail VARCHAR(300)
            )
        ''')
        con.execute('''
            INSERT INTO client_followup_note
                (id, note_no, client_name, subject, details, follow_up_at, status,
                 alarm_on, snooze_count, created_by, created_at)
            VALUES
                (1, 'FU-0001', 'Legacy Open Co', 'Call back', '', ?, 'OPEN', 0, 0, 'ADNAN AHMED', ?),
                (2, 'FU-0002', 'Legacy Done Co', 'Rate sent', '', ?, 'DONE', 0, 0, 'ADNAN AHMED', ?)
        ''', (future_str, now_str, future_str, now_str))
        con.execute('''
            INSERT INTO client_followup_event (id, note_id, event, by_user, at, detail)
            VALUES (1, 1, 'CREATED', 'ADNAN AHMED', ?, 'legacy event')
        ''', (now_str,))
        con.commit()
    finally:
        con.close()

    # Re-boot the app against the legacy DB.
    app2 = create_app({'TESTING': True, 'INSTANCE_PATH': tmp_path / 'instance',
                       'ENABLE_BACKGROUND_WORKERS': False, 'DAILY_BACKUP_SCHEDULER': False,
                       'SESSION_COOKIE_SECURE': False})
    assert not app2.config.get('AMS_BOOTSTRAP_ERROR')
    adnan = app2.test_client()
    assert adnan.post('/login', data={'username': 'ADNAN AHMED',
                                      'password': 'adnan-pass-1'}).status_code == 302

    board_clients = adnan.get('/client-follow-up/api/board').get_json()
    assert board_clients['active_tab']['slug'] == 'clients'
    assert [n['note_no'] for n in board_clients['pending']] == ['FU-0001']
    assert [n['note_no'] for n in board_clients['done']] == ['FU-0002']
    assert board_clients['pending'][0]['events'][0]['detail'] == 'legacy event'

    # Other starter tabs start completely empty (isolated).
    board_con = adnan.get('/client-follow-up/api/board?tab=contractors').get_json()
    assert board_con['counts'] == {'pending': 0, 'done': 0, 'overdue': 0, 'total': 0}
    board_new = adnan.get('/client-follow-up/api/board?tab=new-clients').get_json()
    assert board_new['counts'] == {'pending': 0, 'done': 0, 'overdue': 0, 'total': 0}


# ---------------------------------------------------------------------------
# "Save in tab" chooser — a brand-new tab made after page load is a valid
# save target, renames follow the same tab id, deletes stop being offered
# ---------------------------------------------------------------------------
def test_note_saved_into_brand_new_tab_then_rename_and_delete(desk):
    _, adnan, _, _ = desk
    tabs = adnan.get('/client-follow-up/api/tabs').get_json()['tabs']
    clients_id = tabs[0]['id']

    # A tab made after the page loaded (what the chooser's "+ New tab…"
    # creates) is immediately a valid save target.
    created = adnan.post('/client-follow-up/api/tabs',
                         json={'name': 'Architects', 'entry_mode': 'free'})
    assert created.status_code == 201
    arch_id = created.get_json()['tab']['id']

    note = adnan.post('/client-follow-up/api/notes', json=payload(
        tab_id=arch_id, client_name='Studio Architect',
        subject='Rate for 300 bags')).get_json()['note']
    assert note['tab_id'] == arch_id
    assert note['tab_name'] == 'Architects'

    arch_board = adnan.get(f'/client-follow-up/api/board?tab_id={arch_id}').get_json()
    assert [n['id'] for n in arch_board['pending']] == [note['id']]
    assert arch_board['tabs'][-1]['name'] == 'Architects'
    assert arch_board['tabs'][-1]['counts']['pending'] == 1

    clients_board = adnan.get(
        f'/client-follow-up/api/board?tab_id={clients_id}').get_json()
    assert note['id'] not in [n['id'] for n in clients_board['pending']]

    # Renaming keeps the same tab id, so the chooser's auto-updated label
    # still saves into the same tab.
    assert adnan.post(f'/client-follow-up/api/tabs/{arch_id}/update',
                      json={'name': 'Architects & Designers'}).status_code == 200
    note2 = adnan.post('/client-follow-up/api/notes', json=payload(
        tab_id=arch_id, subject='Second visit')).get_json()['note']
    assert note2['tab_id'] == arch_id
    assert note2['tab_name'] == 'Architects & Designers'

    # After the tab is deleted it is no longer offered: saving with its id
    # is refused (404) instead of silently landing in another tab.
    assert adnan.post(f'/client-follow-up/api/tabs/{arch_id}/delete',
                      json={'force': True}).status_code == 200
    assert adnan.post('/client-follow-up/api/notes',
                      json=payload(tab_id=arch_id)).status_code == 404


def test_save_tab_selector_wiring_in_js():
    """The chooser must be rebuilt from live tabs, not hard-coded names."""
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1]
          / 'static' / 'client_followup.js').read_text(encoding='utf-8')
    for token in (
        'fuSaveTabSelect',
        'renderSaveTabOptions',
        'applySaveTabSelection',
        'reopenNewNoteModalAfterTab',
        "NEW_TAB_VALUE = '__new__'",
        'Save in "',
    ):
        assert token in js, token
    # No hard-coded starter-tab list feeding the selector.
    assert '["Clients", "Contractors"' not in js
    assert "['Clients', 'Contractors'" not in js


def test_save_in_tab_chooser_auto_updates_in_dom(desk, tmp_path):
    """Drive the rendered page in jsdom: chooser lists live tabs, a tab made
    from inside a half-written note becomes the pre-selected save target,
    and saving into it switches the board.  Skipped without node/jsdom."""
    import os
    import shutil
    import subprocess
    from pathlib import Path

    _, adnan, _, _ = desk
    html = adnan.get('/client-follow-up').data.decode()
    assert 'id="fuSaveTabSelect"' in html
    page = tmp_path / 'followup_page.html'
    page.write_text(html, encoding='utf-8')

    node = shutil.which('node')
    if not node:
        pytest.skip('node is not installed')
    repo = Path(__file__).resolve().parents[1]
    probe = subprocess.run([node, '-e', "require.resolve('jsdom')"],
                           cwd=repo, capture_output=True, text=True,
                           env=os.environ.copy())
    if probe.returncode != 0:
        pytest.skip('jsdom is not installed (npm install jsdom)')
    harness = repo / 'tests' / 'js' / 'client_followup_save_tab.js'
    result = subprocess.run([node, str(harness), str(page)],
                            cwd=repo, capture_output=True, text=True,
                            timeout=180, env=os.environ.copy())
    output = (result.stdout or '') + (result.stderr or '')
    if 'SKIP:' in output and result.returncode == 0:
        pytest.skip(output.strip())
    assert result.returncode == 0, output
    assert '23/23 checks passed' in output, output


# ---------------------------------------------------------------------------
# Template smoke check — tab controls and PR #34 mode toggle stay rendered
# ---------------------------------------------------------------------------
def test_page_renders_tab_controls_and_modals(desk):
    _, adnan, _, _ = desk
    html = adnan.get('/client-follow-up').data.decode()
    for token in (
        'id="fuTabBar"',
        'id="fuNewTabBtn"',
        'id="fuEditTabBtn"',
        'id="fuDeleteTabBtn"',
        'id="fuTabModal"',
        'id="fuDeleteTabModal"',
        'id="fuModeListBtn"',
        'id="fuModeFreeBtn"',
        'id="fuSaveTabSelect"',
        'id="fuSaveTabHint"',
        'Save this follow-up in tab',
        'client_followup.js?v=4',
    ):
        assert token in html, token


def test_missed_flag_analysis_and_lifecycle(desk):
    app, adnan, clerk, _ = desk
    tabs = adnan.get('/client-follow-up/api/tabs').get_json()['tabs']
    first, second = tabs[0]['id'], tabs[1]['id']
    note = adnan.post('/client-follow-up/api/notes', json=payload(tab_id=first)).get_json()['note']
    other = adnan.post('/client-follow-up/api/notes', json=payload(tab_id=second)).get_json()['note']
    url = f"/client-follow-up/api/notes/{note['id']}/missed"
    assert clerk.post(url, json={'reason': 'No answer'}).status_code == 403
    assert adnan.post(url, json={'tab_id': second, 'reason': 'No answer'}).status_code == 404
    assert adnan.post(url, json={'reason': '  '}).status_code == 400
    assert adnan.post(url, json={'reason': 'x' * 1001}).status_code == 400
    flagged = adnan.post(url, json={'tab_id': first, 'reason': 'No response'}).get_json()['note']
    assert flagged['status'] == 'OPEN'
    assert flagged['follow_up_at'] == note['follow_up_at']
    assert flagged['missed_reason'] == 'No response' and flagged['missed_at']
    updated = adnan.post(url, json={'reason': 'Price too high'}).get_json()['note']
    assert updated['missed_at'] == flagged['missed_at']
    adnan.post(f"/client-follow-up/api/notes/{other['id']}/missed", json={'reason': 'No response'})
    board = adnan.get(f'/client-follow-up/api/board?tab_id={first}').get_json()
    assert len(board['missed_analysis']) == 2
    assert board['pending'][0]['missed_reason'] == 'Price too high'
    assert adnan.post(f"/client-follow-up/api/notes/{note['id']}/done").status_code == 200
    board = adnan.get(f'/client-follow-up/api/board?tab_id={first}').get_json()
    assert board['done'][0]['missed_at'] == flagged['missed_at']
    assert adnan.post(url, json={'clear': True}).get_json()['note']['missed_at'] is None
    assert len(adnan.get('/client-follow-up/api/board').get_json()['missed_analysis']) == 1
    with app.app_context():
        events = [e.event for e in ClientFollowupEvent.query.filter_by(note_id=note['id']).all()]
        assert {'MISSED_FLAGGED', 'MISSED_UPDATED', 'MISSED_CLEARED'} <= set(events)
