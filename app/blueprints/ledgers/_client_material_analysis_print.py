"""client — Material Analysis print sheet (client split from ledgers.py).

The Material Analysis tab on the Client Ledger page is a live, dark-themed
HTML view.  Its "Print report" button used to call ``window.print()`` on that
page, which printed the whole application shell: the ledger table and the tab
chrome around the report, and — worse — Bootstrap's ``.table-dark`` paints each
cell from ``--bs-table-bg`` (#212529) while the page's print block forces the
text to black, so every figure came out black-on-near-black.

This module renders the report as its own paper document instead: white
background, black type, letterhead, client block, the chosen report
(category-wise or material-wise) with its grand total, and a print trigger.
It uses the very same aggregation the tab uses
(``build_client_material_analysis``), so the sheet and the screen can never
disagree.
"""
from ._common import *  # noqa
from ._client_financial_ledger import build_client_material_analysis

# The two report options offered by the tab (and by this sheet).
MATERIAL_ANALYSIS_REPORTS = ('category', 'material')


@bp.route('/ledger/<int:client_id>/material-analysis/print')
@login_required
def print_client_material_analysis(client_id):
    """Printable Material Analysis sheet for one client (``?report=``)."""
    client = Client.query.get_or_404(client_id)

    report = (request.args.get('report') or 'category').strip().lower()
    if report not in MATERIAL_ANALYSIS_REPORTS:
        report = 'category'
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

    response = make_response(render_template(
        'client_material_analysis_print.html',
        client=client,
        report=report,
        report_title='Material-Wise Report' if report == 'material' else 'Category-Wise Report',
        material_rows=material_rows,
        category_rows=category_rows,
        material_grand=material_grand,
        category_grand=category_grand,
        generated_at=pk_now(),
        auto_print=auto_print,
        # The tab itself, so the sheet can offer a way back to the live view.
        ledger_tab_url=url_for('financial_ledger', client_id=client.id, tab='analysis'),
    ))
    # A printed sheet is always today's figures — never a cached copy from an
    # earlier visit (a stale print is worse than a slow one).
    _disable_response_cache(response)
    return response
