"""Shared booking-cancellation plan (ledger preview + cancel POST handler).

Remaining booked qty must follow the same booking-pool rule already used by
direct-sale validation and the client material ledger:

    remaining = booked - delivered + returned_booked

``returned_booked`` counts IN entries recorded as a *booked* material return
(``nimbus_no='Material Return'`` tagged ``transaction_category='Booked Return'``).
Such a return credits qty back into the client's booking pool, so that qty is
cancellable again. Without this term, a fully dispatched booking that later had
material returned back shows "No remaining booking items to cancel" even though
the material ledger reports a positive remaining qty.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import and_, func, not_, or_
from sqlalchemy.orm import selectinload

from models import Booking, BookingItem, Entry, BookingAllocation, DirectSale, DirectSaleItem, db


def _fmt_date_short(dt_val):
    if not dt_val:
        return ''
    if isinstance(dt_val, str):
        return dt_val
    try:
        return dt_val.strftime('%Y-%m-%d')
    except Exception:
        return str(dt_val)


def _booking_allocated_qty_map(booking_item_ids):
    """Allocated qty per booking item from actual (non-void) sale allocations."""
    if not booking_item_ids:
        return {}
    rows = (
        db.session.query(BookingAllocation.booking_item_id, func.sum(BookingAllocation.qty))
        .join(DirectSaleItem)
        .join(DirectSale)
        .filter(
            BookingAllocation.booking_item_id.in_(booking_item_ids),
            BookingAllocation.is_void == False,  # noqa: E712
            DirectSale.is_void == False,  # noqa: E712
        )
        .group_by(BookingAllocation.booking_item_id)
        .all()
    )
    return {row[0]: float(row[1] or 0) for row in rows}


def build_client_booking_cancel_plan(client):
    """Compute remaining (cancellable) booking lines for a client.

    Returns ``(rows, cancel_total, cancel_total_qty)`` where each row is::

        {
            'item': BookingItem,          # live ORM row (POST handler mutates it)
            'item_id': int,
            'material': str,
            'bill_no': str,
            'booking_date': 'YYYY-MM-DD',
            'remaining_qty': float,       # qty left on this lot (LIFO listing)
            'rate': float,                # price_at_time
            'amount': float,              # remaining_qty * rate
        }

    Deliveries consume the oldest booking first (FIFO); leftover qty therefore
    sits on newer lots and is listed newest-first (LIFO) per material.
    """
    client_name_norm = (client.name or '').strip().lower()

    # Dispatches: OUT rows that draw on the booking pool (booking deliveries,
    # including Direct Sales flagged 'Booking Delivery'). Pure cash/credit
    # direct sales must not consume booked qty.
    delivered_entries = Entry.query.filter(
        (Entry.client_code == client.code) | (func.lower(func.trim(Entry.client)) == client_name_norm),
        Entry.type == 'OUT',
        Entry.is_void == False,  # noqa: E712
        not_(and_(Entry.nimbus_no == 'Direct Sale', Entry.client_category != 'Booking Delivery'))
    ).all()

    # Booked-material returns: IN rows that credit qty back into the booking
    # pool. Same tagging as _client_booked_material_returnable_qty_map().
    booked_return_entries = Entry.query.filter(
        (Entry.client_code == client.code) | (func.lower(func.trim(Entry.client)) == client_name_norm),
        Entry.type == 'IN',
        Entry.is_void == False,  # noqa: E712
        Entry.nimbus_no == 'Material Return',
        or_(
            Entry.transaction_category == 'Booked Return',
            Entry.client_category == 'Booked Return',
        )
    ).all()

    # Effective consumption per material = dispatched - booked returns.
    consumed_totals = {}
    for e in delivered_entries:
        key = e.booked_material or e.material
        consumed_totals[key] = consumed_totals.get(key, 0) + (e.qty or 0)
    for e in booked_return_entries:
        key = e.booked_material or e.material
        consumed_totals[key] = consumed_totals.get(key, 0) - (e.qty or 0)

    # The plan reads ``item.booking`` for every leftover line (date, id and bill
    # reference).  Eager-loading the parent turns that into one join instead of
    # one lazy SELECT per booking item -- which, on a client with thousands of
    # booked lines, was thousands of round trips per ledger page load.
    booking_items = BookingItem.query.options(selectinload(BookingItem.booking)).join(Booking).filter(
        func.lower(func.trim(Booking.client_name)) == client_name_norm,
        Booking.is_void == False  # noqa: E712
    ).order_by(Booking.date_posted.asc(), Booking.id.asc(), BookingItem.id.asc()).all()

    # Actual allocations are the ground truth for "what was delivered against
    # which booking lot". Prefer them over FIFO-replaying delivery totals,
    # because backdated bookings make a pure date-FIFO replay disagree with the
    # real allocations (and show the wrong booking as undelivered).
    # Fallback to FIFO replay when no allocations exist (legacy data) or when
    # booked returns exist for that material (returns replenish pool beyond the
    # original allocation records).
    booking_item_ids = [it.id for it in booking_items if it.id]
    allocated_by_item = _booking_allocated_qty_map(booking_item_ids)
    has_any_allocation = any(float(allocated_by_item.get(it.id, 0) or 0) > 0 for it in booking_items)
    returned_material_keys = {
        (e.booked_material or e.material or '') for e in booked_return_entries
    }

    items_by_material = {}
    for item in booking_items:
        mat_name = item.material_name or ''
        items_by_material.setdefault(mat_name, []).append(item)

    rows = []
    cancel_total = 0.0
    cancel_total_qty = 0.0
    # Totals are accumulated in whole paisa.  A client with tens of thousands of
    # leftover lines used to sum raw floats, so the "Cancel Value" preview could
    # differ from the same figure added up on screen by a fraction of a rupee;
    # the preview is what the operator is about to write off, so it is rounded
    # once, per line, exactly like every other money column in the app.
    def _cents(value):
        return int(Decimal(str(value if value is not None else 0)).quantize(Decimal('0.01')) * 100)

    for mat_name, items in items_by_material.items():
        # Deliveries consume oldest booking first (FIFO). Remaining leftover
        # therefore sits on newer lots. Cancel UI still lists leftover newest-first.
        items.sort(
            key=lambda x: (
                x.booking.date_posted or datetime.min,
                x.booking.id or 0,
                x.id or 0
            )
        )
        use_allocations = has_any_allocation and (mat_name not in returned_material_keys) and any(
            float(allocated_by_item.get(it.id, 0) or 0) > 0 for it in items
        )

        leftovers = []
        if use_allocations:
            for item in items:
                booked_qty = float(item.qty or 0)
                alloc_qty = float(allocated_by_item.get(item.id, 0.0) or 0)
                remaining_qty = max(0.0, booked_qty - alloc_qty)
                if remaining_qty > 0:
                    leftovers.append((item, remaining_qty))
        else:
            remaining_delivered = float(consumed_totals.get(mat_name, 0) or 0)
            for item in items:
                booked_qty = float(item.qty or 0)
                consumed = min(booked_qty, remaining_delivered) if remaining_delivered > 0 else 0
                remaining_delivered = max(0, remaining_delivered - consumed)
                remaining_qty = booked_qty - consumed
                if remaining_qty > 0:
                    leftovers.append((item, remaining_qty))

        leftovers.reverse()
        for item, remaining_qty in leftovers:
            rate = float(item.price_at_time or 0)
            amount = _cents(remaining_qty * rate) / 100.0
            booking = item.booking
            bill_ref = (booking.manual_bill_no or booking.auto_bill_no or f"BK-{booking.id}") if booking else ''
            cancel_total += amount
            cancel_total_qty += remaining_qty
            rows.append({
                'item': item,
                'item_id': item.id,
                'material': mat_name,
                'bill_no': bill_ref,
                'booking_date': _fmt_date_short(booking.date_posted if booking else None),
                'remaining_qty': remaining_qty,
                'rate': rate,
                'amount': amount,
            })

    return rows, round(cancel_total, 2), round(cancel_total_qty, 3)
