"""Tasker — JSON API: board, workflow actions, deadlines, alarm, lookups.

Read-only master lookups (clients / materials) live here purely for the combo
boxes.  Every mutation writes ONLY tasker_* tables.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from flask import current_app, jsonify, request
from flask_login import login_required, current_user
from sqlalchemy.exc import IntegrityError

from models import (
    TaskerCleanupLog,
    TaskerDeadlineReset,
    TaskerEvent,
    TaskerItem,
    TaskerSetting,
    TaskerTask,
    db,
    pk_model_now,
)

from ._common import (
    SALE_TYPES,
    SALE_TYPE_BY_KEY,
    SALE_TYPE_ERROR,
    STAGE_ORDER,
    TERMINAL_STATUSES,
    build_sale_url,
    can_open_sale,
    cleanup_to_dict,
    compute_timing,
    delete_tasks,
    event_to_dict,
    get_or_create_settings,
    is_admin,
    iso,
    log_event,
    next_task_no,
    parse_deadline,
    require_admin,
    reset_to_dict,
    run_auto_clean,
    search_clients,
    search_materials,
    settings_dict,
    sync_alarms,
    tasker_bp,
    task_to_dict,
)

# action name -> (from statuses, to status, stamp field)
_STAGE_ACTIONS = {
    'noted': (('NEW',), 'NOTED', 'noted'),
    'loaded': (('NOTED',), 'LOADED', 'loaded'),
    'dispatched': (('LOADED',), 'DISPATCHED', 'dispatched'),
    'delivered': (('DISPATCHED',), 'DELIVERED', 'delivered'),
}


# ---------------------------------------------------------------------------
# Board / alarm reads
# ---------------------------------------------------------------------------
def _board_query():
    return TaskerTask.query.order_by(
        TaskerTask.status.in_(TERMINAL_STATUSES).asc(),
        TaskerTask.delivery_deadline_at.is_(None).asc(),
        TaskerTask.delivery_deadline_at.asc(),
        TaskerTask.created_at.desc(),
    )


@tasker_bp.route('/api/board')
@login_required
def api_board():
    """Total list + counters.  Also syncs alarm transitions (tasker_* only)."""
    now = pk_model_now()
    # Auto-clean runs before the list is loaded so a freshly removed task does
    # not flash on screen for one poll.  Only closed tasks can ever be removed.
    try:
        auto_clean = run_auto_clean(now=now)
    except Exception:
        db.session.rollback()
        logging.getLogger('tasker').exception('Tasker auto-clean sweep failed')
        auto_clean = {'deleted': 0, 'skipped': 'error'}
    tasks = _board_query().all()
    for t in tasks:
        sync_alarms(t, now=now)

    flt = (request.args.get('filter') or 'all').strip().lower()
    q = (request.args.get('q') or '').strip().lower()

    def _match(t):
        if flt == 'active' and t.status in TERMINAL_STATUSES:
            return False
        if flt == 'overdue' and not (t.note_alarm_on or t.delivery_alarm_on):
            return False
        if flt == 'done' and t.status != 'DELIVERED':
            return False
        if flt == 'cancelled' and t.status != 'CANCELLED':
            return False
        if q:
            hay = ' '.join(
                [t.task_no or '', t.client_name or '', t.client_code or '']
                + [i.material_name or '' for i in (t.items or [])]
            ).lower()
            if q not in hay:
                return False
        return True

    visible = [t for t in tasks if _match(t)]

    # Latest "opened in Sale" hand-off per task — ONE grouped query for the
    # visible ids (never an N+1), read straight from tasker_event.
    sale_open = {}
    visible_ids = [t.id for t in visible]
    if visible_ids:
        latest = (
            db.session.query(
                TaskerEvent.task_id,
                db.func.max(TaskerEvent.id).label('last_id'),
            )
            .filter(
                TaskerEvent.event == 'SALE_OPEN',
                TaskerEvent.task_id.in_(visible_ids),
            )
            .group_by(TaskerEvent.task_id)
            .subquery()
        )
        rows = (
            db.session.query(TaskerEvent)
            .join(latest, TaskerEvent.id == latest.c.last_id)
            .all()
        )
        for ev in rows:
            sale_open[ev.task_id] = {
                'label': (ev.detail or '').strip() or 'Sale',
                'by_user': ev.by_user or '',
                'at': iso(ev.at),
            }

    counts = {s: 0 for s in STAGE_ORDER}
    counts['CANCELLED'] = 0
    overdue = 0
    overdue_tasks = []
    for t in tasks:
        counts[t.status] = counts.get(t.status, 0) + 1
        if t.note_alarm_on or t.delivery_alarm_on:
            overdue += 1
            kinds = []
            if t.note_alarm_on:
                kinds.append('NOTE')
            if t.delivery_alarm_on:
                kinds.append('DELIVERY')
            overdue_tasks.append({
                'task_no': t.task_no,
                'client_name': t.client_name or '',
                'kinds': kinds,
            })

    db.session.commit()
    return jsonify({
        'now': now.isoformat(timespec='seconds'),
        'is_admin': is_admin(),
        'can_open_sale': can_open_sale(),
        'sale_types': [
            {'key': t.key, 'label': t.label, 'hint': t.hint, 'paid': t.paid}
            for t in SALE_TYPES
        ],
        'cleanup': {
            'deleted': int((auto_clean or {}).get('deleted') or 0),
            'skipped': (auto_clean or {}).get('skipped'),
        },
        'overdue_tasks': overdue_tasks,
        'counters': {
            'total': len(tasks),
            'new': counts.get('NEW', 0),
            'noted': counts.get('NOTED', 0),
            'loaded': counts.get('LOADED', 0),
            'dispatched': counts.get('DISPATCHED', 0),
            'delivered': counts.get('DELIVERED', 0),
            'cancelled': counts.get('CANCELLED', 0),
            'overdue': overdue,
        },
        'tasks': [
            dict(task_to_dict(t), sale_open=sale_open.get(t.id))
            for t in visible
        ],
    })


# ---------------------------------------------------------------------------
# Open in Sale (PART B) — asks for the sale type, then hands the cashier a
# prefilled link to the existing Sales screen.  This endpoint writes exactly one
# tasker_event('SALE_OPEN') row and nothing else — no sale, no draft, no stock,
# no ledger, no session.
# ---------------------------------------------------------------------------
@tasker_bp.route('/api/tasks/<int:task_id>/open_sale', methods=['POST'])
@login_required
def api_task_open_sale(task_id):
    if not can_open_sale():
        return jsonify({'success': False, 'error': 'You cannot open Sales.'}), 403

    task = TaskerTask.query.get_or_404(task_id)
    if task.status != 'DELIVERED':
        return jsonify({
            'success': False,
            'error': 'Only a DELIVERED task can be opened in Sale.',
        }), 400

    payload = request.get_json(silent=True) or {}
    key = str(payload.get('sale_type') or '').strip().lower()
    sale_type = SALE_TYPE_BY_KEY.get(key)
    if sale_type is None:
        return jsonify({'success': False, 'error': SALE_TYPE_ERROR}), 400

    now = pk_model_now()
    try:
        url = build_sale_url(task, sale_type)
    except Exception:
        db.session.rollback()
        logging.getLogger('tasker').exception('Tasker open_sale link build failed')
        return jsonify({
            'success': False,
            'error': 'Could not build the Sales link. Try again.',
        }), 500

    log_event(task, 'SALE_OPEN', sale_type.label)
    db.session.commit()
    return jsonify({
        'success': True,
        'sale_type': sale_type.key,
        'label': sale_type.label,
        'category': sale_type.category,
        'url': url,
        'task': dict(task_to_dict(task), sale_open={
            'label': sale_type.label,
            'by_user': current_user.username or '',
            'at': iso(now),
        }),
    })


@tasker_bp.route('/api/alarm_state')
@login_required
def api_alarm_state():
    """Cheap poll for the global alarm widget.

    The alarm read itself is read-only, but this poll runs on every AMS page,
    so it doubles as the trigger for the tasker auto-clean sweep (throttled to
    once per process every few minutes, and only when an admin enabled it).
    """
    now = pk_model_now()
    try:
        run_auto_clean(now=now)
    except Exception:
        db.session.rollback()
        logging.getLogger('tasker').exception('Tasker auto-clean poll failed')
    rows = TaskerTask.query.filter(
        TaskerTask.status.notin_(TERMINAL_STATUSES)
    ).all()
    tripped = []
    note_n = delivery_n = 0
    for t in rows:
        if t.note_deadline_at and t.status == 'NEW' and now > t.note_deadline_at:
            note_n += 1
            tripped.append({'task_no': t.task_no, 'client_name': t.client_name,
                            'kind': 'NOTE', 'overdue_since': t.note_deadline_at.isoformat(timespec='seconds')})
        if t.delivery_deadline_at and now > t.delivery_deadline_at:
            delivery_n += 1
            tripped.append({'task_no': t.task_no, 'client_name': t.client_name,
                            'kind': 'DELIVERY', 'overdue_since': t.delivery_deadline_at.isoformat(timespec='seconds')})
    return jsonify({
        'now': now.isoformat(timespec='seconds'),
        'overdue_count': note_n + delivery_n,
        'note_count': note_n,
        'delivery_count': delivery_n,
        'tasks': tripped,
    })


@tasker_bp.route('/api/tasks/<int:task_id>')
@login_required
def api_task_detail(task_id):
    task = TaskerTask.query.get_or_404(task_id)
    data = task_to_dict(task)
    data['events'] = [event_to_dict(e) for e in task.events]
    data['deadline_resets'] = [reset_to_dict(r) for r in task.deadline_resets]
    return jsonify(data)


# ---------------------------------------------------------------------------
# Read-only combo lookups
# ---------------------------------------------------------------------------
@tasker_bp.route('/api/clients/search')
@login_required
def api_clients_search():
    return jsonify(search_clients(request.args.get('q', '')))


@tasker_bp.route('/api/materials/search')
@login_required
def api_materials_search():
    return jsonify(search_materials(request.args.get('q', '')))


# ---------------------------------------------------------------------------
# Create (admin only)
# ---------------------------------------------------------------------------
def _task_for_request(request_id):
    """The task a previous create with this request_id produced, if any."""
    since = pk_model_now() - timedelta(days=1)
    ev = (TaskerEvent.query
          .filter(TaskerEvent.event == 'CREATED',
                  TaskerEvent.at >= since,
                  TaskerEvent.detail.like(f'%; req:{request_id}%'))
          .order_by(TaskerEvent.id.desc()).first())
    return TaskerTask.query.get(ev.task_id) if ev else None


@tasker_bp.route('/api/tasks', methods=['POST'])
@login_required
def api_create_task():
    guard = require_admin()
    if guard is not None:
        return guard

    payload = request.get_json(silent=True) or {}
    client_name = str(payload.get('client_name') or '').strip()
    if not client_name:
        return jsonify({'success': False, 'error': 'Client is required.'}), 400

    raw_items = payload.get('items') or []
    items = []
    for idx, raw in enumerate(raw_items, start=1):
        name = str((raw or {}).get('material_name') or '').strip()
        if not name:
            continue
        try:
            qty = float((raw or {}).get('qty') or 0)
        except (TypeError, ValueError):
            return jsonify({'success': False,
                            'error': f'Item {idx}: invalid quantity.'}), 400
        items.append({
            'material_ref_id': (raw or {}).get('material_ref_id'),
            'material_code': str((raw or {}).get('material_code') or '').strip(),
            'material_name': name,
            'qty': qty,
            'unit': str((raw or {}).get('unit') or '').strip(),
            'warranty': str((raw or {}).get('warranty') or '').strip(),
            'note': str((raw or {}).get('note') or '').strip(),
        })
    if not items:
        return jsonify({'success': False, 'error': 'At least one item is required.'}), 400

    try:
        note_dl = parse_deadline(payload.get('note_deadline_at'))
        del_dl = parse_deadline(payload.get('delivery_deadline_at'))
    except ValueError as exc:
        return jsonify({'success': False, 'error': str(exc)}), 400

    # Double-submit guard: the modal sends one request_id per opening.  If the
    # same id already created a task (double click, or a retry after a slow or
    # failed response), return that task instead of creating a second one.
    request_id = str(payload.get('request_id') or '').strip()[:64]
    if request_id:
        earlier = _task_for_request(request_id)
        if earlier is not None:
            return jsonify({'success': True, 'duplicate': True,
                            'task': task_to_dict(earlier)})

    task = TaskerTask(
        task_no=next_task_no(),
        client_ref_id=payload.get('client_ref_id'),
        client_code=str(payload.get('client_code') or '').strip(),
        client_name=client_name,
        status='NEW',
        note_deadline_at=note_dl,
        delivery_deadline_at=del_dl,
        task_note=str(payload.get('task_note') or '').strip(),
        created_by=current_user.username,
        created_at=pk_model_now(),
    )
    db.session.add(task)
    try:
        db.session.flush()
    except IntegrityError:
        # Two admins can create a task in the same instant and both take the
        # same next number.  The UNIQUE index on task_no rejects the second
        # insert; take the next number and try once more.
        db.session.rollback()
        task.task_no = next_task_no()
        db.session.add(task)
        db.session.flush()
    for idx, raw in enumerate(items, start=1):
        db.session.add(TaskerItem(task_id=task.id, line_no=idx, **raw))
    detail = f"{len(items)} item(s); note DL={note_dl}; delivery DL={del_dl}"
    if request_id:
        detail += f"; req:{request_id}"
    log_event(task, 'CREATED', detail)
    sync_alarms(task, commit=False)
    db.session.commit()
    return jsonify({'success': True, 'task': task_to_dict(task)})


# ---------------------------------------------------------------------------
# Workflow actions (stage buttons: any signed-in user; cancel/reopen: admin)
# ---------------------------------------------------------------------------
@tasker_bp.route('/api/tasks/<int:task_id>/action', methods=['POST'])
@login_required
def api_task_action(task_id):
    task = TaskerTask.query.get_or_404(task_id)
    payload = request.get_json(silent=True) or {}
    action = str(payload.get('action') or '').strip().lower()
    note = str(payload.get('note') or '').strip()
    now = pk_model_now()

    if action in _STAGE_ACTIONS:
        allowed_from, to_status, stamp = _STAGE_ACTIONS[action]
        if task.status not in allowed_from:
            return jsonify({
                'success': False,
                'error': f'Cannot mark {to_status} while task is {task.status}.',
            }), 400
        task.status = to_status
        setattr(task, f'{stamp}_by', current_user.username)
        setattr(task, f'{stamp}_at', now)
        event_detail = note
        if action == 'delivered':
            if note:
                task.delivered_note = note[:300]
            timing = compute_timing(
                task.delivery_deadline_at, now, verb='Delivered', include_total_mins=True
            )
            if timing and timing.get('label'):
                event_detail = f"{timing['label']} — {note}" if note else timing['label']
        elif action == 'noted' and task.note_deadline_at:
            timing = compute_timing(
                task.note_deadline_at, now, verb='Noted', include_total_mins=False
            )
            if timing and timing.get('label'):
                event_detail = f"{timing['label']} — {note}" if note else timing['label']
        log_event(task, to_status, event_detail)
    elif action == 'cancel':
        if not is_admin():
            return jsonify({'success': False, 'error': 'Admin only.'}), 403
        if task.status in TERMINAL_STATUSES:
            return jsonify({'success': False,
                            'error': f'Cannot cancel a {task.status} task.'}), 400
        task.status_before_cancel = task.status
        task.status = 'CANCELLED'
        task.cancelled_by = current_user.username
        task.cancelled_at = now
        task.cancel_reason = note[:300]
        log_event(task, 'CANCELLED', note)
    elif action == 'reopen':
        if not is_admin():
            return jsonify({'success': False, 'error': 'Admin only.'}), 403
        if task.status != 'CANCELLED':
            return jsonify({'success': False,
                            'error': 'Only a cancelled task can be reopened.'}), 400
        task.status = task.status_before_cancel or 'NEW'
        task.status_before_cancel = None
        task.cancelled_by = None
        task.cancelled_at = None
        log_event(task, 'REOPENED', note)
    else:
        return jsonify({'success': False, 'error': f'Unknown action: {action!r}'}), 400

    sync_alarms(task, now=now, commit=False)
    db.session.commit()
    return jsonify({'success': True, 'task': task_to_dict(task)})


# ---------------------------------------------------------------------------
# Deadline reset (admin only) — "admin saw it and set a new time manually"
# ---------------------------------------------------------------------------
@tasker_bp.route('/api/tasks/<int:task_id>/reset_deadline', methods=['POST'])
@login_required
def api_task_reset_deadline(task_id):
    guard = require_admin()
    if guard is not None:
        return guard

    task = TaskerTask.query.get_or_404(task_id)
    payload = request.get_json(silent=True) or {}
    reason = str(payload.get('reason') or '').strip()
    now = pk_model_now()
    touched = False

    for kind, field in (('NOTE', 'note_deadline_at'), ('DELIVERY', 'delivery_deadline_at')):
        if field not in payload:
            continue
        try:
            new_dl = parse_deadline(payload.get(field))
        except ValueError as exc:
            return jsonify({'success': False, 'error': str(exc)}), 400
        if new_dl is not None and new_dl <= now:
            return jsonify({'success': False,
                            'error': 'The new deadline must be in the future.'}), 400
        old_dl = getattr(task, field)
        if new_dl == old_dl:
            continue
        setattr(task, field, new_dl)
        task.deadline_reset_count = (task.deadline_reset_count or 0) + 1
        db.session.add(TaskerDeadlineReset(
            task_id=task.id,
            kind=kind,
            old_deadline=old_dl,
            new_deadline=new_dl,
            by_user=current_user.username,
            at=now,
            reason=reason[:200],
        ))
        log_event(task, 'DEADLINE_RESET',
                  f'{kind}: {old_dl} -> {new_dl}' + (f' ({reason})' if reason else ''))
        touched = True

    if not touched:
        return jsonify({'success': False,
                        'error': 'Nothing to reset — provide a new note or delivery deadline.'}), 400

    sync_alarms(task, now=now, commit=False)
    db.session.commit()
    return jsonify({'success': True, 'task': task_to_dict(task)})


# ---------------------------------------------------------------------------
# Cleanup / auto-clean (admin only) — permanent delete of any task, including
# DELIVERED and CANCELLED ones.  Every removal is recorded in tasker_cleanup_log.
# ---------------------------------------------------------------------------
def _as_bool(value, default=False):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ('1', 'true', 'yes', 'on')


def _confirm_delete(payload):
    return str((payload or {}).get('confirm') or '').strip().upper() == 'DELETE'


@tasker_bp.route('/api/settings', methods=['GET'])
@login_required
def api_get_settings():
    guard = require_admin()
    if guard is not None:
        return guard
    row = TaskerSetting.query.get(1)
    recent = (
        TaskerCleanupLog.query
        .order_by(TaskerCleanupLog.id.desc())
        .limit(12)
        .all()
    )
    return jsonify({
        'success': True,
        'settings': settings_dict(row),
        'recent_cleanups': [cleanup_to_dict(c) for c in recent],
    })


@tasker_bp.route('/api/settings', methods=['POST'])
@login_required
def api_save_settings():
    guard = require_admin()
    if guard is not None:
        return guard

    payload = request.get_json(silent=True) or {}
    raw_days = payload.get('auto_clean_days')
    try:
        days = int(float(raw_days)) if raw_days is not None and str(raw_days).strip() else 30
    except (TypeError, ValueError):
        return jsonify({'success': False,
                        'error': 'Auto-clean days must be a whole number.'}), 400
    if not 1 <= days <= 3650:
        return jsonify({'success': False,
                        'error': 'Auto-clean days must be between 1 and 3650.'}), 400

    row = get_or_create_settings()
    row.auto_clean_enabled = _as_bool(payload.get('auto_clean_enabled'), False)
    row.auto_clean_days = days
    row.auto_clean_include_cancelled = _as_bool(
        payload.get('auto_clean_include_cancelled'), True
    )
    row.updated_by = current_user.username
    db.session.commit()
    # New switches should take effect on the very next poll, not after the
    # throttle window of a previous sweep.
    current_app.extensions.pop('tasker_auto_clean', None)
    return jsonify({'success': True, 'settings': settings_dict(row)})


@tasker_bp.route('/api/tasks/<int:task_id>/delete', methods=['POST'])
@login_required
def api_task_delete(task_id):
    """Admin-only permanent delete — works for every status, DELIVERED too."""
    guard = require_admin()
    if guard is not None:
        return guard
    payload = request.get_json(silent=True) or {}
    if not _confirm_delete(payload):
        return jsonify({'success': False,
                        'error': 'Type DELETE to confirm this permanent deletion.'}), 400

    task = TaskerTask.query.get_or_404(task_id)
    data = task_to_dict(task)
    summary = delete_tasks(
        [task], mode='MANUAL', by_user=current_user.username,
        reason=str(payload.get('reason') or '').strip(),
    )[0]
    db.session.commit()
    return jsonify({'success': True, 'deleted': summary, 'task': data})


@tasker_bp.route('/api/tasks/bulk_delete', methods=['POST'])
@login_required
def api_tasks_bulk_delete():
    """Admin-only permanent delete of the ticked rows (any status)."""
    guard = require_admin()
    if guard is not None:
        return guard
    payload = request.get_json(silent=True) or {}
    if not _confirm_delete(payload):
        return jsonify({'success': False,
                        'error': 'Type DELETE to confirm this permanent deletion.'}), 400

    raw_ids = payload.get('task_ids')
    if isinstance(raw_ids, (int, str)):
        raw_ids = [raw_ids]
    if not isinstance(raw_ids, list) or not raw_ids:
        return jsonify({'success': False, 'error': 'No tasks selected.'}), 400
    ids = set()
    for raw in raw_ids:
        try:
            ids.add(int(raw))
        except (TypeError, ValueError):
            return jsonify({'success': False,
                            'error': f'Invalid task id: {raw!r}'}), 400
    if len(ids) > 200:
        return jsonify({'success': False,
                        'error': 'Select at most 200 tasks at once.'}), 400

    rows = TaskerTask.query.filter(TaskerTask.id.in_(ids)).all()
    deleted = delete_tasks(
        rows, mode='BULK', by_user=current_user.username,
        reason=str(payload.get('reason') or '').strip(),
    )
    db.session.commit()
    return jsonify({
        'success': True,
        'deleted': len(deleted),
        'tasks': deleted,
        'missing': sorted(ids - {d['id'] for d in deleted}),
    })


@tasker_bp.route('/api/cleanup', methods=['POST'])
@login_required
def api_cleanup():
    """Admin-only age sweep over closed tasks (dry run or real delete)."""
    guard = require_admin()
    if guard is not None:
        return guard

    payload = request.get_json(silent=True) or {}
    raw_statuses = payload.get('statuses')
    if raw_statuses is None:
        statuses = ['DELIVERED', 'CANCELLED']
    else:
        if isinstance(raw_statuses, str):
            raw_statuses = [raw_statuses]
        statuses = sorted({
            str(s).strip().upper() for s in (raw_statuses or [])
            if str(s).strip().upper() in TERMINAL_STATUSES
        })
    if not statuses:
        return jsonify({'success': False,
                        'error': 'Choose at least one closed status.'}), 400

    try:
        days = int(float(payload.get('older_than_days', 30)))
    except (TypeError, ValueError):
        return jsonify({'success': False,
                        'error': 'Days must be a whole number.'}), 400
    if not 0 <= days <= 3650:
        return jsonify({'success': False,
                        'error': 'Days must be between 0 and 3650.'}), 400

    dry_run = _as_bool(payload.get('dry_run'), False)
    if not dry_run and not _confirm_delete(payload):
        return jsonify({'success': False,
                        'error': 'Type DELETE to confirm this permanent deletion.'}), 400

    now = pk_model_now()
    cutoff = now - timedelta(days=days)
    rows = (
        TaskerTask.query
        .filter(TaskerTask.status.in_(statuses))
        .filter(db.func.coalesce(TaskerTask.updated_at, TaskerTask.created_at) <= cutoff)
        .order_by(TaskerTask.id.asc())
        .limit(500)
        .all()
    )
    summary = [{
        'id': t.id,
        'task_no': t.task_no,
        'client_name': t.client_name or '',
        'status': t.status,
        'updated_at': t.updated_at.isoformat(timespec='seconds') if t.updated_at else None,
    } for t in rows]

    deleted = []
    if not dry_run and rows:
        deleted = delete_tasks(
            rows, mode='CLEANUP', by_user=current_user.username,
            reason=str(payload.get('reason') or '').strip(),
        )
        db.session.commit()

    return jsonify({
        'success': True,
        'dry_run': dry_run,
        'statuses': statuses,
        'older_than_days': days,
        'matched': len(rows),
        'deleted': len(deleted),
        'tasks': summary,
    })
