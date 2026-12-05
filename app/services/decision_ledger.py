"""Gross booking material valuation for the decision ledger."""
from datetime import date, datetime, time, timedelta

from models import Material, MaterialCategory, Service

# ``Entry.date`` is free-text.  Live rows are written as ``YYYY-MM-DD``, but
# imported/legacy rows can be ``DD-MM-YYYY`` or ``DD/MM/YYYY``.  Anything in
# this list must be parsed, because treating an unreadable legacy date as
# "undated" would fold it into every window on the page.
_ENTRY_DATE_FORMATS = (
    '%Y-%m-%d',
    '%Y/%m/%d',
    '%d-%m-%Y',
    '%d/%m/%Y',
    '%d-%m-%y',
    '%d/%m/%y',
)

_ENTRY_TIME_FORMATS = ('%H:%M:%S', '%H:%M', '%H:%M:%S.%f')


def parse_entry_dt(date_value, time_value=None):
    """Parse an ``Entry`` (date, time) pair into a datetime.

    Returns a real datetime for every format the data actually uses, and
    ``None`` only when the date genuinely cannot be read — the caller decides
    what an undated row means.  Deliberately *not* built on the generic
    ``_parse_ledger_entry_dt`` helper, which silently collapses ``DD-MM-YYYY``
    to ``datetime.min`` and would therefore hide a legacy row inside every
    date window.
    """
    if isinstance(date_value, datetime):
        dt = date_value
    elif isinstance(date_value, date):
        dt = datetime.combine(date_value, time.min)
    else:
        raw = str(date_value or '').strip()
        if not raw:
            return None
        dt = None
        # A value that carries its own time wins; the split time is a fallback.
        for fmt in _ENTRY_DATE_FORMATS:
            try:
                dt = datetime.strptime(raw, fmt)
                break
            except ValueError:
                continue
        if dt is None:
            try:
                dt = datetime.fromisoformat(raw.replace('Z', '').strip())
            except ValueError:
                return None
        if dt.time() != time.min:
            return dt
    raw_time = str(time_value or '').strip()
    if raw_time:
        for fmt in _ENTRY_TIME_FORMATS:
            try:
                return datetime.combine(dt.date(), datetime.strptime(raw_time, fmt).time())
            except ValueError:
                continue
    return dt


def _as_day(value):
    """Parse a ``YYYY-MM-DD`` date input; anything else is treated as absent."""
    if not value:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(str(value).strip(), '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None


class LedgerPeriod:
    """Resolved date window for the decision ledger.

    A single date (``date_to``) is the *as-of* date: booked and delivered are
    both measured up to it, so ``remaining`` means "still owed on that day" and
    stays non-negative.  A ``date_from`` adds an opening snapshot taken at the
    end of the previous day, giving ``opening + movement = closing``.

    ``cutoff_to``/``cutoff_from_exclusive`` are naive datetimes in the same
    Pakistan-time convention the models write with, or ``None`` for all time.
    ``has_range`` is what lifts the active-client filter: a client deactivated
    later must still show up in a view of an earlier date.
    """

    __slots__ = ('date_from', 'date_to', 'cutoff_to', 'cutoff_from_exclusive',
                 'has_range', 'invalid', 'label')

    def __init__(self, date_from=None, date_to=None, today=None, invalid=(),
                 swapped=False):
        self.date_from = date_from
        self.date_to = date_to
        self.has_range = bool(date_from or date_to)
        self.invalid = tuple(invalid)
        self.label = self._label(swapped)
        end_of_day = time(23, 59, 59, 999999)
        self.cutoff_to = datetime.combine(date_to, end_of_day) if date_to else None
        # The day before ``date_from``, at its last instant: every movement
        # date strictly before ``date_from`` is in, and nothing on or after it.
        self.cutoff_from_exclusive = (
            datetime.combine(date_from, end_of_day) - timedelta(days=1)
            if date_from else None
        )

    def _label(self, swapped):
        if not self.has_range:
            return 'All time'
        if self.date_from and self.date_to:
            base = f'{self.date_from.isoformat()} to {self.date_to.isoformat()}'
            return f'{base} (dates swapped)' if swapped else base
        if self.date_to:
            return f'as of {self.date_to.isoformat()}'
        return f'from {self.date_from.isoformat()}'

    @property
    def is_all_time(self):
        return not self.has_range

    @property
    def period_start(self):
        """First day of the movement period (inclusive)."""
        return self.date_from

    @property
    def period_end(self):
        """Last day of the movement period (inclusive)."""
        return self.date_to

    def to_dict(self):
        return {
            'date_from': self.date_from.isoformat() if self.date_from else '',
            'date_to': self.date_to.isoformat() if self.date_to else '',
            'has_range': self.has_range,
            'label': self.label,
            'invalid': list(self.invalid),
        }


def resolve_ledger_period(date_from=None, date_to=None, *, today=None):
    """Turn raw request values into a :class:`LedgerPeriod`.

    Invalid input is ignored rather than raising — a hand-edited URL must never
    500 a ledger page.  A reversed range is swapped, the same rule
    ``profit_loss.resolve_report_period`` uses for custom dates.
    """
    invalid = []
    raw_from = str(date_from).strip() if date_from else ''
    raw_to = str(date_to).strip() if date_to else ''
    start = _as_day(raw_from)
    end = _as_day(raw_to)
    if raw_from and start is None:
        invalid.append('date_from')
    if raw_to and end is None:
        invalid.append('date_to')
    swapped = False
    if start and end and start > end:
        start, end = end, start
        swapped = True
    # A future as-of date is left alone on purpose: it honestly reports the
    # position up to that date, and clamping would silently rewrite the request.
    return LedgerPeriod(start, end, today=today, invalid=invalid, swapped=swapped)


def _material_values(items, delivered_qty, allocated_by_item):
    """Value deliveries at their booking rates; estimate unallocated legacy rows FIFO.

    Quantities without a booking rate are left unpriced rather than inventing one.
    Values are gross line prices, before discounts.
    """
    booked_value = sum(float(i.qty or 0) * float(i.price_at_time or 0) for i in items)
    remaining_delivery = max(0.0, delivered_qty)
    delivered_value = 0.0
    used = {}
    for item in items:
        qty = min(max(0.0, allocated_by_item.get(item.id, 0)), remaining_delivery)
        used[item.id] = qty
        delivered_value += qty * float(item.price_at_time or 0)
        remaining_delivery -= qty
    # Older dispatches may not have allocation records. Use remaining booking lots FIFO.
    for item in items:
        qty = min(max(0.0, float(item.qty or 0) - used.get(item.id, 0)), remaining_delivery)
        delivered_value += qty * float(item.price_at_time or 0)
        remaining_delivery -= qty
    return booked_value, delivered_value, booked_value - delivered_value, remaining_delivery


def _new_category_group(key, category_id, name):
    return {
        'key': key,
        'id': category_id,
        'name': name,
        'materials': [],
        'booked': 0,
        'dispatched': 0,
        'remaining': 0,
        'booked_cost': 0.0,
        'dispatched_cost': 0.0,
        'remaining_cost': 0.0,
        'unpriced_qty': 0.0,
    }


def _qty_buckets(materials):
    """Per-unit quantity totals for one category.

    Quantities measured in different units must never be added together, so a
    category carries one bucket per distinct unit (case-insensitive; services
    and unknown names keep their own bucket).  A single bucket means the
    category can show one compatible total.
    """
    buckets = {}
    for item in materials:
        label = (item.get('unit') or '').strip()
        bucket = buckets.setdefault(label.lower(), {
            'label': label, 'booked': 0, 'dispatched': 0, 'remaining': 0,
        })
        for field in ('booked', 'dispatched', 'remaining'):
            bucket[field] += item.get(field) or 0
    return sorted(buckets.values(), key=lambda b: (b['label'].lower(), b['label']))


def build_category_summary(material_rows, norm_key):
    """Bucket the flat material summary under Material-Master categories.

    Presentation only: every figure on a group is the plain sum of the rows
    the caller already computed — this never re-prices, re-counts or
    re-allocates anything, so the All-Categories totals stay byte-identical
    to the flat summary.

    * Category and unit come from the masters, matched by the same normalised
      name key the caller used (booking/entry names are free text, no FKs).
    * Inactive masters still count, so historical rows keep their category.
    * Services (``Rent …``, ``Chaugath Labour``) carry no category by design
      and land in the ``Uncategorised`` group, as do names with no master row.
    * Every ``MaterialCategory`` row becomes a group, even one with no
      activity yet; ``Uncategorised`` is appended only when it has rows.
    """
    meta = {}
    for mat in Material.query.all():
        key = norm_key(mat.name)
        if key and key not in meta:
            meta[key] = (mat.category_id, (mat.unit or '').strip())
    for svc in Service.query.all():
        key = norm_key(svc.name)
        if key and key not in meta:
            meta[key] = (None, (svc.unit or '').strip())

    groups = {}
    for cat in MaterialCategory.query.all():
        key = f'cat-{cat.id}'
        groups[key] = _new_category_group(
            key, cat.id, (cat.name or '').strip() or f'Category {cat.id}')
    order = sorted(groups, key=lambda k: groups[k]['name'].lower())

    uncat = None
    for row in material_rows:
        cat_id, unit = meta.get(norm_key(row.get('name')), (None, ''))
        group = groups.get(f'cat-{cat_id}') if cat_id else None
        if group is None:
            if uncat is None:
                uncat = _new_category_group('uncat', None, 'Uncategorised')
                groups['uncat'] = uncat
                order.append('uncat')
            group = uncat
        item = dict(row)
        item['unit'] = unit
        item['group_key'] = group['key']
        group['materials'].append(item)
        for field in ('booked', 'dispatched', 'remaining', 'booked_cost',
                      'dispatched_cost', 'remaining_cost', 'unpriced_qty'):
            group[field] += row.get(field) or 0

    summary = [groups[k] for k in order]
    for group in summary:
        group['qty_buckets'] = _qty_buckets(group['materials'])
    return summary


