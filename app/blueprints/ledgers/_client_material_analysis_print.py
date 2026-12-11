"""client — Material Analysis print sheet (client split from ledgers.py).

Client Ledger → Material Analysis has a **Print report** button.  It opens this
route, which renders the report as a printed document.

Two formats:

``?lang=ur`` (default)
    The approved Urdu bill sheet the shop already prints for a sale — the same
    letterhead, QR block, navy rules, party panels, navy table header over
    zebra rows, summary box with the solid total bar and the signature rule
    (see :mod:`app.services.urdu_material_analysis` and
    :mod:`app.services.urdu_receipt`).  Reported as a PDF when the server can
    shape Nastaleeq, otherwise as the browser print page of the same drawing
    (exactly the fallback the sales bill uses).

``?lang=en``
    A plain English A4 sheet (``client_material_analysis_print.html``) for
    internal use.

Both read the same aggregation the tab shows (``build_client_material_analysis``)
so the paper and the screen can never disagree.
"""
from ._common import *  # noqa
from ._client_financial_ledger import build_client_material_analysis

# The two report options offered by the tab (and by this sheet).
MATERIAL_ANALYSIS_REPORTS = ('category', 'material')


def _material_analysis_lang(raw):
    """``ur`` (default) prints the Urdu bill sheet, ``en`` the English A4."""
    value = (raw or 'ur').strip().lower()
    if value in ('en', 'eng', 'english'):
        return 'en'
    return 'ur'


@bp.route('/ledger/<int:client_id>/material-analysis/print')
@login_required
def print_client_material_analysis(client_id):
    """Printable Material Analysis sheet for one client (``?report=``)."""
    client = Client.query.get_or_404(client_id)

    report = (request.args.get('report') or 'category').strip().lower()
    if report not in MATERIAL_ANALYSIS_REPORTS:
        report = 'category'
    lang = _material_analysis_lang(request.args.get('lang'))
    # ``?auto=0`` renders the sheet without opening the browser print dialog
    # (used by tests and by anyone who wants to look at it first).
    auto_print = (request.args.get('auto') or '1').strip().lower() not in ('0', 'false', 'no', 'off')

    client_name_norm = (client.name or '').strip().lower()
    materials = Material.query.order_by(Material.name.asc()).all()
    services = Service.query.order_by(Service.name.asc()).all()
    material_rows, category_rows, material_grand, category_grand = build_client_material_analysis(
        client_name_norm, materials=materials, services=services,
        client_code=client.code,
    )
    generated_at = pk_now()

    if lang == 'en':
        response = make_response(render_template(
            'client_material_analysis_print.html',
            client=client,
            report=report,
            report_title='Material-Wise Report' if report == 'material' else 'Category-Wise Report',
            material_rows=material_rows,
            category_rows=category_rows,
            material_grand=material_grand,
            category_grand=category_grand,
            generated_at=generated_at,
            auto_print=auto_print,
            # The tab itself, so the sheet can offer a way back to the live view.
            ledger_tab_url=url_for('financial_ledger', client_id=client.id, tab='analysis'),
        ))
        response.headers['Content-Disposition'] = 'inline; filename=material-analysis.html'
        _disable_response_cache(response)
        return response

    # --- The Urdu bill sheet ------------------------------------------------
    from app.services import urdu_material_analysis
    from app.services.urdu_names import urdu_name

    settings_row = Settings.query.first()
    company_name = (getattr(settings_row, 'company_name', '') or
                    'FAZAL BUILDING MATERIALS')
    proprietor = urdu_name(getattr(settings_row, 'proprietor_name_ur', '') or '')
    # Same branding rule as the Urdu bill: the reference proprietor belongs to
    # the reference business only.
    if not proprietor and company_name.upper() == 'FAZAL BUILDING MATERIALS':
        proprietor = 'عدنان احمد'
    billed_total = (material_grand.get('amount') if report == 'material'
                    else category_grand.get('payment'))
    document = urdu_material_analysis.build_document(
        client_name=client.name or '',
        client_name_ur=(getattr(client, 'name_ur', '') or ''),
        client_code=client.code or '',
        client_phone=getattr(client, 'phone', '') or '',
        client_category=client.category or '',
        report=report,
        material_rows=material_rows,
        category_rows=category_rows,
        material_grand=material_grand,
        category_grand=category_grand,
        generated_at=generated_at,
        company_name=urdu_name(company_name),
        company_address=urdu_name(
            getattr(settings_row, 'company_address', '') or 'JALAL PUR SOBTIAN GUJRAT'),
        company_phone=(getattr(settings_row, 'company_phone', '') or
                       '+92331-0000993 | +92340-3872722'),
        proprietor=proprietor,
        qr_text='MA|%s|%s|%s' % (client.code or client.id, report,
                                 urdu_material_analysis._money(billed_total)),
        qr_caption=client.code or '',
    )

    stamp = generated_at.strftime('%d-%m-%Y_%I-%M%p')
    title = 'Material Analysis - %s' % (client.name or '')

    data = None
    # A forced browser render (?format=html) or a server without the Nastaleeq
    # shaping stack falls back to the print page of the very same drawing, the
    # same rule the Urdu bill follows.
    force_html = (request.args.get('format') or '').strip().lower() == 'html'
    if not force_html:
        try:
            from app.services.urdu_text import harfbuzz_available
            can_print_pdf = harfbuzz_available()
        except Exception:
            can_print_pdf = False
        if can_print_pdf:
            try:
                data = urdu_material_analysis.render_pdf(document, title=title)
            except Exception:
                logging.getLogger(__name__).warning(
                    'Material Analysis PDF rendering failed; serving the browser print page.',
                    exc_info=True,
                )
                data = None

    if data:
        response = Response(data, mimetype='application/pdf')
        name = f'MA-{stamp}-UR.pdf'
    else:
        response = make_response(urdu_material_analysis.render_html(
            document, title=title,
            # ``format=html`` only forces the browser renderer; whether the
            # dialog opens is decided by ``auto`` alone.
            auto_print=auto_print,
            # The sheet is opened in a new tab, so its "واپس" button must lead
            # back to the client's ledger rather than to a blank history.
            back_url=url_for('financial_ledger', client_id=client.id, tab='analysis')))
        name = f'MA-{stamp}-UR.html'

    response.headers['Content-Disposition'] = f'inline; filename={name}'
    _disable_response_cache(response)
    return response
