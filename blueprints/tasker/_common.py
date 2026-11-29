"""Tasker — shared helpers for the isolated tracking board.

Everything here touches ONLY ``tasker_*`` tables (plus read-only SELECTs of
Client / Material for the combo lookups).  Nothing in this module imports or
writes sales, delivery, billing, stock or cash code.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta
from typing import NamedTuple
from urllib.parse import urlencode

from flask import Blueprint, current_app, jsonify, request, url_for
from flask_login import current_user

from models import (
    Client,
    Material,
    TaskerCleanupLog,
    TaskerDeadlineReset,
    TaskerEvent,
    TaskerItem,
    TaskerSetting,
    TaskerTask,
    db,
    pk_model_now,
)

log = logging.getLogger('tasker')

# ---------------------------------------------------------------------------
# Module configuration (read by utils.module_loader on startup)
# ---------------------------------------------------------------------------
MODULE_CONFIG = {
    'name': 'Tasker',
    'description': (
        'Isolated delivery tracking board: client + items + warranty + '
        'admin deadlines, NEW -> NOTED -> LOADED -> DISPATCHED -> DELIVERED, '
        'with a red + audible alarm when a deadline is missed.'
    ),
    'url_prefix': '/tasker',
    'enabled': True,
    'version': '1.3.0',
    'author': 'AMS',
    'requires_login': True,
}

tasker_bp = Blueprint('tasker', __name__)

# Stage order for the forward-only workflow.
STAGE_ORDER = ('NEW', 'NOTED', 'LOADED', 'DISPATCHED', 'DELIVERED')
TERMINAL_STATUSES = ('DELIVERED', 'CANCELLED')

# Auto-clean is evaluated lazily (board poll / global alarm poll).  The sweep
# itself is cheap, but we still rate-limit it per process so a busy shop with
# many open tabs does not turn every poll into a write.
AUTO_CLEAN_MIN_INTERVAL_SEC = 300


# ---------------------------------------------------------------------------
# Small guards
# ---------------------------------------------------------------------------
def is_admin():
    """Only the admin role may create tasks or reset deadlines (owner rule)."""
    return bool(
        current_user.is_authenticated
        and getattr(current_user, 'role', '') in ('admin', 'root')
    )


def require_admin():
    """403 JSON for non-admins.  Returns None when the caller is admin."""
    if is_admin():
        return None
    return jsonify({'success': False, 'error': 'Admin only.'}), 403


def _actor():
    return (getattr(current_user, 'username', None) or '').strip() or None


# ---------------------------------------------------------------------------
# "Open in Sale" hand-off — the ONLY bridge between Tasker and Sales
# ---------------------------------------------------------------------------
# Tasker asks the cashier *which* sale type this delivery is, then opens the
# existing Sales screen with the New Sale sheet prefilled.  Tasker never
# creates a sale, a draft, a reservation or a stock movement: the only write is
# one ``tasker_event('SALE_OPEN')`` row, and nothing from the sales package is
# imported here (the category texts below are plain strings, matched against
# the Sales-side ``SALE_CATEGORY_CHOICES`` constant at the far end of the link).
class SaleType(NamedTuple):
    key: str          # what Tasker's own API accepts: cash / due / booking / …
    category: str     # the real DirectSale.category in the Sales module
    label: str        # short label in the Tasker UI
    hint: str         # one-line explanation under the label
    paid: bool        # "paid now" (cash money moves at the counter)


SALE_TYPES = (
    SaleType('cash',        'Cash',              'Cash',
             'Customer pays now — unbilled cash sale', True),
    SaleType('due',         'Credit Customer',   'Due',
             'Full value on credit against the client ledger', False),
    SaleType('booking',     'Booking Delivery',  'Booking',
             'Delivered against an existing booking at the booked rate', False),
    SaleType('booking_due', 'Mixed Transaction', 'Booking + Due',
             'Part from the booking, balance on credit', False),
    SaleType('open_khata',  'Open Khata',        'Open Khata',
             'Walk-in / open khata account', False),
)
SALE_TYPE_BY_KEY = {t.key: t for t in SALE_TYPES}

SALE_TYPE_ERROR = 'Choose a sale type: cash, due, booking, booking + due, open khata.'


def can_open_sale():
    """The same permission gate the Sales sidebar link uses.

    A user who cannot open the Sales screen must not be offered the hand-off,
    and the API refuses it too.  The import is defensive so an older tree
    without ``app.services.permissions`` still behaves like the rest of Tasker
    (admin/root only).
    """
    try:
        from app.services.permissions import _user_can
        return bool(_user_can('can_manage_sales'))
    except Exception:  # pragma: no cover - only on a tree without the module
        return is_admin()


def sale_payload(task, limit=25):
    """Item lines handed to Sales: name + qty + unit, nothing else.

    The names are the task's own snapshots — they are never re-resolved
    against the Material master and never written back anywhere.
    """
    lines = []
    for item in (task.items or []):
        if len(lines) >= limit:
            break
        name = (item.material_name or '').strip()
        if not name:
            continue
        lines.append({
            'name': name[:160],
            'qty': fmt_num(item.qty),
            'unit': (item.unit or '').strip()[:20],
        })
    return lines


def _resolve_client_code(name):
    """Read-only Client lookup for a task that carries no client code."""
    name = (name or '').strip()
    if not name:
        return ''
    row = (
        Client.query
        .filter(Client.name.ilike(name))
        .order_by(Client.is_active.desc(), Client.id.asc())
        .first()
    )
    return (row.code or '').strip() if row else ''


def build_sale_url(task, sale_type):
    """Deep link into the existing Sales screen (server-built query string)."""
    try:
        base = url_for('direct_sales_page')
    except Exception:  # pragma: no cover - only outside a request/app context
        base = '/direct_sales'
    client_code = (task.client_code or '').strip() or _resolve_client_code(task.client_name)
    params = [
        ('new_sale', '1'),
        ('sale_type', sale_type.category),
        ('client_code', client_code),
        ('client_name', (task.client_name or '').strip()),
        ('task_no', (task.task_no or '').strip()),
        ('items', json.dumps(sale_payload(task), separators=(',', ':'))),
    ]
    return base + '?' + urlencode(params)


def log_event(task, event, detail=''):
    """Append to the task's own event trail (tasker_event only)."""
    db.session.add(TaskerEvent(
        task_id=task.id,
        event=event,
        by_user=_actor(),
        at=pk_model_now(),
        detail=(detail or '')[:300],
    ))


# ---------------------------------------------------------------------------
# Plan vs actual — the four stamped stages against their planned times
# ---------------------------------------------------------------------------
# The admin sets two times: the NOTE deadline ("first look") and the DELIVERY
# deadline ("time allowed").  Between them the floor must load and dispatch, so
# the window Note -> Delivery is split into three equal steps (owner decision
# 2026-11-29):
#
#     Noted      = note_deadline_at
#     Loaded     = note + step        (1/3 of the window)
#     Dispatched = note + 2*step      (2/3 of the window)
#     Delivered  = delivery_deadline_at
#
# The plan is derived, never stored: no schema change, and tasks created before
# this feature get a plan too.  Each stage's clock stops on its own stamp and
# records how far before/after its planned time it happened.
STAGE_PLAN = (
    # (key, label) — the four stamped stages, in order
    ('noted', 'Noted'),
    ('loaded', 'Loaded'),
    ('dispatched', 'Dispatched'),
    ('delivered', 'Delivered'),
)


def plan_times(task):
    """Planned moment for each stage, derived from the two admin deadlines.

    Returns ``{stage: (planned_datetime|None, derived_bool)}``.  ``derived`` is
    True for the two interpolated middle stages and False for the two times the
    admin actually typed.
    """
    plan = {
        'noted': (task.note_deadline_at, False),
        'loaded': (None, True),
        'dispatched': (None, True),
        'delivered': (task.delivery_deadline_at, False),
    }
    start, end = task.note_deadline_at, task.delivery_deadline_at
    if start is None or end is None or end <= start:
        return plan
    span = end - start
    plan['loaded'] = (start + span / 3, True)
    plan['dispatched'] = (start + span * 2 / 3, True)
    return plan


def _stamp_at(task, stage):
    return getattr(task, f'{stage}_at', None)


def _stamp_by(task, stage):
    return getattr(task, f'{stage}_by', None)


def stage_plan(task):
    """Plan-vs-actual rows for the four stages (JSON-ready, serialisable).

    Each row carries the planned time, the actual stamp, the frozen
    before/after result (``timing``) and how long the step itself took
    (``step_seconds`` = this stamp minus the previous stage's stamp).  Nothing
    here moves once a stage is stamped.
    """
    plan = plan_times(task)
    rows = []
    previous_at = task.created_at
    for key, label in STAGE_PLAN:
        planned, derived = plan.get(key, (None, False))
        actual = _stamp_at(task, key)
        timing = compute_timing(
            planned, actual,
            verb=label,
            include_total_mins=(key == 'delivered'),
        )
        step_seconds = None
        if actual is not None and previous_at is not None:
            step_seconds = int(round((actual - previous_at).total_seconds()))
            previous_at = actual
        if actual is not None:
            status = 'done'
        elif task.status == 'CANCELLED':
            status = 'stopped'
        elif planned is not None and pk_model_now() > planned:
            status = 'late'
        elif planned is None:
            status = 'no_plan'
        else:
            status = 'pending'
        rows.append({
            'key': key,
            'label': label,
            'planned_at': iso(planned),
            'plan_derived': derived,
            'actual_at': iso(actual),
            'by_user': _stamp_by(task, key),
            'status': status,
            'timing': timing,
            'step_seconds': step_seconds,
            'step_duration': (
                _format_timing_duration(abs(step_seconds))[0]
                if step_seconds is not None else None
            ),
        })
    total = None
    if task.created_at and task.delivered_at:
        total = int(round((task.delivered_at - task.created_at).total_seconds()))
    return {
        'rows': rows,
        'window_seconds': (
            int(round((task.delivery_deadline_at - task.note_deadline_at).total_seconds()))
            if task.note_deadline_at and task.delivery_deadline_at
            and task.delivery_deadline_at > task.note_deadline_at else None
        ),
        'total_seconds': total,
        'total_duration': _format_timing_duration(abs(total))[0] if total is not None else None,
    }


# ---------------------------------------------------------------------------
# Deadline / alarm logic
# ---------------------------------------------------------------------------
def note_overdue_now(task, now):
    """Overdue while still un-noted past the admin's note deadline."""
    return bool(
        task.note_deadline_at
        and task.status == 'NEW'
        and now > task.note_deadline_at
    )


def delivery_overdue_now(task, now):
    """Overdue while not delivered/cancelled past the delivery deadline."""
    return bool(
        task.delivery_deadline_at
        and task.status not in TERMINAL_STATUSES
        and now > task.delivery_deadline_at
    )


def sync_alarms(task, now=None, commit=False):
    """Recompute the two alarm flags, logging ON/OFF transitions.

    Called on board reads and every action so the red state and the event
    trail stay consistent without any background worker.
    """
    now = now or pk_model_now()
    changed = False

    n_over = note_overdue_now(task, now)
    if n_over and not task.note_alarm_on:
        task.note_alarm_on = True
        task.note_overdue_since = now
        log_event(task, 'ALARM_ON', f'Note deadline missed ({task.note_deadline_at})')
        changed = True
    elif not n_over and task.note_alarm_on:
        task.note_alarm_on = False
        task.note_overdue_since = None
        log_event(task, 'ALARM_OFF', 'Note deadline alarm cleared')
        changed = True

    d_over = delivery_overdue_now(task, now)
    if d_over and not task.delivery_alarm_on:
        task.delivery_alarm_on = True
        task.delivery_overdue_since = now
        log_event(task, 'ALARM_ON', f'Delivery deadline missed ({task.delivery_deadline_at})')
        changed = True
    elif not d_over and task.delivery_alarm_on:
        task.delivery_alarm_on = False
        task.delivery_overdue_since = None
        log_event(task, 'ALARM_OFF', 'Delivery deadline alarm cleared')
        changed = True

    if changed and commit:
        db.session.commit()
    return changed


def iso(dt):
    return dt.isoformat(timespec='seconds') if dt else None


def fmt_num(value):
    try:
        f = float(value or 0)
    except (TypeError, ValueError):
        return 0
    return int(f) if f == int(f) else f


def _format_timing_duration(abs_seconds: int, include_total_mins: bool = False):
    """Format a non-negative duration in seconds for before/after deadline text.

    Returns ``(duration_text, abs_minutes)``.
    """
    abs_seconds = max(0, int(abs_seconds))
    if abs_seconds == 0:
        return '0 mins', 0
    if abs_seconds < 60:
        return f'{abs_seconds} sec', 0
    total_mins = (abs_seconds + 30) // 60
    if total_mins < 60:
        unit = 'min' if total_mins == 1 else 'mins'
        return f'{total_mins} {unit}', total_mins
    if total_mins < 1440:
        hours, mins = divmod(total_mins, 60)
        base = f'{hours}h {mins}m' if mins else f'{hours}h'
        if include_total_mins:
            return f'{base} ({total_mins} mins)', total_mins
        return base, total_mins
    days, rem = divmod(total_mins, 1440)
    hours, mins = divmod(rem, 60)
    parts = [f'{days}d']
    if hours:
        parts.append(f'{hours}h')
    if mins:
        parts.append(f'{mins}m')
    return ' '.join(parts), total_mins


def compute_timing(deadline_at, actual_at, verb='Delivered', include_total_mins=False):
    """Frozen timing summary comparing an actual stamp against its deadline.

    Returns ``None`` while ``actual_at`` is unset (the stage has not finished).
    Once stamped, the result never moves — the clock is stopped at ``actual_at``
    and permanently records how many minutes before or after the deadline it
    happened.
    """
    if actual_at is None:
        return None
    if deadline_at is None:
        return {
            'state': 'no_deadline',
            'diff_seconds': None,
            'diff_minutes': None,
            'abs_minutes': None,
            'at': iso(actual_at),
            'deadline_at': None,
            'duration': '',
            'label': f'{verb} (no deadline)',
            'short_label': f'{verb} · no deadline',
        }
    diff_seconds = int(round((actual_at - deadline_at).total_seconds()))
    if diff_seconds == 0:
        return {
            'state': 'on_time',
            'diff_seconds': 0,
            'diff_minutes': 0,
            'abs_minutes': 0,
            'at': iso(actual_at),
            'deadline_at': iso(deadline_at),
            'duration': '0 mins',
            'label': f'{verb} on time',
            'short_label': 'On time',
        }
    abs_sec = abs(diff_seconds)
    duration, abs_mins = _format_timing_duration(
        abs_sec, include_total_mins=include_total_mins
    )
    if diff_seconds < 0:
        state = 'before'
        rel = 'before deadline'
        diff_mins = -abs_mins
    else:
        state = 'after'
        rel = 'after deadline'
        diff_mins = abs_mins
    return {
        'state': state,
        'diff_seconds': diff_seconds,
        'diff_minutes': diff_mins,
        'abs_minutes': abs_mins,
        'at': iso(actual_at),
        'deadline_at': iso(deadline_at),
        'duration': duration,
        'label': f'{verb} {duration} {rel}',
        'short_label': f'{duration} {rel}',
    }


# ---------------------------------------------------------------------------
# Serialisation
# ---------------------------------------------------------------------------
def item_to_dict(item: TaskerItem):
    return {
        'id': item.id,
        'line_no': item.line_no,
        'material_ref_id': item.material_ref_id,
        'material_code': item.material_code or '',
        'material_name': item.material_name or '',
        'qty': fmt_num(item.qty),
        'unit': item.unit or '',
        'warranty': item.warranty or '',
        'note': item.note or '',
    }


def task_to_dict(task: TaskerTask, with_items=True):
    now = pk_model_now()
    note_timing = (
        compute_timing(task.note_deadline_at, task.noted_at, verb='Noted', include_total_mins=False)
        if task.noted_at else None
    )
    if task.status == 'DELIVERED':
        delivery_timing = compute_timing(
            task.delivery_deadline_at,
            task.delivered_at,
            verb='Delivered',
            include_total_mins=True,
        ) or {
            'state': 'no_deadline',
            'diff_seconds': None,
            'diff_minutes': None,
            'abs_minutes': None,
            'at': None,
            'deadline_at': iso(task.delivery_deadline_at),
            'duration': '',
            'label': 'Delivered',
            'short_label': 'Delivered',
        }
    else:
        delivery_timing = None

    data = {
        'id': task.id,
        'task_no': task.task_no,
        'client_ref_id': task.client_ref_id,
        'client_code': task.client_code or '',
        'client_name': task.client_name or '',
        'status': task.status,
        'note_deadline_at': iso(task.note_deadline_at),
        'delivery_deadline_at': iso(task.delivery_deadline_at),
        'note_overdue': note_overdue_now(task, now),
        'delivery_overdue': delivery_overdue_now(task, now),
        'note_alarm_on': bool(task.note_alarm_on),
        'delivery_alarm_on': bool(task.delivery_alarm_on),
        'note_timing': note_timing,
        'delivery_timing': delivery_timing,
        'deadline_reset_count': task.deadline_reset_count or 0,
        'stamps': {
            'noted_by': task.noted_by, 'noted_at': iso(task.noted_at),
            'loaded_by': task.loaded_by, 'loaded_at': iso(task.loaded_at),
            'dispatched_by': task.dispatched_by, 'dispatched_at': iso(task.dispatched_at),
            'delivered_by': task.delivered_by, 'delivered_at': iso(task.delivered_at),
        },
        'delivered_note': task.delivered_note or '',
        'task_note': task.task_note or '',
        'created_by': task.created_by,
        'created_at': iso(task.created_at),
        'cancelled_by': task.cancelled_by,
        'cancelled_at': iso(task.cancelled_at),
        'cancel_reason': task.cancel_reason or '',
        # Plan vs actual: the four stages, their planned times and the frozen
        # before/after result.  Derived from the two admin deadlines — no new
        # column, no migration.
        'plan': stage_plan(task),
    }
    if with_items:
        data['items'] = [item_to_dict(i) for i in (task.items or [])]
    return data


def event_to_dict(ev: TaskerEvent):
    return {
        'event': ev.event,
        'by_user': ev.by_user,
        'at': iso(ev.at),
        'detail': ev.detail or '',
    }


def reset_to_dict(r: TaskerDeadlineReset):
    return {
        'kind': r.kind,
        'old_deadline': iso(r.old_deadline),
        'new_deadline': iso(r.new_deadline),
        'by_user': r.by_user,
        'at': iso(r.at),
        'reason': r.reason or '',
    }


# ---------------------------------------------------------------------------
# Deadline parsing / task numbering
# ---------------------------------------------------------------------------
def parse_deadline(raw):
    """Accept 'YYYY-MM-DDTHH:MM[:SS]' (datetime-local) as naive PK-local time."""
    txt = (raw or '').strip()
    if not txt:
        return None
    try:
        parsed = datetime.fromisoformat(txt)
    except ValueError:
        raise ValueError(f'Invalid date/time: {raw!r} (expected YYYY-MM-DDTHH:MM)')
    return parsed.replace(tzinfo=None)


def _task_no_digits(raw):
    """Numeric part of a 'TK-0001' task number, or None when it is not one."""
    m = re.fullmatch(r'TK-(\d+)', (raw or '').strip())
    return int(m.group(1)) if m else None


def next_task_no():
    """Next permanent task number.

    The number must never be reused, even after a task is deleted, so the
    high-water mark is taken from both live tasks and the cleanup log.

    Live tasks must be scanned by ``task_no`` as well as ``id``: after a
    delete, a surviving row can carry a number larger than any live id (for
    example ``TK-0007`` on id 1 once TK-0001..TK-0006 were deleted).  Using
    ``max(id)`` alone handed that number out again and the UNIQUE index on
    ``task_no`` rejected the insert with a 500.
    """
    top = db.session.query(db.func.max(TaskerTask.id)).scalar() or 0
    for (no,) in db.session.query(TaskerTask.task_no).all():
        digits = _task_no_digits(no)
        if digits is not None:
            top = max(top, digits)
    try:
        for (no,) in db.session.query(TaskerCleanupLog.task_no).all():
            digits = _task_no_digits(no)
            if digits is not None:
                top = max(top, digits)
    except Exception:
        # Older database where create_all has not added the log table yet —
        # fall back to the live-task maximum.
        db.session.rollback()
    return f'TK-{top + 1:04d}'


# ---------------------------------------------------------------------------
# Cleanup / auto-clean (admin only; tasker_* tables only)
# ---------------------------------------------------------------------------
def settings_dict(row=None):
    """Auto-clean switches as plain JSON data (no DB write)."""
    return {
        'auto_clean_enabled': bool(row and row.auto_clean_enabled),
        'auto_clean_days': int(row.auto_clean_days or 30) if row else 30,
        'auto_clean_include_cancelled': (
            bool(row.auto_clean_include_cancelled) if row else True
        ),
        'updated_by': (row.updated_by if row else None),
        'updated_at': iso(row.updated_at) if row else None,
    }


def get_or_create_settings():
    row = TaskerSetting.query.get(1)
    if row is None:
        row = TaskerSetting(id=1)
        db.session.add(row)
        db.session.flush()
    return row


def cleanup_to_dict(c: TaskerCleanupLog):
    return {
        'id': c.id,
        'task_id': c.task_id,
        'task_no': c.task_no,
        'client_name': c.client_name or '',
        'status': c.status or '',
        'items_count': c.items_count or 0,
        'mode': c.mode,
        'deleted_by': c.deleted_by or '',
        'deleted_at': iso(c.deleted_at),
        'reason': c.reason or '',
    }


def delete_task(task, mode, by_user, reason='', now=None):
    """Permanently remove one task and keep a snapshot in the cleanup log.

    Items, events and deadline resets go with it through the model cascades.
    Nothing outside tasker_* is touched.
    """
    now = now or pk_model_now()
    summary = {
        'id': task.id,
        'task_no': task.task_no,
        'status': task.status or '',
        'client_name': task.client_name or '',
    }
    db.session.add(TaskerCleanupLog(
        task_id=task.id,
        task_no=task.task_no,
        client_name=task.client_name or '',
        status=task.status or '',
        items_count=len(task.items or []),
        mode=mode,
        deleted_by=by_user or None,
        deleted_at=now,
        reason=(reason or '')[:300],
    ))
    db.session.delete(task)
    return summary


def delete_tasks(tasks, mode, by_user, reason='', now=None):
    return [delete_task(t, mode, by_user, reason, now) for t in tasks]


def run_auto_clean(now=None, force=False):
    """Lazily delete closed tasks that passed the admin-set retention.

    Called from the board poll and the cheap global alarm poll, so closed tasks
    are cleaned even if nobody opens the Tasker page.  Only DELIVERED (and,
    when enabled, CANCELLED) tasks are ever candidates — an active task can
    never be auto-deleted.
    """
    row = TaskerSetting.query.get(1)
    if row is None or not row.auto_clean_enabled:
        return {'deleted': 0, 'skipped': 'disabled'}

    now = now or pk_model_now()
    state = current_app.extensions.setdefault('tasker_auto_clean', {})
    last = state.get('last_run_at')
    if not force and last and (now - last).total_seconds() < AUTO_CLEAN_MIN_INTERVAL_SEC:
        return {'deleted': 0, 'skipped': 'throttled'}
    state['last_run_at'] = now

    days = max(1, int(row.auto_clean_days or 30))
    statuses = ['DELIVERED']
    if row.auto_clean_include_cancelled:
        statuses.append('CANCELLED')
    cutoff = now - timedelta(days=days)

    rows = (
        TaskerTask.query
        .filter(TaskerTask.status.in_(statuses))
        .filter(db.func.coalesce(TaskerTask.updated_at, TaskerTask.created_at) <= cutoff)
        .order_by(TaskerTask.id.asc())
        .all()
    )
    if not rows:
        return {'deleted': 0, 'skipped': None}

    deleted = delete_tasks(
        rows, mode='AUTO', by_user='auto',
        reason=f'auto-clean: closed tasks older than {days} day(s)', now=now,
    )
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        log.exception('Tasker auto-clean failed')
        return {'deleted': 0, 'skipped': 'error'}
    return {'deleted': len(deleted), 'skipped': None, 'tasks': deleted}


# ---------------------------------------------------------------------------
# Read-only combo lookups (SELECT only — never writes master data)
# ---------------------------------------------------------------------------
def search_clients(q, limit=25):
    query = Client.query
    q = (q or '').strip()
    if q:
        query = query.filter(db.or_(
            Client.name.ilike(f'%{q}%'),
            Client.code.ilike(f'%{q}%'),
        ))
    rows = query.order_by(Client.is_active.desc(), Client.name.asc(), Client.id.asc()).limit(limit).all()
    return [
        {'id': c.id, 'name': c.name, 'code': c.code or '',
         'category': c.category or '', 'is_active': bool(c.is_active)}
        for c in rows
    ]


def search_materials(q, limit=25):
    query = Material.query
    q = (q or '').strip()
    if q:
        query = query.filter(db.or_(
            Material.name.ilike(f'%{q}%'),
            Material.code.ilike(f'%{q}%'),
        ))
    rows = query.order_by(Material.is_active.desc(), Material.name.asc(), Material.id.asc()).limit(limit).all()
    return [
        {'id': m.id, 'name': m.name, 'code': m.code or '',
         'unit': m.unit or '', 'is_active': bool(m.is_active)}
        for m in rows
    ]
