from datetime import datetime
from decimal import Decimal

import pytest

from app.services.booking_fifo import (
    BookingFifoError, BookingLine, DeliveryAllocation,
    available_booking_lines, plan_fulfillment,
)


def line(item, booking, day, qty, rate):
    return BookingLine(item, booking, datetime(2026, 1, day), Decimal(str(qty)), Decimal(str(rate)))


def allocation(pk, item, qty, returned=0):
    return DeliveryAllocation(pk, item, Decimal(str(qty)), Decimal(str(returned)))


def test_fifo_spans_rates_and_ties_use_booking_then_item_id():
    lines = [line(3, 2, 1, 10, 1530), line(2, 1, 1, 5, 1480), line(1, 1, 1, 5, 1470)]
    available = available_booking_lines(lines, [allocation(1, 1, 5), allocation(2, 2, 3)])
    plan = plan_fulfillment(available, 6)
    assert [(p.item_id, p.quantity, p.rate) for p in plan] == [
        (2, Decimal('2'), Decimal('1480')), (3, Decimal('4'), Decimal('1530'))]


def test_return_restores_original_allocation_then_reuses_old_rate():
    lines = [line(1, 1, 1, 10, 1480), line(2, 2, 2, 10, 1530)]
    available = available_booking_lines(lines, [allocation(1, 1, 10, 2), allocation(2, 2, 5)])
    plan = plan_fulfillment(available, 3)
    assert [(p.item_id, p.quantity, p.rate) for p in plan] == [
        (1, Decimal('2'), Decimal('1480')), (2, Decimal('1'), Decimal('1530'))]
    # Re-delivery consumes the restored quantity; a later return of that new
    # allocation restores it again, rather than counting all returns twice.
    available = available_booking_lines(lines, [allocation(1, 1, 10, 2),
                                                 allocation(2, 2, 5), allocation(3, 1, 2, 1)])
    assert [(x.line.item_id, x.remaining) for x in available] == [(1, Decimal('1')), (2, Decimal('5'))]


def test_cancelled_quantity_not_subtracted_twice_and_gross_can_exceed_current_qty():
    lines = [line(1, 1, 1, '74.7', 265)]
    assert available_booking_lines(lines, [allocation(1, 1, '87.1', '12.4')]) == []


def test_future_booking_allowed_but_flagged():
    available = available_booking_lines([line(1, 1, 2, 10, 1480)], [])
    assert plan_fulfillment(available, 1, datetime(2026, 1, 1))[0].booked_after_delivery
    assert not plan_fulfillment(available, 1, datetime(2026, 1, 3))[0].booked_after_delivery


@pytest.mark.parametrize('lines, allocations', [
    ([line(1, 1, 1, 10, 1), line(1, 2, 2, 10, 2)], []),
    ([line(1, 1, 1, 10, 1)], [allocation(1, 2, 1)]),
    ([line(1, 1, 1, 10, 1)], [allocation(1, 1, 1), allocation(1, 1, 1)]),
    ([line(1, 1, 1, 10, 1)], [allocation(1, 1, 1, 2)]),
    ([line(1, 1, 1, 10, 1)], [allocation(1, 1, 11)]),
    ([line(1, 1, 1, -1, 1)], []),
    ([line(1, 1, 1, 10, 'NaN')], []),
    ([BookingLine(1, 1, None, Decimal('1'), Decimal('1'))], []),
])
def test_inconsistent_or_unverified_snapshots_fail_closed(lines, allocations):
    with pytest.raises(BookingFifoError):
        available_booking_lines(lines, allocations)


def test_insufficient_or_invalid_request_fails_closed():
    available = available_booking_lines([line(1, 1, 1, 10, 1480)], [])
    for qty in (11, -1, 'Infinity'):
        with pytest.raises(BookingFifoError):
            plan_fulfillment(available, qty)
    assert plan_fulfillment(available, 0) == []
