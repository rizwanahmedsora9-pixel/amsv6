"""Client Follow Up — JSON API: board, create, snooze, done, reopen, alarm.

Every route is gated by :func:`require_followup` (403 for anyone who is not
the allowlisted user).  Mutations write ONLY ``client_followup_*`` tables;
the client combo is a read-only SELECT.
"""
from __future__ import annotations

from flask import jsonify, request
from flask_login import current_user, login_required

from models import ClientFollowupNote, db, pk_model_now

from ._common import (
    DONE_STATUS,
    OPEN_STATUS,
    client_followup_bp,
    is_overdue,
    iso,
    log_event,
    next_note_no,
    note_to_dict,
    parse_dt,
    require_followup,
    search_clients,
    sync_alarm,
)


def error(message, status=400):
    return jsonify({'success': False, 'error': message}), status


def _get_note_or_404(note_id):
    note = db.session.get(ClientFollowupNote, note_id)
    if note is None:
        return None, (jsonify({'success': False, 'error': 'Note not found.'}), 404)
    return note, None


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------
@client_followup_bp.route('/api/board')
@login_required
def api_board():
    """Full board: pending + completed lists, counters, overdue blockers."""
    guard = require_followup()
    if guard is not None:
        return guard

    now = pk_model_now()
    notes = ClientFollowupNote.query.order_by(
        ClientFollowupNote.status == DONE_STATUS,   # OPEN first
        ClientFollowupNote.follow_up_at.asc(),
        ClientFollowupNote.id.desc(),
    ).all()
    for note in notes:
        sync_alarm(note, now=now)

    q = (request.args.get('q') or '').strip().lower()
    pending, done, overdue = [], [], []
    for note in notes:
        payload = note_to_dict(note, now)
        if note.status == DONE_STATUS:
            done.append(payload)
        else:
            pending.append(payload)
            if payload['overdue']:
                overdue.append({
                    'id': note.id,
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

    db.session.commit()
    return jsonify({
        'now': now.isoformat(timespec='seconds'),
        'pending': pending,
        'done': done,
        'overdue': overdue,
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
    """Cheap poll for the blocking popup: overdue notes only."""
    guard = require_followup()
    if guard is not None:
        return guard

    now = pk_model_now()
    rows = ClientFollowupNote.query.filter(
        ClientFollowupNote.status == OPEN_STATUS
    ).order_by(ClientFollowupNote.follow_up_at.asc()).all()
    overdue = []
    for note in rows:
        sync_alarm(note, now=now)
        if is_overdue(note, now):
            overdue.append({
                'id': note.id,
                'note_no': note.note_no,
                'client_name': note.client_name or '',
                'subject': note.subject or '',
                'follow_up_at': iso(note.follow_up_at),
            })
    db.session.commit()
    return jsonify({
        'now': now.isoformat(timespec='seconds'),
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
# Create
# ---------------------------------------------------------------------------
@client_followup_bp.route('/api/notes', methods=['POST'])
@login_required
def api_create():
    guard = require_followup()
    if guard is not None:
        return guard

    payload = request.get_json(silent=True) or {}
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
              f'{note.client_name}: {note.subject} @ {follow_up_at}')
    sync_alarm(note, now=now, commit=False)
    db.session.commit()
    return jsonify({'success': True, 'note': note_to_dict(note, now)}), 201


# ---------------------------------------------------------------------------
# Snooze — reschedule the follow-up time (clears the blocking alarm)
# ---------------------------------------------------------------------------
@client_followup_bp.route('/api/notes/<int:note_id>/snooze', methods=['POST'])
@login_required
def api_snooze(note_id):
    guard = require_followup()
    if guard is not None:
        return guard
    note, err = _get_note_or_404(note_id)
    if err is not None:
        return err
    if note.status != OPEN_STATUS:
        return error('Only pending notes can be snoozed.')

    payload = request.get_json(silent=True) or {}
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
    note, err = _get_note_or_404(note_id)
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
    note, err = _get_note_or_404(note_id)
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
    note, err = _get_note_or_404(note_id)
    if err is not None:
        return err

    summary = {'id': note.id, 'note_no': note.note_no,
               'client_name': note.client_name or ''}
    db.session.delete(note)
    db.session.commit()
    return jsonify({'success': True, 'deleted': summary})
