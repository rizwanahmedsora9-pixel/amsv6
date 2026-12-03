"""pages — split from import_export.py."""
from ._common import *  # noqa

@import_export_bp.route('/')
@login_required
def import_export_page():
    # Only some workbook tools need pandas; SQLite snapshots do not.
    pandas_unavailable = not _validate_pandas_installed()

    full_raw_import_enabled = str(
        os.environ.get('FULL_RAW_IMPORT_ENABLED', current_app.config.get('FULL_RAW_IMPORT_ENABLED', '0'))
    ).strip().lower() in ['1', 'true', 'on', 'yes']
    report_name = request.args.get('full_raw_import_report') or session.get('full_raw_import_report')
    report_meta = session.get('full_raw_import_report_meta')
    if report_name and report_meta and report_meta.get('name') == report_name:
        full_raw_import_report = report_meta
    elif report_name:
        full_raw_import_report = {'name': report_name, 'created_at': None}
    else:
        full_raw_import_report = None

    full_db_sync_enabled = str(
        os.environ.get('FULL_DB_SYNC_ENABLED', current_app.config.get('FULL_DB_SYNC_ENABLED', '1'))
    ).strip().lower() in ['1', 'true', 'on', 'yes']
    full_db_report_name = (request.args.get('full_db_import_report')
                           or session.get('full_db_import_report'))
    full_db_report_meta = session.get('full_db_import_report_meta')
    if full_db_report_name and full_db_report_meta and full_db_report_meta.get('name') == full_db_report_name:
        full_db_import_report = full_db_report_meta
    elif full_db_report_name:
        # Session cookie lost (e.g. user table was replaced and the browser
        # dropped the cookie, or the flash was consumed by a login bounce).
        # The report JSON on disk is the source of truth — rebuild the
        # summary from it so the PASS banner still shows after redirect.
        full_db_import_report = {'name': full_db_report_name, 'created_at': None}
        try:
            from pathlib import Path as _P
            from app.services.import_artifacts import reports_dir as _reports_dir
            _safe = _P(full_db_report_name).name
            if _safe == full_db_report_name and _safe.endswith('.json'):
                _rp = _P(_reports_dir()) / _safe
                if _rp.exists():
                    import json as _json
                    _rep = _json.loads(_rp.read_text(encoding='utf-8'))
                    full_db_import_report = {
                        'name': full_db_report_name,
                        'created_at': _rep.get('imported_at'),
                        'mode': _rep.get('mode'),
                        'status': _rep.get('verification'),
                        'integrity': _rep.get('integrity'),
                        'fk_violations': _rep.get('fk_violations'),
                        'rows_deleted': _rep.get('rows_deleted_total'),
                        'rows_inserted': _rep.get('rows_inserted_total'),
                        'tables_shared': _rep.get('tables_shared'),
                        'source_file': _P(str(_rep.get('source_path') or '')).name,
                        'backup_path': _rep.get('backup_path'),
                        'count_mismatches': _rep.get('count_mismatches'),
                        'unique_indexes_lost': [
                            str(i.get('name')) for i in (_rep.get('unique_indexes_lost') or [])
                        ],
                        'unique_indexes_recreated': _rep.get('unique_indexes_recreated') or [],
                    }
        except Exception:
            pass
    else:
        full_db_import_report = None
    tenants = []
    export_modules = [
        {'key': key, 'label': cfg['label'], 'tables': cfg['tables']}
        for key, cfg in EXPORT_MODULES.items()
    ]
    return render_template(
        'import_export_new.html',
        pandas_unavailable=pandas_unavailable,
        full_raw_import_enabled=full_raw_import_enabled,
        full_raw_import_report=full_raw_import_report,
        tenants=tenants,
        export_modules=export_modules,
        full_db_sync_enabled=full_db_sync_enabled,
        full_db_import_report=full_db_import_report,
    )

