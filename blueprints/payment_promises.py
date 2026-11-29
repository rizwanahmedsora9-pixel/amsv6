"""Promise tracker only: never records payments or alters account balances."""
from datetime import datetime
from decimal import Decimal, InvalidOperation

from flask import Blueprint, jsonify, render_template, request
from flask_login import current_user, login_required
from sqlalchemy.orm import selectinload
from models import db, pk_model_now, PaymentPromise, PaymentPromiseEvent

MODULE_CONFIG = {'name': 'Payment Promises', 'url_prefix': '/payment-promises', 'enabled': True}
payment_promises_bp = Blueprint('payment_promises', __name__)


def admin():
    return getattr(current_user, 'role', '') in ('admin', 'root')


def error(message, status=400):
    return jsonify(success=False, error=message), status


def log(row, action, detail=''):
    db.session.add(PaymentPromiseEvent(promise=row, action=action, detail=detail[:500],
                                       by_user=current_user.username, at=pk_model_now()))


def parse_due(value):
    try:
        dt = datetime.fromisoformat(str(value or ''))
        if dt.tzinfo is not None or dt <= pk_model_now():
            raise ValueError()
        return dt
    except (TypeError, ValueError):
        raise ValueError('Enter a future date and time (Pakistan time).')


def serialize(row, now):
    return {'id': row.id, 'number': 'PP-%06d' % row.id, 'party_name': row.party_name,
            'party_type': row.party_type, 'amount': str(row.amount), 'due_at': row.due_at.isoformat(),
            'note': row.note, 'status': row.status, 'overdue': row.status == 'PENDING' and now > row.due_at,
            'created_at': row.created_at.isoformat(), 'created_by': row.created_by,
            'completed_at': row.completed_at.isoformat() if row.completed_at else None,
            'completed_by': row.completed_by,
            'events': [{'action': e.action, 'detail': e.detail, 'by': e.by_user,
                        'at': e.at.isoformat()} for e in row.events]}


@payment_promises_bp.route('/', strict_slashes=False)
@login_required
def board():
    return render_template('payment_promises.html', is_admin=admin())


@payment_promises_bp.route('/api/board')
@login_required
def api_board():
    now = pk_model_now()
    rows = PaymentPromise.query.options(selectinload(PaymentPromise.events)).order_by(
        PaymentPromise.due_at.asc(), PaymentPromise.id.desc()).all()
    return jsonify(is_admin=admin(), now=now.isoformat(), promises=[serialize(r, now) for r in rows])


@payment_promises_bp.route('/api/alarm_state')
@login_required
def alarm_state():
    rows = PaymentPromise.query.filter(PaymentPromise.status == 'PENDING',
                                       PaymentPromise.due_at < pk_model_now()).order_by(PaymentPromise.due_at).all()
    return jsonify(overdue_count=len(rows), promises=[{'number': 'PP-%06d' % r.id,
                                                       'party_name': r.party_name} for r in rows])


@payment_promises_bp.route('/api/promises', methods=['POST'])
@login_required
def create():
    if not admin():
        return error('Admin only.', 403)
    data = request.get_json(silent=True) or {}
    name = str(data.get('party_name') or '').strip()
    kind = data.get('party_type')
    note = str(data.get('note') or '').strip()
    if not name or len(name) > 160 or kind not in ('Supplier', 'Party') or len(note) > 500:
        return error('Enter a name (up to 160 characters), a type, and a note of up to 500 characters.')
    try:
        amount = Decimal(str(data.get('amount', '')))
        if not amount.is_finite() or amount <= 0 or amount >= Decimal('100000000000000') or amount.as_tuple().exponent < -2:
            raise ValueError()
        due = parse_due(data.get('due_at'))
    except (InvalidOperation, ValueError):
        return error('Enter a valid positive amount (up to 2 decimals) and a future date and time (Pakistan time).')
    row = PaymentPromise(party_name=name, party_type=kind, amount=amount, due_at=due,
                         note=note, created_by=current_user.username)
    db.session.add(row)
    log(row, 'CREATED', 'Promised for ' + due.isoformat(timespec='minutes'))
    db.session.commit()
    return jsonify(success=True, promise=serialize(row, pk_model_now()))


@payment_promises_bp.route('/api/promises/<int:id>/complete', methods=['POST'])
@login_required
def complete(id):
    row = PaymentPromise.query.get_or_404(id)
    if row.status != 'PENDING':
        return error('Promise is already completed.')
    row.status = 'COMPLETED'
    row.completed_at = pk_model_now()
    row.completed_by = current_user.username
    log(row, 'COMPLETED', 'Marked fulfilled in tracker only; no payment was recorded.')
    db.session.commit()
    return jsonify(success=True)


@payment_promises_bp.route('/api/promises/<int:id>/reset', methods=['POST'])
@login_required
def reset(id):
    if not admin():
        return error('Admin only.', 403)
    row = PaymentPromise.query.get_or_404(id)
    if row.status != 'PENDING':
        return error('Only pending promises can be rescheduled.')
    data = request.get_json(silent=True) or {}
    try:
        due = parse_due(data.get('due_at'))
    except ValueError as exc:
        return error(str(exc))
    if due == row.due_at:
        return error('Choose a different date or time.')
    reason = str(data.get('reason') or '').strip()
    if len(reason) > 200:
        return error('Reason must be at most 200 characters.')
    log(row, 'RESCHEDULED', f'{row.due_at.isoformat(timespec="minutes")} → {due.isoformat(timespec="minutes")}' + (f' — {reason}' if reason else ''))
    row.due_at = due
    db.session.commit()
    return jsonify(success=True)


@payment_promises_bp.route('/api/promises/<int:id>/delete', methods=['POST'])
@login_required
def delete(id):
    if not admin():
        return error('Admin only.', 403)
    if (request.get_json(silent=True) or {}).get('confirm') != 'DELETE':
        return error('Deletion must be confirmed.')
    row = PaymentPromise.query.get_or_404(id)
    db.session.delete(row)
    db.session.commit()
    return jsonify(success=True)
