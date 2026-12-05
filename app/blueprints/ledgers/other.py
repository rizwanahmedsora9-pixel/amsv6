"""other — split from ledgers.py."""
from ._common import *  # noqa

from app.services.decision_ledger import (
    _material_values,
    build_category_summary,
    parse_entry_dt,
    resolve_ledger_period,
)


# --- Decision Ledger: as-of time filter -----------------------------------
#
# ``Entry.date`` is a free-text ``String(20)`` column, so it can never be
# compared as a SQL string: a legacy ``15-11-2026`` row sorts *after*
# ``2026-11-01`` and would silently leak across a date window.  Every entry
# date therefore goes through ``parse_entry_dt`` and is compared in Python.


def _entry_on_or_before(entry, cutoff):
    """As-of test for ``Entry`` rows.

    Undated legacy rows are always kept — an ERP ledger must not hide value
    just because a date is missing, and ``filter_ledger_rows`` makes the same
    choice for ``datetime.min`` rows.
    """
    if cutoff is None:
        return True
    dt = parse_entry_dt(getattr(entry, 'date', None), getattr(entry, 'time', None))
    return dt is None or dt <= cutoff


def _client_snapshot(client, cutoff):
    """Financial + material position for one client as of ``cutoff``.

    ``cutoff is None`` means all time and is the original, unfiltered
    calculation.  A datetime narrows every dated source to that instant.

    The as-of rule is deliberate: booked and delivered are both measured up to
    the same instant, so ``remaining`` means "still owed on that day" and can
    never go negative the way a same-window booked−delivered subtraction would
    make it.  Which clients are listed is the caller's decision, so a client
    deactivated later still appears in an as-of view of an earlier date.
    """
    def scope(query, column):
        if cutoff is None:
            return query
        # Keep NULL dates in scope; only a known later date excludes a row.
        return query.filter(or_(column <= cutoff, column.is_(None)))

    # --- Financial totals (void-safe) ---
    bookings_q = scope(Booking.query.filter(Booking.client_name == client.name,
                                            Booking.is_void == False),
                       Booking.date_posted)
    payments_q = scope(Payment.query.filter(Payment.client_name == client.name,
                                            Payment.is_void == False),
                       Payment.date_posted)
    ds_q = scope(DirectSale.query.filter(
        func.lower(DirectSale.client_name) == client.name.lower(),
        DirectSale.is_void == False), DirectSale.date_posted)

    b_debit = sum(float(b.amount or 0) for b in bookings_q.all())
    b_credit = sum(float(b.paid_amount or 0) for b in bookings_q.all())
    p_credit = sum(float(p.amount or 0) for p in payments_q.all())
    ds_rows = ds_q.all()
    ds_debit = sum(float(s.amount or 0) for s in ds_rows)
    ds_credit = sum(float(s.paid_amount or 0) for s in ds_rows)

    b_discount = sum(float(b.discount or 0) for b in bookings_q.all())
    try:
        p_discount = _client_waive_off_total((client.name or '').strip().lower(),
                                             cutoff_dt=cutoff)
    except Exception:
        p_discount = 0
    ds_discount = sum(float(s.discount or 0) for s in ds_rows)

    opening_balance = _to_float_or_zero(getattr(client, 'opening_balance', 0))
    # The opening balance is a business start date, not a transaction: as of a
    # cutoff it counts only once it was posted.  Undated legacy openings count.
    if cutoff is not None:
        opening_dt = getattr(client, 'opening_balance_date', None)
        if opening_dt is not None and opening_dt > cutoff:
            opening_balance = 0.0
    opening_debit = opening_balance if opening_balance > 0 else 0
    opening_credit = abs(opening_balance) if opening_balance < 0 else 0

    total_debit = b_debit + ds_debit + opening_debit
    total_credit = (b_credit + p_credit + ds_credit + ds_discount + b_discount
                    + p_discount + opening_credit)
    balance = total_debit - total_credit

    # --- Per-Client Material Summary ---
    booked_res = scope(
        db.session.query(BookingItem.material_name, func.sum(BookingItem.qty))
        .join(Booking)
        .filter(Booking.client_name == client.name, Booking.is_void == False),
        Booking.date_posted,
    ).group_by(BookingItem.material_name).all()

    booked_map = {}
    material_labels = {}
    for mat_name, qty in booked_res:
        mat_key = _material_norm_key(mat_name)
        if not mat_key:
            continue
        booked_map[mat_key] = float(booked_map.get(mat_key, 0) or 0) + float(qty or 0)
        material_labels.setdefault(mat_key, (mat_name or '').strip())

    # Keep individual booking lots: prices can differ between bookings.
    booking_items = scope(
        BookingItem.query.join(Booking).filter(Booking.client_name == client.name,
                                               Booking.is_void == False),
        Booking.date_posted,
    ).order_by(Booking.date_posted.asc(), Booking.id.asc(), BookingItem.id.asc()).all()
    items_by_material = {}
    for item in booking_items:
        key = _material_norm_key(item.material_name)
        if key:
            items_by_material.setdefault(key, []).append(item)
            material_labels.setdefault(key, (item.material_name or '').strip())
    item_ids = [item.id for item in booking_items]
    allocated_by_item = {}
    if item_ids:
        allocation_rows = db.session.query(
            BookingAllocation.booking_item_id, func.sum(BookingAllocation.qty)
        ).join(DirectSale, BookingAllocation.sale_id == DirectSale.id).filter(
            BookingAllocation.booking_item_id.in_(item_ids),
            BookingAllocation.is_void == False, DirectSale.is_void == False
        ).group_by(BookingAllocation.booking_item_id).all()
        allocated_by_item = {item_id: float(qty or 0) for item_id, qty in allocation_rows}

    client_entry_match = (Entry.client == client.name)
    if client.code:
        client_entry_match = or_(Entry.client_code == client.code, client_entry_match)
    entries = Entry.query.filter(
        client_entry_match,
        Entry.type == 'OUT',
        Entry.is_void == False
    ).filter(
        or_(
            func.coalesce(Entry.nimbus_no, '') != 'Direct Sale',
            Entry.client_category == 'Booking Delivery'
        )
    ).all()

    dispatched_map = {}
    for e in entries:
        if not _entry_on_or_before(e, cutoff):
            continue
        key = _material_norm_key(e.booked_material or e.material)
        if key:
            dispatched_map[key] = dispatched_map.get(key, 0) + float(e.qty or 0)
            material_labels.setdefault(key, (e.booked_material or e.material or '').strip())

    # Booked-material returns credit qty back into the booking pool. The
    # cancel plan and the sale-allocation pool already net them (same
    # tagging as booking_cancel_plan); without this the summary printed a
    # negative remaining after a return + cancel — e.g. Ring 6x6 showed
    # 87.1 dispatched − 12.4 returned = 74.7 booked, not −12.4.
    returned_map = {}
    return_entries = Entry.query.filter(
        client_entry_match,
        Entry.type == 'IN',
        Entry.is_void == False,
        Entry.nimbus_no == 'Material Return',
        or_(
            Entry.transaction_category == 'Booked Return',
            Entry.client_category == 'Booked Return',
        )
    ).all()
    for e in return_entries:
        if not _entry_on_or_before(e, cutoff):
            continue
        key = _material_norm_key(e.booked_material or e.material)
        if key:
            returned_map[key] = returned_map.get(key, 0) + float(e.qty or 0)

    materials_summary = []
    total_remaining_qty = 0
    total_reserved_cost = 0
    total_booked_cost = 0
    total_dispatched_cost = 0
    all_mats = set(booked_map.keys()) | set(dispatched_map.keys())

    for m in sorted(all_mats, key=lambda x: str(material_labels.get(x, x)).lower()):
        b = booked_map.get(m, 0)
        # Net of booked returns; never below zero — an over-return leaves
        # the full booked obligation standing, as in booking_cancel_plan.
        d = max(0.0, dispatched_map.get(m, 0) - returned_map.get(m, 0))
        rem = b - d
        booked_cost, dispatched_cost, remaining_cost, unpriced_qty = _material_values(
            items_by_material.get(m, []), d, allocated_by_item
        )
        if b > 0 or d > 0 or rem != 0:
            materials_summary.append({
                'name': material_labels.get(m, m),
                'booked': b,
                'dispatched': d,
                'remaining': rem,
                'unpriced_qty': unpriced_qty,
                'booked_cost': booked_cost,
                'dispatched_cost': dispatched_cost,
                'remaining_cost': remaining_cost
            })
            total_remaining_qty += rem
            total_reserved_cost += remaining_cost
            total_booked_cost += booked_cost
            total_dispatched_cost += dispatched_cost

    return {
        'client': client,
        'financial': {
            'debit': total_debit,
            'credit': total_credit,
            'balance': balance
        },
        'materials': materials_summary,
        'material_totals': {
            'total_remaining_qty': total_remaining_qty,
            'total_reserved_cost': total_reserved_cost,
            'total_booked_cost': total_booked_cost,
            'total_dispatched_cost': total_dispatched_cost
        }
    }


def _overall_material_summary(snapshot_rows):
    """Sum every client snapshot into one flat, category-ready material list."""
    overall_map = {}
    for row in snapshot_rows:
        for mat in row['materials']:
            key = _material_norm_key(mat['name'])
            if key not in overall_map:
                overall_map[key] = dict(name=mat['name'], booked=0, dispatched=0,
                                        remaining=0, booked_cost=0, dispatched_cost=0,
                                        remaining_cost=0, unpriced_qty=0)
            for field in ('booked', 'dispatched', 'remaining', 'booked_cost',
                          'dispatched_cost', 'remaining_cost', 'unpriced_qty'):
                overall_map[key][field] += mat[field]
    return sorted(overall_map.values(), key=lambda m: m['name'].lower())


@bp.route('/decision_ledger')
@login_required
def decision_ledger():
    # --- Time filter (as-of snapshot) ---
    # ``date_to`` is the as-of date: booked and delivered are both measured up
    # to it, so remaining stays "what was still owed on that day".  An
    # optional ``date_from`` adds an opening snapshot taken at the end of the
    # previous day, so the page can show opening + movement = closing.
    period = resolve_ledger_period(
        request.args.get('date_from'),
        request.args.get('date_to'),
        today=pk_today(),
    )

    # The client population does not depend on the dates: a client deactivated
    # later must still appear in an as-of view of an earlier date, so a dated
    # request lifts the active-only filter.  Date filtering never decides *who*
    # is listed — a client added today may legitimately hold backdated
    # bookings, so only the figures are re-scoped, never the roster.
    if period.has_range:
        clients = Client.query.all()
    else:
        clients = Client.query.filter_by(is_active=True).all()

    client_financial_summary = [_client_snapshot(c, period.cutoff_to) for c in clients]

    # Opening snapshot (end of the day before ``date_from``).  It is the same
    # function at an earlier instant, so ``opening + movement == closing``
    # holds by construction rather than by a second, drifty subtraction.
    opening_rows = {}
    if period.cutoff_from_exclusive is not None:
        opening_rows = {
            row['client'].id: row
            for row in (_client_snapshot(c, period.cutoff_from_exclusive) for c in clients)
        }
        for row in client_financial_summary:
            prior = opening_rows.get(row['client'].id)
            row['opening'] = {
                'balance': prior['financial']['balance'] if prior else 0,
                'movement': row['financial']['balance'] - (
                    prior['financial']['balance'] if prior else 0),
            }

    # --- Filters & Pagination (Client Summary) ---
    q = request.args.get('q', '').strip()
    category_filter = request.args.get('category', '').strip()
    balance_filter = request.args.get('balance', 'all').strip().lower()
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    per_page = min(max(per_page, 5), 100)

    def _match(row):
        if q:
            ql = q.lower()
            if ql not in (row['client'].name or '').lower() and ql not in (row['client'].code or '').lower():
                return False
        if category_filter and (row['client'].category or '') != category_filter:
            return False
        bal = row['financial']['balance']
        if balance_filter == 'debit' and bal <= 0:
            return False
        if balance_filter == 'credit' and bal >= 0:
            return False
        if balance_filter == 'zero' and bal != 0:
            return False
        return True

    filtered = [r for r in client_financial_summary if _match(r)]
    total = len(filtered)
    total_pages = max(1, (total + per_page - 1) // per_page)
    if page < 1:
        page = 1
    if page > total_pages:
        page = total_pages
    start = (page - 1) * per_page
    end = start + per_page
    paged = filtered[start:end]

    # Overall figures cover every client in scope (the whole business),
    # independent of the client filters and pagination — but they DO follow the
    # dates, which the card subtitle now states instead of claiming otherwise.
    overall_material_summary = _overall_material_summary(client_financial_summary)
    overall_totals = {field: sum(m[field] for m in overall_material_summary)
                      for field in ('booked_cost', 'dispatched_cost', 'remaining_cost', 'unpriced_qty')}

    # Opening + movement, derived from the two real snapshots only, so the
    # arithmetic can never disagree with the table on screen.
    period_totals = None
    if opening_rows:
        opening_summary = _overall_material_summary(
            [opening_rows.get(row['client'].id, row) for row in client_financial_summary])
        opening_totals = {field: sum(m[field] for m in opening_summary)
                          for field in ('booked_cost', 'dispatched_cost', 'remaining_cost')}
        period_totals = {
            'opening': opening_totals,
            'movement': {field: overall_totals[field] - opening_totals[field]
                         for field in opening_totals},
            'closing': {field: overall_totals[field] for field in opening_totals},
        }

    # Presentation grouping only: buckets the figures computed above under the
    # Material-Master categories.  No number is recomputed or re-allocated
    # here, so the All-Categories totals stay identical to the flat summary.
    category_summary = build_category_summary(overall_material_summary, _material_norm_key)

    category_options = sorted({c.category for c in clients if c.category})
    for default_cat in ['General', 'Open Khata', 'Walking-Customer', 'Misc']:
        if default_cat not in category_options:
            category_options.append(default_cat)
    category_options = sorted(category_options, key=lambda x: str(x).lower())

    return render_template('decision_ledger.html',
                           overall_material_summary=overall_material_summary,
                           category_summary=category_summary,
                           data=paged,
                           q=q,
                           category_filter=category_filter,
                           balance_filter=balance_filter,
                           page=page,
                           per_page=per_page,
                           total=total,
                           total_pages=total_pages,
                           categories=category_options,
                           overall_totals=overall_totals,
                           period=period,
                           period_totals=period_totals)


@bp.route('/material_ledger/<int:mat_id>')
@login_required
def material_ledger_page(mat_id):
    material = Material.query.get_or_404(mat_id)

    # Fetch all entries
    entries = Entry.query.filter_by(material=material.name, is_void=False).all()

    # Helper to parse date for sorting
    def parse_entry_datetime(e):
        d_str = e.date or ""
        t_str = e.time or "00:00:00"
        try:
            return datetime.strptime(f"{d_str} {t_str}", '%Y-%m-%d %H:%M:%S')
        except ValueError:
            pass
        try:
            return datetime.strptime(f"{d_str} {t_str}", '%d-%m-%Y %H:%M:%S')
        except ValueError:
            pass
        return datetime.min

    # Sort by Date/Time, then ID to ensure stable sort
    entries.sort(key=lambda x: (parse_entry_datetime(x), x.id))

    history = []
    running_balance = 0

    for e in entries:
        qty_add = e.qty if e.type == 'IN' else 0
        qty_delivered = e.qty if e.type == 'OUT' else 0
        running_balance += (qty_add - qty_delivered)

        date_display = e.date
        try:
            dt = datetime.strptime(e.date, '%Y-%m-%d')
            date_display = dt.strftime('%d-%m-%Y')
        except (ValueError, TypeError):
            pass

        history.append({
            'date': date_display,
            'item': e.material,
            'bill_no': e.bill_no or e.auto_bill_no or '',
            'note': (e.note or '').strip(),
            'add': qty_add,
            'delivered': qty_delivered,
            'balance': running_balance
        })

    clients = Client.query.filter_by(is_active=True).order_by(Client.name.asc()).all()
    all_materials = Material.query.order_by(Material.name.asc()).all()

    return render_template('material_ledger.html',
                           material=material,
                           history=history,
                           clients=clients,
                           materials=all_materials)


