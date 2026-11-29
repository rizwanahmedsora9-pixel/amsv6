"""Payment promises are isolated reminders, not financial transactions."""
from datetime import timedelta

import pytest
from werkzeug.security import generate_password_hash
from app import create_app
from models import db, pk_model_now, PaymentPromise, SidebarItem, User
from app.services.sidebar_nav import effective_layout


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setenv('APP_DB_PATH', str(tmp_path / 'promises.db'))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health.json'))
    monkeypatch.setenv('SECRET_KEY', 'promise-tests')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'PromiseAdmin')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'promise-admin-pass-1')
    app = create_app({'TESTING': True, 'INSTANCE_PATH': tmp_path / 'instance',
                      'ENABLE_BACKGROUND_WORKERS': False, 'DAILY_BACKUP_SCHEDULER': False,
                      'SESSION_COOKIE_SECURE': False})
    assert not app.config.get('AMS_BOOTSTRAP_ERROR')
    with app.app_context():
        db.session.add(User(username='PromiseClerk', password_hash=generate_password_hash('clerk-pass-1'), role='user', status='active'))
        db.session.commit()
    admin = app.test_client()
    clerk = app.test_client()
    admin.post('/login', data={'username': 'PromiseAdmin', 'password': 'promise-admin-pass-1'})
    clerk.post('/login', data={'username': 'PromiseClerk', 'password': 'clerk-pass-1'})
    return app, admin, clerk


def payload(**kw):
    data = {'party_name': 'Example Supplier', 'party_type': 'Supplier', 'amount': '1250.50',
            'due_at': (pk_model_now() + timedelta(hours=1)).isoformat(), 'note': 'Invoice promise'}
    data.update(kw)
    return data


def test_lifecycle_and_isolation(desk):
    app, admin, clerk = desk
    with app.app_context():
        # Snapshot non-tracker domain tables. The app-wide HTTP audit log records all successful writes.
        tables = [t for t in db.metadata.sorted_tables if not t.name.startswith('payment_promise') and t.name != 'audit_log']
        before = {t.name: db.session.execute(db.select(db.func.count()).select_from(t)).scalar() for t in tables}
    created = admin.post('/payment-promises/api/promises', json=payload()).get_json()['promise']
    id = created['id']
    assert created['amount'] == '1250.50'
    assert admin.get('/payment-promises/api/alarm_state').get_json()['overdue_count'] == 0
    with app.app_context():
        row = db.session.get(PaymentPromise, id)
        row.due_at = pk_model_now() - timedelta(minutes=1)
        db.session.commit()
    assert clerk.get('/payment-promises/api/alarm_state').get_json()['overdue_count'] == 1
    assert admin.get('/payment-promises/api/board').get_json()['promises'][0]['overdue']
    new_due = (pk_model_now() + timedelta(hours=2)).isoformat()
    assert clerk.post(f'/payment-promises/api/promises/{id}/reset', json={'due_at':new_due}).status_code == 403
    assert admin.post(f'/payment-promises/api/promises/{id}/reset', json={'due_at':new_due, 'reason':'Agreed'}).status_code == 200
    assert admin.get('/payment-promises/api/alarm_state').get_json()['overdue_count'] == 0
    assert clerk.post(f'/payment-promises/api/promises/{id}/complete', json={}).status_code == 200
    board = admin.get('/payment-promises/api/board').get_json()['promises'][0]
    assert board['status'] == 'COMPLETED' and board['completed_by'] == 'PromiseClerk'
    assert [e['action'] for e in board['events']] == ['CREATED', 'RESCHEDULED', 'COMPLETED']
    assert clerk.post(f'/payment-promises/api/promises/{id}/delete', json={'confirm':'DELETE'}).status_code == 403
    assert admin.post(f'/payment-promises/api/promises/{id}/delete', json={'confirm':'DELETE'}).status_code == 200
    with app.app_context():
        after = {t.name: db.session.execute(db.select(db.func.count()).select_from(t)).scalar() for t in tables}
        assert before == after


def test_validation_permissions_and_sidebar(desk):
    app, admin, clerk = desk
    assert app.test_client().get('/payment-promises/api/board').status_code in (302, 401)
    assert clerk.post('/payment-promises/api/promises', json=payload()).status_code == 403
    for changes in ({'amount':'NaN'}, {'amount':'-1'}, {'amount':'1.001'}, {'party_name':'  '},
                    {'party_type':'Other'}, {'due_at':'2000-01-01T12:00'}, {'due_at':'2030-01-01T12:00+05:00'}):
        assert admin.post('/payment-promises/api/promises', json=payload(**changes)).status_code == 400
    assert clerk.get('/payment-promises').status_code == 200
    with app.app_context():
        keys = [i['key'] for i in effective_layout()['items']]
        assert keys.index('payment_promises') == keys.index('tasker') + 1


def test_overdue_completion_and_existing_sidebar(desk):
    app, admin, clerk = desk
    promise = admin.post('/payment-promises/api/promises', json=payload(party_type='Party')).get_json()['promise']
    with app.app_context():
        row = db.session.get(PaymentPromise, promise['id'])
        row.due_at = pk_model_now() - timedelta(minutes=10)
        db.session.add(SidebarItem(key='tasker', sort_order=1))
        db.session.add(SidebarItem(key='dashboard', sort_order=2))
        db.session.commit()
        keys = [i['key'] for i in effective_layout()['items']]
        assert keys.index('payment_promises') == keys.index('tasker') + 1
    assert clerk.get('/payment-promises/api/alarm_state').get_json()['overdue_count'] == 1
    assert clerk.post(f"/payment-promises/api/promises/{promise['id']}/complete", json={}).status_code == 200
    assert clerk.get('/payment-promises/api/alarm_state').get_json()['overdue_count'] == 0
    assert admin.post(f"/payment-promises/api/promises/{promise['id']}/reset", json={'due_at': payload()['due_at']}).status_code == 400
    assert admin.post(f"/payment-promises/api/promises/{promise['id']}/delete", json={}).status_code == 400
