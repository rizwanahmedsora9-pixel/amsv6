"""HTTP routes: api."""
from __future__ import annotations

from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, send_file, Response, make_response, send_from_directory, abort, session, current_app
from flask_login import login_required, login_user, logout_user, current_user
from datetime import datetime, date, timedelta
from sqlalchemy import func, case, text, or_, and_, exists, not_
from types import SimpleNamespace
from decimal import Decimal, ROUND_HALF_UP
import os, io, json, re, logging, calendar

from models import *
from app.services.api import *  # noqa
from app.services.financial_ledgers import _client_snapshot_for
from utils.audit import audit_log

bp = Blueprint('api', __name__)

@bp.route('/api/ui/theme', methods=['GET', 'POST'])
def ui_theme_preference_api():
    if request.method == 'GET':
        stored = (session.get('ui_theme') or '').strip().lower()
        theme = stored if stored in ('light', 'dark') else None
        return jsonify({'theme': theme})

    payload = request.get_json(silent=True) or {}
    theme = str(payload.get('theme', '')).strip().lower()
    if theme not in ('light', 'dark'):
        return jsonify({'ok': False, 'error': 'Invalid theme'}), 400
    session['ui_theme'] = theme
    return jsonify({'ok': True, 'theme': theme})


@bp.route('/api/client_booking_status/<client_code>')
@login_required
def api_client_booking_status(client_code):
    client = get_client_by_input(client_code)
    if not client:
        return jsonify([])

    # An edit form must see the booking balance as it was BEFORE the sale it
    # is editing.  The edit handler recomputes balances with the edited sale's
    # own entries/allocations excluded (see
    # app/blueprints/sales/_direct_sales_edit_direct_sale.py), so the status
    # panel and the pre-save validation must use the same view — otherwise
    # re-opening a sale that consumed the whole booking shows balance 0 and
    # the form demands a rate for rows the server still treats as booked
    # fulfilment (rate 0).  ``?exclude_sale_id=`` is only passed by the edit
    # modal; the add flow never passes it.
    exclude_sale_id = None
    raw_exclude = (request.args.get('exclude_sale_id') or '').strip()
    if raw_exclude:
        try:
            exclude_sale_id = int(raw_exclude)
        except (TypeError, ValueError):
            exclude_sale_id = None
    # Mirrors the edit handler's exclusion exactly (same OR predicate, so the
    # client-side view can never diverge from what the server will compute).
    own_movement_filter = None
    if exclude_sale_id is not None:
        own_movement_filter = or_(
            Entry.source_module != 'sales',
            Entry.source_id != exclude_sale_id,
        )

    # Get bookings by client name (Booking model uses name)
    bookings = Booking.query.filter(
        func.lower(func.trim(Booking.client_name)) == func.lower(func.trim(client.name)),
        Booking.is_void == False
    ).all()
    booking_ids = [b.id for b in bookings]

    def _material_key(v):
        txt = (v or '').strip().lower()
        return re.sub(r'[^a-z0-9]+', '', txt)

    def _fmt_date_short(dt_val):
        if not dt_val:
            return ''
        try:
            return dt_val.strftime('%Y-%m-%d')
        except Exception:
            return str(dt_val)

    booked_totals = {}
    material_labels = {}
    # Per-material booking lots in FIFO order (oldest first). Used to report
    # which lot is next to deliver and at which rate, so the sale page shows a
    # FIFO-correct rate and split (old booking consumed before new).
    material_lots = {}
    all_lot_items = []
    if booking_ids:
        items = []
        for idx in range(0, len(booking_ids), 900):
            items.extend(
                BookingItem.query.filter(BookingItem.booking_id.in_(booking_ids[idx:idx + 900])).all()
            )  # BookingItem doesn't have is_void, parent Booking does
        # Sort items by booking date/id so FIFO lot order is deterministic.
        items.sort(
            key=lambda it: (
                (it.booking.date_posted if it.booking and getattr(it.booking, 'date_posted', None) else datetime.min),
                (it.booking.id if it.booking and getattr(it.booking, 'id', None) else 0),
                it.id or 0,
            )
        )
        all_lot_items = items
        for item in items:
            raw_mat = (item.material_name or '').strip()
            key = _material_key(raw_mat)
            if not key:
                continue
            booked_totals[key] = booked_totals.get(key, 0) + (item.qty or 0)
            if key not in material_labels:
                material_labels[key] = raw_mat
            booking = item.booking
            bill_ref = ''
            if booking:
                bill_ref = (booking.manual_bill_no or booking.auto_bill_no or f"BK-{booking.id}")
            material_lots.setdefault(key, []).append({
                'booking_item_id': item.id,
                'booking_id': booking.id if booking else None,
                'bill_no': bill_ref,
                'booking_date': _fmt_date_short(booking.date_posted if booking else None),
                'material': raw_mat,
                'booked_qty': float(item.qty or 0),
                'rate': float(item.price_at_time or 0),
            })

    # Get delivered totals from Entry (OUT)
    client_name_norm = (client.name or '').strip().lower()
    entries_q = Entry.query.filter(
        (Entry.client_code == client.code) | (func.lower(func.trim(Entry.client)) == client_name_norm),
        Entry.type == 'OUT'
    ).filter(
        Entry.is_void == False,
        # Direct Sale credit/cash rows must not consume booking balance.
        not_(and_(Entry.nimbus_no == 'Direct Sale', Entry.client_category != 'Booking Delivery'))
    )
    if own_movement_filter is not None:
        entries_q = entries_q.filter(own_movement_filter)
    entries = entries_q.all()

    delivered_totals = {}
    for e in entries:
        key = _material_key(e.booked_material or e.material)
        if not key:
            continue
        delivered_totals[key] = delivered_totals.get(key, 0) + e.qty

    returned_totals = {}
    returns_q = Entry.query.filter(
        (Entry.client_code == client_code) | (func.lower(func.trim(Entry.client)) == client_name_norm),
        Entry.type == 'IN',
        Entry.is_void == False,
        Entry.nimbus_no == 'Material Return',
        Entry.transaction_category == 'Booked Return'
    )
    if own_movement_filter is not None:
        returns_q = returns_q.filter(own_movement_filter)
    returns = returns_q.all()
    for e in returns:
        key = _material_key(e.material)
        if not key:
            continue
        returned_totals[key] = returned_totals.get(key, 0) + e.qty

    # Actual allocated qty per booking item (source of truth for what was
    # already delivered against which booking lot).
    allocated_by_item = {}
    lot_item_ids = [it.id for it in all_lot_items if it.id]
    if lot_item_ids:
        alloc_q = db.session.query(
            BookingAllocation.booking_item_id,
            func.sum(BookingAllocation.qty)
        ).join(DirectSaleItem).join(DirectSale).filter(
            BookingAllocation.booking_item_id.in_(lot_item_ids),
            BookingAllocation.is_void == False,
            DirectSale.is_void == False
        )
        if exclude_sale_id is not None:
            # Per-lot remaining must ignore the edited sale's own allocations
            # for the same reason the delivered totals do (see above).
            alloc_q = alloc_q.filter(DirectSale.id != exclude_sale_id)
        alloc_rows = alloc_q.group_by(BookingAllocation.booking_item_id).all()
        allocated_by_item = {row[0]: float(row[1] or 0) for row in alloc_rows}

    status_data = []
    for key, booked_qty in booked_totals.items():
        delivered_qty = delivered_totals.get(key, 0)
        returned_qty = returned_totals.get(key, 0)
        net_consumed = max(0.0, float(delivered_qty or 0) - float(returned_qty or 0))

        # Remaining per lot: prefer actual allocation records (exact truth of
        # which booking was delivered). This keeps the sale-page rate/split
        # aligned with real allocations even when bookings were backdated.
        # Fallback: FIFO replay of net delivered qty when no allocations exist,
        # or when booked returns exist (returns replenish pool beyond the
        # original allocation records).
        lots = []
        has_any_allocation = any((allocated_by_item.get(lot.get('booking_item_id'), 0.0) > 0) for lot in material_lots.get(key, []))
        has_returns = float(returned_totals.get(key, 0) or 0) > 0
        if has_any_allocation and not has_returns:
            for lot in material_lots.get(key, []):
                lot_booked = float(lot.get('booked_qty') or 0)
                alloc_qty = float(allocated_by_item.get(lot.get('booking_item_id'), 0.0) or 0)
                lot_remaining = max(0.0, lot_booked - alloc_qty)
                if lot_remaining > 0:
                    lots.append({
                        'booking_item_id': lot.get('booking_item_id'),
                        'booking_id': lot.get('booking_id'),
                        'bill_no': lot.get('bill_no') or '',
                        'booking_date': lot.get('booking_date') or '',
                        'booked_qty': lot_booked,
                        'remaining_qty': lot_remaining,
                        'rate': float(lot.get('rate') or 0),
                    })
        else:
            # No allocations recorded (legacy/edge case), or returns exist:
            # fall back to FIFO consumption over delivery totals.
            remaining_to_consume = net_consumed
            for lot in material_lots.get(key, []):
                lot_booked = float(lot.get('booked_qty') or 0)
                consumed = min(lot_booked, remaining_to_consume) if remaining_to_consume > 0 else 0.0
                remaining_to_consume = max(0.0, remaining_to_consume - consumed)
                lot_remaining = max(0.0, lot_booked - consumed)
                if lot_remaining > 0:
                    lots.append({
                        'booking_item_id': lot.get('booking_item_id'),
                        'booking_id': lot.get('booking_id'),
                        'bill_no': lot.get('bill_no') or '',
                        'booking_date': lot.get('booking_date') or '',
                        'booked_qty': lot_booked,
                        'remaining_qty': lot_remaining,
                        'rate': float(lot.get('rate') or 0),
                    })

        # Next rate = FIFO-next lot with remaining qty (oldest remaining first).
        # If nothing remains, fall back to the newest lot's rate for reference.
        fifo_next_rate = 0.0
        if lots:
            fifo_next_rate = float(lots[0].get('rate') or 0)
        else:
            all_lots = material_lots.get(key, [])
            if all_lots:
                fifo_next_rate = float(all_lots[-1].get('rate') or 0)

        status_data.append({
            'material': material_labels.get(key, key),
            'booked': booked_qty,
            'delivered': delivered_qty,
            'returned': returned_qty,
            'balance': booked_qty - delivered_qty + returned_qty,
            'unit_price': fifo_next_rate,
            # FIFO lot breakdown (oldest remaining first) so the sale page can
            # split a delivery across bookings/rates when qty spans lots.
            'fifo_next_rate': fifo_next_rate,
            'lots': lots,
        })

    return jsonify(status_data)


@bp.route('/api/client_financial_summary/<client_code>')
@login_required
def api_client_financial_summary(client_code):
    client = get_client_by_input(client_code)
    if not client:
        resp = jsonify({'found': False, 'generated_at': pk_now().strftime('%Y-%m-%d %H:%M:%S')})
        resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        resp.headers['Pragma'] = 'no-cache'
        resp.headers['Expires'] = '0'
        return resp
    unified_ledger = build_client_financial_ledger(client, snapshot=_client_snapshot_for(client))
    summary = {
        'balance': float(unified_ledger.get('closing_balance') or 0),
        'debit_total': float(unified_ledger.get('total_debit') or 0),
        'credit_total': float(unified_ledger.get('total_credit') or 0),
        'cash_received_total': float(unified_ledger.get('total_credit') or 0),
        'waive_off_total': sum(float(row.get('credit') or 0) for row in unified_ledger.get('rows', []) if row.get('type') == 'Waive-Off'),
        'status': (unified_ledger.get('status') or '').lower(),
    }
    resp = jsonify({
        'found': True,
        'client_name': client.name,
        'client_code': client.code,
        'generated_at': pk_now().strftime('%Y-%m-%d %H:%M:%S'),
        **summary
    })
    resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    resp.headers['Pragma'] = 'no-cache'
    resp.headers['Expires'] = '0'
    return resp


@bp.route('/api/last_sold_price')
@login_required
def api_last_sold_price():
    client = request.args.get('client', '').strip()
    material = request.args.get('material', '').strip()
    if not client or not material:
        return jsonify({'found': False, 'price': None})
    item = db.session.query(DirectSaleItem).join(
        DirectSale, DirectSaleItem.sale_id == DirectSale.id
    ).filter(
        DirectSale.is_void == False,
        DirectSale.client_name == client,
        DirectSaleItem.product_name == material,
    ).order_by(DirectSale.date_posted.desc()).first()
    if item:
        sale_date = item.direct_sale.date_posted.strftime('%Y-%m-%d') if item.direct_sale and item.direct_sale.date_posted else ''
        return jsonify({'found': True, 'price': item.price_at_time, 'date': sale_date})
    return jsonify({'found': False, 'price': None})


@bp.route('/api/material_next_code')
@login_required
def api_material_next_code():
    category_id = (request.args.get('category_id') or '').strip()
    material_name = (request.args.get('material_name') or '').strip()
    category = None
    if category_id:
        try:
            category = db.session.get(MaterialCategory, int(category_id))
        except Exception:
            category = None
    if not category:
        category = get_or_create_material_category('General')
    code = _next_material_code_for_category(category, material_name=material_name)
    return jsonify({
        'success': True,
        'code': code,
        'category_id': category.id if category else None,
        'category_name': category.name if category else 'General',
        'is_ft_product': bool((material_name or '').strip().upper().startswith('FT-'))
    })


@bp.route('/api/client_next_code')
@login_required
def api_client_next_code():
    return jsonify({
        'success': True,
        'code': generate_client_code()
    })


@bp.route('/api/notifications/contact_history/<int:bill_id>')
@login_required
def api_notifications_contact_history(bill_id):
    pb = db.session.get(PendingBill, bill_id)
    if not pb:
        return jsonify({'error': 'Pending bill not found'}), 404

    logs = FollowUpContact.query.filter_by(pending_bill_id=pb.id).order_by(
        FollowUpContact.contacted_at.desc(),
        FollowUpContact.id.desc()
    ).all()
    return jsonify([{
        'id': x.id,
        'contacted_at': x.contacted_at.strftime('%Y-%m-%d %H:%M') if x.contacted_at else '',
        'channel': x.channel or '',
        'response': x.response or '',
        'note': x.note or '',
        'created_by': x.created_by or ''
    } for x in logs])


@bp.route('/api/notifications/due')
@login_required
def api_notifications_due():
    """Due follow-up reminders for the alarm dialog — a PURE READ.

    Every open tab polls this every 15 seconds.  Marking ``alerted_at`` here
    turned that poll into a write (and a commit) on the shared SQLite file, so
    on a rollback-journal host (PythonAnywhere) the alarm could take the write
    lock on every tab, every 15 seconds — which is exactly what makes an
    unrelated save fail with "database is busy".  The reminder only needs to be
    alarmed ONCE per tab session, and the dialog acknowledges it explicitly
    (``/api/notifications/due/ack``), so the poll itself must not write.
    """
    now = pk_now()
    # Never alarm for a bill that has already been paid or voided, even if a
    # stale reminder exists from older data or another payment workflow.
    due = FollowUpReminder.query.join(PendingBill).filter(
        FollowUpReminder.is_done == False,
        FollowUpReminder.remind_at <= now,
        FollowUpReminder.alerted_at == None,
        PendingBill.is_paid == False,
        PendingBill.is_void == False,
    ).order_by(FollowUpReminder.remind_at.asc()).all()
    payload = []
    for r in due:
        pb = r.pending_bill
        payload.append({
            'id': r.id,
            'client': pb.client_name if pb else '',
            'bill_no': pb.bill_no if pb else '',
            'amount': float(pb.amount or 0) if pb else 0,
            'note': r.note or '',
            'remind_at': r.remind_at.strftime('%Y-%m-%d %H:%M')
        })
    return jsonify(payload)


@bp.route('/api/notifications/due/ack', methods=['POST'])
@login_required
def api_notifications_due_ack():
    """Record that the due reminders were shown (one write, when the browser
    says it actually displayed them — never on a poll)."""
    raw = request.get_json(silent=True) or {}
    ids = []
    for value in (raw.get('ids') or request.form.getlist('ids[]') or []):
        try:
            ids.append(int(value))
        except (TypeError, ValueError):
            continue
    if not ids:
        return jsonify({'ok': True, 'marked': 0})
    now = pk_now()
    marked = 0
    for reminder in FollowUpReminder.query.filter(
        FollowUpReminder.id.in_(ids),
        FollowUpReminder.alerted_at == None,
    ).all():
        reminder.alerted_at = now
        marked += 1
    if marked:
        db.session.commit()
    return jsonify({'ok': True, 'marked': marked})


def _ledger_revision():
    """Cheap change token for the live GRN / Profit & Loss screens.

    A replay of the full FIFO ledger is far too expensive to poll.  SQLite
    updates the database file (or its WAL sidecar) on every committed business
    transaction, including edits and voids, so the browser can poll this tiny
    token and only request a fresh projection when the underlying data moved.
    """
    import hashlib
    from pathlib import Path

    raw_path = current_app.config.get("APP_DB_PATH") or ""
    parts = []
    for suffix in ("", "-wal", "-shm"):
        try:
            stat = Path(f"{raw_path}{suffix}").stat()
            parts.append(f"{suffix}:{stat.st_size}:{stat.st_mtime_ns}")
        except (OSError, ValueError, TypeError):
            parts.append(f"{suffix}:missing")
    # Deliberately no PRAGMA data_version here: that counter is per SQLite
    # connection and can change when Flask checks out a different pooled
    # connection, which would make the UI refresh even with no business change.
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:32]


@bp.route('/api/ledger_revision')
@login_required
def api_ledger_revision():
    """Return the current stock/sales ledger revision (no FIFO replay)."""
    response = jsonify({
        "ok": True,
        "revision": _ledger_revision(),
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    })
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return response


@bp.route('/api/grn_consumption')
@login_required
def api_grn_consumption():
    """Per-lot GRN consumption, for the GRN screen's live indicator refresh.

    Read-only and derived from the same authoritative FIFO replay the Profit &
    Loss report uses for COGS (posted GRNAllocation rows first, then the dated
    global movement replay), so a refresh can never invent a different answer
    than a page load or disagree with reported cost.
    """
    from app.services.grn_consumption import build_grn_consumption

    raw = (request.args.get('grn_ids') or '').strip()
    ids = [int(part) for part in re.split(r'[,\s]+', raw) if part.isdigit()]
    data = build_grn_consumption(grn_ids=ids or None)

    def stamp(value):
        return value.isoformat(sep=' ', timespec='minutes') if hasattr(value, 'isoformat') else value

    items = {
        str(item_id): {**row, 'date': stamp(row.get('date'))}
        for item_id, row in data['items'].items()
    }
    grns = {}
    for grn_id, row in data['grns'].items():
        payload = {key: value for key, value in row.items() if key != 'items'}
        payload['date'] = stamp(payload.get('date'))
        grns[str(grn_id)] = payload
    return jsonify({
        'ok': True,
        'items': items,
        'grns': grns,
        'inventory': data['inventory'],
        'warnings': data['warnings'][:20],
        'notes': data['notes'],
    })


@bp.route('/api/clients/search')
@login_required
def api_clients_search():
    q = request.args.get('q', '').strip()
    query = Client.query.filter(Client.is_active == True)
    if q:
        query = query.filter(
            db.or_(Client.name.ilike(f'%{q}%'), Client.code.ilike(f'%{q}%'))
        )
    clients = query.order_by(Client.name.asc(), Client.id.asc()).limit(25).all()
    return jsonify([{'id': c.id, 'name': c.name, 'code': c.code, 'category': c.category} for c in clients])


@bp.route('/api/suppliers/search')
@login_required
def api_suppliers_search():
    q = request.args.get('q', '').strip()
    query = Supplier.query.filter(Supplier.is_active == True)
    if q:
        query = query.filter(Supplier.name.ilike(f'%{q}%'))
    suppliers = query.order_by(Supplier.name.asc(), Supplier.id.asc()).limit(25).all()
    return jsonify([{'id': s.id, 'name': s.name, 'phone': s.phone or ''} for s in suppliers])


@bp.route('/api/check_bill/<path:bill_no>')
@login_required
def check_bill_api(bill_no):
    """Check a bill reference across every bill-bearing source.

    The legacy implementation probed only ``Entry.bill_no``, so auto-billed
    sales (``direct_sale.auto_bill_no``) reported ``exists: false`` while
    the row and its page existed.  The shared ``_lookup_bill`` matcher walks
    bookings, payments, invoices, sales, GRNs and pending bills.
    """
    from app.services.billing import _lookup_bill, _bill_no_variants

    booking, payment, invoice, sale, grn, pending = _lookup_bill(bill_no)
    if sale is not None:
        return jsonify({
            'exists': True,
            'kind': 'direct_sale',
            'id': sale.id,
            'bill_no': sale.manual_bill_no or sale.auto_bill_no or f'DS-{sale.id}',
            'client_name': sale.client_name or '',
            'url': url_for('view_bill', bill_no=sale.manual_bill_no or sale.auto_bill_no or f'DS-{sale.id}'),
        })
    if booking is not None:
        return jsonify({
            'exists': True,
            'kind': 'booking',
            'id': booking.id,
            'bill_no': booking.manual_bill_no or booking.auto_bill_no or f'BK-{booking.id}',
        })
    if payment is not None:
        return jsonify({
            'exists': True,
            'kind': 'payment',
            'id': payment.id,
            'bill_no': payment.manual_bill_no or payment.auto_bill_no or f'PAY-{payment.id}',
        })
    if invoice is not None:
        return jsonify({
            'exists': True,
            'kind': 'invoice',
            'id': invoice.id,
            'bill_no': invoice.invoice_no,
        })
    if grn is not None:
        return jsonify({
            'exists': True,
            'kind': 'grn',
            'id': grn.id,
            'bill_no': grn.manual_bill_no or grn.auto_bill_no,
        })
    if pending is not None:
        return jsonify({
            'exists': True,
            'kind': 'pending_bill',
            'id': pending.id,
            'bill_no': pending.bill_no,
        })

    variants = _bill_no_variants(bill_no)
    entry = Entry.query.filter(Entry.bill_no.in_(variants), Entry.is_void == False).first()
    if entry:
        return jsonify({
            'exists': True,
            'url': url_for('tracking', search=bill_no),
            'material': entry.material,
            'qty': int(entry.qty)
        })
    return jsonify({'exists': False})


@bp.route('/api/supplier_balance/<int:id>')
@login_required
def api_supplier_balance(id):
    supplier = db.session.get(Supplier, id)
    if not supplier:
        return jsonify({'balance': 0})

    ledger = build_supplier_financial_ledger(supplier)
    return jsonify({
        'balance': float(ledger['closing_balance'] or 0),
        'opening_balance': float(_to_float_or_zero(getattr(supplier, 'opening_balance', 0))),
        'total_bill': float(ledger['total_credit'] or 0),
        'total_paid': float(ledger['total_debit'] or 0),
        'rows': len(ledger['rows'] or [])
    })


@bp.route('/api/audit/financial-integrity')
@login_required
def api_financial_integrity_audit():
    """Read-only ghost/duplicate/orphan audit; no questionable data is deleted."""
    return jsonify(financial_integrity_audit())


