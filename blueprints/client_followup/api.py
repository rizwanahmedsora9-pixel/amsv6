"""Client Follow Up — JSON API: isolated tabs, board, notes & overdue alarm.

Every route is gated by :func:`require_followup` (403 for anyone who is not
the allowlisted user).  Mutations write ONLY ``client_followup_*`` tables;
the client combo is a read-only SELECT.  Every tab is an isolated board:
queries, counters, search, alarms and note mutations are scoped to the tab.
"""
from __future__ import annotations

from flask import jsonify, request
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError

from models import ClientFollowupNote, ClientFollowupTab, db, pk_model_now

from ._common import (
    DONE_STATUS,
    MAX_TAB_NAME_LEN,
    OPEN_STATUS,
    VALID_ENTRY_MODES,
    client_followup_bp,
    ensure_tabs,
    is_overdue,
    iso,
    log_event,
    next_note_no,
    normalize_tab_name,
    note_to_dict,
    ordered_tabs,
    parse_dt,
    parse_tab_id,
    require_followup,
    resolve_tab,
    search_clients,
    sync_alarm,
    tab_counts_map,
    tab_name_key,
    tab_to_dict,
    unique_tab_slug,
)


def error(message, status=400, **extra):
    body = {'success': False, 'error': message}
    body.update(extra)
    return jsonify(body), status


def _json_dict():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _extract_raw_tab_id(payload=None):
    if isinstance(payload, dict) and payload.get('tab_id') is not None:
        raw = payload.get('tab_id')
        if isinstance(raw, bool) or str(raw).strip() != '':
            return raw, True
    arg = request.args.get('tab_id')
    if arg is not None and str(arg).strip() != '':
        return arg, True
    return None, False


def _get_note_or_404(note_id, payload=None):
    ensure_tabs(commit=False)
    note = db.session.get(ClientFollowupNote, note_id)
    if note is None:
        return None, error('Note not found.', 404)
    raw_tid, has_tid = _extract_raw_tab_id(payload)
    if has_tid:
        expected = parse_tab_id(raw_tid)
        if expected is None or note.tab_id != expected:
            return None, error('Note not found in this tab.', 404)
    return note, None


def _validate_entry_mode(raw, default='free'):
    if raw is None or str(raw).strip() == '':
        return default, None
    mode = str(raw).strip().lower()
    if mode not in VALID_ENTRY_MODES:
        return None, error('Invalid entry mode (expected "list" or "free").')
    return mode, None


def _serialize_tabs(tabs, now=None):
    counts_by_tab = tab_counts_map(now=now)
    return [tab_to_dict(t, counts_by_tab) for t in tabs], counts_by_tab


# ---------------------------------------------------------------------------
# Tabs — create, rename/configure, delete (all from the same page)
# ---------------------------------------------------------------------------
@client_followup_bp.route('/api/tabs', methods=['GET'])
@login_required
def api_tabs_list():
    guard = require_followup()
    if guard is not None:
        return guard
    now = pk_model_now()
    tabs = ensure_tabs(commit=True)
    serialized, _ = _serialize_tabs(tabs, now=now)
    return jsonify({
        'now': now.isoformat(timespec='seconds'),
        'tabs': serialized,
    })


@client_followup_bp.route('/api/tabs', methods=['POST'])
@login_required
def api_tabs_create():
    guard = require_followup()
    if guard is not None:
        return guard

    tabs = ensure_tabs(commit=False)
    payload = _json_dict()
    name = normalize_tab_name(payload.get('name'))
    if not name:
        return error('Tab name is required.')
    if len(name) > MAX_TAB_NAME_LEN:
        return error(f'Tab name must be {MAX_TAB_NAME_LEN} characters or fewer.')

    mode, err = _validate_entry_mode(payload.get('entry_mode'), default='free')
    if err is not None:
        return err

    key = tab_name_key(name)
    if ClientFollowupTab.query.filter_by(name_key=key).first() is not None:
        return error('A tab with this name already exists.')

    now = pk_model_now()
    max_order = max((t.sort_order or 0 for t in tabs), default=-1)
    tab = ClientFollowupTab(
        name=name,
        name_key=key,
        slug=unique_tab_slug(name),
        entry_mode=mode,
        sort_order=max_order + 1,
        is_default=False,
        created_by=(getattr(current_user, 'username', None) or None),
        created_at=now,
    )
    db.session.add(tab)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return error('A tab with this name already exists.')

    all_tabs = ordered_tabs()
    serialized, counts_by_tab = _serialize_tabs(all_tabs, now=now)
    return jsonify({
        'success': True,
        'tab': tab_to_dict(tab, counts_by_tab),
        'tabs': serialized,
    }), 201


@client_followup_bp.route('/api/tabs/<int:tab_id>/update', methods=['POST'])
@login_required
def api_tabs_update(tab_id):
    guard = require_followup()
    if guard is not None:
        return guard

    ensure_tabs(commit=False)
    tab = db.session.get(ClientFollowupTab, tab_id)
    if tab is None:
        return error('Tab not found.', 404)

    payload = _json_dict()
    if 'name' in payload:
        name = normalize_tab_name(payload.get('name'))
        if not name:
            return error('Tab name is required.')
        if len(name) > MAX_TAB_NAME_LEN:
            return error(f'Tab name must be {MAX_TAB_NAME_LEN} characters or fewer.')
        key = tab_name_key(name)
        dup = ClientFollowupTab.query.filter(
            ClientFollowupTab.name_key == key,
            ClientFollowupTab.id != tab.id,
        ).first()
        if dup is not None:
            return error('A tab with this name already exists.')
        old_key = tab.name_key
        tab.name = name
        tab.name_key = key
        if key != old_key:
            tab.slug = unique_tab_slug(name, exclude_id=tab.id)

    if 'entry_mode' in payload:
        mode, err = _validate_entry_mode(payload.get('entry_mode'),
                                         default=tab.entry_mode or 'free')
        if err is not None:
            return err
        tab.entry_mode = mode

    now = pk_model_now()
    tab.updated_at = now
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return error('A tab with this name already exists.')

    all_tabs = ordered_tabs()
    serialized, counts_by_tab = _serialize_tabs(all_tabs, now=now)
    return jsonify({
        'success': True,
        'tab': tab_to_dict(tab, counts_by_tab),
        'tabs': serialized,
    })


@client_followup_bp.route('/api/tabs/<int:tab_id>/delete', methods=['POST'])
@login_required
def api_tabs_delete(tab_id):
    guard = require_followup()
    if guard is not None:
        return guard

    tabs = ensure_tabs(commit=False)
    tab = next((t for t in tabs if t.id == tab_id), None)
    if tab is None:
        return error('Tab not found.', 404)
    if len(tabs) <= 1:
        return error('Cannot delete the last remaining tab.')

    payload = _json_dict()
    force = payload.get('force') is True
    note_count = ClientFollowupNote.query.filter_by(tab_id=tab.id).count()
    if note_count > 0 and not force:
        return error(
            f'Tab "{tab.name}" still has {note_count} note(s). '
            'Confirm permanent deletion to remove them with the tab.',
            status=400,
            note_count=note_count,
            requires_force=True,
        )

    summary = {'id': tab.id, 'name': tab.name, 'deleted_notes': note_count}
    idx = tabs.index(tab)
    # ORM cascade removes ONLY this tab's notes and their events.
    db.session.delete(tab)
    db.session.commit()

    now = pk_model_now()
    remaining = ordered_tabs()
    fallback = remaining[min(idx, len(remaining) - 1)]
    serialized, _ = _serialize_tabs(remaining, now=now)
    return jsonify({
        'success': True,
        'deleted': summary,
        'fallback_tab_id': fallback.id,
        'tabs': serialized,
    })


# ---------------------------------------------------------------------------
# Reads (strictly scoped to active tab)
# ---------------------------------------------------------------------------
@client_followup_bp.route('/api/board')
@login_required
def api_board():
    """Isolated tab board: pending + completed lists, counters, overdue blockers."""
    guard = require_followup()
    if guard is not None:
        return guard

    now = pk_model_now()
    tabs = ensure_tabs(commit=False)
    active_tab, err = resolve_tab(
        tabs,
        raw_tab_id=request.args.get('tab_id'),
        raw_slug=request.args.get('tab'),
    )
    if err is not None:
        db.session.commit()
        return err

    notes = (
        ClientFollowupNote.query
        .filter(ClientFollowupNote.tab_id == active_tab.id)
        .order_by(
            ClientFollowupNote.status == DONE_STATUS,   # OPEN first
            ClientFollowupNote.follow_up_at.asc(),
            ClientFollowupNote.id.desc(),
        )
        .all()
    )
    for note in notes:
        sync_alarm(note, now=now)

    q = (request.args.get('q') or '').strip().lower()
    pending, done, overdue = [], [], []
    for note in notes:
        payload = note_to_dict(note, now, tab_name=active_tab.name)
        if note.status == DONE_STATUS:
            done.append(payload)
        else:
            pending.append(payload)
            if payload['overdue']:
                overdue.append({
                    'id': note.id,
                    'tab_id': active_tab.id,
                    'tab_name': active_tab.name,
                    'note_no': note.note_no,
                    'client_name': note.client_name or '',
                    'subject': note.subject or '',
                    'follow_up_at': payload['follow_up_at'],
                })
        if q:
            hay = ' '.join([
                note.note_no or '', note.client_name or '',
                note.subject or '', note.details or '',
            ]).lower()
            payload['_match'] = q in hay
        else:
            payload['_match'] = True

    pending = [p for p in pending if p.pop('_match', True)]
    done = [d for d in done if d.pop('_match', True)]

    serialized_tabs, counts_by_tab = _serialize_tabs(tabs, now=now)
    db.session.commit()
    return jsonify({
        'now': now.isoformat(timespec='seconds'),
        'active_tab': tab_to_dict(active_tab, counts_by_tab),
        'tabs': serialized_tabs,
        'pending': pending,
        'done': done,
        'overdue': overdue,
        # Metadata for analysis across tabs; no client-master writes.
        'missed_analysis': [
            {'tab_id': n.tab_id, 'missed_at': iso(n.missed_at),
             'reason': n.missed_reason or ''}
            for n in ClientFollowupNote.query.filter(
                ClientFollowupNote.missed_at.isnot(None)).all()
        ],
        'counts': {
            'pending': len(pending),
            'done': len(done),
            'overdue': len(overdue),
            'total': len(pending) + len(done),
        },
    })


@client_followup_bp.route('/api/alarm_state')
@login_required
def api_alarm_state():
    """Cheap poll for the blocking popup: overdue notes (optionally per tab)."""
    guard = require_followup()
    if guard is not None:
        return guard

    now = pk_model_now()
    tabs = ensure_tabs(commit=False)
    tab_names = {t.id: t.name for t in tabs}

    raw_tid = request.args.get('tab_id')
    raw_slug = request.args.get('tab')
    scoped_tab = None
    if ((raw_tid is not None and raw_tid.strip() != '')
            or (raw_slug is not None and raw_slug.strip() != '')):
        scoped_tab, err = resolve_tab(tabs, raw_tab_id=raw_tid, raw_slug=raw_slug)
        if err is not None:
            db.session.commit()
            return err

    query = ClientFollowupNote.query.filter(ClientFollowupNote.status == OPEN_STATUS)
    if scoped_tab is not None:
        query = query.filter(ClientFollowupNote.tab_id == scoped_tab.id)
    rows = query.order_by(ClientFollowupNote.follow_up_at.asc()).all()

    overdue = []
    for note in rows:
        sync_alarm(note, now=now)
        if is_overdue(note, now):
            overdue.append({
                'id': note.id,
                'tab_id': note.tab_id,
                'tab_name': tab_names.get(note.tab_id, ''),
                'note_no': note.note_no,
                'client_name': note.client_name or '',
                'subject': note.subject or '',
                'follow_up_at': iso(note.follow_up_at),
            })
    db.session.commit()
    return jsonify({
        'now': now.isoformat(timespec='seconds'),
        'tab_id': scoped_tab.id if scoped_tab is not None else None,
        'overdue_count': len(overdue),
        'notes': overdue,
    })


@client_followup_bp.route('/api/clients/search')
@login_required
def api_clients_search():
    """Read-only client suggestions for the combo box (free text also OK)."""
    guard = require_followup()
    if guard is not None:
        return guard
    return jsonify({'clients': search_clients(request.args.get('q') or '')})


# ---------------------------------------------------------------------------
# Create (scoped to active tab)
# ---------------------------------------------------------------------------
@client_followup_bp.route('/api/notes', methods=['POST'])
@login_required
def api_create():
    guard = require_followup()
    if guard is not None:
        return guard

    tabs = ensure_tabs(commit=False)
    payload = _json_dict()
    target_tab, err = resolve_tab(
        tabs,
        raw_tab_id=payload.get('tab_id'),
        raw_slug=payload.get('tab'),
    )
    if err is not None:
        return err

    client_name = str(payload.get('client_name') or '').strip()
    subject = str(payload.get('subject') or '').strip()
    details = str(payload.get('details') or '').strip()
    if not client_name:
        return error('Client name is required.')
    if not subject:
        return error('What the client asked for is required.')
    try:
        follow_up_at = parse_dt(payload.get('follow_up_at'))
    except ValueError as exc:
        return error(str(exc))
    now = pk_model_now()
    if follow_up_at <= now:
        return error('The follow-up time must be in the future.')

    note = ClientFollowupNote(
        tab_id=target_tab.id,
        note_no=next_note_no(),
        client_name=client_name[:160],
        client_code=str(payload.get('client_code') or '').strip()[:50],
        client_ref_id=payload.get('client_ref_id') or None,
        subject=subject[:300],
        details=details[:1000],
        follow_up_at=follow_up_at,
        status=OPEN_STATUS,
        created_by=(getattr(current_user, 'username', None) or None),
        created_at=now,
    )
    db.session.add(note)
    db.session.flush()
    log_event(note, 'CREATED',
              f'[{target_tab.name}] {note.client_name}: {note.subject} @ {follow_up_at}')
    sync_alarm(note, now=now, commit=False)
    db.session.commit()
    return jsonify({'success': True,
                    'note': note_to_dict(note, now, tab_name=target_tab.name)}), 201


# ---------------------------------------------------------------------------
# Snooze — reschedule the follow-up time (clears the blocking alarm)
# ---------------------------------------------------------------------------
@client_followup_bp.route('/api/notes/<int:note_id>/snooze', methods=['POST'])
@login_required
def api_snooze(note_id):
    guard = require_followup()
    if guard is not None:
        return guard
    payload = _json_dict()
    note, err = _get_note_or_404(note_id, payload=payload)
    if err is not None:
        return err
    if note.status != OPEN_STATUS:
        return error('Only pending notes can be snoozed.')

    try:
        new_time = parse_dt(payload.get('follow_up_at'))
    except ValueError as exc:
        return error(str(exc))
    now = pk_model_now()
    if new_time <= now:
        return error('The new follow-up time must be in the future.')

    old = note.follow_up_at
    note.follow_up_at = new_time
    note.snooze_count = (note.snooze_count or 0) + 1
    log_event(note, 'SNOOZED', f'{old} -> {new_time}')
    sync_alarm(note, now=now, commit=False)
    db.session.commit()
    return jsonify({'success': True, 'note': note_to_dict(note, now)})


# ---------------------------------------------------------------------------
# Mark done / reopen
# ---------------------------------------------------------------------------
@client_followup_bp.route('/api/notes/<int:note_id>/done', methods=['POST'])
@login_required
def api_done(note_id):
    guard = require_followup()
    if guard is not None:
        return guard
    payload = _json_dict()
    note, err = _get_note_or_404(note_id, payload=payload)
    if err is not None:
        return err
    if note.status == DONE_STATUS:
        return error('Note is already marked done.')

    now = pk_model_now()
    note.status = DONE_STATUS
    note.done_by = (getattr(current_user, 'username', None) or None)
    note.done_at = now
    log_event(note, 'DONE', 'Marked done')
    sync_alarm(note, now=now, commit=False)
    db.session.commit()
    return jsonify({'success': True, 'note': note_to_dict(note, now)})


@client_followup_bp.route('/api/notes/<int:note_id>/reopen', methods=['POST'])
@login_required
def api_reopen(note_id):
    guard = require_followup()
    if guard is not None:
        return guard
    payload = _json_dict()
    note, err = _get_note_or_404(note_id, payload=payload)
    if err is not None:
        return err
    if note.status != DONE_STATUS:
        return error('Only completed notes can be reopened.')

    now = pk_model_now()
    note.status = OPEN_STATUS
    note.done_by = None
    note.done_at = None
    log_event(note, 'REOPENED', 'Back to pending')
    sync_alarm(note, now=now, commit=False)
    db.session.commit()
    return jsonify({'success': True, 'note': note_to_dict(note, now)})


# ---------------------------------------------------------------------------
# Delete (permanent — the board belongs to a single user)
# ---------------------------------------------------------------------------
@client_followup_bp.route('/api/notes/<int:note_id>/delete', methods=['POST'])
@login_required
def api_delete(note_id):
    guard = require_followup()
    if guard is not None:
        return guard
    payload = _json_dict()
    note, err = _get_note_or_404(note_id, payload=payload)
    if err is not None:
        return err

    summary = {'id': note.id, 'tab_id': note.tab_id,
               'note_no': note.note_no, 'client_name': note.client_name or ''}
    db.session.delete(note)
    db.session.commit()
    return jsonify({'success': True, 'deleted': summary})


@client_followup_bp.route('/api/notes/<int:note_id>/missed', methods=['POST'])
@login_required
def api_missed(note_id):
    """Flag, edit or clear a missed-client reason without changing status/time."""
    guard = require_followup()
    if guard is not None:
        return guard
    payload = _json_dict()
    note, err = _get_note_or_404(note_id, payload=payload)
    if err is not None:
        return err
    if payload.get('clear') is True:
        if note.missed_at is None:
            return error('Note is not flagged.')
        log_event(note, 'MISSED_CLEARED', note.missed_reason or '')
        note.missed_at = None
        note.missed_reason = None
    else:
        reason = payload.get('reason')
        if not isinstance(reason, str) or not reason.strip():
            return error('Please enter a reason or observation.')
        reason = reason.strip()
        if len(reason) > 1000:
            return error('Reason must be 1000 characters or fewer.')
        if note.missed_at is None:
            if note.status != OPEN_STATUS:
                return error('Only pending notes can be flagged.')
            note.missed_at = pk_model_now()
            event = 'MISSED_FLAGGED'
        else:
            event = 'MISSED_UPDATED'
        note.missed_reason = reason
        log_event(note, event, reason[:300])
    db.session.commit()
    return jsonify({'success': True, 'note': note_to_dict(note)})
