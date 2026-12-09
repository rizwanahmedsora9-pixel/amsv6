"""Helpers for the existing customer booking-rate lookup.

This is not a FIFO availability calculation: it intentionally preserves the
legacy latest-dated rate behaviour until that workflow is redesigned.
"""


def latest_booking_rates(items, material_key):
    """Return the legacy latest-dated rate per normalized material.

    Equal timestamps retain the first item encountered, as the previous callers
    did. No ordering is imposed here; callers must not treat this as the rate of
    an outstanding booking or as an allocation decision.
    """
    latest_price = {}
    latest_price_dt = {}
    for item in items:
        key = material_key((item.material_name or '').strip())
        if not key:
            continue
        booking = item.booking
        booking_date = booking.date_posted if booking and getattr(booking, 'date_posted', None) else None
        previous_date = latest_price_dt.get(key)
        if (key not in latest_price_dt
                or (booking_date and previous_date and booking_date > previous_date)
                or (booking_date and not previous_date)):
            latest_price_dt[key] = booking_date
            latest_price[key] = float(item.price_at_time or 0)
        elif key not in latest_price:
            latest_price[key] = float(item.price_at_time or 0)
    return latest_price
