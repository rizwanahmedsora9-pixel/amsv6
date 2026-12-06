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

from flask import Blueprint, jsonify
from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from app.services.followup_access import is_followup_user  # noqa: F401  (re-export)
from models import (
    Client,
    ClientFollowupEvent,
    ClientFollowupNote,
    ClientFollowupTab,
    db,
    pk_model_now,
)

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

# Starter tabs seeded ONLY when client_followup_tab is empty (so renaming or
# deleting a starter tab later will never resurrect it).
DEFAULT_TABS = (
    ('Clients', 'clients', 'list', 0),
    ('Contractors', 'contractors', 'free', 1),
    ('New Clients', 'new-clients', 'free', 2),
)
VALID_ENTRY_MODES = frozenset({'list', 'free'})
MAX_TAB_NAME_LEN = 60
_SPACE_RE = re.compile(r'\s+')
_SLUG_RE = re.compile(r'[^a-z0-9]+')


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


def note_to_dict(note, now=None, tab_name=None):
    now = now or pk_model_now()
    if tab_name is None:
        tab_name = note.tab.name if note.tab is not None else ''
    return {
        'id': note.id,
        'tab_id': note.tab_id,
        'tab_name': tab_name or '',
        'note_no': note.note_no or '',
        'client_ref_id': note.client_ref_id,
        'client_code': note.client_code or '',
        'client_name': note.client_name or '',
        'subject': note.subject or '',
        'details': note.details or '',
        'follow_up_at': iso(note.follow_up_at),
        'status': note.status,
        'missed_at': iso(note.missed_at),
        'missed_reason': note.missed_reason or '',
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
# Isolated tabs
# ---------------------------------------------------------------------------
def normalize_tab_name(raw) -> str:
    return _SPACE_RE.sub(' ', str(raw or '')).strip()


def tab_name_key(name: str) -> str:
    return normalize_tab_name(name).casefold()


def parse_tab_id(raw):
    """Return a positive int tab id, or ``None`` for invalid values."""
    if raw is None or isinstance(raw, bool):
        return None
    txt = str(raw).strip()
    if not txt:
        return None
    try:
        val = int(txt)
    except (TypeError, ValueError):
        return None
    return val if val > 0 else None


def unique_tab_slug(name: str, exclude_id=None) -> str:
    base = _SLUG_RE.sub('-', normalize_tab_name(name).lower()).strip('-')
    if not base:
        base = 'tab'
    base = base[:68]
    candidate = base
    suffix = 2
    while True:
        q = ClientFollowupTab.query.filter(ClientFollowupTab.slug == candidate)
        if exclude_id is not None:
            q = q.filter(ClientFollowupTab.id != exclude_id)
        if q.first() is None:
            return candidate
        candidate = f'{base}-{suffix}'
        suffix += 1


def ordered_tabs():
    return (
        ClientFollowupTab.query
        .order_by(ClientFollowupTab.sort_order.asc(), ClientFollowupTab.id.asc())
        .all()
    )


def ensure_tabs(commit=False):
    """Ensure starter tabs exist (only if empty) and link legacy orphan notes."""
    tabs = ordered_tabs()
    dirty = False
    if not tabs:
        now = pk_model_now()
        try:
            with db.session.begin_nested():
                for name, slug, mode, order in DEFAULT_TABS:
                    db.session.add(ClientFollowupTab(
                        name=name,
                        name_key=tab_name_key(name),
                        slug=slug,
                        entry_mode=mode,
                        sort_order=order,
                        is_default=True,
                        created_at=now,
                    ))
                db.session.flush()
            dirty = True
        except IntegrityError:
            pass
        tabs = ordered_tabs()

    if tabs:
        valid_ids = [t.id for t in tabs]
        default_tab = next((t for t in tabs if t.slug == 'clients'), tabs[0])
        orphans = (
            ClientFollowupNote.query
            .filter(db.or_(
                ClientFollowupNote.tab_id.is_(None),
                ~ClientFollowupNote.tab_id.in_(valid_ids),
            ))
            .update({ClientFollowupNote.tab_id: default_tab.id},
                    synchronize_session='fetch')
        )
        if orphans:
            dirty = True

    if dirty and commit:
        db.session.commit()
    return tabs


def resolve_tab(tabs, raw_tab_id=None, raw_slug=None):
    """Pick the requested tab or default to the first tab when omitted.

    An explicit but unknown/malformed ``tab_id`` or ``tab`` slug returns
    ``(None, 404 response)`` rather than silently leaking another tab's data.
    """
    has_id = raw_tab_id is not None and str(raw_tab_id).strip() != ''
    has_slug = raw_slug is not None and str(raw_slug).strip() != ''
    if has_id:
        tid = parse_tab_id(raw_tab_id)
        if tid is None:
            return None, (jsonify({'success': False, 'error': 'Tab not found.'}), 404)
        match = next((t for t in tabs if t.id == tid), None)
        if match is None:
            return None, (jsonify({'success': False, 'error': 'Tab not found.'}), 404)
        return match, None
    if has_slug:
        slug = str(raw_slug).strip().lower()
        match = next((t for t in tabs if (t.slug or '').lower() == slug), None)
        if match is None:
            return None, (jsonify({'success': False, 'error': 'Tab not found.'}), 404)
        return match, None
    return tabs[0], None


def tab_counts_map(now=None):
    """Read-only per-tab pending / done / overdue / total counts."""
    now = now or pk_model_now()
    rows = (
        db.session.query(
            ClientFollowupNote.tab_id,
            db.func.sum(db.case((ClientFollowupNote.status == OPEN_STATUS, 1), else_=0)),
            db.func.sum(db.case((ClientFollowupNote.status == DONE_STATUS, 1), else_=0)),
            db.func.sum(db.case((
                db.and_(
                    ClientFollowupNote.status == OPEN_STATUS,
                    ClientFollowupNote.follow_up_at.isnot(None),
                    ClientFollowupNote.follow_up_at < now,
                ),
                1,
            ), else_=0)),
        )
        .group_by(ClientFollowupNote.tab_id)
        .all()
    )
    out = {}
    for tid, pend, done, over in rows:
        p = int(pend or 0)
        d = int(done or 0)
        o = int(over or 0)
        out[tid] = {'pending': p, 'done': d, 'overdue': o, 'total': p + d}
    return out


def tab_to_dict(tab, counts_by_tab=None):
    counts = (counts_by_tab or {}).get(tab.id) or {
        'pending': 0, 'done': 0, 'overdue': 0, 'total': 0,
    }
    mode = tab.entry_mode if tab.entry_mode in VALID_ENTRY_MODES else 'free'
    return {
        'id': tab.id,
        'name': tab.name,
        'slug': tab.slug,
        'entry_mode': mode,
        'sort_order': tab.sort_order or 0,
        'is_default': bool(tab.is_default),
        'counts': dict(counts),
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
