"""Pure FIFO planning primitives for future booking fulfillment integration.

This module deliberately performs no queries, writes, or implicit legacy-data
matching. Callers must supply a complete, verified snapshot within their own
transaction; it is not yet connected to any production transaction path.
"""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Optional


class BookingFifoError(ValueError):
    """The supplied snapshot cannot be safely used to plan fulfillment."""


def _number(value, field):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise BookingFifoError(f'{field} must be a finite non-negative number') from exc
    if not result.is_finite() or result < 0:
        raise BookingFifoError(f'{field} must be a finite non-negative number')
    return result


@dataclass(frozen=True)
class BookingLine:
    item_id: int
    booking_id: int
    posted_at: datetime
    quantity: Decimal
    rate: Decimal


@dataclass(frozen=True)
class DeliveryAllocation:
    allocation_id: int
    booking_item_id: int
    quantity: Decimal
    returned_quantity: Decimal = Decimal('0')


@dataclass(frozen=True)
class AvailableLine:
    line: BookingLine
    remaining: Decimal


@dataclass(frozen=True)
class FulfillmentPart:
    item_id: int
    booking_id: int
    quantity: Decimal
    rate: Decimal
    booked_after_delivery: bool = False


def available_booking_lines(lines, allocations):
    """Compute exact outstanding quantities from explicitly linked allocations.

    ``quantity`` is the current booking quantity, already adjusted for any
    cancellation; it must not be reduced by cancelled quantity a second time.
    An allocation's return quantity must already be verified against active,
    explicitly linked returns. Gross allocations can exceed current booking qty
    when returns and cancellation occurred; net fulfilled cannot.
    """
    lines = list(lines)
    by_id = {}
    consumed = {}
    for line in lines:
        if line.item_id in by_id:
            raise BookingFifoError('Duplicate booking item')
        if not isinstance(line.posted_at, datetime):
            raise BookingFifoError('Booking date is missing or invalid')
        _number(line.quantity, 'Booking quantity')
        _number(line.rate, 'Booking rate')
        by_id[line.item_id] = line
        consumed[line.item_id] = Decimal('0')

    seen = set()
    for allocation in allocations:
        if allocation.allocation_id in seen:
            raise BookingFifoError('Duplicate delivery allocation')
        seen.add(allocation.allocation_id)
        if allocation.booking_item_id not in by_id:
            raise BookingFifoError('Allocation references an unknown booking item')
        quantity = _number(allocation.quantity, 'Allocated quantity')
        returned = _number(allocation.returned_quantity, 'Returned quantity')
        if returned > quantity:
            raise BookingFifoError('Returned quantity exceeds its delivery allocation')
        consumed[allocation.booking_item_id] += quantity - returned

    result = []
    for line in sorted(lines, key=lambda x: (x.posted_at, x.booking_id, x.item_id)):
        remaining = _number(line.quantity, 'Booking quantity') - consumed[line.item_id]
        if remaining < 0:
            raise BookingFifoError('Net delivered quantity exceeds current booking quantity')
        if remaining > 0:
            result.append(AvailableLine(line=line, remaining=remaining))
    return result


def plan_fulfillment(available_lines, requested_quantity, delivery_date: Optional[datetime] = None):
    """Plan a single booked quantity; never silently allocate an excess sale.

    Later-dated bookings remain eligible (the existing rule). Each resulting
    part identifies that condition so an integrating UI can show a warning.
    """
    needed = _number(requested_quantity, 'Requested quantity')
    if delivery_date is not None and not isinstance(delivery_date, datetime):
        raise BookingFifoError('Delivery date is invalid')
    result = []
    for available in available_lines:
        if needed == 0:
            break
        remaining = _number(available.remaining, 'Available quantity')
        take = min(needed, remaining)
        if not take:
            continue
        line = available.line
        result.append(FulfillmentPart(
            item_id=line.item_id,
            booking_id=line.booking_id,
            quantity=take,
            rate=_number(line.rate, 'Booking rate'),
            booked_after_delivery=bool(delivery_date and line.posted_at > delivery_date),
        ))
        needed -= take
    if needed > 0:
        raise BookingFifoError('Not enough verified booked quantity')
    return result
