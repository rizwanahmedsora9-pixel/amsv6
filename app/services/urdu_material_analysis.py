"""Material Analysis printed on the approved Urdu bill sheet.

Client Ledger → Material Analysis → **Print report** hands the client the same
kind of paper the shop already gives for a sale: the approved Urdu sheet from
:mod:`app.services.urdu_receipt` — Nastaleeq letterhead, QR block, the two navy
rules, the four-cell date/time strip, the pale party panels, the navy table
header over zebra rows, the summary box closed by the solid navy total bar and
the signature rule.

Nothing here recomputes a figure.  The rows and totals are the ones
``build_client_material_analysis`` already produced for the tab, so the sheet
and the screen cannot disagree; this module only decides *how* they are laid
out.  The sheet carries its own table columns (material / category / qty /
amount / rent, or category / items / qty / payment / rent / share), which
:mod:`app.services.urdu_receipt` supports per document — the bill's own
columns are untouched.
"""
from __future__ import annotations

from app.services import urdu_receipt as R
from app.services.bill_urdu import DEFAULT_SHOP_NOTE
from app.services.urdu_names import urdu_name

# Labels of the sheet, in its own words (one place to change a wording).
L_CLIENT = 'کلائنٹ'
L_CATEGORY = 'قسم'
L_REPORT = 'رپورٹ'
L_INDEX = 'نمبر'
L_MATERIAL = 'مال / آئٹم'
L_QTY = 'مقدار'
L_AMOUNT = 'رقم (روپے)'
L_RENT = 'کرایہ'
L_ITEMS_COUNT = 'اشیاء'
L_SHARE = 'حصہ'
L_SIGN = 'مجاز دستخط'
L_MATERIAL_TITLE = 'مال کی تفصیلات'
L_CATEGORY_TITLE = 'اقسام کی تفصیلات'
L_TERMS = 'حساب کی بنیاد'
L_TOTAL_CATEGORIES = 'کل اقسام'
L_TOTAL_MATERIALS = 'کل اشیاء'
L_TOTAL_QTY = 'کل مقدار'
L_TOTAL_RENT = 'کل کرایہ'
L_TOTAL_AMOUNT = 'کل بل رقم'
L_EMPTY = 'کوئی بل شدہ لائن نہیں ملی'
REPORT_LABELS = {'category': L_CATEGORY_TITLE, 'material': L_MATERIAL_TITLE}

# The note in the strip above the party block (the bill prints the shop note
# there; a report says what it is built from).
REPORT_NOTE = 'یہ رپورٹ اسی گاہک کی بل شدہ لائنوں کی بنیاد پر تیار کی گئی ہے'

# The two clauses under "حساب کی بنیاد", in the bill's terms band.
REPORT_TERMS = (
    'ہر لائن کی قیمت: مقدار × ریٹ − لائن رعایت؛ کرایہ سروس لائنوں پر لاگو ہوتا ہے۔',
    'یہ رپورٹ صرف بل شدہ لائنوں سے بنی ہے؛ لیجر میں کوئی نیا اندراج شامل یا تبدیل نہیں ہوتا۔',
)

# Column widths add up to the sheet's content width (R.CONTENT_W = 379.8426pt).
MATERIAL_WIDTHS = (
    ('index', L_INDEX, 28.0, 'index'),
    ('name', L_MATERIAL, 104.0, 'text'),
    ('category', L_CATEGORY, 74.0, 'text'),
    ('qty', L_QTY, 52.0, 'center'),
    ('amount', L_AMOUNT, 72.0, 'money'),
    ('rent', L_RENT, 49.8426, 'money'),
)
CATEGORY_WIDTHS = (
    ('category', L_CATEGORY, 118.0, 'text'),
    ('materials', L_ITEMS_COUNT, 40.0, 'center'),
    ('qty', L_QTY, 50.0, 'center'),
    ('payment', L_AMOUNT, 72.0, 'money'),
    ('rent', L_RENT, 50.0, 'money'),
    ('share', L_SHARE, 49.8426, 'center'),
)


def _money(value):
    """Money exactly as the sheet prints it (see ``urdu_receipt._qty``)."""
    return R._qty(value)


def _columns(specs):
    """Build drawing columns from ``(key, label, width, kind)``, right to left.

    The sheet is read right to left: the first spec sits at the right edge and
    the last one at the left.  ``urdu_receipt`` draws a left-to-right list, so
    the built list is reversed to match the reading order of the table.
    """
    x1 = R.RIGHT
    built = []
    for key, label, width, kind in specs:
        x0 = x1 - float(width)
        if kind == 'center' or kind == 'index':
            x = (x0 + x1) / 2.0
        else:
            # Right-anchored cells keep the same 4.62pt inset the bill uses,
            # which is also the padding the fit calculation assumes.
            x = x1 - 4.62
        built.append({
            'key': key,
            'label': label,
            'x0': round(x0, 4),
            'x1': round(x1, 4),
            'x': round(x, 4),
            'label_x': round(x1 - 0.75, 4),
            'align': 'center' if kind in ('center', 'index') else 'right',
            'kind': kind,
        })
        x1 = x0
    built.reverse()
    return built


def material_columns():
    return _columns(MATERIAL_WIDTHS)


def category_columns():
    return _columns(CATEGORY_WIDTHS)


def _material_rows(rows, urdu_text=True):
    """Tab rows -> the sheet's item rows (same numbers, Urdu wording)."""
    out = []
    for index, row in enumerate(rows or [], start=1):
        name = (row.get('name_ur') or '').strip() if urdu_text else ''
        if not name:
            name = urdu_name(row.get('material') or '') if urdu_text else (row.get('material') or '')
        out.append({
            'index': index,
            'name': name,
            'category': urdu_name(row.get('category') or ''),
            'qty': _money(row.get('qty')),
            'amount': _money(row.get('amount')),
            'rent': _money(row.get('rent')),
        })
    return out


def _category_rows(rows):
    out = []
    for index, row in enumerate(rows or [], start=1):
        out.append({
            'index': index,
            'category': urdu_name(row.get('category') or ''),
            'materials': str(int(row.get('materials') or 0)),
            'qty': _money(row.get('qty')),
            'payment': _money(row.get('payment')),
            'rent': _money(row.get('rent')),
            'share': '{:,.1f}%'.format(float(row.get('share') or 0)),
        })
    return out


def build_document(*, client_name='', client_name_ur='', client_code='', client_phone='',
                   client_category='', report='category', material_rows=None,
                   category_rows=None, material_grand=None, category_grand=None,
                   generated_at=None, company_name='', company_address='',
                   company_phone='', proprietor='', note='', qr_text='',
                   qr_caption=''):
    """Return the ``urdu_receipt`` document for one Material Analysis sheet."""
    material_grand = material_grand or {}
    category_grand = category_grand or {}
    report = 'material' if str(report).strip().lower() == 'material' else 'category'
    is_material = report == 'material'

    items = (_material_rows(material_rows) if is_material
             else _category_rows(category_rows))
    if not items:
        # An empty report still prints a document: the client sees the sheet
        # with "no billed lines", not a blank page or an error.
        items = [{'index': 1, 'name': L_EMPTY}]

    money_total = (material_grand.get('amount') if is_material
                   else category_grand.get('payment'))
    rent_total = (material_grand.get('rent') if is_material
                  else category_grand.get('rent'))
    summary = [
        {'label': L_TOTAL_CATEGORIES, 'value': str(int(category_grand.get('categories') or 0))},
        {'label': L_TOTAL_MATERIALS, 'value': str(int(material_grand.get('materials') or 0))},
        {'label': L_TOTAL_QTY, 'value': _money(material_grand.get('qty'))},
        {'label': L_TOTAL_RENT, 'value': _money(rent_total)},
        {'label': L_TOTAL_AMOUNT, 'value': _money(money_total), 'total': True},
    ]

    doc_no = 'MA-%s' % (client_code or '')
    if generated_at is not None:
        doc_no = 'MA-%s-%s' % (client_code or '', generated_at.strftime('%Y%m%d'))

    fields = []
    if client_category:
        fields.append((L_CATEGORY, urdu_name(client_category)))
    fields.append((L_REPORT, REPORT_LABELS[report]))

    return R.build_document(
        bill_no=doc_no,
        date_posted=generated_at,
        company_name=company_name,
        company_address=company_address,
        company_phone=company_phone,
        proprietor=proprietor,
        note=note or REPORT_NOTE,
        party_name=urdu_name(client_name, client_name_ur),
        party_code=client_code or '',
        party_phone=R._phone(client_phone),
        party_label=L_CLIENT,
        fields=fields,
        # The meta strip keeps the bill's four cells; only the last word
        # changes from "بل نمبر" to "رپورٹ".
        meta_labels={'bill': L_REPORT},
        type_label='Analysis',
        items=items,
        items_columns=material_columns() if is_material else category_columns(),
        items_title=L_MATERIAL_TITLE if is_material else L_CATEGORY_TITLE,
        summary=summary,
        terms=[{'text': text} for text in REPORT_TERMS],
        terms_title=L_TERMS,
        signature_label=L_SIGN,
        qr_text=qr_text,
        qr_caption=qr_caption or client_code or doc_no,
        show_items=True,
    )


def render_html(document, title='Material Analysis', auto_print=False, back_url=None):
    """Full print page (same pages as the PDF), ready for the browser."""
    return R.render_html(document, title=title, auto_print=auto_print,
                         back_url=back_url)


def render_pdf(document, title='Material Analysis'):
    """PDF bytes, or ``None`` when ReportLab / the shaped font is unavailable."""
    return R.render_pdf(document, title=title)


def default_note():
    """The shop note the bill prints (kept so callers can reuse it)."""
    return DEFAULT_SHOP_NOTE
