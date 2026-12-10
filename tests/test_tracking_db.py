"""The isolated tracking database — the contract the owner asked for.

Tasker, Payment Promises and Client Follow Up are conversation-tracking
modules.  Their data must:

* live **separately** in the database — never inside the business database
  file, so it cannot mix with or disturb any other feature;
* travel **inside every backup file** (daily ``.db``, maintenance backups and
  ``.amsdb`` snapshots);
* be **cleared by a data wipe** (full wipe and the granular target);
* **come back on restore** — restoring a backup brings all three modules'
  rows back, and they are separated again immediately.

These tests pin that contract end to end.
"""
import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest

from app import create_app
from models import (
    Client,
    ClientFollowupNote,
    ClientFollowupTab,
    PaymentPromise,
    TaskerTask,
    User,
    db,
    pk_model_now,
)

TRACKING_TABLES = (
    "tasker_item", "tasker_event", "tasker_deadline_reset", "tasker_cleanup_log",
    "tasker_task", "tasker_setting", "payment_promise_event", "payment_promise",
    "client_followup_event", "client_followup_note", "client_followup_tab",
)


def _table_names(db_file):
    con = sqlite3.connect(str(db_file))
    try:
        return {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )}
    finally:
        con.close()


def _count(db_file, table):
    con = sqlite3.connect(str(db_file))
    try:
        return int(con.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
    finally:
        con.close()


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setenv('APP_DB_PATH', str(tmp_path / 'main.db'))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health.json'))
    monkeypatch.setenv('SECRET_KEY', 'tracking-db-tests')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'TrackingAdmin')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'tracking-admin-pass-1')
    monkeypatch.delenv('TRACKING_DB_PATH', raising=False)
    app = create_app({
        'TESTING': True,
        'INSTANCE_PATH': tmp_path / 'instance',
        'ENABLE_BACKGROUND_WORKERS': False,
        'DAILY_BACKUP_SCHEDULER': False,
        'SESSION_COOKIE_SECURE': False,
        'BACKUP_DIR': str(tmp_path / 'backups'),
        'MAINTENANCE_TEMP_DIR': str(tmp_path / 'maint-temp'),
    })
    assert not app.config.get('AMS_BOOTSTRAP_ERROR')
    admin = app.test_client()
    assert admin.post('/login', data={
        'username': 'TrackingAdmin',
        'password': 'tracking-admin-pass-1',
    }).status_code == 302
    return app, admin, tmp_path


def _csrf(client):
    with client.session_transaction() as sess:
        return sess.get('_csrf_token')


def _seed(app):
    """One row per module + one ordinary business row."""
    with app.app_context():
        promise = PaymentPromise(party_name='Example Supplier', party_type='Supplier',
                                 amount=1250, due_at=pk_model_now() + timedelta(hours=2),
                                 created_by='TrackingAdmin')
        tab = ClientFollowupTab(name='Clients', name_key='clients', slug='clients')
        note = ClientFollowupNote(tab=tab, note_no='FU-1', client_name='Bilal Traders',
                                  subject='Quoted 500 bags cement', follow_up_at=pk_model_now(),
                                  created_by='ADNAN AHMED')
        task = TaskerTask(task_no='T-1', client_name='Test Client', created_by='TrackingAdmin')
        client = Client(code='C-T1', name='Main DB Client')
        db.session.add_all([promise, tab, note, task, client])
        db.session.commit()
        return {'promise': promise.id, 'note': note.id, 'task': task.id}


# ---------------------------------------------------------------------------
# Physical separation
# ---------------------------------------------------------------------------
def test_registry_matches_models():
    """TRACKING_TABLES (file-level helper) == tables declared on the bind."""
    from full_db_sync.tracking import TRACKING_TABLES as REGISTRY

    assert set(REGISTRY) == set(TRACKING_TABLES)
    from models import db as models_db
    declared = set(models_db.metadatas['tracking'].tables)
    assert declared == set(REGISTRY)
    # ... and none of them may appear on the main bind.
    assert not (set(models_db.metadata.tables) & set(REGISTRY))


def test_data_lives_in_a_separate_database_file(desk):
    app, _, tmp_path = desk
    _seed(app)
    main = tmp_path / 'main.db'
    tracking = tmp_path / 'ams_tracking.db'
    assert tracking.is_file(), 'tracking database file must exist beside the main DB'

    main_tables = _table_names(main)
    assert not (set(TRACKING_TABLES) & main_tables), \
        'tracking tables must never live inside the business database'
    for table in TRACKING_TABLES:
        assert table in _table_names(tracking)

    assert _count(tracking, 'payment_promise') == 1
    assert _count(tracking, 'client_followup_note') == 1
    assert _count(tracking, 'tasker_task') == 1
    # The business row is in the main database — untouched by the modules.
    assert _count(main, 'client') == 1

    # ORM reads route to the right file transparently.
    with app.app_context():
        assert PaymentPromise.query.count() == 1
        assert ClientFollowupNote.query.count() == 1
        assert TaskerTask.query.count() == 1
        assert Client.query.count() == 1


def test_normal_boot_never_touches_tracking_data(desk):
    app, _, tmp_path = desk
    _seed(app)
    # Re-bootstrap against the same files (second boot) — the data stays.
    from app.services.schema import _bootstrap_database
    with app.app_context():
        _bootstrap_database()
        assert PaymentPromise.query.count() == 1
    assert _count(tmp_path / 'ams_tracking.db', 'payment_promise') == 1
    assert not (set(TRACKING_TABLES) & _table_names(tmp_path / 'main.db'))


# ---------------------------------------------------------------------------
# Legacy migration — embedded tables move out at boot
# ---------------------------------------------------------------------------
def test_boot_migrates_embedded_tables_into_tracking_file(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from models import db as models_db

    main = tmp_path / 'main.db'
    # Build a legacy single-file database: every table, tracking included.
    engine = create_engine(f'sqlite:///{main}')
    for metadata in models_db.metadatas.values():
        metadata.create_all(bind=engine)
    con = sqlite3.connect(str(main))
    con.execute(
        "INSERT INTO payment_promise (party_name, party_type, amount, due_at, note, status,"
        " created_at, created_by) VALUES ('Legacy Party', 'Supplier', 99, '2026-12-01',"
        " 'from an old backup', 'PENDING', '2026-12-01', 'OldAdmin')"
    )
    con.commit()
    con.close()
    engine.dispose()
    assert _count(main, 'payment_promise') == 1

    monkeypatch.setenv('APP_DB_PATH', str(main))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health.json'))
    monkeypatch.setenv('SECRET_KEY', 'migration-tests')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'MigrateAdmin')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'migrate-admin-pass-1')
    monkeypatch.delenv('TRACKING_DB_PATH', raising=False)
    app = create_app({
        'TESTING': True, 'INSTANCE_PATH': tmp_path / 'instance',
        'ENABLE_BACKGROUND_WORKERS': False, 'DAILY_BACKUP_SCHEDULER': False,
        'SESSION_COOKIE_SECURE': False,
    })
    assert not app.config.get('AMS_BOOTSTRAP_ERROR')

    # Embedded copy is gone from the main file; the row moved to the tracking
    # file and is readable through the ORM.
    assert not (set(TRACKING_TABLES) & _table_names(main))
    tracking = tmp_path / 'ams_tracking.db'
    assert _count(tracking, 'payment_promise') == 1
    with app.app_context():
        row = PaymentPromise.query.first()
        assert row is not None and row.party_name == 'Legacy Party'


def test_migration_archives_a_populated_tracking_file(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from models import db as models_db

    main = tmp_path / 'main.db'
    engine = create_engine(f'sqlite:///{main}')
    for metadata in models_db.metadatas.values():
        metadata.create_all(bind=engine)
    con = sqlite3.connect(str(main))
    con.execute(
        "INSERT INTO payment_promise (party_name, party_type, amount, due_at, note, status,"
        " created_at, created_by) VALUES ('Winner', 'Supplier', 5, '2026-12-01', '',"
        " 'PENDING', '2026-12-01', 'A')"
    )
    con.commit()
    con.close()
    engine.dispose()

    # A tracking file that already has rows must be archived, never destroyed.
    tracking = tmp_path / 'ams_tracking.db'
    engine_t = create_engine(f'sqlite:///{tracking}')
    models_db.metadatas['tracking'].create_all(bind=engine_t)
    con = sqlite3.connect(str(tracking))
    con.execute(
        "INSERT INTO payment_promise (party_name, party_type, amount, due_at, note, status,"
        " created_at, created_by) VALUES ('Archived', 'Supplier', 7, '2026-12-01', '',"
        " 'PENDING', '2026-12-01', 'B')"
    )
    con.commit()
    con.close()
    engine_t.dispose()

    monkeypatch.setenv('APP_DB_PATH', str(main))
    monkeypatch.setenv('AMS_SCHEMA_VERSION', 'v44')
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(tmp_path / 'health.json'))
    monkeypatch.setenv('SECRET_KEY', 'migration-tests-2')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'MigrateAdmin2')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'migrate-admin-pass-2')
    monkeypatch.delenv('TRACKING_DB_PATH', raising=False)
    app = create_app({
        'TESTING': True, 'INSTANCE_PATH': tmp_path / 'instance',
        'ENABLE_BACKGROUND_WORKERS': False, 'DAILY_BACKUP_SCHEDULER': False,
        'SESSION_COOKIE_SECURE': False,
    })
    assert not app.config.get('AMS_BOOTSTRAP_ERROR')

    assert _count(tracking, 'payment_promise') == 1
    con = sqlite3.connect(str(tracking))
    assert con.execute("SELECT party_name FROM payment_promise").fetchone()[0] == 'Winner'
    con.close()
    archives = list(tmp_path.glob('ams_tracking.archived-*.db'))
    assert archives, 'the replaced tracking file must be archived, not destroyed'
    assert _count(archives[0], 'payment_promise') == 1


# ---------------------------------------------------------------------------
# Backup carries it — wipe clears it — restore brings it back
# ---------------------------------------------------------------------------
def test_backup_carries_tracking_and_restore_brings_it_back(desk):
    app, _, tmp_path = desk
    _seed(app)
    from app.services.maintenance import create_backup, restore_backup, list_backups

    result = create_backup(app, reason='test')
    backup_dir = Path(result['path'])
    artifact = backup_dir / 'database.sqlite3'
    # ONE self-contained artifact carries the tracking tables too.
    artifact_tables = _table_names(artifact)
    for table in TRACKING_TABLES:
        assert table in artifact_tables
    assert _count(artifact, 'payment_promise') == 1
    assert _count(artifact, 'tasker_task') == 1

    # A full data wipe clears both stores.
    from app.services.full_wipe import wipe_all_business_data
    with app.app_context():
        wipe_all_business_data(db.session)
        db.session.commit()
    assert _count(tmp_path / 'ams_tracking.db', 'payment_promise') == 0
    assert _count(tmp_path / 'ams_tracking.db', 'client_followup_note') == 0
    assert _count(tmp_path / 'ams_tracking.db', 'tasker_task') == 0

    # Restore brings everything back — and separates the stores again.
    restore_backup(app, backup_dir)
    tracking = tmp_path / 'ams_tracking.db'
    main = tmp_path / 'main.db'
    assert _count(tracking, 'payment_promise') == 1
    assert _count(tracking, 'client_followup_note') == 1
    assert _count(tracking, 'tasker_task') == 1
    assert not (set(TRACKING_TABLES) & _table_names(main)), \
        'restore must re-separate the tracking tables out of the main file'
    assert _count(main, 'client') == 1
    with app.app_context():
        assert PaymentPromise.query.count() == 1


def test_daily_backup_file_carries_tracking_too(desk):
    app, _, tmp_path = desk
    _seed(app)
    from app.services.daily_backup import create_daily_backup

    with app.app_context():
        result = create_daily_backup(app, reason='test')
    backup_file = Path(result['path'])
    for table in TRACKING_TABLES:
        assert table in _table_names(backup_file)
    assert _count(backup_file, 'payment_promise') == 1
    assert _count(backup_file, 'client_followup_note') == 1
    assert _count(backup_file, 'user') >= 1  # credentials come along as before


def test_snapshot_roundtrip_restores_tracking_separately(desk, tmp_path, monkeypatch):
    app, _, base = desk
    _seed(app)
    from full_db_sync.engine import export_snapshot, import_snapshot, verify_snapshot

    main = base / 'main.db'
    tracking = base / 'ams_tracking.db'
    snap = base / 'snap.amsdb'
    report = export_snapshot(main, out_path=snap,
                             tracking_db_path=tracking, meta_extra={'requested_by': 'test'})
    assert report['ok']
    assert report['tracking'].get('payment_promise') == 1
    # The snapshot is one file that carries the tracking tables.
    assert 'payment_promise' in _table_names(snap)
    assert verify_snapshot(snap)['ok']

    # Import into a fresh instance: tracking rows land in ITS tracking file,
    # and its main database stays free of tracking tables.
    target_dir = base / 'restore-target'
    target_dir.mkdir()
    monkeypatch.setenv('APP_DB_PATH', str(target_dir / 'main.db'))
    monkeypatch.setenv('DB_HEALTH_SNAPSHOT_PATH', str(target_dir / 'health.json'))
    monkeypatch.setenv('SECRET_KEY', 'snapshot-target-tests')
    monkeypatch.setenv('DEFAULT_ADMIN_USER', 'SnapAdmin')
    monkeypatch.setenv('DEFAULT_ADMIN_PASSWORD', 'snap-admin-pass-1')
    monkeypatch.delenv('TRACKING_DB_PATH', raising=False)
    app2 = create_app({
        'TESTING': True, 'INSTANCE_PATH': target_dir / 'instance',
        'ENABLE_BACKGROUND_WORKERS': False, 'DAILY_BACKUP_SCHEDULER': False,
        'SESSION_COOKIE_SECURE': False,
    })
    assert not app2.config.get('AMS_BOOTSTRAP_ERROR')
    imp = import_snapshot(
        snap, target_dir / 'main.db', mode='clean_replace',
        backup_target=True, backup_dir=target_dir / 'import-backups',
        include_users=True, require_sidecar=False,
        tracking_db_path=target_dir / 'ams_tracking.db',
    )
    assert imp['ok']
    assert imp['tracking']['tables'].get('payment_promise') == 1
    assert not (set(TRACKING_TABLES) & _table_names(target_dir / 'main.db'))
    assert _count(target_dir / 'ams_tracking.db', 'payment_promise') == 1
    assert _count(target_dir / 'ams_tracking.db', 'tasker_task') == 1
    with app2.app_context():
        assert PaymentPromise.query.count() == 1
        assert ClientFollowupNote.query.count() == 1


# ---------------------------------------------------------------------------
# Wipes clear the tracking modules too
# ---------------------------------------------------------------------------
def test_full_wipe_clears_tracking_and_granular_target_works(desk):
    app, admin, tmp_path = desk
    _seed(app)

    # Granular: only the tracking target ticked.
    res = admin.post('/delete_selected_data', data={
        'confirm_text': 'DELETE SELECTED',
        'delete_targets': ['tracking'],
        '_csrf_token': _csrf(admin),
    })
    assert res.status_code == 302
    tracking = tmp_path / 'ams_tracking.db'
    assert _count(tracking, 'payment_promise') == 0
    assert _count(tracking, 'client_followup_note') == 0
    assert _count(tracking, 'tasker_task') == 0
    # Business data is untouched by the granular tracking wipe.
    assert _count(tmp_path / 'main.db', 'client') == 1

    # Re-seed, then the full wipe must clear the tracking store as well.
    _seed(app)
    from app.services.full_wipe import wipe_all_business_data
    with app.app_context():
        wipe_all_business_data(db.session)
        db.session.commit()
    assert _count(tracking, 'payment_promise') == 0
    assert _count(tracking, 'client_followup_note') == 0
    assert _count(tracking, 'tasker_task') == 0


def test_full_db_clean_all_data_clears_tracking(desk):
    app, _, tmp_path = desk
    _seed(app)
    from full_db_sync.engine import clean_all_data

    report = clean_all_data(tmp_path / 'main.db', backup=True,
                            backup_dir=tmp_path / 'clean-backups',
                            tracking_db_path=tmp_path / 'ams_tracking.db')
    assert report['ok']
    assert sum(report['tracking_deleted'].values()) >= 3
    assert _count(tmp_path / 'ams_tracking.db', 'payment_promise') == 0
    assert _count(tmp_path / 'ams_tracking.db', 'tasker_task') == 0
    assert _count(tmp_path / 'ams_tracking.db', 'client_followup_note') == 0


# ---------------------------------------------------------------------------
# Other features are not disturbed
# ---------------------------------------------------------------------------
def test_xlsx_full_raw_table_list_keeps_tracking_sheets(desk):
    """The legacy full-raw XLSX flow must still see the tracking tables."""
    from blueprints.import_export._common import all_sorted_tables
    names = {t.name for t in all_sorted_tables()}
    for table in TRACKING_TABLES:
        assert table in names
