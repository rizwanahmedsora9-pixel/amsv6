"""Tasker — the isolated delivery tracking board.

Pins down the owner's rules (2026-11-22):

* workflow is strictly forward: NEW -> NOTED -> LOADED -> DISPATCHED -> DELIVERED,
  every step stamped with who + when;
* two admin-set deadlines (note + delivery); missing either turns the task
  red and raises the alarm until an ADMIN resets that time manually;
* create / reset / cancel / reopen are admin-only, the stage buttons are for
  any signed-in user;
* full isolation: every FK on tasker_* tables stays inside tasker_*, and a
  full task lifecycle does not touch a single row of clients, materials,
  sales, payments, stock or any other domain table.
"""
from datetime import timedelta

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from models import (
    Client,
    Material,
    TaskerCleanupLog,
    TaskerDeadlineReset,
    TaskerEvent,
    TaskerItem,
    TaskerSetting,
    TaskerTask,
    User,
    db,
    pk_model_now,
)


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setenv('APP_DB_PATH', str(tmp_path / 'tasker.db'))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health_snapshot.json'))
    monkeypatch.setenv('SECRET_KEY', 'isolated-tasker-test')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'TaskerAdmin')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'tasker-admin-pass-1')
    app = create_app({'TESTING': True, 'INSTANCE_PATH': tmp_path / 'instance',
                      'ENABLE_BACKGROUND_WORKERS': False, 'DAILY_BACKUP_SCHEDULER': False,
                      'SESSION_COOKIE_SECURE': False})
    assert not app.config.get('AMS_BOOTSTRAP_ERROR')
    admin = app.test_client()
    assert admin.post('/login', data={'username': 'TaskerAdmin',
                                      'password': 'tasker-admin-pass-1'}).status_code == 302
    return app, admin


@pytest.fixture
def clerk(desk):
    """A plain signed-in user (NOT admin) — the 'other user' who notes tasks."""
    app, _ = desk
    with app.app_context():
        db.session.add(User(username='TaskerClerk',
                            password_hash=generate_password_hash('clerk-pass-1'),
                            role='user', status='active'))
        db.session.commit()
    web = app.test_client()
    assert web.post('/login', data={'username': 'TaskerClerk',
                                    'password': 'clerk-pass-1'}).status_code == 302
    return web


def _payload(**over):
    now = pk_model_now()
    body = {
        'client_ref_id': None,
        'client_code': 'C-1',
        'client_name': 'Test Client',
        'items': [
            {'material_name': 'Maple Cement 50kg', 'qty': 100, 'unit': 'Bags',
             'warranty': 'n/a'},
            {'material_name': '6mm Steel', 'qty': 2, 'unit': 'Tons',
             'warranty': '1 year'},
        ],
        'note_deadline_at': (now + timedelta(minutes=30)).isoformat(timespec='seconds'),
        'delivery_deadline_at': (now + timedelta(hours=4)).isoformat(timespec='seconds'),
        'task_note': 'deliver to site',
    }
    body.update(over)
    return body


def _create(web, **over):
    resp = web.post('/tasker/api/tasks', json=_payload(**over))
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()['success'] is True
    return resp.get_json()['task']


# ---------------------------------------------------------------------------
# Access
# ---------------------------------------------------------------------------
def test_login_wall(desk):
    app, _ = desk
    anon = app.test_client()
    assert anon.get('/tasker').status_code in (302, 401)
    assert anon.get('/tasker/api/board').status_code in (302, 401)
    assert anon.get('/tasker/api/alarm_state').status_code in (302, 401)


def test_page_renders_for_plain_user(desk, clerk):
    resp = clerk.get('/tasker')
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    # Two-card board: ALL PENDING + COMPLETED; the old single table is gone.
    assert 'id="tkPendingBody"' in html
    assert 'id="tkCompletedBody"' in html
    assert 'tkBoardBody' not in html
    assert 'New Task' in html  # button exists (hidden by JS for non-admins)
    # The admin-only selection chrome is not rendered at all for a plain user.
    assert 'id="tkSelectAll"' not in html
    assert 'id="tkCleanSelectedBtn"' not in html


def test_page_renders_selection_chrome_for_admin(desk):
    _, admin = desk
    html = admin.get('/tasker').get_data(as_text=True)
    assert 'id="tkPendingBody"' in html and 'id="tkCompletedBody"' in html
    assert 'id="tkSelectAll"' in html
    assert 'id="tkCleanSelectedBtn"' in html
    assert 'Select all' in html
    # The sale-type modal exists; its rows come from the board payload.
    assert 'id="tkSaleModal"' in html
    assert 'Tasker stays isolated' in html


# ---------------------------------------------------------------------------
# Lifecycle — strictly forward, stamped
# ---------------------------------------------------------------------------
def test_full_lifecycle_and_stamps(desk, clerk):
    app, admin = desk
    task = _create(admin)
    assert task['status'] == 'NEW'
    assert task['task_no'].startswith('TK-')
    assert len(task['items']) == 2
    assert task['items'][1]['warranty'] == '1 year'

    # Forward-only: cannot deliver straight from NEW.
    bad = clerk.post(f"/tasker/api/tasks/{task['id']}/action", json={'action': 'delivered'})
    assert bad.status_code == 400

    # The floor workflow, pressed by the plain user.
    for action, expect in [('noted', 'NOTED'), ('loaded', 'LOADED'),
                           ('dispatched', 'DISPATCHED'), ('delivered', 'DELIVERED')]:
        resp = clerk.post(f"/tasker/api/tasks/{task['id']}/action",
                          json={'action': action, 'note': 'ok'})
        assert resp.status_code == 200, resp.get_json()
        assert resp.get_json()['task']['status'] == expect

    detail = clerk.get(f"/tasker/api/tasks/{task['id']}").get_json()
    for key in ('noted', 'loaded', 'dispatched', 'delivered'):
        assert detail['stamps'][f'{key}_by'] == 'TaskerClerk'
        assert detail['stamps'][f'{key}_at']
    events = [e['event'] for e in detail['events']]
    assert events[0] == 'CREATED'
    assert 'NOTED' in events and 'DELIVERED' in events

    # One-way: a delivered task cannot go back.
    again = clerk.post(f"/tasker/api/tasks/{task['id']}/action", json={'action': 'noted'})
    assert again.status_code == 400


def test_stage_buttons_are_open_to_any_user_but_forward_only(desk, clerk):
    _, admin = desk
    task = _create(admin)
    assert clerk.post(f"/tasker/api/tasks/{task['id']}/action",
                      json={'action': 'loaded'}).status_code == 400  # NEW -> LOADED forbidden
    assert clerk.post(f"/tasker/api/tasks/{task['id']}/action",
                      json={'action': 'noted'}).status_code == 200


# ---------------------------------------------------------------------------
# Deadlines + alarm + admin time reset
# ---------------------------------------------------------------------------
def test_note_deadline_missed_raises_alarm_until_admin_resets(desk, clerk):
    app, admin = desk
    past = (pk_model_now() - timedelta(hours=1)).isoformat(timespec='seconds')
    task = _create(admin, note_deadline_at=past)

    board = clerk.get('/tasker/api/board').get_json()
    assert board['counters']['overdue'] == 1
    row = board['tasks'][0]
    assert row['note_overdue'] is True
    assert row['note_alarm_on'] is True
    assert board['overdue_tasks'] == [
        {'task_no': task['task_no'], 'client_name': 'Test Client', 'kinds': ['NOTE']}
    ]

    alarm = clerk.get('/tasker/api/alarm_state').get_json()
    assert alarm['overdue_count'] == 1
    assert alarm['tasks'][0]['kind'] == 'NOTE'
    assert alarm['tasks'][0]['task_no'] == task['task_no']

    # Normal users cannot silence the alarm.
    assert clerk.post(f"/tasker/api/tasks/{task['id']}/reset_deadline",
                      json={'note_deadline_at': future()}).status_code == 403
    assert clerk.get('/tasker/api/alarm_state').get_json()['overdue_count'] == 1

    # Admin sees it and sets a NEW manual time — the alarm stops.
    resp = admin.post(f"/tasker/api/tasks/{task['id']}/reset_deadline",
                      json={'note_deadline_at': future(), 'reason': 'seen at the yard'})
    assert resp.status_code == 200
    assert resp.get_json()['task']['note_overdue'] is False
    assert clerk.get('/tasker/api/alarm_state').get_json()['overdue_count'] == 0

    with app.app_context():
        resets = TaskerDeadlineReset.query.filter_by(task_id=task['id']).all()
        assert len(resets) == 1
        assert resets[0].kind == 'NOTE'
        assert resets[0].by_user == 'TaskerAdmin'
        assert resets[0].reason == 'seen at the yard'
        events = [e.event for e in TaskerEvent.query.filter_by(task_id=task['id']).all()]
        assert 'ALARM_ON' in events and 'DEADLINE_RESET' in events and 'ALARM_OFF' in events


def test_delivery_deadline_missed_is_its_own_alarm(desk, clerk):
    app, admin = desk
    past = (pk_model_now() - timedelta(hours=1)).isoformat(timespec='seconds')
    task = _create(admin, delivery_deadline_at=past)

    alarm = clerk.get('/tasker/api/alarm_state').get_json()
    assert alarm['delivery_count'] == 1
    assert alarm['note_count'] == 0
    board = clerk.get('/tasker/api/board').get_json()
    assert board['overdue_tasks'][0]['kinds'] == ['DELIVERY']

    # Delivered in time-warp terms: the delivery alarm drops on delivery.
    for action in ('noted', 'loaded', 'dispatched', 'delivered'):
        assert clerk.post(f"/tasker/api/tasks/{task['id']}/action",
                          json={'action': action}).status_code == 200
    assert clerk.get('/tasker/api/alarm_state').get_json()['overdue_count'] == 0


def test_reset_rejects_a_deadline_in_the_past(desk):
    _, admin = desk
    task = _create(admin)
    resp = admin.post(f"/tasker/api/tasks/{task['id']}/reset_deadline",
                      json={'delivery_deadline_at':
                            (pk_model_now() - timedelta(minutes=5)).isoformat(timespec='seconds')})
    assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Admin-only management
# ---------------------------------------------------------------------------
def test_create_cancel_reopen_are_admin_only(desk, clerk):
    app, admin = desk
    assert clerk.post('/tasker/api/tasks', json=_payload()).status_code == 403

    task = _create(admin)
    assert clerk.post(f"/tasker/api/tasks/{task['id']}/action",
                      json={'action': 'cancel'}).status_code == 403

    assert admin.post(f"/tasker/api/tasks/{task['id']}/action",
                      json={'action': 'cancel', 'note': 'client postponed'}).status_code == 200
    board = admin.get('/tasker/api/board').get_json()
    assert board['tasks'][0]['status'] == 'CANCELLED'

    # Reopen restores the stage the task was at before the cancel.
    assert admin.post(f"/tasker/api/tasks/{task['id']}/action",
                      json={'action': 'reopen'}).status_code == 200
    assert admin.get('/tasker/api/board').get_json()['tasks'][0]['status'] == 'NEW'


# ---------------------------------------------------------------------------
# Read-only combo lookups
# ---------------------------------------------------------------------------
def test_combo_lookups_read_only(desk, clerk):
    app, _ = desk
    with app.app_context():
        db.session.add(Client(code='CL-77', name='Bilal Traders'))
        db.session.add(Material(code='M-5', name='Pioneer Cement', unit='Bags'))
        db.session.commit()
        before_clients = Client.query.count()
        before_materials = Material.query.count()

    found = clerk.get('/tasker/api/clients/search?q=bilal').get_json()
    assert any(c['name'] == 'Bilal Traders' for c in found)
    found = clerk.get('/tasker/api/materials/search?q=pioneer').get_json()
    assert any(m['name'] == 'Pioneer Cement' and m['unit'] == 'Bags' for m in found)

    with app.app_context():
        assert Client.query.count() == before_clients
        assert Material.query.count() == before_materials


# ---------------------------------------------------------------------------
# Isolation — the hard requirement
# ---------------------------------------------------------------------------
def test_tasker_foreign_keys_stay_inside_tasker(desk):
    app, _ = desk
    with app.app_context():
        tasker_tables = {}
        for metadata in db.metadatas.values():
            for table in metadata.tables.values():
                if table.name.startswith('tasker_'):
                    tasker_tables[table.name] = table
        # The tables live on the tracking bind now — make sure the loop below
        # is not vacuous before asserting FK isolation.
        assert 'tasker_task' in tasker_tables
        assert 'tasker_item' in tasker_tables
        for table in tasker_tables.values():
            for fk in table.foreign_keys:
                target = fk.column.table.name
                assert target.startswith('tasker_'), (
                    f'{table.name} references {target} — isolation broken!'
                )


def test_full_lifecycle_touches_no_other_domain_table(desk, clerk):
    from models import Booking, DirectSale, Entry, Payment, Supplier

    app, admin = desk
    with app.app_context():
        db.session.add(Client(code='CL-1', name='Isolation Client'))
        db.session.add(Supplier(name='Isolation Supplier'))
        db.session.add(Material(code='M-1', name='Isolation Cement', unit='Bags'))
        db.session.commit()
        domain = (Client, Supplier, Material, Booking, DirectSale, Entry, Payment)
        before = {m.__name__: m.query.count() for m in domain}

    task = _create(admin, client_name='Isolation Client')
    for action in ('noted', 'loaded', 'dispatched', 'delivered'):
        clerk.post(f"/tasker/api/tasks/{task['id']}/action", json={'action': action})
    admin.post(f"/tasker/api/tasks/{task['id']}/reset_deadline",
               json={'note_deadline_at': future()})
    clerk.get('/tasker/api/board')
    clerk.get('/tasker/api/alarm_state')

    with app.app_context():
        after = {m.__name__: m.query.count() for m in domain}
        assert after == before, 'Tasker wrote to a non-tasker domain table!'
        # The work itself landed only in tasker_* rows.
        assert TaskerTask.query.count() == 1
        assert TaskerItem.query.count() == 2
        assert TaskerEvent.query.count() >= 5


def future():
    return (pk_model_now() + timedelta(hours=2)).isoformat(timespec='seconds')


# ---------------------------------------------------------------------------
# Cleanup / auto-clean — admin-only permanent delete, even for DELIVERED tasks
# ---------------------------------------------------------------------------
def _deliver(web, task_id):
    for action in ('noted', 'loaded', 'dispatched', 'delivered'):
        resp = web.post(f'/tasker/api/tasks/{task_id}/action', json={'action': action})
        assert resp.status_code == 200, resp.get_json()


def _backdate(app, task_ids, days=40):
    with app.app_context():
        for task_id in task_ids:
            task = TaskerTask.query.get(task_id)
            task.updated_at = pk_model_now() - timedelta(days=days)
        db.session.commit()


def test_admin_can_delete_a_delivered_task_and_plain_user_cannot(desk, clerk):
    app, admin = desk
    task = _create(admin)
    _deliver(clerk, task['id'])
    assert admin.get(f"/tasker/api/tasks/{task['id']}").get_json()['status'] == 'DELIVERED'

    # "even completed marked" — a normal user may never delete a completed task.
    denied = clerk.post(f"/tasker/api/tasks/{task['id']}/delete", json={'confirm': 'DELETE'})
    assert denied.status_code == 403
    with app.app_context():
        assert TaskerTask.query.get(task['id']) is not None

    # A confirmation word is required server-side too.
    no_confirm = admin.post(f"/tasker/api/tasks/{task['id']}/delete", json={'confirm': 'nope'})
    assert no_confirm.status_code == 400

    resp = admin.post(f"/tasker/api/tasks/{task['id']}/delete",
                      json={'confirm': 'DELETE', 'reason': 'duplicate entry'})
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()['deleted']['task_no'] == task['task_no']

    with app.app_context():
        assert TaskerTask.query.get(task['id']) is None
        assert TaskerItem.query.filter_by(task_id=task['id']).count() == 0
        assert TaskerEvent.query.filter_by(task_id=task['id']).count() == 0
        assert TaskerDeadlineReset.query.filter_by(task_id=task['id']).count() == 0
        log = TaskerCleanupLog.query.filter_by(task_id=task['id']).one()
        assert log.mode == 'MANUAL'
        assert log.deleted_by == 'TaskerAdmin'
        assert log.status == 'DELIVERED'
        assert log.reason == 'duplicate entry'


def test_task_number_is_never_reused_after_a_delete(desk):
    _, admin = desk
    first = _create(admin)
    assert first['task_no'] == 'TK-0001'
    assert admin.post(f"/tasker/api/tasks/{first['id']}/delete",
                      json={'confirm': 'DELETE'}).status_code == 200
    second = _create(admin)
    assert second['task_no'] == 'TK-0002', 'a cleaned-up task number must not be reused'


def test_create_survives_deleting_the_newest_tasks(desk):
    """A live task number can exceed the live max id after a delete.

    Deleting the newest rows leaves e.g. TK-0007 on id 1; the next create must
    not hand out TK-0007 again (the UNIQUE index would turn it into a 500).
    """
    _, admin = desk
    a = _create(admin)
    b = _create(admin)
    assert (a['task_no'], b['task_no']) == ('TK-0001', 'TK-0002')

    for task in (a, b):
        assert admin.post(f"/tasker/api/tasks/{task['id']}/delete",
                          json={'confirm': 'DELETE'}).status_code == 200

    c = _create(admin)
    assert c['task_no'] == 'TK-0003'
    d = _create(admin)
    assert d['task_no'] == 'TK-0004'
    e = _create(admin)
    assert e['task_no'] == 'TK-0005'

    app, _ = desk
    with app.app_context():
        numbers = [t.task_no for t in TaskerTask.query.order_by(TaskerTask.id).all()]
        assert numbers == ['TK-0003', 'TK-0004', 'TK-0005']
        assert len(set(numbers)) == len(numbers)


def test_create_retries_when_a_concurrent_create_takes_the_same_number(desk, monkeypatch):
    """A second admin inserting at the same instant must not get a 500."""
    _, admin = desk
    existing = _create(admin)
    assert existing['task_no'] == 'TK-0001'

    from blueprints.tasker import api as tasker_api

    real_next = tasker_api.next_task_no
    calls = {'n': 0}

    def racing_next():
        calls['n'] += 1
        # First call simulates the number the other admin just inserted.
        return 'TK-0001' if calls['n'] == 1 else real_next()

    monkeypatch.setattr(tasker_api, 'next_task_no', racing_next)
    task = _create(admin)
    assert task['task_no'] == 'TK-0002'
    assert calls['n'] == 2


def test_bulk_delete_and_cleanup_are_admin_only(desk, clerk):
    app, admin = desk
    a = _create(admin)
    b = _create(admin)

    assert clerk.post('/tasker/api/tasks/bulk_delete',
                      json={'task_ids': [a['id'], b['id']], 'confirm': 'DELETE'}).status_code == 403
    assert clerk.post('/tasker/api/cleanup',
                      json={'statuses': ['DELIVERED'], 'older_than_days': 0,
                            'confirm': 'DELETE'}).status_code == 403
    assert clerk.get('/tasker/api/settings').status_code == 403

    resp = admin.post('/tasker/api/tasks/bulk_delete',
                      json={'task_ids': [a['id'], b['id']], 'confirm': 'DELETE',
                            'reason': 'wrong client'})
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()['deleted'] == 2
    with app.app_context():
        assert TaskerTask.query.count() == 0
        assert TaskerCleanupLog.query.filter_by(mode='BULK').count() == 2


def test_manual_cleanup_only_removes_old_closed_tasks(desk):
    app, admin = desk
    delivered = _create(admin)
    cancelled = _create(admin)
    active = _create(admin)

    _deliver(admin, delivered['id'])
    assert admin.post(f"/tasker/api/tasks/{cancelled['id']}/action",
                      json={'action': 'cancel'}).status_code == 200
    _backdate(app, [delivered['id'], cancelled['id'], active['id']], days=40)

    # Dry run reports but changes nothing.
    preview = admin.post('/tasker/api/cleanup',
                         json={'statuses': ['DELIVERED', 'CANCELLED'],
                               'older_than_days': 30, 'dry_run': True})
    assert preview.status_code == 200, preview.get_json()
    assert preview.get_json()['matched'] == 2
    with app.app_context():
        assert TaskerTask.query.count() == 3

    # Real run needs DELETE and leaves the active task alone.
    denied = admin.post('/tasker/api/cleanup',
                        json={'statuses': ['DELIVERED', 'CANCELLED'], 'older_than_days': 30})
    assert denied.status_code == 400

    resp = admin.post('/tasker/api/cleanup',
                      json={'statuses': ['DELIVERED', 'CANCELLED'], 'older_than_days': 30,
                            'confirm': 'DELETE', 'reason': 'year-end cleanup'})
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()['deleted'] == 2

    with app.app_context():
        assert TaskerTask.query.count() == 1
        assert TaskerTask.query.get(active['id']) is not None
        logs = TaskerCleanupLog.query.filter_by(mode='CLEANUP').all()
        assert len(logs) == 2
        assert {l.task_id for l in logs} == {delivered['id'], cancelled['id']}


def test_auto_clean_removes_only_old_closed_tasks(desk):
    app, admin = desk
    delivered = _create(admin)
    cancelled = _create(admin)
    active = _create(admin)

    _deliver(admin, delivered['id'])
    admin.post(f"/tasker/api/tasks/{cancelled['id']}/action", json={'action': 'cancel'})
    _backdate(app, [delivered['id'], cancelled['id'], active['id']], days=40)

    saved = admin.post('/tasker/api/settings', json={
        'auto_clean_enabled': True,
        'auto_clean_days': 30,
        'auto_clean_include_cancelled': True,
    })
    assert saved.status_code == 200, saved.get_json()

    board = admin.get('/tasker/api/board').get_json()
    assert board['cleanup']['deleted'] == 2
    with app.app_context():
        assert TaskerTask.query.count() == 1
        assert TaskerTask.query.get(active['id']) is not None
        logs = TaskerCleanupLog.query.filter_by(mode='AUTO').all()
        assert len(logs) == 2
        assert {l.deleted_by for l in logs} == {'auto'}
        assert {l.task_id for l in logs} == {delivered['id'], cancelled['id']}


def test_auto_clean_can_exclude_cancelled(desk):
    app, admin = desk
    delivered = _create(admin)
    cancelled = _create(admin)
    _deliver(admin, delivered['id'])
    admin.post(f"/tasker/api/tasks/{cancelled['id']}/action", json={'action': 'cancel'})
    _backdate(app, [delivered['id'], cancelled['id']], days=40)

    admin.post('/tasker/api/settings', json={
        'auto_clean_enabled': True,
        'auto_clean_days': 30,
        'auto_clean_include_cancelled': False,
    })
    admin.get('/tasker/api/board')
    with app.app_context():
        assert TaskerTask.query.get(cancelled['id']) is not None
        assert TaskerTask.query.get(delivered['id']) is None


def test_auto_clean_settings_validation_and_history(desk):
    app, admin = desk
    assert admin.post('/tasker/api/settings', json={'auto_clean_days': 0}).status_code == 400
    assert admin.post('/tasker/api/settings', json={'auto_clean_days': 4000}).status_code == 400

    resp = admin.post('/tasker/api/settings', json={
        'auto_clean_enabled': True, 'auto_clean_days': 45,
        'auto_clean_include_cancelled': False,
    })
    assert resp.status_code == 200
    assert resp.get_json()['settings']['auto_clean_enabled'] is True
    assert resp.get_json()['settings']['auto_clean_days'] == 45

    got = admin.get('/tasker/api/settings').get_json()
    assert got['settings']['auto_clean_days'] == 45
    assert got['settings']['auto_clean_include_cancelled'] is False

    # Cleanup history is exposed to the admin.
    task = _create(admin)
    admin.post(f"/tasker/api/tasks/{task['id']}/delete", json={'confirm': 'DELETE'})
    history = admin.get('/tasker/api/settings').get_json()['recent_cleanups']
    assert history[0]['task_no'] == task['task_no']
    assert history[0]['mode'] == 'MANUAL'



# ---------------------------------------------------------------------------
# Double-submit guard — one click must never create two tasks
# ---------------------------------------------------------------------------
def test_same_request_id_creates_one_task(desk):
    app, admin = desk
    body = _payload(request_id='form-open-1')
    first = admin.post('/tasker/api/tasks', json=body)
    again = admin.post('/tasker/api/tasks', json=body)   # double click / retry
    assert first.status_code == 200 and again.status_code == 200
    assert again.get_json()['duplicate'] is True
    assert again.get_json()['task']['task_no'] == first.get_json()['task']['task_no']
    assert admin.get('/tasker/api/board').get_json()['counters']['total'] == 1
    with app.app_context():
        assert TaskerTask.query.count() == 1
        assert TaskerItem.query.count() == 2


def test_new_request_id_creates_another_task(desk):
    admin = desk[1]
    _create(admin, request_id='form-open-1')
    second = _create(admin, request_id='form-open-2')   # a deliberate new task
    assert second['task_no'] == 'TK-0002'
    assert admin.get('/tasker/api/board').get_json()['counters']['total'] == 2


def test_requests_without_id_are_not_deduplicated(desk):
    admin = desk[1]
    _create(admin)
    _create(admin)
    assert admin.get('/tasker/api/board').get_json()['counters']['total'] == 2


# ---------------------------------------------------------------------------
# Open in Sale — Part B hand-off (Tasker asks the type, Sales screen opens prefilled)
# ---------------------------------------------------------------------------
SALE_CATEGORY_BY_KEY = {
    'cash': 'Cash',
    'due': 'Credit Customer',
    'booking': 'Booking Delivery',
    'booking_due': 'Mixed Transaction',
    'open_khata': 'Open Khata',
}


def _delivered_task(admin, clerk, **over):
    task = _create(admin, **over)
    _deliver(clerk, task['id'])
    return task


def test_open_in_sale_only_after_delivery(desk, clerk):
    app, admin = desk
    task = _create(admin)

    early = clerk.post(f"/tasker/api/tasks/{task['id']}/open_sale", json={'sale_type': 'cash'})
    assert early.status_code == 400
    assert early.get_json()['error'] == 'Only a DELIVERED task can be opened in Sale.'

    _deliver(clerk, task['id'])
    bad = clerk.post(f"/tasker/api/tasks/{task['id']}/open_sale", json={'sale_type': 'free_bee'})
    assert bad.status_code == 400
    assert bad.get_json()['error'] == (
        'Choose a sale type: cash, due, booking, booking + due, open khata.'
    )
    missing = clerk.post(f"/tasker/api/tasks/{task['id']}/open_sale", json={})
    assert missing.status_code == 400
    assert missing.get_json()['success'] is False


def test_open_in_sale_builds_a_prefilled_link_for_every_sale_type(desk, clerk):
    app, admin = desk
    task = _delivered_task(admin, clerk)
    with app.app_context():
        db.session.add(Client(code='CL-OPEN-1', name='Open Sale Client'))
        db.session.commit()

    with app.app_context():
        client = Client.query.filter_by(code='CL-OPEN-1').one()
        # The task was snapshotted with a code, so no master lookup is needed.
        assert client.code

    from urllib.parse import parse_qs, urlsplit
    for key, category in SALE_CATEGORY_BY_KEY.items():
        resp = clerk.post(f"/tasker/api/tasks/{task['id']}/open_sale", json={'sale_type': key})
        assert resp.status_code == 200, resp.get_json()
        data = resp.get_json()
        assert data['success'] is True
        assert data['sale_type'] == key
        assert data['category'] == category
        assert data['label']
        query = parse_qs(urlsplit(data['url']).query)
        assert query['new_sale'] == ['1']
        assert query['sale_type'] == [category]
        assert query['task_no'] == [task['task_no']]
        assert query['client_code'] == ['C-1']
        assert 'task_no=' in data['url']

    with app.app_context():
        events = TaskerEvent.query.filter_by(task_id=task['id'], event='SALE_OPEN').all()
        assert len(events) == len(SALE_CATEGORY_BY_KEY)
        # The event carries Tasker's own short label, never a sales value.
        assert {e.detail for e in events} == {'Cash', 'Due', 'Booking', 'Booking + Due', 'Open Khata'}
        assert {e.by_user for e in events} == {'TaskerClerk'}


def test_open_in_sale_writes_no_sales_data(desk, clerk):
    from models import DirectSale, DirectSaleItem

    app, admin = desk
    with app.app_context():
        db.session.add(Client(code='C-1', name='Test Client'))
        db.session.commit()
        before = DirectSale.query.count()
        before_items = DirectSaleItem.query.count()

    task = _delivered_task(admin, clerk)
    resp = clerk.post(f"/tasker/api/tasks/{task['id']}/open_sale", json={'sale_type': 'booking'})
    assert resp.status_code == 200
    assert resp.get_json()['url'].startswith('/direct_sales?')

    with app.app_context():
        assert DirectSale.query.count() == before
        assert DirectSaleItem.query.count() == before_items
        # The only write is Tasker's own event row.
        assert TaskerEvent.query.filter_by(task_id=task['id'], event='SALE_OPEN').count() == 1


def test_board_exposes_sale_types_and_the_opened_mark(desk, clerk):
    app, admin = desk
    task = _delivered_task(admin, clerk)

    board = clerk.get('/tasker/api/board').get_json()
    assert board['can_open_sale'] is True
    assert [t['key'] for t in board['sale_types']] == list(SALE_CATEGORY_BY_KEY)
    # A plain user with Sales rights can hand off (the stage buttons are open
    # to any signed-in user, and so is the Sales screen for this account).
    row = board['tasks'][0]
    assert row['sale_open'] is None

    assert clerk.post(f"/tasker/api/tasks/{task['id']}/open_sale",
                      json={'sale_type': 'due'}).status_code == 200
    board = clerk.get('/tasker/api/board').get_json()
    mark = board['tasks'][0]['sale_open']
    assert mark['label'] == 'Due'
    assert mark['by_user'] == 'TaskerClerk'
    assert mark['at']

    # The latest hand-off wins (one grouped query, one mark per task).
    admin.post(f"/tasker/api/tasks/{task['id']}/open_sale", json={'sale_type': 'cash'})
    board = admin.get('/tasker/api/board').get_json()
    assert board['tasks'][0]['sale_open']['label'] == 'Cash'
    assert board['tasks'][0]['sale_open']['by_user'] == 'TaskerAdmin'


def test_open_in_sale_follows_the_sales_permission(desk, clerk):
    app, admin = desk
    task = _delivered_task(admin, clerk)
    clerk_id = None
    with app.app_context():
        user = User.query.filter_by(username='TaskerClerk').one()
        user.can_manage_sales = False
        db.session.commit()
        clerk_id = user.id
    assert clerk_id

    board = clerk.get('/tasker/api/board').get_json()
    assert board['can_open_sale'] is False

    denied = clerk.post(f"/tasker/api/tasks/{task['id']}/open_sale", json={'sale_type': 'cash'})
    assert denied.status_code == 403
    assert denied.get_json()['error'] == 'You cannot open Sales.'
    with app.app_context():
        assert TaskerEvent.query.filter_by(task_id=task['id'], event='SALE_OPEN').count() == 0

    # The admin still can (admin/root bypass the flag through _user_can).
    assert admin.get('/tasker/api/board').get_json()['can_open_sale'] is True


def _sales_fixture(tmp_path, monkeypatch):
    monkeypatch.setenv('APP_DB_PATH', str(tmp_path / 'sales-open.db'))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health.json'))
    monkeypatch.setenv('SECRET_KEY', 'tasker-open-sale-test')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'OpenSaleAdmin')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'open-sale-pass-1')
    app = create_app({'TESTING': True, 'INSTANCE_PATH': tmp_path / 'instance',
                      'ENABLE_BACKGROUND_WORKERS': False, 'DAILY_BACKUP_SCHEDULER': False,
                      'SESSION_COOKIE_SECURE': False})
    assert not app.config.get('AMS_BOOTSTRAP_ERROR')
    web = app.test_client()
    assert web.post('/login', data={'username': 'OpenSaleAdmin',
                                    'password': 'open-sale-pass-1'}).status_code == 302
    return app, web


def test_sales_screen_accepts_the_hand_off_link(tmp_path, monkeypatch):
    app, web = _sales_fixture(tmp_path, monkeypatch)
    task = _create(web, client_code='C-9', client_name='Handoff Client')
    _deliver(web, task['id'])

    resp = web.post(f"/tasker/api/tasks/{task['id']}/open_sale", json={'sale_type': 'cash'})
    assert resp.status_code == 200, resp.get_json()
    url = resp.get_json()['url']

    page = web.get(url)
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert '"category": "Cash"' in html
    assert f'Tasker {task["task_no"]}' in html
    assert 'Maple Cement 50kg' in html
    assert '"qty": "100"' in html
    # The resume path that opens the sheet is the page's existing one.
    assert '"mode": "add"' in html


def test_sales_page_ignores_a_broken_hand_off(tmp_path, monkeypatch):
    app, web = _sales_fixture(tmp_path, monkeypatch)

    bad = [
        '?new_sale=1&sale_type=NotAType&client_name=X',
        '?new_sale=1&sale_type=',                          # no type at all
        '?new_sale=1&sale_type=Cash',                      # no client at all
        '?new_sale=0&sale_type=Cash&client_name=X',
        '?sale_type=Cash&client_name=X',
    ]
    for query in bad:
        resp = web.get('/direct_sales' + query)
        assert resp.status_code == 200, query
        html = resp.get_data(as_text=True)
        assert '"mode": "add"' not in html, query

    # Junk items are simply dropped — the page still opens, the client and the
    # type are kept, and no material line is invented.
    for junk in ('not-json', '[1,2,3]', '%7B%7D'):
        resp = web.get('/direct_sales?new_sale=1&sale_type=Cash&client_name=X&items=' + junk)
        assert resp.status_code == 200, junk
        assert '"product_name": ""' not in resp.get_data(as_text=True)

    # A good link (category alias accepted) still prefills.
    resp = web.get('/direct_sales?new_sale=1&sale_type=credit&client_name=Ali&items='
                   '%5B%7B%22name%22%3A%22Tiles%22%2C%22qty%22%3A5%7D%5D')
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert '"category": "Credit Customer"' in html
    assert 'Tiles' in html


# ---------------------------------------------------------------------------
# Frozen delivery & note timing (clock stops on completion; before/after DL)
# ---------------------------------------------------------------------------
def test_compute_timing_formats_before_after_on_time_and_no_deadline():
    from datetime import datetime
    from blueprints.tasker._common import compute_timing

    dl = datetime(2026, 11, 29, 14, 0, 0)

    assert compute_timing(dl, None) is None

    no_dl = compute_timing(None, dl, verb='Delivered', include_total_mins=True)
    assert no_dl['state'] == 'no_deadline'
    assert no_dl['label'] == 'Delivered (no deadline)'

    exact = compute_timing(dl, dl, verb='Delivered', include_total_mins=True)
    assert exact['state'] == 'on_time'
    assert exact['diff_seconds'] == 0
    assert exact['diff_minutes'] == 0
    assert exact['label'] == 'Delivered on time'

    sec_early = compute_timing(dl, dl - timedelta(seconds=25), verb='Delivered', include_total_mins=True)
    assert sec_early['state'] == 'before'
    assert sec_early['diff_seconds'] == -25
    assert sec_early['label'] == 'Delivered 25 sec before deadline'

    sec_late = compute_timing(dl, dl + timedelta(seconds=15), verb='Delivered', include_total_mins=True)
    assert sec_late['state'] == 'after'
    assert sec_late['diff_seconds'] == 15
    assert sec_late['label'] == 'Delivered 15 sec after deadline'

    one_min = compute_timing(dl, dl - timedelta(minutes=1), verb='Delivered', include_total_mins=True)
    assert one_min['state'] == 'before'
    assert one_min['diff_minutes'] == -1
    assert one_min['label'] == 'Delivered 1 min before deadline'

    mins_early = compute_timing(dl, dl - timedelta(minutes=18), verb='Delivered', include_total_mins=True)
    assert mins_early['state'] == 'before'
    assert mins_early['abs_minutes'] == 18
    assert mins_early['diff_minutes'] == -18
    assert mins_early['label'] == 'Delivered 18 mins before deadline'

    mins_late = compute_timing(dl, dl + timedelta(minutes=12), verb='Delivered', include_total_mins=True)
    assert mins_late['state'] == 'after'
    assert mins_late['abs_minutes'] == 12
    assert mins_late['diff_minutes'] == 12
    assert mins_late['label'] == 'Delivered 12 mins after deadline'

    hours_early = compute_timing(dl, dl - timedelta(hours=1, minutes=15), verb='Delivered', include_total_mins=True)
    assert hours_early['state'] == 'before'
    assert hours_early['abs_minutes'] == 75
    assert hours_early['label'] == 'Delivered 1h 15m (75 mins) before deadline'

    note_hours = compute_timing(dl, dl - timedelta(hours=1, minutes=15), verb='Noted', include_total_mins=False)
    assert note_hours['label'] == 'Noted 1h 15m before deadline'

    days_late = compute_timing(dl, dl + timedelta(days=1, hours=2, minutes=5), verb='Delivered', include_total_mins=True)
    assert days_late['state'] == 'after'
    assert days_late['label'] == 'Delivered 1d 2h 5m after deadline'


def test_delivered_task_stops_timer_and_exposes_before_and_after_deadline(desk, clerk):
    app, admin = desk
    now = pk_model_now()

    # 1) Delivered BEFORE deadline (18 mins early)
    early_task = _create(
        admin,
        note_deadline_at=(now + timedelta(minutes=20)).isoformat(timespec='seconds'),
        delivery_deadline_at=(now + timedelta(minutes=18)).isoformat(timespec='seconds'),
    )
    assert early_task['delivery_timing'] is None
    assert early_task['note_timing'] is None

    # Mark NOTED -> note_timing freezes, delivery_timing stays None while pending
    noted_resp = clerk.post(f"/tasker/api/tasks/{early_task['id']}/action", json={'action': 'noted'})
    assert noted_resp.status_code == 200
    noted_data = noted_resp.get_json()['task']
    assert noted_data['note_timing']['state'] == 'before'
    assert 'before deadline' in noted_data['note_timing']['label']
    assert noted_data['delivery_timing'] is None

    # Finish delivery -> delivery_timing freezes with before-deadline summary
    for act in ('loaded', 'dispatched', 'delivered'):
        r = clerk.post(f"/tasker/api/tasks/{early_task['id']}/action",
                       json={'action': act, 'note': 'handed over' if act == 'delivered' else ''})
        assert r.status_code == 200

    # Pin exact stamps so we prove the timing stays frozen even after the
    # deadline has long passed in wall-clock time.
    with app.app_context():
        row = TaskerTask.query.get(early_task['id'])
        row.delivery_deadline_at = now - timedelta(hours=2)
        row.delivered_at = row.delivery_deadline_at - timedelta(minutes=18)
        db.session.commit()

    board = clerk.get('/tasker/api/board').get_json()
    early_row = next(t for t in board['tasks'] if t['id'] == early_task['id'])
    assert early_row['delivery_overdue'] is False
    assert early_row['delivery_timing']['state'] == 'before'
    assert early_row['delivery_timing']['abs_minutes'] == 18
    assert early_row['delivery_timing']['label'] == 'Delivered 18 mins before deadline'

    detail = clerk.get(f"/tasker/api/tasks/{early_task['id']}").get_json()
    assert detail['delivery_timing']['label'] == 'Delivered 18 mins before deadline'
    del_ev = [e for e in detail['events'] if e['event'] == 'DELIVERED'][-1]
    assert 'before deadline' in del_ev['detail']
    assert 'handed over' in del_ev['detail']

    # 2) Delivered AFTER deadline (25 mins late)
    late_task = _create(
        admin,
        note_deadline_at=(now - timedelta(minutes=40)).isoformat(timespec='seconds'),
        delivery_deadline_at=(now - timedelta(minutes=25)).isoformat(timespec='seconds'),
    )
    assert clerk.get('/tasker/api/alarm_state').get_json()['overdue_count'] >= 1
    _deliver(clerk, late_task['id'])
    # Alarm drops once delivered, while late timing stays recorded permanently.
    assert clerk.get('/tasker/api/alarm_state').get_json()['overdue_count'] == 0

    with app.app_context():
        row = TaskerTask.query.get(late_task['id'])
        row.delivery_deadline_at = now - timedelta(minutes=25)
        row.delivered_at = now
        db.session.commit()

    board = clerk.get('/tasker/api/board').get_json()
    late_row = next(t for t in board['tasks'] if t['id'] == late_task['id'])
    assert late_row['delivery_overdue'] is False
    assert late_row['delivery_timing']['state'] == 'after'
    assert late_row['delivery_timing']['abs_minutes'] == 25
    assert late_row['delivery_timing']['label'] == 'Delivered 25 mins after deadline'

    # 3) Delivered with NO deadline -> stopped neutral label
    no_dl_task = _create(admin, note_deadline_at=None, delivery_deadline_at=None)
    _deliver(clerk, no_dl_task['id'])
    no_dl_detail = clerk.get(f"/tasker/api/tasks/{no_dl_task['id']}").get_json()
    assert no_dl_detail['delivery_timing']['state'] == 'no_deadline'
    assert no_dl_detail['delivery_timing']['label'] == 'Delivered (no deadline)'


def test_tasker_page_has_theme_tokens_and_vivid_button_classes(desk):
    _, admin = desk
    html = admin.get('/tasker').get_data(as_text=True)
    assert 'tasker.js?v=10' in html
    assert 'html[data-theme="light"]' in html
    assert 'tk-timing-early' in html
    assert 'tk-timing-late' in html
    assert 'tk-btn-amber' in html
    assert 'tk-btn-sale' in html
    assert 'tk-btn-danger' in html
    # Inside the Tasker board block itself, no dim outline buttons remain.
    board_start = html.index('id="tkCleanBtn"')
    board_end = html.index('tasker.js?v=10')
    assert 'btn-outline-' not in html[board_start:board_end]



# ---------------------------------------------------------------------------
# Plan vs actual — the four stages against their planned times
# ---------------------------------------------------------------------------
def test_plan_splits_the_admin_window_into_three_equal_steps(desk):
    """Noted = note deadline, Loaded = +1/3, Dispatched = +2/3, Delivered = delivery."""
    _, admin = desk
    now = pk_model_now()
    note_dl = now + timedelta(hours=3)
    del_dl = note_dl + timedelta(hours=9)
    task = _create(admin, note_deadline_at=note_dl.isoformat(timespec='seconds'),
                   delivery_deadline_at=del_dl.isoformat(timespec='seconds'))

    rows = {r['key']: r for r in task['plan']['rows']}
    assert [r['key'] for r in task['plan']['rows']] == [
        'noted', 'loaded', 'dispatched', 'delivered']

    assert rows['noted']['planned_at'] == note_dl.strftime('%Y-%m-%dT%H:%M:%S')
    assert rows['loaded']['planned_at'] == (note_dl + timedelta(hours=3)).strftime('%Y-%m-%dT%H:%M:%S')
    assert rows['dispatched']['planned_at'] == (note_dl + timedelta(hours=6)).strftime('%Y-%m-%dT%H:%M:%S')
    assert rows['delivered']['planned_at'] == del_dl.strftime('%Y-%m-%dT%H:%M:%S')

    # The two middle steps are interpolated, the outer two are admin-set.
    assert rows['noted']['plan_derived'] is False
    assert rows['delivered']['plan_derived'] is False
    assert rows['loaded']['plan_derived'] is True
    assert rows['dispatched']['plan_derived'] is True

    assert task['plan']['window_seconds'] == 9 * 3600
    assert task['plan']['total_seconds'] is None  # nothing stamped yet
    assert all(r['actual_at'] is None and r['timing'] is None for r in task['plan']['rows'])
    assert rows['noted']['status'] == 'pending'


def test_plan_freezes_each_stage_against_its_own_planned_time(desk, clerk):
    """Every stage keeps its own before/after result and its own step duration."""
    app, admin = desk
    now = pk_model_now()
    note_dl = now - timedelta(hours=6)
    del_dl = now + timedelta(hours=3)
    task = _create(admin, note_deadline_at=note_dl.isoformat(timespec='seconds'),
                   delivery_deadline_at=del_dl.isoformat(timespec='seconds'))
    for act in ('noted', 'loaded', 'dispatched', 'delivered'):
        assert clerk.post(f"/tasker/api/tasks/{task['id']}/action",
                          json={'action': act}).status_code == 200

    # Hand-place the stamps: noted 10 mins late, loaded on plan, dispatched
    # 2h late, delivered 1h before the delivery deadline.
    plan = {r['key']: r['planned_at'] for r in
            clerk.get(f"/tasker/api/tasks/{task['id']}").get_json()['plan']['rows']}
    from datetime import datetime as _dt
    noted_at = _dt.fromisoformat(plan['noted']) + timedelta(minutes=10)
    loaded_at = _dt.fromisoformat(plan['loaded'])
    dispatched_at = _dt.fromisoformat(plan['dispatched']) + timedelta(hours=2)
    delivered_at = _dt.fromisoformat(plan['delivered']) - timedelta(hours=1)
    with app.app_context():
        row = TaskerTask.query.get(task['id'])
        row.noted_at = noted_at
        row.loaded_at = loaded_at
        row.dispatched_at = dispatched_at
        row.delivered_at = delivered_at
        db.session.commit()

    data = clerk.get(f"/tasker/api/tasks/{task['id']}").get_json()
    rows = {r['key']: r for r in data['plan']['rows']}

    assert rows['noted']['timing']['state'] == 'after'
    assert rows['noted']['timing']['short_label'] == '10 mins after deadline'
    assert rows['loaded']['timing']['state'] == 'on_time'
    assert rows['dispatched']['timing']['state'] == 'after'
    assert rows['dispatched']['timing']['short_label'] == '2h after deadline'
    assert rows['delivered']['timing']['state'] == 'before'
    assert rows['delivered']['timing']['abs_minutes'] == 60

    # Step durations are stamp-to-stamp (created -> noted -> loaded -> ...).
    assert rows['noted']['step_seconds'] is not None
    assert rows['loaded']['step_seconds'] == int(
        (loaded_at - noted_at).total_seconds())
    assert rows['dispatched']['step_seconds'] == int(
        (dispatched_at - loaded_at).total_seconds())
    assert rows['delivered']['step_seconds'] == int(
        (delivered_at - dispatched_at).total_seconds())
    assert all(r['status'] == 'done' for r in data['plan']['rows'])
    # Created -> delivered, measured from the real (sub-second) created stamp.
    with app.app_context():
        created_at = TaskerTask.query.get(task['id']).created_at
    assert abs(data['plan']['total_seconds'] - int(
        (delivered_at - created_at).total_seconds())) <= 1


def test_plan_flags_a_stage_whose_planned_time_passed_unstamped(desk, clerk):
    _, admin = desk
    now = pk_model_now()
    # Noted long ago, loaded never stamped, plan step already in the past.
    task = _create(admin,
                   note_deadline_at=(now - timedelta(hours=9)).isoformat(timespec='seconds'),
                   delivery_deadline_at=(now + timedelta(hours=3)).isoformat(timespec='seconds'))
    assert clerk.post(f"/tasker/api/tasks/{task['id']}/action",
                      json={'action': 'noted'}).status_code == 200

    board = clerk.get('/tasker/api/board').get_json()
    row = next(t for t in board['tasks'] if t['id'] == task['id'])
    rows = {r['key']: r for r in row['plan']['rows']}
    assert rows['noted']['status'] == 'done'
    # 12h window from -9h: loaded planned at -5h, dispatched at -1h — both
    # already in the past and not stamped -> late.  Delivered is still ahead.
    assert rows['loaded']['status'] == 'late'
    assert rows['loaded']['actual_at'] is None
    assert rows['dispatched']['status'] == 'late'
    assert rows['dispatched']['actual_at'] is None
    assert rows['delivered']['status'] == 'pending'


def test_plan_without_deadlines_is_empty_but_never_crashes(desk, clerk):
    _, admin = desk
    task = _create(admin, note_deadline_at=None, delivery_deadline_at=None)
    rows = {r['key']: r for r in task['plan']['rows']}
    assert all(r['planned_at'] is None for r in task['plan']['rows'])
    assert all(r['plan_derived'] is (r['key'] in ('loaded', 'dispatched'))
               for r in task['plan']['rows'])
    assert rows['noted']['status'] == 'no_plan'
    assert task['plan']['window_seconds'] is None

    # A backwards window (delivery before note) is treated as "no split", not
    # as a negative plan.
    now = pk_model_now()
    backwards = _create(admin,
                        note_deadline_at=(now + timedelta(hours=4)).isoformat(timespec='seconds'),
                        delivery_deadline_at=(now + timedelta(hours=1)).isoformat(timespec='seconds'))
    rows = {r['key']: r for r in backwards['plan']['rows']}
    assert rows['loaded']['planned_at'] is None
    assert rows['dispatched']['planned_at'] is None
    assert rows['noted']['planned_at'] is not None
    assert rows['delivered']['planned_at'] is not None
    assert backwards['plan']['window_seconds'] is None

    # A cancelled task stops the plan instead of calling it late.
    assert clerk.post(f"/tasker/api/tasks/{task['id']}/action",
                      json={'action': 'cancel', 'note': 'x'}).status_code == 403
    cancelled = admin.post(f"/tasker/api/tasks/{task['id']}/action",
                           json={'action': 'cancel', 'note': 'client walked'})
    assert cancelled.status_code == 200
    data = clerk.get(f"/tasker/api/tasks/{task['id']}").get_json()
    assert all(r['status'] in ('stopped', 'done') for r in data['plan']['rows'])


def test_plan_reaches_the_page_and_the_board_payload(desk, clerk):
    _, admin = desk
    task = _create(admin)
    board = clerk.get('/tasker/api/board').get_json()
    row = next(t for t in board['tasks'] if t['id'] == task['id'])
    assert row['plan']['rows'] and row['plan']['rows'][0]['key'] == 'noted'

    html = clerk.get('/tasker').get_data(as_text=True)
    assert 'tasker.js?v=10' in html
    assert '.tk-stage-strip' in html
    assert '.tk-plan-table' in html

    js = (__import__('pathlib').Path('static/tasker.js')).read_text(encoding='utf-8')
    for marker in ('function stageStrip(', 'function planTable(',
                   'tk-stage-strip', 'tk-plan-table', 'Plan vs actual'):
        assert marker in js
