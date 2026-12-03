"""Client Follow Up — shared helpers for the private notes board.

Everything here touches ONLY ``client_followup_*`` tables (plus read-only
SELECTs of Client for the combo suggestions).  Nothing in this module
imports or writes sales, delivery, billing, stock, cash or client-master
data.

The gate — :func:`is_followup_user` — lives in
``app.services.followup_access`` and is the SINGLE source of truth for who
may see this feature (sidebar, page and every API route all ask it).
"""
from __future__ import annotations

import logging
import re
from datetime import datetime

from flask import Blueprint, jsonify, request
from flask_login import current_user

from app.services.followup_access import is_followup_user  # noqa: F401  (re-export)
from models import Client, ClientFollowupEvent, ClientFollowupNote, db, pk_model_now

log = logging.getLogger('client_followup')

# --------------------------------------------------------------------------- 
# Module configuration (read by utils.module_loader on startup)
# ---------------------------------------------------------------------------
MODULE_CONFIG = {
    'name': 'Client Follow Up',
    'description': (
        'Strictly private client follow-up notes: client visited and asked '
        'for something → note with a follow-up time; snooze to reschedule, '
        'mark done; overdue raises a full-page blocking alarm with siren.'
    ),
    'url_prefix': '/client-follow-up',
    'enabled': True,
    'version': '1.0.0',
    'author': 'AMS',
    'requires_login': True,
}

client_followup_bp = Blueprint('client_followup', __name__)

OPEN_STATUS = 'OPEN'
DONE_STATUS = 'DONE'


# ---------------------------------------------------------------------------
# The gate — 403 for everyone except the allowlisted user
# ---------------------------------------------------------------------------
def is_allowed() -> bool:
    try:
        return bool(is_followup_user(current_user))
    except Exception:
        log.exception('Client Follow Up access check failed')
        return False


def require_followup():
    """``None`` when the caller may use this module, else a 403 response."""
    if is_allowed():
        return None
    return jsonify({'success': False, 'error': 'Access denied.'}), 403


def _actor():
    return (getattr(current_user, 'username', None) or '').strip() or None


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def iso(dt):
    return dt.isoformat(timespec='seconds') if dt else None


def parse_dt(raw):
    """Accept 'YYYY-MM-DDTHH:MM[:SS]' (datetime-local) as naive PK-local time."""
    txt = (raw or '').strip()
    if not txt:
        raise ValueError('Enter a follow-up date and time.')
    try:
        parsed = datetime.fromisoformat(txt)
    except ValueError:
        raise ValueError(f'Invalid date/time: {raw!r} (expected YYYY-MM-DDTHH:MM)')
    return parsed.replace(tzinfo=None)


def log_event(note, event, detail=''):
    db.session.add(ClientFollowupEvent(
        note_id=note.id,
        event=event,
        by_user=_actor(),
        at=pk_model_now(),
        detail=(detail or '')[:300],
    ))


def _note_no_digits(raw):
    m = re.fullmatch(r'FU-(\d+)', (raw or '').strip())
    return int(m.group(1)) if m else None


def next_note_no():
    """Next permanent note number (never reused, even after a delete)."""
    top = db.session.query(db.func.max(ClientFollowupNote.id)).scalar() or 0
    for (no,) in db.session.query(ClientFollowupNote.note_no).all():
        digits = _note_no_digits(no)
        if digits is not None:
            top = max(top, digits)
    return f'FU-{top + 1:04d}'


def is_overdue(note, now=None) -> bool:
    now = now or pk_model_now()
    return (
        note.status == OPEN_STATUS
        and note.follow_up_at is not None
        and note.follow_up_at < now
    )


def sync_alarm(note, now=None, commit=False):
    """Recompute the alarm flag, logging ON/OFF transitions (tasker-style)."""
    now = now or pk_model_now()
    changed = False
    over = is_overdue(note, now)
    if over and not note.alarm_on:
        note.alarm_on = True
        note.overdue_since = now
        log_event(note, 'ALARM_ON', f'Follow-up time missed ({note.follow_up_at})')
        changed = True
    elif not over and note.alarm_on:
        note.alarm_on = False
        note.overdue_since = None
        log_event(note, 'ALARM_OFF', 'Follow-up alarm cleared')
        changed = True
    if changed and commit:
        db.session.commit()
    return changed


def note_to_dict(note, now=None):
    now = now or pk_model_now()
    return {
        'id': note.id,
        'note_no': note.note_no or '',
        'client_ref_id': note.client_ref_id,
        'client_code': note.client_code or '',
        'client_name': note.client_name or '',
        'subject': note.subject or '',
        'details': note.details or '',
        'follow_up_at': iso(note.follow_up_at),
        'status': note.status,
        'overdue': is_overdue(note, now),
        'alarm_on': bool(note.alarm_on),
        'overdue_since': iso(note.overdue_since),
        'snooze_count': note.snooze_count or 0,
        'created_by': note.created_by,
        'created_at': iso(note.created_at),
        'done_by': note.done_by,
        'done_at': iso(note.done_at),
        'events': [
            {'event': e.event, 'by_user': e.by_user, 'at': iso(e.at),
             'detail': e.detail or ''}
            for e in (note.events or [])
        ],
    }


# ---------------------------------------------------------------------------
# Read-only combo suggestions (SELECT only — free text is always allowed)
# ---------------------------------------------------------------------------
def search_clients(q, limit=25):
    query = Client.query
    q = (q or '').strip()
    if q:
        query = query.filter(db.or_(
            Client.name.ilike(f'%{q}%'),
            Client.code.ilike(f'%{q}%'),
        ))
    rows = (query
            .order_by(Client.is_active.desc(), Client.name.asc(), Client.id.asc())
            .limit(limit).all())
    return [
        {'id': c.id, 'name': c.name, 'code': c.code or '',
         'category': c.category or '', 'is_active': bool(c.is_active)}
        for c in rows
    ]
