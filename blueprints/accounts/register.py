"""All Entries Register routes.

A single place to review every financial record: source documents, party
subledgers, account postings, cash-flow/projection rows, exceptions, and
hard-deleted audit tombstones.
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime

from flask import Response, make_response, render_template, request

from ._common import *  # noqa: F401,F403  (blueprint, db, login, helpers)
from app.services.entries_register import (
    ROLE_LABELS,
    STATUS_LABELS,
    build_register,
    build_register_export,
    register_csv_rows,
)


def _parse_date(name):
    raw = (request.args.get(name) or "").strip()
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return None


def _register_args():
    """Parse the shared filter state used by screen and export.

    The register defaults to *all dates*: an "all entries" view must not hide
    older history unless the operator explicitly narrows the range.
    """
    date_from = _parse_date("from")
    date_to = _parse_date("to")
    if date_from and date_to and date_to < date_from:
        date_from, date_to = date_to, date_from

    def _int_arg(name):
        value = request.args.get(name, type=int)
        return value if value and value > 0 else None

    return {
        "date_from": date_from,
        "date_to": date_to,
        "search": (request.args.get("q") or "").strip(),
        "type_filter": (request.args.get("type") or "").strip(),
        "role_filter": (request.args.get("role") or "").strip(),
        "status_filter": (request.args.get("status") or "").strip(),
        "account_id": _int_arg("account_id"),
        "party_kind": (request.args.get("party_kind") or "").strip(),
        "party_id": _int_arg("party_id"),
        "party_name": (request.args.get("party_name") or "").strip(),
        "include_voided": request.args.get("include_voided", "1") == "1",
        "include_projections": request.args.get("include_projections", "1") == "1",
    }


def _page_url(page_number):
    args = request.args.to_dict(flat=True)
    args["page"] = page_number
    return url_for("accounts.all_entries_register", **args)


def _export_url():
    args = request.args.to_dict(flat=True)
    args.pop("page", None)
    return url_for("accounts.all_entries_register_csv", **args)


@accounts_bp.route("/register")
@login_required
def all_entries_register():
    """Read-only all-entries register."""
    page = max(request.args.get("page", 1, type=int) or 1, 1)
    per_page = request.args.get("per_page", 100, type=int) or 100
    per_page = min(max(per_page, 10), 500)
    args = _register_args()
    result = build_register(page=page, per_page=per_page, **args)

    accounts = Account.query.order_by(Account.name.asc(), Account.id.asc()).all()
    clients = Client.query.order_by(Client.name.asc(), Client.id.asc()).all()
    suppliers = Supplier.query.order_by(Supplier.name.asc(), Supplier.id.asc()).all()

    return render_template(
        "accounts/register.html",
        result=result,
        rows=result["rows"],
        totals=result["totals"],
        accounts=accounts,
        clients=clients,
        suppliers=suppliers,
        filters=args,
        role_labels=ROLE_LABELS,
        status_labels=STATUS_LABELS,
        entry_types=result["entry_types"],
        type_counts=result["type_counts"],
        status_counts=result["status_counts"],
        role_counts=result["role_counts"],
        page_url=_page_url,
        export_url=_export_url(),
    )


@accounts_bp.route("/register/export.csv")
@login_required
def all_entries_register_csv():
    """Export the current filtered register (all pages) as CSV."""
    args = _register_args()
    rows = build_register_export(**args)

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerows(register_csv_rows(rows))
    data = buffer.getvalue()
    # Excel on Windows reads UTF-8 reliably with a BOM.
    payload = "\ufeff" + data
    response = make_response(payload)
    response.headers["Content-Type"] = "text/csv; charset=utf-8"
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    response.headers["Content-Disposition"] = (
        f'attachment; filename="all_entries_register_{stamp}.csv"'
    )
    return response