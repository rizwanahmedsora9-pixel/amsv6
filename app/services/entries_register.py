"""All Entries Register — one read-only view of every financial record.

The register deliberately does **not** union table amounts and call the result
"money".  A business event normally exists in more than one place::

    source document  ->  party subledger  ->  account ledger  ->  cash flow

Only one row in that chain is the canonical money movement.  Every other row
remains visible as a projection/supporting row, so nothing is hidden but nothing
is counted twice either.

The register is read-only: it never mutates accounting, stock, parties, or
posting state.  It also exposes hard-deleted records that survive only in the
structured accounting audit log.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Iterable

from models import (
    Account,
    AccountReconciliation,
    AccountingAuditLog,
    AccountTransaction,
    AuditLog,
    Booking,
    CashDayDifference,
    CashFlowEntry,
    CementConversion,
    Client,
    DeliveryPerson,
    DeliveryPersonPayment,
    DeliveryRent,
    DirectSale,
    FbmCashDrawerEntry,
    FBMRental,
    GRN,
    GRNCharge,
    LoanMovement,
    MaterialReturn,
    Payment,
    PaymentPromise,
    PendingBill,
    SaleDeliveryPerson,
    StockAdjustment,
    Supplier,
    SupplierPayment,
    WaiveOff,
    db,
)


# ---------------------------------------------------------------------------
# Vocabulary
# ---------------------------------------------------------------------------

ROLE_SOURCE = "source"
ROLE_PARTY = "party_subledger"
ROLE_ACCOUNT = "account_posting"
ROLE_PROJECTION = "projection"
ROLE_EXCEPTION = "exception"
ROLE_AUDIT = "audit_tombstone"

# Accounts whose category is cash/bank are the real money boundary.  Other
# account categories are ledger-only (liability, reconciliation counter,
# own funds, etc.): their movements are visible but are not counted as
# external money entering/leaving the business.
MONEY_CATEGORIES = {"cash", "bank"}

STATUS_POSTED = "posted"
STATUS_UNPOSTED = "unposted"
STATUS_PARTIAL = "partial"
STATUS_ORPHAN = "orphan"
STATUS_MISMATCH = "mismatch"
STATUS_VOID = "void"
STATUS_INFO = "info"
STATUS_NOT_APPLICABLE = "not_applicable"
STATUS_DELETED = "deleted"

# AccountTransaction.source_type values that are reconciled from a source
# document.  Matching uses this map plus note markers as a legacy fallback.
# ``suffix`` distinguishes multiple events on one document (cash receipt vs
# loss/waive-off) so they are never matched across event types.
TX_SOURCE_MODELS = {
    "payment": ("Payment", "payment"),
    "supplierpayment": ("SupplierPayment", "supplier_payment"),
    "directsale": ("DirectSale", "direct_sale"),
    "booking": ("Booking", "booking"),
    "materialreturn": ("MaterialReturn", "material_return"),
    "grn_payment": ("SupplierPayment", "grn_payment"),
    "grn": ("GRN", "grn_auto_payment"),
    "deliverypersonpayment": ("DeliveryPersonPayment", "driver_payment"),
    "cashflowentry": ("CashFlowEntry", "cash_flow_entry"),
    "loanprincipal": ("LoanMovement", "loan_movement"),
    "accountreconciliation": ("AccountReconciliation", "account_reconciliation"),
    "cashdaydifference": ("CashDayDifference", "cash_day_difference"),
    "account": ("Account", "account_adjustment"),
}

def _tx_event_kind(tx) -> str:
    """Classify an account row as cash, loss, transfer, or other.

    The same source id can legitimately own both a cash row and a non-cash
    ``Loss`` row (for example a client receipt plus its discount).  Matching
    must never compare the two amounts.
    """
    tx_type = (getattr(tx, "transaction_type", "") or "").strip().lower()
    if tx_type == "loss":
        return "loss"
    if (getattr(tx, "from_account_id", None) and getattr(tx, "to_account_id", None)):
        return "transfer"
    if (getattr(tx, "from_account_id", None) or getattr(tx, "to_account_id", None)):
        return "cash"
    return "other"

# Marker prefixes written into notes by the accounting services.  They are
# intentionally treated as a fallback because older rows do not have a
# structured source_type/source_id pair.
MARKER_RE = re.compile(
    r"\[SRC:([A-Za-z_]+):(\d+)(?::([A-Za-z]+))?\](?::([A-Za-z]+))?",
    re.IGNORECASE,
)
AUTO_GRN_RE = re.compile(r"\[AUTO_GRN_PAY:(\d+)\]", re.IGNORECASE)
RECON_RE = re.compile(r"\[RECON:ACCOUNT:(\d+)\]", re.IGNORECASE)


@dataclass
class RegisterRow:
    """One normalized row in the register."""

    key: str
    entry_type: str
    entry_label: str
    record_id: str
    date: datetime | None = None
    reference: str = ""
    party_name: str = ""
    party_kind: str = ""
    party_id: int | None = None
    account_id: int | None = None
    account_name: str = ""
    account_to_id: int | None = None
    account_to_name: str = ""
    direction: str = ""
    amount: float = 0.0
    money_in: float = 0.0
    money_out: float = 0.0
    role: str = ROLE_SOURCE
    status: str = STATUS_INFO
    canonical: bool = False
    linked_tx_id: int | None = None
    linked_source_type: str = ""
    linked_source_id: int | None = None
    linked_source_label: str = ""
    linked_source_url: str = ""
    source_url: str = ""
    account_url: str = ""
    payment_method: str = ""
    description: str = ""
    note: str = ""
    created_by: str = ""
    is_void: bool = False
    flags: list[str] = field(default_factory=list)
    exception: str = ""
    deleted_at: datetime | None = None

    @property
    def sort_date(self) -> datetime:
        return self.date or datetime.min

    @property
    def search_blob(self) -> str:
        return " ".join(
            str(part or "")
            for part in (
                self.entry_label,
                self.record_id,
                self.reference,
                self.party_name,
                self.account_name,
                self.account_to_name,
                self.description,
                self.note,
                self.payment_method,
                self.created_by,
                self.linked_source_label,
            )
        ).lower()

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "entry_type": self.entry_type,
            "entry_label": self.entry_label,
            "record_id": self.record_id,
            "date": self.date,
            "reference": self.reference,
            "party_name": self.party_name,
            "party_kind": self.party_kind,
            "party_id": self.party_id,
            "account_id": self.account_id,
            "account_name": self.account_name,
            "account_to_id": self.account_to_id,
            "account_to_name": self.account_to_name,
            "direction": self.direction,
            "amount": round(float(self.amount or 0), 2),
            "money_in": round(float(self.money_in or 0), 2),
            "money_out": round(float(self.money_out or 0), 2),
            "role": self.role,
            "status": self.status,
            "canonical": self.canonical,
            "linked_tx_id": self.linked_tx_id,
            "linked_source_type": self.linked_source_type,
            "linked_source_id": self.linked_source_id,
            "linked_source_label": self.linked_source_label,
            "linked_source_url": self.linked_source_url,
            "source_url": self.source_url,
            "account_url": self.account_url,
            "payment_method": self.payment_method,
            "description": self.description,
            "note": self.note,
            "created_by": self.created_by,
            "is_void": self.is_void,
            "flags": list(self.flags),
            "exception": self.exception,
            "deleted_at": self.deleted_at,
        }


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _money(value: Any) -> float:
    try:
        return round(float(value or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def _as_dt(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, time.min)
    raw = str(value).strip()
    if not raw:
        return None
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M",
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%d-%m-%Y",
    ):
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


def _bill_ref(*values: Any) -> str:
    for value in values:
        text = str(value or "").strip()
        if text:
            return text
    return ""


def _safe_url(endpoint: str, **values: Any) -> str:
    """Resolve an endpoint when possible; an empty link is better than a 500."""
    try:
        from flask import url_for

        return url_for(endpoint, **values)
    except Exception:
        return ""


def _account_maps() -> tuple[dict[int, Account], dict[int, str]]:
    accounts = {a.id: a for a in Account.query.all()}
    names = {a.id: (a.name or f"Account #{a.id}") for a in accounts.values()}
    return accounts, names


def _account_name_for(account_id, account_names: dict[int, str]) -> str:
    if not account_id:
        return ""
    return account_names.get(account_id) or f"Account #{account_id}"


def _party_maps() -> tuple[dict[int, Client], dict[int, Supplier], dict[str, Client]]:
    clients = {c.id: c for c in Client.query.all()}
    suppliers = {s.id: s for s in Supplier.query.all()}
    by_name: dict[str, Client] = {}
    for client in clients.values():
        key = (client.name or "").strip().lower()
        if key and key not in by_name:
            by_name[key] = client
    return clients, suppliers, by_name


def _tx_amount(tx: AccountTransaction) -> float:
    """Exact minor-unit amount when available, legacy float otherwise."""
    if getattr(tx, "amount_minor", None) is not None:
        return round(int(tx.amount_minor or 0) / 100.0, 2)
    return _money(tx.amount)


def _source_identity(
    source_type: str | None, source_id: Any, note: str | None = None
) -> tuple[str, int | None, str]:
    """Return (source type, source id, marker suffix) for an account row.

    Structured ``source_type/source_id`` is preferred; the ``[SRC:Kind:id]``
    note marker is the legacy fallback.  The optional suffix distinguishes a
    cash receipt from its non-cash loss/waive-off companion.
    """
    raw_type = (source_type or "").strip()
    try:
        raw_id = int(source_id) if source_id not in (None, "") else None
    except (TypeError, ValueError):
        raw_id = None

    text = note or ""
    match = MARKER_RE.search(text)
    marker_type = match.group(1) if match else ""
    marker_id = int(match.group(2)) if match else None
    suffix = ((match.group(3) or match.group(4) or "").upper()) if match else ""
    if raw_type and raw_id:
        return raw_type, raw_id, suffix
    if marker_type and marker_id:
        return marker_type, marker_id, suffix
    return raw_type, raw_id, suffix


def _source_identity_for_document(source_type: str | None, source_id: Any, note: str | None = None) -> tuple[str, int | None]:
    """Two-value variant for source documents (no event suffix needed)."""
    kind, ident, _suffix = _source_identity(source_type, source_id, note)
    return kind, ident


def _source_link(source_type: str, source_id: int | None) -> tuple[str, str]:
    """Best-effort label/url for a source document."""
    if not source_id:
        return ("", "")
    kind = (source_type or "").strip()
    low = kind.lower()
    if low == "payment":
        return f"Payment #{source_id}", _safe_url("view_bill_detail", type="Payment", id=source_id)
    if low == "supplierpayment":
        return f"Supplier Payment #{source_id}", _safe_url("accounts.supplier_payments")
    if low == "directsale":
        return f"Direct Sale #{source_id}", _safe_url("view_bill_detail", type="DirectSale", id=source_id)
    if low == "booking":
        return f"Booking #{source_id}", _safe_url("view_bill_detail", type="Booking", id=source_id)
    if low == "materialreturn":
        return f"Material Return #{source_id}", _safe_url("view_bill_detail", type="MaterialReturn", id=source_id)
    if low == "grn_payment":
        return f"GRN Voucher #{source_id}", _safe_url("accounts.grn_payments")
    if low == "grn":
        grn = db.session.get(GRN, source_id)
        if grn:
            bill = _bill_ref(grn.manual_bill_no, grn.auto_bill_no, f"GRN-{grn.id}")
            return f"GRN #{source_id}", _safe_url("view_bill", bill_no=bill, src="grn", src_id=grn.id)
        return f"GRN #{source_id}", _safe_url("grn")
    if low == "deliverypersonpayment":
        from models import DeliveryPersonPayment
        payment = db.session.get(DeliveryPersonPayment, source_id)
        driver_id = getattr(payment, "delivery_person_id", None) if payment else None
        return (
            f"Driver Payment #{source_id}",
            _safe_url("ledgers.delivery_person_ledger", id=driver_id) if driver_id else "",
        )
    if low == "cashflowentry":
        return f"Cash Flow Entry #{source_id}", _safe_url("cash_flow")
    if low in ("account_receipt", "account_expense"):
        return f"Cash Flow Entry #{source_id}", _safe_url("cash_flow")
    if low == "loanprincipal":
        return f"Loan Movement #{source_id}", _safe_url("accounts.loan_register")
    if low == "accountreconciliation":
        return f"Reconciliation #{source_id}", _safe_url("accounts.reconciliations")
    if low == "cashdaydifference":
        return f"Cash Day Difference #{source_id}", _safe_url("daily_reconciliation")
    if low == "account":
        return f"Account #{source_id}", _safe_url("accounts.account_ledger", account_id=source_id)
    return (f"{kind} #{source_id}" if kind else "", "")


def _row_search_match(row: RegisterRow, query: str) -> bool:
    q = (query or "").strip().lower()
    if not q:
        return True
    return q in row.search_blob


def _row_date(row: RegisterRow) -> date | None:
    return row.sort_date.date() if row.date else None


def _status_for_source(is_void: bool, *, has_tx: bool, expected_tx: bool) -> str:
    if is_void:
        return STATUS_VOID
    if has_tx:
        return STATUS_POSTED
    if expected_tx:
        return STATUS_UNPOSTED
    return STATUS_INFO


def _is_money_account(account: Account | None) -> bool:
    if account is None:
        return False
    return (account.category or "").strip().lower() in MONEY_CATEGORIES


def _account_direction(
    tx: AccountTransaction,
    amount: float,
    accounts: dict[int, Account] | None = None,
) -> tuple[str, float, float]:
    """Classify business-level money movement for one ledger row.

    A transfer between two cash/bank accounts is internal and contributes
    zero to business-level money in/out.  A row between a money account and a
    ledger-only account (e.g. a reconciliation counter or loan) does change
    cash/bank, so it is counted in the direction of the money account.
    """
    from_id, to_id = tx.from_account_id, tx.to_account_id
    from_account = accounts.get(from_id) if accounts else None
    to_account = accounts.get(to_id) if accounts else None
    from_money = _is_money_account(from_account) if accounts is not None else bool(from_id)
    to_money = _is_money_account(to_account) if accounts is not None else bool(to_id)

    if from_money and to_money:
        return "transfer", 0.0, 0.0
    if to_money:
        return "in", amount, 0.0
    if from_money:
        return "out", 0.0, amount
    if from_id and to_id:
        return "ledger_transfer", 0.0, 0.0
    return "none", 0.0, 0.0


def _money_legs(
    tx: AccountTransaction,
    amount: float,
    accounts: dict[int, Account],
) -> tuple[float, float]:
    """Return (in, out) for the row's business-level money effect."""
    direction, money_in, money_out = _account_direction(tx, amount, accounts)
    return money_in, money_out


# ---------------------------------------------------------------------------
# Collector
# ---------------------------------------------------------------------------

def collect_entries() -> list[RegisterRow]:
    """Collect every financial record currently visible in the database.

    The result is intentionally broad.  Filtering and pagination happen in
    :func:`build_register` so export and screen share exactly the same rows.
    """
    accounts, account_names = _account_maps()
    _clients, suppliers, clients_by_name = _party_maps()
    rows: list[RegisterRow] = []

    # Index source documents so account postings and projections can prove
    # their links rather than being silently trusted.
    payments = {p.id: p for p in Payment.query.all()}
    supplier_payments = {p.id: p for p in SupplierPayment.query.all()}
    direct_sales = {s.id: s for s in DirectSale.query.all()}
    bookings = {b.id: b for b in Booking.query.all()}
    material_returns = {r.id: r for r in MaterialReturn.query.all()}
    material_returns_by_payment = {
        r.payment_id: r for r in material_returns.values()
        if getattr(r, "payment_id", None)
    }
    grns = {g.id: g for g in GRN.query.all()}
    grn_charges = {c.id: c for c in GRNCharge.query.all()}
    driver_payments = {p.id: p for p in DeliveryPersonPayment.query.all()}
    cash_flow_entries = {e.id: e for e in CashFlowEntry.query.all()}
    loan_movements = {m.id: m for m in LoanMovement.query.all()}
    reconciliations = {r.id: r for r in AccountReconciliation.query.all()}
    day_differences = {d.id: d for d in CashDayDifference.query.all()}

    # AccountTransaction grouped by the document it claims to represent and
    # by event kind (cash vs loss), so a receipt never swallows its discount.
    tx_by_source: dict[tuple[str, int, str], list[AccountTransaction]] = defaultdict(list)
    all_tx = AccountTransaction.query.order_by(
        AccountTransaction.date_posted.asc(), AccountTransaction.id.asc()
    ).all()
    for tx in all_tx:
        source_type, source_id, _suffix = _source_identity(tx.source_type, tx.source_id, tx.note)
        if source_type and source_id:
            tx_by_source[
                (source_type.strip().lower(), int(source_id), _tx_event_kind(tx))
            ].append(tx)

    def linked_txs(*keys: tuple[str, int | None] | tuple[str, int | None, str]) -> list[AccountTransaction]:
        """Find account rows for a document.

        A two-tuple means "cash rows" (the common case).  Pass an explicit
        third item (e.g. ``"loss"``) for non-cash companion rows.
        """
        found: list[AccountTransaction] = []
        seen: set[int] = set()
        for key in keys:
            if len(key) == 2:
                source_type, source_id = key
                kinds = ("cash", "transfer")
            else:
                source_type, source_id, kind = key
                kinds = (kind,)
            if not source_id:
                continue
            for event_kind in kinds:
                for tx in tx_by_source.get(
                    ((source_type or "").strip().lower(), int(source_id), event_kind), []
                ):
                    if tx.id not in seen:
                        seen.add(tx.id)
                        found.append(tx)
        return found

    def add_party_row(
        *,
        key: str,
        entry_type: str,
        entry_label: str,
        record_id: str,
        date_value: Any,
        reference: str,
        party_name: str,
        party_kind: str,
        party_id: int | None,
        amount: float,
        role: str,
        status: str,
        canonical: bool,
        source_type: str,
        source_id: int | None,
        source_url: str = "",
        method: str = "",
        description: str = "",
        note: str = "",
        created_by: str = "",
        is_void: bool = False,
        flags: Iterable[str] = (),
        exception: str = "",
    ) -> None:
        rows.append(
            RegisterRow(
                key=key,
                entry_type=entry_type,
                entry_label=entry_label,
                record_id=record_id,
                date=_as_dt(date_value),
                reference=reference or "",
                party_name=party_name or "",
                party_kind=party_kind,
                party_id=party_id,
                direction="",
                amount=_money(amount),
                role=role,
                status=status,
                canonical=canonical,
                linked_source_type=source_type,
                linked_source_id=source_id,
                linked_source_label=(
                    f"{source_type} #{source_id}" if source_type and source_id else ""
                ),
                source_url=source_url,
                payment_method=method or "",
                description=description or "",
                note=note or "",
                created_by=created_by or "",
                is_void=is_void,
                flags=list(flags),
                exception=exception,
            )
        )

    # ------------------------------------------------------------------
    # Client receipts / refunds / material-return credits / waive-offs
    # ------------------------------------------------------------------
    for payment in payments.values():
        # Match app.services.payments_crud._client_payment_source():
        # [MATERIAL_RETURN:<id>] marker, explicit source fields, then the
        # reverse MaterialReturn.payment_id link.
        marker_ret = re.search(r"\[MATERIAL_RETURN:(\d+)\]", payment.note or "", re.I)
        if marker_ret:
            source_type, source_id = "MaterialReturn", int(marker_ret.group(1))
        elif (payment.source_type or "").strip():
            source_type, source_id = _source_identity_for_document(
                payment.source_type, payment.source_id, payment.note
            )
        else:
            linked_ret = material_returns_by_payment.get(payment.id)
            if linked_ret is not None:
                source_type, source_id = "MaterialReturn", linked_ret.id
            else:
                source_type, source_id = _source_identity_for_document(
                    payment.source_type, payment.source_id, payment.note
                )
        # A Payment's own accounting is keyed by Payment id.  The source
        # identity is only used to find its material-return parent.
        own_tx = linked_txs(("payment", payment.id))
        active_tx = [tx for tx in own_tx if not tx.is_void]
        loss_tx = [
            tx for tx in linked_txs(("payment", payment.id, "loss"))
            if not tx.is_void
        ]
        amount = _money(payment.amount)
        is_return = (
            (source_type or "").lower() == "materialreturn"
            or (payment.payment_type or "").strip().lower() == "material return"
            or (payment.method or "").strip().lower() == "material return"
        )
        is_refund = (
            (payment.payment_type or "").strip().lower() in ("refund", "repayment")
            or amount < 0
            or (payment.method or "").strip().lower() == "refund"
        )
        discount = _money(payment.discount)
        is_void = bool(payment.is_void)
        needs_account = amount != 0 and not is_return
        expected_account = needs_account
        if is_void:
            status = STATUS_VOID
        elif is_return:
            status = STATUS_NOT_APPLICABLE  # non-cash credit; not an account movement
        elif active_tx:
            status = STATUS_POSTED
        elif loss_tx:
            status = STATUS_POSTED  # waive-off-only document: non-cash loss is posted
        elif needs_account:
            status = STATUS_UNPOSTED
        else:
            status = STATUS_NOT_APPLICABLE

        label = "Client Refund" if is_refund else ("Material Return Credit" if is_return else "Client Receipt")
        flags: list[str] = []
        if is_return:
            flags.append("non_cash")
        if discount > 0:
            flags.append("waive_off")
        if payment.client_id is None and (payment.client_name or "").strip():
            flags.append("party_unlinked")
        if needs_account and not active_tx and not is_void:
            flags.append("missing_account_posting")
        if active_tx and any(abs(_tx_amount(tx) - abs(amount)) > 0.009 for tx in active_tx):
            flags.append("amount_mismatch")
            if status == STATUS_POSTED:
                status = STATUS_MISMATCH
        if len(active_tx) > 1:
            flags.append("duplicate_account_posting")
        if loss_tx and discount <= 0:
            flags.append("loss_without_discount")
        if discount > 0 and not loss_tx and not is_void:
            flags.append("missing_loss_posting")

        money_in = abs(amount) if (not is_refund and not is_return and not is_void) else 0.0
        money_out = abs(amount) if (is_refund and not is_return and not is_void) else 0.0
        if is_void:
            money_in = money_out = 0.0
        canonical = not is_return
        row = RegisterRow(
            key=f"payment:{payment.id}",
            entry_type="Payment",
            entry_label=label,
            record_id=f"Payment #{payment.id}",
            date=payment.date_posted,
            reference=_bill_ref(payment.manual_bill_no, payment.auto_bill_no, f"PAY-{payment.id}"),
            party_name=payment.client_name or "",
            party_kind="Client",
            party_id=payment.client_id,
            account_id=payment.payment_account_id,
            account_name=account_names.get(payment.payment_account_id, "") or (
                (payment.account_name or payment.bank_name or "")
                if payment.payment_account_id else ""
            ),
            direction=("in" if money_in else ("out" if money_out else "")),
            amount=amount,
            money_in=money_in,
            money_out=money_out,
            role=ROLE_PARTY,
            status=status,
            canonical=canonical,
            linked_tx_id=(
                active_tx[0].id if active_tx else (loss_tx[0].id if loss_tx else None)
            ),
            linked_source_type=("MaterialReturn" if is_return and source_id else "Payment"),
            linked_source_id=(source_id if is_return and source_id else payment.id),
            linked_source_label=(
                f"Material Return #{source_id}"
                if is_return and source_id else f"Payment #{payment.id}"
            ),
            source_url=(
                _source_link("MaterialReturn", source_id)[1]
                if is_return and source_id else
                _safe_url("view_bill_detail", type="Payment", id=payment.id)
            ),
            account_url=(
                _safe_url("accounts.account_ledger", account_id=payment.payment_account_id)
                if payment.payment_account_id
                else ""
            ),
            payment_method=payment.method or "",
            description=f"{label} — {payment.client_name or 'Client'}",
            note=payment.note or "",
            created_by=payment.created_by or "",
            is_void=is_void,
            flags=flags,
            exception=(
                "Money recorded with no cash/bank account"
                if "missing_account_posting" in flags and not payment.payment_account_id and not is_void
                else (
                    "Source receipt has no account posting"
                    if "missing_account_posting" in flags and not is_void
                    else ""
                )
            ),
        )
        rows.append(row)

        # The dedicated WaiveOff row is a projection of Payment.discount (or
        # DirectSale.discount) and is linked to the canonical non-cash Loss
        # account transaction.  It is never added to money in/out.
        for waive in WaiveOff.query.filter_by(payment_id=payment.id).all():
            loss_tx = [
                tx for tx in linked_txs(("payment", payment.id, "loss"))
                if not tx.is_void
            ]
            rows.append(
                RegisterRow(
                    key=f"waiveoff:{waive.id}",
                    entry_type="WaiveOff",
                    entry_label="Client Waive-off",
                    record_id=f"Waive-off #{waive.id}",
                    date=waive.date_posted,
                    reference=waive.bill_no or row.reference,
                    party_name=waive.client_name or payment.client_name or "",
                    party_kind="Client",
                    party_id=payment.client_id,
                    account_id=(loss_tx[0].from_account_id or loss_tx[0].to_account_id) if loss_tx else None,
                    account_name=(
                        account_names.get(loss_tx[0].from_account_id or loss_tx[0].to_account_id, "")
                        if loss_tx else ""
                    ),
                    direction="none",
                    amount=_money(waive.amount),
                    role=ROLE_PROJECTION,
                    status=(STATUS_VOID if waive.is_void else (STATUS_POSTED if loss_tx else STATUS_UNPOSTED)),
                    canonical=False,
                    linked_tx_id=(loss_tx[0].id if loss_tx else None),
                    linked_source_type="Payment",
                    linked_source_id=payment.id,
                    linked_source_label=f"Payment #{payment.id}",
                    source_url=row.source_url,
                    description=waive.reason or "Waive-off (non-cash loss)",
                    note=waive.note or "",
                    created_by=waive.created_by or "",
                    is_void=bool(waive.is_void),
                    flags=["non_cash", "projection"],
                    exception=("Waive-off has no loss posting" if not loss_tx and not waive.is_void else ""),
                )
            )

    # Direct-sale waive-offs have no payment_id; the marker is in note.
    for waive in WaiveOff.query.filter(WaiveOff.payment_id.is_(None)).all():
        marker = re.search(r"\[direct_sale_discount:(\d+)\]", waive.note or "", re.IGNORECASE)
        sale_id = int(marker.group(1)) if marker else None
        sale = direct_sales.get(sale_id) if sale_id else None
        sale_loss_tx = (
            [tx for tx in linked_txs(("directsale", sale.id, "loss")) if not tx.is_void]
            if sale else []
        )
        rows.append(
            RegisterRow(
                key=f"waiveoff:{waive.id}",
                entry_type="WaiveOff",
                entry_label="Sale Waive-off",
                record_id=f"Waive-off #{waive.id}",
                date=waive.date_posted,
                reference=waive.bill_no or (sale.manual_bill_no if sale else "") or (sale.auto_bill_no if sale else ""),
                party_name=waive.client_name or (sale.client_name if sale else "") or "",
                party_kind="Client",
                party_id=(sale.client_id if sale and hasattr(sale, "client_id") else None),
                amount=_money(waive.amount),
                role=ROLE_PROJECTION,
                status=(
                    STATUS_VOID if waive.is_void
                    else (STATUS_POSTED if sale_loss_tx else STATUS_NOT_APPLICABLE)
                ),
                canonical=False,
                linked_tx_id=(sale_loss_tx[0].id if sale_loss_tx else None),
                linked_source_type=("DirectSale" if sale else ""),
                linked_source_id=(sale.id if sale else None),
                linked_source_label=(f"Direct Sale #{sale.id}" if sale else ""),
                source_url=(_safe_url("view_bill_detail", type="DirectSale", id=sale.id) if sale else ""),
                description=waive.reason or "Direct-sale discount / waive-off",
                note=waive.note or "",
                created_by=waive.created_by or "",
                is_void=bool(waive.is_void),
                flags=["non_cash", "projection"],
                exception="",
            )
        )

    # ------------------------------------------------------------------
    # Supplier payments (standalone, auto-GRN, and GRN_PAYMENT vouchers)
    # ------------------------------------------------------------------
    for payment in supplier_payments.values():
        raw_source_type = (payment.source_type or "").strip()
        marker_grn = AUTO_GRN_RE.search(payment.note or "")
        if marker_grn:
            source_type, source_id = "GRN", int(marker_grn.group(1))
        else:
            source_type, source_id = _source_identity_for_document(
                payment.source_type, payment.source_id, payment.note
            )
        own_tx = linked_txs(
            ("supplierpayment", payment.id),
            ("grn_payment", payment.id),
        )
        if not own_tx and (source_type or "").strip().lower() in ("account_receipt", "account_expense"):
            own_tx = linked_txs(("cashflowentry", source_id))
        auto_marker = AUTO_GRN_RE.search(payment.note or "")
        auto_grn_id = int(auto_marker.group(1)) if auto_marker else None
        is_auto_grn = bool(
            auto_marker
            or (payment.payment_kind or "").strip().upper() == "LEGACY_GRN_AUTO"
            or raw_source_type.lower() == "grn"
        )
        if is_auto_grn and not auto_grn_id:
            auto_grn_id = payment.grn_id or source_id or next(
                (
                    gid for gid, grn in grns.items()
                    if _bill_ref(
                        grn.manual_bill_no, grn.auto_bill_no, f"GRN-{grn.id}"
                    ).lower() in (payment.note or "").lower()
                ),
                None,
            )
        is_grn_voucher = bool(payment.grn_id) or (source_type or "").lower() == "grn_payment"
        if not own_tx:
            # Legacy rows may be keyed by their own SupplierPayment id only.
            if (source_type or "").lower() == "supplierpayment" and source_id == payment.id:
                own_tx = linked_txs((source_type, source_id))
        active_tx = [tx for tx in own_tx if not tx.is_void]
        amount = _money(payment.amount)
        expected_account = bool(payment.payment_account_id) and amount > 0
        if payment.is_void:
            status = STATUS_VOID
        elif active_tx:
            status = STATUS_POSTED
        elif expected_account:
            status = STATUS_UNPOSTED
        else:
            status = STATUS_INFO
        flags: list[str] = []
        if is_auto_grn:
            flags.append("legacy_grn_auto")
        if is_grn_voucher:
            flags.append("grn_linked")
        if payment.grn_charge_id:
            flags.append("grn_charge")
        if expected_account and not active_tx and not payment.is_void:
            flags.append("missing_account_posting")
        if len(active_tx) > 1:
            flags.append("duplicate_account_posting")
        if active_tx and any(abs(_tx_amount(tx) - amount) > 0.009 for tx in active_tx):
            flags.append("amount_mismatch")
            if status == STATUS_POSTED:
                status = STATUS_MISMATCH
        supplier = suppliers.get(payment.supplier_id)
        label = "GRN Voucher" if is_grn_voucher else ("Legacy GRN Payment" if is_auto_grn else "Supplier Payment")
        money_out = amount if (not payment.is_void and amount > 0) else 0.0
        rows.append(
            RegisterRow(
                key=f"supplier_payment:{payment.id}",
                entry_type="SupplierPayment",
                entry_label=label,
                record_id=f"Supplier Payment #{payment.id}",
                date=payment.date_posted,
                reference=_bill_ref(
                    payment.manual_bill_no,
                    payment.auto_bill_no,
                    payment.reference,
                    f"SP-{payment.id}",
                ),
                party_name=(supplier.name if supplier else "") or payment.recipient_name or "",
                party_kind="Supplier",
                party_id=payment.supplier_id,
                account_id=payment.payment_account_id,
                account_name=account_names.get(payment.payment_account_id, "") or (
                    (payment.account_name or payment.bank_name or "")
                    if payment.payment_account_id else ""
                ),
                direction="out" if money_out else "",
                amount=amount,
                money_in=0.0,
                money_out=money_out,
                role=ROLE_PARTY,
                status=status,
                canonical=True,
                linked_tx_id=(active_tx[0].id if active_tx else None),
                linked_source_type=("GRN" if is_auto_grn else (source_type or "SupplierPayment")),
                linked_source_id=(auto_grn_id if is_auto_grn else payment.id),
                linked_source_label=(
                    f"GRN #{auto_grn_id}" if is_auto_grn and auto_grn_id else f"Supplier Payment #{payment.id}"
                ),
                source_url=(
                    _source_link("GRN", auto_grn_id)[1]
                    if is_auto_grn and auto_grn_id
                    else (
                        _safe_url("accounts.grn_payments")
                        if is_grn_voucher else
                        _safe_url("view_bill", bill_no=_bill_ref(
                            payment.manual_bill_no, payment.auto_bill_no, payment.reference
                        ))
                    )
                ),
                account_url=(
                    _safe_url("accounts.account_ledger", account_id=payment.payment_account_id)
                    if payment.payment_account_id else ""
                ),
                payment_method=payment.method or "",
                description=f"{label} — {(supplier.name if supplier else '') or payment.recipient_name or 'Supplier'}",
                note=payment.note or "",
                created_by=payment.created_by or "",
                is_void=bool(payment.is_void),
                flags=flags,
                exception=(
                    "Supplier payment has no cash/bank account"
                    if "missing_account_posting" in flags and not payment.payment_account_id and not payment.is_void
                    else (
                        "Supplier payment has no account posting"
                        if "missing_account_posting" in flags and not payment.is_void
                        else ""
                    )
                ),
            )
        )

    # ------------------------------------------------------------------
    # GRN source documents and their charges
    # ------------------------------------------------------------------
    auto_grn_ids = {
        int(m.group(1))
        for p in supplier_payments.values()
        if not p.is_void and (m := AUTO_GRN_RE.search(p.note or ""))
    }
    for grn in grns.values():
        bill = _bill_ref(grn.manual_bill_no, grn.auto_bill_no, f"GRN-{grn.id}")
        material_amount = _money(grn.supplier_material_amount)
        if material_amount <= 0:
            material_amount = _money(sum(
                _money(item.qty) * _money(item.price_at_time) for item in grn.items
            ))
        charges_total = _money(sum(
            _money(c.amount) for c in grn.charges if not c.is_void
        ))
        # Reconcile with the canonical obligation breakdown.  Display the
        # original total, and expose remaining/paid as explicit flags rather
        # than inferring payment state from direct charge sums.
        # The source document amount remains material + all charges; the
        # canonical breakdown separately tells us what is actually owed.
        doc_amount = _money(material_amount + charges_total)
        try:
            from app.services.grn_costing import grn_breakdown
            breakdown = grn_breakdown(grn)
            original_obligation = _money(sum(
                _money(o.get("original")) for o in (breakdown.get("obligations") or [])
            ))
            remaining_obligation = _money(breakdown.get("total_remaining"))
            paid_obligation = _money(max(0.0, original_obligation - remaining_obligation))
        except Exception:
            original_obligation = doc_amount
            remaining_obligation = 0.0
            paid_obligation = 0.0
        is_legacy_costing = (getattr(grn, "costing_mode", "LEGACY") or "LEGACY").upper() == "LEGACY"
        bill_lower = bill.lower()
        has_auto = grn.id in auto_grn_ids or any(
            not p.is_void and (
                p.grn_id == grn.id and (
                    (getattr(p, "payment_kind", "") or "").upper() == "LEGACY_GRN_AUTO"
                    or (getattr(p, "source_type", "") or "").upper() == "GRN"
                )
                or (
                    (p.supplier_id == grn.supplier_id)
                    and (
                        ((p.source_type or "").strip().lower() == "grn" and p.source_id == grn.id)
                        or (p.note or "").strip().lower().startswith(
                            f"auto-payment for grn #{bill_lower}"
                        )
                    )
                )
            )
            for p in supplier_payments.values()
        )
        unrepresented_legacy = (
            is_legacy_costing and not has_auto and _money(grn.paid_amount) > 0
        )
        legacy_paid = _money(grn.paid_amount) if unrepresented_legacy else 0.0
        unexpected_landed_paid = (
            not is_legacy_costing and not has_auto and _money(grn.paid_amount) > 0
        )
        is_void = bool(grn.is_void or grn.is_cancelled)
        rows.append(
            RegisterRow(
                key=f"grn:{grn.id}",
                entry_type="GRN",
                entry_label="Goods Receipt Note",
                record_id=f"GRN #{grn.id}",
                date=grn.date_posted,
                reference=bill,
                party_name=grn.supplier or (grn.supplier_rel.name if grn.supplier_rel else "") or "",
                party_kind="Supplier",
                party_id=grn.supplier_id,
                account_id=grn.payment_account_id,
                account_name=account_names.get(grn.payment_account_id, ""),
                direction="",
                amount=doc_amount,
                money_in=0.0,
                money_out=0.0,
                role=ROLE_SOURCE,
                status=(STATUS_VOID if is_void else STATUS_INFO),
                canonical=False,
                linked_source_type="GRN",
                linked_source_id=grn.id,
                linked_source_label=f"GRN #{grn.id}",
                source_url=_safe_url("view_bill", bill_no=bill, src="grn", src_id=grn.id),
                account_url=(
                    _safe_url("accounts.account_ledger", account_id=grn.payment_account_id)
                    if grn.payment_account_id else ""
                ),
                payment_method=grn.payment_type or "",
                description=(
                    f"GRN from {grn.supplier or (grn.supplier_rel.name if grn.supplier_rel else 'Supplier')} "
                    f"— obligations {original_obligation:.2f}, paid {paid_obligation:.2f}, "
                    f"remaining {remaining_obligation:.2f}"
                ),
                note=grn.note or "",
                created_by=grn.created_by or "",
                is_void=is_void,
                flags=[
                    x for x in (
                        "cancelled" if grn.is_cancelled else "",
                        "legacy_paid" if legacy_paid else "",
                        f"costing_{(getattr(grn, 'costing_mode', 'LEGACY') or 'LEGACY').lower()}",
                        f"obligations_paid:{paid_obligation:.2f}",
                        f"obligations_remaining:{remaining_obligation:.2f}",
                    ) if x
                ],
                exception=(
                    "Legacy GRN paid amount has no SupplierPayment/account posting"
                    if legacy_paid and not is_void else ""
                ),
            )
        )
        if legacy_paid and not is_void:
            # The GRN itself is not an account document.  The legacy
            # paid_amount is still counted by existing dashboards/KPIs when no
            # marked SupplierPayment exists, so expose it explicitly as an
            # unposted legacy money-out row rather than hiding it.
            rows.append(
                RegisterRow(
                    key=f"grn-legacy-paid:{grn.id}",
                    entry_type="GRN Legacy Payment",
                    entry_label="Legacy GRN Paid Amount",
                    record_id=f"GRN #{grn.id} paid_amount",
                    date=grn.date_posted,
                    reference=bill,
                    party_name=grn.supplier or (grn.supplier_rel.name if grn.supplier_rel else "") or "",
                    party_kind="Supplier",
                    party_id=grn.supplier_id,
                    account_id=grn.payment_account_id,
                    account_name=account_names.get(grn.payment_account_id, ""),
                    direction="out",
                    amount=legacy_paid,
                    money_in=0.0,
                    money_out=legacy_paid,
                    role=ROLE_EXCEPTION,
                    status=STATUS_UNPOSTED,
                    canonical=True,
                    linked_source_type="GRN",
                    linked_source_id=grn.id,
                    linked_source_label=f"GRN #{grn.id}",
                    source_url=_safe_url("view_bill", bill_no=bill, src="grn", src_id=grn.id),
                    payment_method=grn.payment_type or "",
                    description="Legacy GRN paid_amount counted without a SupplierPayment",
                    note=grn.note or "",
                    created_by=grn.created_by or "",
                    flags=["legacy_grn_paid", "missing_account_posting"],
                    exception="No SupplierPayment and no AccountTransaction exists for this paid amount",
                )
            )
        if unexpected_landed_paid and not is_void:
            rows.append(
                RegisterRow(
                    key=f"grn-unexpected-paid:{grn.id}",
                    entry_type="GRN Unexpected Payment",
                    entry_label="Unexpected LANDED GRN paid_amount",
                    record_id=f"GRN #{grn.id} paid_amount",
                    date=grn.date_posted,
                    reference=bill,
                    party_name=grn.supplier or (grn.supplier_rel.name if grn.supplier_rel else "") or "",
                    party_kind="Supplier",
                    party_id=grn.supplier_id,
                    account_id=grn.payment_account_id,
                    account_name=_account_name_for(grn.payment_account_id, account_names),
                    amount=_money(grn.paid_amount),
                    role=ROLE_EXCEPTION,
                    status=STATUS_ORPHAN,
                    canonical=False,
                    linked_source_type="GRN",
                    linked_source_id=grn.id,
                    linked_source_label=f"GRN #{grn.id}",
                    source_url=_safe_url("view_bill", bill_no=bill, src="grn", src_id=grn.id),
                    description="LANDED GRNs must not carry a paid_amount; supplier ledger ignores this value",
                    note=grn.note or "",
                    created_by=grn.created_by or "",
                    flags=["landed_grn", "unexpected_paid_amount"],
                    exception="LANDED GRN paid_amount is not a valid payment and has no account effect",
                )
            )
        for charge in grn.charges:
            if charge.is_void:
                continue
            charge_payments = [
                p for p in supplier_payments.values()
                if not p.is_void and p.grn_charge_id == charge.id
            ]
            paid = _money(sum(_money(p.amount) for p in charge_payments))
            amount = _money(charge.amount)
            rows.append(
                RegisterRow(
                    key=f"grn_charge:{charge.id}",
                    entry_type="GRNCharge",
                    entry_label="GRN Charge",
                    record_id=f"GRN Charge #{charge.id}",
                    date=charge.created_at or grn.date_posted,
                    reference=bill,
                    party_name=charge.recipient_name or charge.label or "",
                    party_kind=(charge.recipient_type or "Recipient").title(),
                    party_id=charge.recipient_party_id,
                    amount=amount,
                    direction="",
                    role=ROLE_SOURCE,
                    status=(STATUS_POSTED if paid >= amount and amount > 0 else (STATUS_PARTIAL if paid > 0 else STATUS_INFO)),
                    canonical=False,
                    linked_source_type="GRN",
                    linked_source_id=grn.id,
                    linked_source_label=f"GRN #{grn.id}",
                    source_url=_safe_url("view_bill", bill_no=bill, src="grn", src_id=grn.id),
                    description=f"{charge.label or charge.charge_type or 'Charge'} — {charge.recipient_name or ''}".strip(" —"),
                    note=charge.note or "",
                    created_by=charge.created_by or "",
                    flags=[
                        x for x in (
                            "in_supplier_bill" if charge.include_in_supplier else "own_recipient",
                            "capitalized" if (charge.cost_treatment or "").upper() == "INVENTORY" else "expense",
                        ) if x
                    ],
                )
            )

    # ------------------------------------------------------------------
    # Direct sales
    # ------------------------------------------------------------------
    for sale in direct_sales.values():
        own_tx = [tx for tx in linked_txs(("directsale", sale.id)) if not tx.is_void]
        amount = _money(sale.amount)
        paid = _money(sale.paid_amount)
        discount = _money(sale.discount)
        due = _money(max(0.0, amount - discount - paid))
        expected_account = paid > 0
        if sale.is_void:
            status = STATUS_VOID
        elif own_tx:
            status = STATUS_POSTED
        elif expected_account:
            status = STATUS_UNPOSTED
        else:
            status = STATUS_INFO
        flags: list[str] = []
        if due > 0:
            flags.append("receivable")
        if sale.invoice_id:
            flags.append("invoiced")
        if expected_account and not own_tx and not sale.is_void:
            flags.append("missing_account_posting")
        if own_tx and any(abs(_tx_amount(tx) - paid) > 0.009 for tx in own_tx):
            flags.append("amount_mismatch")
            if status == STATUS_POSTED:
                status = STATUS_MISMATCH
        if len(own_tx) > 1:
            flags.append("duplicate_account_posting")
        client = clients_by_name.get((sale.client_name or "").strip().lower())
        rows.append(
            RegisterRow(
                key=f"direct_sale:{sale.id}",
                entry_type="DirectSale",
                entry_label="Direct Sale",
                record_id=f"Direct Sale #{sale.id}",
                date=sale.date_posted,
                reference=_bill_ref(sale.manual_bill_no, sale.auto_bill_no, f"DS-{sale.id}"),
                party_name=sale.client_name or "",
                party_kind="Client",
                party_id=(client.id if client else None),
                account_id=sale.payment_account_id,
                account_name=account_names.get(sale.payment_account_id, ""),
                direction=("in" if paid > 0 and not sale.is_void else ""),
                amount=amount,
                money_in=(paid if not sale.is_void else 0.0),
                money_out=0.0,
                role=ROLE_SOURCE,
                status=status,
                canonical=True,
                linked_tx_id=(own_tx[0].id if own_tx else None),
                linked_source_type="DirectSale",
                linked_source_id=sale.id,
                linked_source_label=f"Direct Sale #{sale.id}",
                source_url=_safe_url("view_bill_detail", type="DirectSale", id=sale.id),
                account_url=(
                    _safe_url("accounts.account_ledger", account_id=sale.payment_account_id)
                    if sale.payment_account_id else ""
                ),
                payment_method=sale.payment_method or "",
                description=f"Sale to {sale.client_name or 'Client'} ({sale.category or ''})".strip(),
                note=sale.note or "",
                created_by="",
                is_void=bool(sale.is_void),
                flags=flags,
                exception=(
                    "Sale counter receipt has no cash/bank account"
                    if "missing_account_posting" in flags and not sale.payment_account_id and not sale.is_void
                    else (
                        "Sale counter receipt has no account posting"
                        if "missing_account_posting" in flags and not sale.is_void else ""
                    )
                ),
            )
        )

    # ------------------------------------------------------------------
    # Bookings
    # ------------------------------------------------------------------
    for booking in bookings.values():
        own_tx = [tx for tx in linked_txs(("booking", booking.id)) if not tx.is_void]
        amount = _money(booking.amount)
        paid = _money(booking.paid_amount)
        discount = _money(booking.discount)
        due = _money(max(0.0, amount - discount - paid))
        expected_account = paid > 0
        if booking.is_void:
            status = STATUS_VOID
        elif own_tx:
            status = STATUS_POSTED
        elif expected_account:
            status = STATUS_UNPOSTED
        else:
            status = STATUS_INFO
        flags: list[str] = []
        if due > 0:
            flags.append("receivable")
        if expected_account and not own_tx and not booking.is_void:
            flags.append("missing_account_posting")
        if own_tx and any(abs(_tx_amount(tx) - paid) > 0.009 for tx in own_tx):
            flags.append("amount_mismatch")
            if status == STATUS_POSTED:
                status = STATUS_MISMATCH
        if len(own_tx) > 1:
            flags.append("duplicate_account_posting")
        client = clients_by_name.get((booking.client_name or "").strip().lower())
        rows.append(
            RegisterRow(
                key=f"booking:{booking.id}",
                entry_type="Booking",
                entry_label="Booking",
                record_id=f"Booking #{booking.id}",
                date=booking.date_posted,
                reference=_bill_ref(booking.manual_bill_no, booking.auto_bill_no, f"BK-{booking.id}"),
                party_name=booking.client_name or "",
                party_kind="Client",
                party_id=(client.id if client else None),
                account_id=booking.receive_in_account_id,
                account_name=account_names.get(booking.receive_in_account_id, ""),
                direction=("in" if paid > 0 and not booking.is_void else ""),
                amount=amount,
                money_in=(paid if not booking.is_void else 0.0),
                money_out=0.0,
                role=ROLE_SOURCE,
                status=status,
                canonical=True,
                linked_tx_id=(own_tx[0].id if own_tx else None),
                linked_source_type="Booking",
                linked_source_id=booking.id,
                linked_source_label=f"Booking #{booking.id}",
                source_url=_safe_url("view_bill_detail", type="Booking", id=booking.id),
                account_url=(
                    _safe_url("accounts.account_ledger", account_id=booking.receive_in_account_id)
                    if booking.receive_in_account_id else ""
                ),
                payment_method="",
                description=f"Booking for {booking.client_name or 'Client'}",
                note=booking.note or "",
                is_void=bool(booking.is_void),
                flags=flags,
                exception=(
                    "Booking advance has no account posting"
                    if "missing_account_posting" in flags and not booking.is_void else ""
                ),
            )
        )

    # ------------------------------------------------------------------
    # Material returns (credit documents) and their linked payments
    # ------------------------------------------------------------------
    for ret in material_returns.values():
        linked_payment = payments.get(ret.payment_id) if ret.payment_id else None
        expected = bool(ret.amount) and not ret.is_void
        if ret.is_void:
            status = STATUS_VOID
        elif linked_payment and not linked_payment.is_void:
            status = STATUS_POSTED
        elif expected:
            status = STATUS_UNPOSTED
        else:
            status = STATUS_INFO
        client = clients_by_name.get((ret.client_name or "").strip().lower())
        rows.append(
            RegisterRow(
                key=f"material_return:{ret.id}",
                entry_type="MaterialReturn",
                entry_label="Material Return",
                record_id=f"Material Return #{ret.id}",
                date=ret.date_posted,
                reference=_bill_ref(ret.manual_bill_no, ret.auto_bill_no, f"RTN-{ret.id}"),
                party_name=ret.client_name or "",
                party_kind="Client",
                party_id=(client.id if client else None),
                amount=_money(ret.amount),
                direction="none",
                role=ROLE_SOURCE,
                status=status,
                canonical=False,
                linked_tx_id=None,
                linked_source_type="Payment" if linked_payment else "",
                linked_source_id=(linked_payment.id if linked_payment else None),
                linked_source_label=(f"Payment #{linked_payment.id}" if linked_payment else ""),
                source_url=_safe_url("view_bill_detail", type="MaterialReturn", id=ret.id),
                description=f"Return credit for {ret.client_name or 'Client'}",
                note=ret.note or "",
                is_void=bool(ret.is_void),
                flags=["non_cash", "return_" + (ret.return_type or "normal")],
                exception=("Return has no linked client credit payment" if expected and not linked_payment else ""),
            )
        )

    # ------------------------------------------------------------------
    # Account transactions — the authoritative cash/bank ledger
    # ------------------------------------------------------------------
    for tx in all_tx:
        source_type, source_id, source_suffix = _source_identity(tx.source_type, tx.source_id, tx.note)
        source_key = (source_type or "").strip().lower()
        is_void = bool(tx.is_void)
        direction, money_in, money_out = _account_direction(tx, _tx_amount(tx), accounts)
        source_label, source_url = _source_link(source_type, source_id)
        flags: list[str] = []
        status = STATUS_VOID if is_void else STATUS_POSTED
        note_text = tx.note or ""
        recon_account_marker = RECON_RE.search(note_text)
        if recon_account_marker and not source_type:
            # Auto reconciliation from utils/reconciliation.py has no
            # source_type/source_id by design; its marker is the account id.
            source_type = "Account"
            source_id = int(recon_account_marker.group(1))
            source_key = "account"
            source_label, source_url = _source_link(source_type, source_id)
        if "[RECON:DAY:" in note_text or "[RECON:RESOLVE:" in note_text:
            if "counter_posting" not in flags:
                flags.append("counter_posting")
            if not source_type:
                source_type = "CashDayDifference"
                source_key = "cashdaydifference"
        if not source_type:
            flags.append("no_source_link")
        if source_key == "cashdaydifference" and not source_id:
            source_label, source_url = "Daily reconciliation", _safe_url("daily_reconciliation")
        if source_type and source_id:
            model_info = TX_SOURCE_MODELS.get(source_key)
            if model_info:
                model_name, _ = model_info
                exists = False
                if model_name == "Payment":
                    exists = source_id in payments
                elif model_name == "SupplierPayment":
                    exists = source_id in supplier_payments
                elif model_name == "GRN":
                    exists = source_id in grns
                elif model_name == "DirectSale":
                    exists = source_id in direct_sales
                elif model_name == "Booking":
                    exists = source_id in bookings
                elif model_name == "MaterialReturn":
                    exists = source_id in material_returns
                elif model_name == "DeliveryPersonPayment":
                    exists = source_id in driver_payments
                elif model_name == "CashFlowEntry":
                    exists = source_id in cash_flow_entries
                elif model_name == "LoanMovement":
                    exists = source_id in loan_movements
                elif model_name == "AccountReconciliation":
                    exists = source_id in reconciliations
                elif model_name == "CashDayDifference":
                    exists = source_id in day_differences
                elif model_name == "Account":
                    exists = source_id in accounts
                else:
                    exists = True
                if not exists and not is_void:
                    flags.append("orphan_source")
                    status = STATUS_ORPHAN
        if tx.reconciliation_id:
            flags.append("reconciliation")
        if source_key == "cashdaydifference" and "counter_posting" not in flags:
            flags.append("counter_posting")
        if source_key == "loanprincipal":
            flags.append("loan_principal")
        if direction == "none":
            flags.append("non_cash")
        if source_suffix:
            flags.append(f"event_{source_suffix.lower()}")

        from_money = _is_money_account(accounts.get(tx.from_account_id))
        to_money = _is_money_account(accounts.get(tx.to_account_id))
        if from_money and to_money:
            # Internal cash/bank transfer: show the whole route.
            row_account_id, row_account_to_id = tx.from_account_id, tx.to_account_id
        elif to_money:
            # External money in, or a ledger-only account moving money in.
            row_account_id, row_account_to_id = tx.to_account_id, tx.from_account_id
        elif from_money:
            # Money out to an external party / ledger-only account.
            row_account_id, row_account_to_id = tx.from_account_id, tx.to_account_id
        else:
            row_account_id, row_account_to_id = (
                (tx.from_account_id or tx.to_account_id),
                (tx.to_account_id if tx.from_account_id and tx.to_account_id else None),
            )
        row = RegisterRow(
            key=f"account_tx:{tx.id}",
            entry_type="AccountTransaction",
            entry_label=(tx.transaction_type or "Account Entry"),
            record_id=f"Account Transaction #{tx.id}",
            date=tx.date_posted,
            reference=(source_label or f"TX-{tx.id}"),
            party_name=tx.party_name or "",
            party_kind=(tx.party_type or "").replace("_", " ").title(),
            party_id=tx.party_id,
            account_id=row_account_id,
            account_name=account_names.get(row_account_id, ""),
            account_to_id=(row_account_to_id),
            account_to_name=(account_names.get(row_account_to_id, "") if row_account_to_id else ""),
            direction=direction,
            amount=_tx_amount(tx),
            money_in=(0.0 if is_void else money_in),
            money_out=(0.0 if is_void else money_out),
            role=ROLE_ACCOUNT,
            status=status,
            canonical=True,
            linked_tx_id=tx.id,
            linked_source_type=source_type,
            linked_source_id=source_id,
            linked_source_label=source_label,
            linked_source_url=source_url,
            source_url=source_url,
            account_url=(
                _safe_url("accounts.account_ledger", account_id=row_account_id)
                if row_account_id else ""
            ),
            payment_method="",
            description=tx.description or "",
            note=tx.note or "",
            created_by=tx.created_by or "",
            is_void=is_void,
            flags=flags,
            exception=(
                "Account posting has no source document"
                if "no_source_link" in flags and not is_void else
                ("Linked source document is missing" if "orphan_source" in flags and not is_void else "")
            ),
        )
        rows.append(row)

    # ------------------------------------------------------------------
    # Cash-flow entries — metadata/projection for manual AccountTransactions
    # ------------------------------------------------------------------
    for entry in cash_flow_entries.values():
        tx = None
        if entry.account_tx_id:
            tx = next((t for t in all_tx if t.id == entry.account_tx_id), None)
        if tx is None:
            tx = next(
                (t for t in all_tx if t.source_type == "CashFlowEntry" and t.source_id == entry.id),
                None,
            )
        is_void = bool(entry.is_void)
        rows.append(
            RegisterRow(
                key=f"cash_flow_entry:{entry.id}",
                entry_type="CashFlowEntry",
                entry_label="Cash Flow Entry",
                record_id=f"Cash Flow Entry #{entry.id}",
                date=entry.date_posted,
                reference=entry.reference or f"CF-{entry.id}",
                party_name=entry.party_name or "",
                party_kind=(entry.party_type or "").title(),
                party_id=entry.party_id,
                account_id=entry.account_id,
                account_name=account_names.get(entry.account_id, ""),
                account_to_id=entry.destination_account_id,
                account_to_name=account_names.get(entry.destination_account_id, ""),
                direction=("transfer" if entry.direction == "transfer" else ("in" if entry.direction == "in" else "out")),
                amount=_money(entry.amount),
                money_in=0.0,
                money_out=0.0,
                role=ROLE_PROJECTION,
                status=(STATUS_VOID if is_void else (STATUS_POSTED if tx else STATUS_UNPOSTED)),
                canonical=False,
                linked_tx_id=(tx.id if tx else None),
                linked_source_type=("CashFlowEntry" if tx else ""),
                linked_source_id=entry.id,
                linked_source_label=f"Cash Flow Entry #{entry.id}",
                source_url=_safe_url("cash_flow"),
                account_url=(_safe_url("accounts.account_ledger", account_id=entry.account_id) if entry.account_id else ""),
                description=entry.description or "",
                note=entry.note or "",
                created_by=entry.created_by or "",
                is_void=is_void,
                flags=["projection", "manual_cash_flow"],
                exception=("Cash-flow metadata has no account transaction" if not tx and not is_void else ""),
            )
        )

    # ------------------------------------------------------------------
    # Drawer entries — an independent projection, not canonical account money
    # ------------------------------------------------------------------
    for entry in FbmCashDrawerEntry.query.all():
        is_void = bool(entry.is_void)
        rows.append(
            RegisterRow(
                key=f"drawer_entry:{entry.id}",
                entry_type="FbmCashDrawerEntry",
                entry_label="Cash Drawer Entry",
                record_id=f"Drawer Entry #{entry.id}",
                date=entry.date_posted,
                reference=f"DRAWER-{entry.id}",
                party_name="",
                account_name="Cash Drawer",
                direction=("in" if (entry.entry_type or "").lower() == "in" else "out"),
                amount=_money(entry.amount),
                money_in=0.0,
                money_out=0.0,
                role=ROLE_PROJECTION,
                status=(STATUS_VOID if is_void else STATUS_INFO),
                canonical=False,
                source_url=_safe_url("daily_reconciliation"),
                description=(
                    f"{entry.category or 'Cash drawer'} — independent drawer record "
                    "(not an AccountTransaction)"
                ),
                note=entry.note or "",
                created_by=entry.created_by or "",
                is_void=is_void,
                flags=["drawer_projection", "not_account_linked"],
                exception="",
            )
        )

    # ------------------------------------------------------------------
    # Pending bills / receivables
    # ------------------------------------------------------------------
    for bill in PendingBill.query.all():
        is_void = bool(bill.is_void)
        amount = _money(bill.amount)
        source_label = ""
        source_url = ""
        if bill.source_table == "direct_sale" and bill.source_id:
            source_label = f"Direct Sale #{bill.source_id}"
            source_url = _safe_url("view_bill_detail", type="DirectSale", id=bill.source_id)
        elif bill.source_table == "booking" and bill.source_id:
            source_label = f"Booking #{bill.source_id}"
            source_url = _safe_url("view_bill_detail", type="Booking", id=bill.source_id)
        rows.append(
            RegisterRow(
                key=f"pending_bill:{bill.id}",
                entry_type="PendingBill",
                entry_label=("Receivable (Paid)" if bill.is_paid else "Receivable"),
                record_id=f"Pending Bill #{bill.id}",
                date=_as_dt(bill.created_at),
                reference=bill.bill_no or f"PB-{bill.id}",
                party_name=bill.client_name or "",
                party_kind="Client",
                party_id=None,
                amount=amount,
                direction="",
                role=ROLE_PROJECTION,
                status=(STATUS_VOID if is_void else (STATUS_POSTED if bill.is_paid else STATUS_INFO)),
                canonical=False,
                linked_source_type=(bill.source_table or ""),
                linked_source_id=bill.source_id,
                linked_source_label=source_label,
                linked_source_url=source_url,
                source_url=source_url or _safe_url("pending_bills"),
                description=bill.reason or "Pending bill",
                note=bill.note or "",
                created_by=bill.created_by or "",
                is_void=is_void,
                flags=[x for x in ("paid" if bill.is_paid else "outstanding", "manual" if bill.is_manual else "derived") if x],
            )
        )

    # ------------------------------------------------------------------
    # Delivery rent / driver allocations / driver payments
    # ------------------------------------------------------------------
    for rent in DeliveryRent.query.all():
        sale = direct_sales.get(rent.sale_id) if rent.sale_id else None
        rows.append(
            RegisterRow(
                key=f"delivery_rent:{rent.id}",
                entry_type="DeliveryRent",
                entry_label="Delivery Rent",
                record_id=f"Delivery Rent #{rent.id}",
                date=rent.date_posted,
                reference=rent.bill_no or (sale.auto_bill_no if sale else f"DR-{rent.id}"),
                party_name=rent.delivery_person_name or "",
                party_kind="Driver",
                amount=_money(rent.amount),
                role=ROLE_SOURCE,
                status=(STATUS_VOID if rent.is_void else STATUS_INFO),
                canonical=False,
                linked_source_type=("DirectSale" if sale else ""),
                linked_source_id=(sale.id if sale else None),
                linked_source_label=(f"Direct Sale #{sale.id}" if sale else ""),
                source_url=(_safe_url("view_bill_detail", type="DirectSale", id=sale.id) if sale else _safe_url("delivery_rents_page")),
                description=f"Rent payable to {rent.delivery_person_name or 'driver'}",
                note=rent.note or "",
                created_by=rent.created_by or "",
                is_void=bool(rent.is_void),
                flags=["driver_payable"],
            )
        )

    for alloc in SaleDeliveryPerson.query.all():
        sale = direct_sales.get(alloc.sale_id)
        person = db.session.get(DeliveryPerson, alloc.delivery_person_id)
        rows.append(
            RegisterRow(
                key=f"sale_delivery_person:{alloc.id}",
                entry_type="SaleDeliveryPerson",
                entry_label="Driver Rent Allocation",
                record_id=f"Driver Allocation #{alloc.id}",
                date=alloc.created_at or (sale.date_posted if sale else None),
                reference=(sale.auto_bill_no if sale else f"SDP-{alloc.id}"),
                party_name=(person.name if person else ""),
                party_kind="Driver",
                party_id=alloc.delivery_person_id,
                amount=_money(alloc.rent_amount),
                role=ROLE_SOURCE,
                status=(STATUS_VOID if alloc.is_void or (sale and sale.is_void) else STATUS_INFO),
                canonical=False,
                linked_source_type="DirectSale",
                linked_source_id=alloc.sale_id,
                linked_source_label=f"Direct Sale #{alloc.sale_id}",
                source_url=(_safe_url("view_bill_detail", type="DirectSale", id=alloc.sale_id) if sale else ""),
                description=f"Driver rent allocated to {person.name if person else 'driver'}",
                is_void=bool(alloc.is_void),
                flags=["driver_payable"],
            )
        )

    for payment in driver_payments.values():
        own_tx = [tx for tx in linked_txs(("deliverypersonpayment", payment.id)) if not tx.is_void]
        paid = _money(payment.amount_paid)
        waive = _money(payment.waive_off_amount)
        person = db.session.get(DeliveryPerson, payment.delivery_person_id)
        if payment.is_void:
            status = STATUS_VOID
        elif own_tx:
            status = STATUS_POSTED
        elif paid > 0:
            status = STATUS_UNPOSTED
        else:
            status = STATUS_INFO
        rows.append(
            RegisterRow(
                key=f"driver_payment:{payment.id}",
                entry_type="DeliveryPersonPayment",
                entry_label="Driver Payment",
                record_id=f"Driver Payment #{payment.id}",
                date=payment.date_posted,
                reference=payment.reference or f"DPP-{payment.id}",
                party_name=(person.name if person else ""),
                party_kind="Driver",
                party_id=payment.delivery_person_id,
                account_id=payment.payment_account_id,
                account_name=account_names.get(payment.payment_account_id, ""),
                direction=("out" if paid > 0 and not payment.is_void else ""),
                amount=_money(paid + waive),
                money_in=0.0,
                money_out=(paid if not payment.is_void else 0.0),
                role=ROLE_PARTY,
                status=status,
                canonical=True,
                linked_tx_id=(own_tx[0].id if own_tx else None),
                linked_source_type="DeliveryPersonPayment",
                linked_source_id=payment.id,
                linked_source_label=f"Driver Payment #{payment.id}",
                source_url=_safe_url("delivery_person_ledger", id=payment.delivery_person_id),
                account_url=(
                    _safe_url("accounts.account_ledger", account_id=payment.payment_account_id)
                    if payment.payment_account_id else ""
                ),
                payment_method=payment.method or "",
                description=f"Driver payment to {person.name if person else 'driver'}",
                note=payment.note or "",
                created_by=payment.created_by or "",
                is_void=bool(payment.is_void),
                flags=[x for x in ("waive_off" if waive > 0 else "", "rent_allocated" if payment.allocation_id else "unallocated") if x],
                exception=("Driver payment has no account posting" if paid > 0 and not own_tx and not payment.is_void else ""),
            )
        )

    # ------------------------------------------------------------------
    # Loan movements
    # ------------------------------------------------------------------
    for movement in loan_movements.values():
        tx = None
        if movement.account_tx_id:
            tx = next((t for t in all_tx if t.id == movement.account_tx_id), None)
        if tx is None:
            candidates = linked_txs(("loanprincipal", movement.id))
            tx = candidates[0] if candidates else None
        amount = _money(movement.amount_minor) / 100.0
        received = (movement.movement_type or "").lower() == "received"
        rows.append(
            RegisterRow(
                key=f"loan_movement:{movement.id}",
                entry_type="LoanMovement",
                entry_label=("Loan Received" if received else "Loan Repaid"),
                record_id=f"Loan Movement #{movement.id}",
                date=movement.date_posted,
                reference=movement.reference or f"LOAN-{movement.id}",
                party_name=(movement.loan_party.name if movement.loan_party else ""),
                party_kind="Loan Party",
                party_id=movement.loan_party_id,
                account_id=movement.cash_account_id,
                account_name=account_names.get(movement.cash_account_id, ""),
                direction=("in" if received else "out"),
                amount=amount,
                money_in=0.0,
                money_out=0.0,
                role=ROLE_SOURCE,
                status=(STATUS_POSTED if tx else STATUS_UNPOSTED),
                canonical=False,
                linked_tx_id=(tx.id if tx else None),
                linked_source_type="LoanPrincipal",
                linked_source_id=movement.id,
                linked_source_label=f"Loan Movement #{movement.id}",
                source_url=_safe_url("accounts.loan_register"),
                account_url=_safe_url("accounts.account_ledger", account_id=movement.cash_account_id),
                description=f"Loan principal {movement.movement_type} — {movement.loan_party.name if movement.loan_party else ''}",
                note=movement.note or "",
                created_by=movement.created_by or "",
                flags=["loan_principal"],
                exception=("" if tx else "Loan movement has no linked account transaction"),
            )
        )

    # ------------------------------------------------------------------
    # Account reconciliations and cash-day differences
    # ------------------------------------------------------------------
    for rec in reconciliations.values():
        tx = None
        if rec.adjustment_transaction_id:
            tx = next((t for t in all_tx if t.id == rec.adjustment_transaction_id), None)
        rows.append(
            RegisterRow(
                key=f"account_reconciliation:{rec.id}",
                entry_type="AccountReconciliation",
                entry_label="Account Reconciliation",
                record_id=f"Reconciliation #{rec.id}",
                date=_as_dt(rec.reconciliation_date) or rec.created_at,
                reference=f"RECON-{rec.id}",
                party_name="",
                account_id=rec.account_id,
                account_name=account_names.get(rec.account_id, ""),
                direction=("in" if _money(rec.difference) > 0 else ("out" if _money(rec.difference) < 0 else "none")),
                amount=abs(_money(rec.difference)),
                role=ROLE_SOURCE,
                status=STATUS_POSTED,
                canonical=False,
                linked_tx_id=(tx.id if tx else None),
                linked_source_type="AccountReconciliation",
                linked_source_id=rec.id,
                linked_source_label=f"Reconciliation #{rec.id}",
                source_url=_safe_url("accounts.reconciliations"),
                account_url=_safe_url("accounts.account_ledger", account_id=rec.account_id),
                description=f"Reconciliation {rec.difference_type} for {account_names.get(rec.account_id, '')}",
                note=rec.note or "",
                created_by=rec.created_by or "",
                flags=["reconciliation", rec.difference_type or ""],
            )
        )

    for diff in day_differences.values():
        tx_ids = [x for x in (diff.posted_out_tx_id, diff.posted_in_tx_id, diff.resolution_out_tx_id, diff.resolution_in_tx_id) if x]
        tx = next((t for t in all_tx if t.id in tx_ids), None)
        rows.append(
            RegisterRow(
                key=f"cash_day_difference:{diff.id}",
                entry_type="CashDayDifference",
                entry_label="Cash Day Difference",
                record_id=f"Day Difference #{diff.id}",
                date=diff.recorded_at,
                reference=f"DAY-{diff.position_date.isoformat() if diff.position_date else ''}",
                party_name=diff.account_name or "",
                account_id=diff.account_id,
                account_name=account_names.get(diff.account_id, diff.account_name or ""),
                direction=("out" if (diff.kind or "").lower() == "less" else "in"),
                amount=abs(_money(diff.difference)),
                role=ROLE_SOURCE,
                status=(STATUS_VOID if diff.posted_status == "reversed" else (STATUS_POSTED if diff.posted_status in ("posted", "resolved") else STATUS_INFO)),
                canonical=False,
                linked_tx_id=(tx.id if tx else None),
                linked_source_type="CashDayDifference",
                linked_source_id=diff.id,
                linked_source_label=f"Cash Day Difference #{diff.id}",
                source_url=_safe_url("daily_reconciliation"),
                account_url=_safe_url("accounts.account_ledger", account_id=diff.account_id),
                description=f"{diff.kind.title()} count on {diff.position_date} — {diff.status}/{diff.posted_status}",
                note=diff.resolution_note or "",
                created_by=diff.recorded_by or "",
                flags=["counter_posting", diff.posted_status or ""],
            )
        )

    # ------------------------------------------------------------------
    # Stock adjustments / cement conversions (value-only entries)
    # ------------------------------------------------------------------
    for adj in StockAdjustment.query.all():
        is_void = bool(adj.is_void)
        rows.append(
            RegisterRow(
                key=f"stock_adjustment:{adj.id}",
                entry_type="StockAdjustment",
                entry_label=("Stock Loss" if (adj.direction or "").upper() == "LOSS" else "Stock Gain"),
                record_id=f"Stock Adjustment #{adj.id}",
                date=adj.date_posted or _as_dt(adj.adjustment_date),
                reference=adj.reference or f"SA-{adj.id}",
                party_name=adj.material or "",
                party_kind="Material",
                amount=abs(_money(adj.total_value)),
                direction=("out" if (adj.direction or "").upper() == "LOSS" else "in"),
                role=ROLE_SOURCE,
                status=(STATUS_VOID if is_void else STATUS_INFO),
                canonical=False,
                linked_source_type="Entry",
                linked_source_id=adj.entry_id,
                linked_source_label=(f"Entry #{adj.entry_id}" if adj.entry_id else ""),
                source_url=_safe_url("inventory.lost_ledger"),
                description=f"{adj.reason} — {adj.material} ({adj.qty})",
                note=adj.note or "",
                created_by=adj.created_by or "",
                is_void=is_void,
                flags=["stock_value", "non_cash"],
            )
        )

    for conv in CementConversion.query.all():
        rows.append(
            RegisterRow(
                key=f"cement_conversion:{conv.id}",
                entry_type="CementConversion",
                entry_label="Cement Conversion",
                record_id=f"Cement Conversion #{conv.id}",
                date=conv.date_posted or _as_dt(conv.conversion_date),
                reference=conv.reference or f"CC-{conv.id}",
                party_name=f"{conv.source_material} → {conv.dest_material}",
                party_kind="Material",
                amount=abs(_money(conv.total_transferred_cost)),
                direction="none",
                role=ROLE_SOURCE,
                status=(STATUS_VOID if (conv.status or "").upper() == "REVERSED" else STATUS_INFO),
                canonical=False,
                linked_source_type="CementConversion",
                linked_source_id=conv.id,
                linked_source_label=f"Cement Conversion #{conv.id}",
                source_url=_safe_url("inventory.cement_conversion_detail", conversion_id=conv.id),
                description=f"{conv.bags_converted} bags → {conv.kg_produced} KG",
                note=conv.note or "",
                created_by=conv.created_by or "",
                is_void=((conv.status or "").upper() == "REVERSED"),
                flags=["stock_value", "non_cash"],
            )
        )

    # ------------------------------------------------------------------
    # Payment promises (standalone, explicitly no accounting links)
    # ------------------------------------------------------------------
    for promise in PaymentPromise.query.all():
        rows.append(
            RegisterRow(
                key=f"payment_promise:{promise.id}",
                entry_type="PaymentPromise",
                entry_label="Payment Promise",
                record_id=f"Promise #{promise.id}",
                date=promise.due_at,
                reference=f"PROMISE-{promise.id}",
                party_name=promise.party_name or "",
                party_kind=(promise.party_type or "").title(),
                amount=_money(promise.amount),
                direction=("in" if (promise.party_type or "").lower() == "client" else "out"),
                role=ROLE_EXCEPTION,
                status=(STATUS_POSTED if (promise.status or "").upper() == "COMPLETED" else STATUS_INFO),
                canonical=False,
                source_url=_safe_url("payment_promises.board"),
                description=f"Promise {promise.status.lower() if promise.status else ''}",
                note=promise.note or "",
                created_by=promise.created_by or "",
                flags=["standalone", "no_accounting_link"],
                exception="Standalone promise; no accounting or party-ledger link",
            )
        )

    # ------------------------------------------------------------------
    # FBM rentals — standalone rental schema.  No posting integration was
    # found, so paid_amount/payment_account_id is exposed as an exception, not
    # presented as cash that reached the account ledger.
    # ------------------------------------------------------------------
    for rental in FBMRental.query.all():
        paid = _money(rental.paid_amount)
        total = _money(rental.total_amount)
        discount = _money(rental.discount_amount)
        due = _money(max(0.0, total - paid - discount))
        is_void = (rental.status or "").strip().lower() in ("void", "cancelled", "canceled")
        client_name = rental.client.full_name if rental.client else ""
        item_name = rental.item.name if rental.item else ""
        rows.append(
            RegisterRow(
                key=f"fbm_rental:{rental.id}",
                entry_type="FBMRental",
                entry_label="FBM Rental",
                record_id=f"Rental #{rental.id}",
                date=rental.start_datetime or rental.created_at,
                reference=f"RENT-{rental.id}",
                party_name=client_name,
                party_kind="Rental Client",
                party_id=rental.client_id,
                account_id=rental.payment_account_id,
                account_name=_account_name_for(rental.payment_account_id, account_names),
                amount=total,
                direction="",
                money_in=0.0,
                money_out=0.0,
                role=ROLE_EXCEPTION if paid > 0 else ROLE_SOURCE,
                status=(STATUS_VOID if is_void else (STATUS_UNPOSTED if paid > 0 else STATUS_INFO)),
                canonical=False,
                linked_source_type="FBMRental",
                linked_source_id=rental.id,
                linked_source_label=f"Rental #{rental.id}",
                source_url="",
                description=f"{item_name} × {rental.qty or 0} — {rental.status or ''}",
                note=rental.note or "",
                is_void=is_void,
                flags=[
                    x for x in (
                        "standalone",
                        "no_posting_integration",
                        "receivable" if due > 0 else "",
                        "paid_unposted" if paid > 0 else "",
                    ) if x
                ],
                exception=(
                    "Rental paid_amount/payment_account_id has no AccountTransaction integration"
                    if paid > 0 and not is_void else ""
                ),
            )
        )

    # ------------------------------------------------------------------
    # Structured audit tombstones — hard-deleted records leave only audit
    # ------------------------------------------------------------------
    rows.extend(_deleted_audit_rows(account_names))

    return rows


def _deleted_audit_rows(account_names: dict[int, str]) -> list[RegisterRow]:
    rows: list[RegisterRow] = []
    entity_types = [
        "Payment", "SupplierPayment", "AccountTransaction",
        "DeliveryPersonPayment", "LoanMovement", "Account", "Supplier",
        "CashDayDifference",
    ]
    events = AccountingAuditLog.query.filter(
        AccountingAuditLog.action.in_(["Delete", "HardDelete"]),
        AccountingAuditLog.entity_type.in_(entity_types),
    ).order_by(AccountingAuditLog.created_at.asc()).all()
    for event in events:
        before = {}
        try:
            before = json.loads(event.before_json or "{}") or {}
        except (TypeError, ValueError):
            before = {}
        # amount_before_minor is authoritative.  The legacy fallback is only
        # for old audit rows written before minor-unit columns existed.
        if event.amount_before_minor is not None:
            amount_value = _money(int(event.amount_before_minor or 0) / 100.0)
        else:
            raw_amount = before.get("amount")
            if raw_amount is None:
                raw_amount = before.get("amount_paid")
            amount_value = _money(raw_amount)
        account_id = event.account_before_id or before.get("payment_account_id")
        entity_label = {
            "Payment": "Client Payment",
            "SupplierPayment": "Supplier Payment",
            "AccountTransaction": "Account Transaction",
            "DeliveryPersonPayment": "Driver Payment",
            "LoanMovement": "Loan Movement",
            "Account": "Account",
            "Supplier": "Supplier",
            "CashDayDifference": "Cash Day Difference",
        }.get(event.entity_type, event.entity_type)
        party_name = (
            before.get("client_name")
            or before.get("supplier_name")
            or before.get("delivery_person_name")
            or before.get("name")
            or ""
        )
        rows.append(
            RegisterRow(
                key=f"deleted_audit:{event.id}",
                entry_type=f"Deleted {event.entity_type}",
                entry_label=f"Deleted {entity_label}",
                record_id=f"Audit #{event.id}",
                date=event.created_at,
                reference=str(
                    before.get("manual_bill_no")
                    or before.get("auto_bill_no")
                    or before.get("bill_no")
                    or before.get("reference")
                    or ""
                ),
                party_name=str(party_name),
                party_kind=event.entity_type,
                account_id=account_id,
                account_name=_account_name_for(account_id, account_names),
                amount=amount_value,
                direction="",
                money_in=0.0,
                money_out=0.0,
                role=ROLE_AUDIT,
                status=STATUS_DELETED,
                canonical=False,
                linked_source_type=event.entity_type,
                linked_source_id=event.entity_id,
                linked_source_label=f"{event.entity_type} #{event.entity_id} (deleted)",
                description=f"{event.action} — {entity_label} #{event.entity_id} by {event.username or 'unknown'}",
                note=event.reason or "",
                created_by=event.username or "",
                is_void=True,
                flags=["deleted", "audit_only", "structured_audit"],
                exception="Source row was hard-deleted; only the audit snapshot remains",
                deleted_at=event.created_at,
            )
        )

    # Payment hard-delete policy also writes the legacy AuditLog.  Those rows
    # have no structured amount, but hiding them would make the deletion trail
    # incomplete, so keep them visible as audit-only evidence.
    financial_delete_actions = {
        "payment.hard_delete": "Payment",
        "pending_bill.hard_delete": "PendingBill",
        "supplier.hard_delete": "Supplier",
    }
    legacy_rows = AuditLog.query.filter(
        AuditLog.action.in_(list(financial_delete_actions))
    ).order_by(AuditLog.timestamp.asc()).all()
    for entry in legacy_rows:
        action = entry.action or ""
        entity_type = financial_delete_actions.get(action, "Record")
        details = entry.details or ""
        amount_value = 0.0
        amount_match = (
            re.search(r"amount\s*=\s*([0-9]+(?:\.[0-9]+)?)", details, re.I)
            or re.search(r"[\"']amount[\"']\s*:\s*([0-9]+(?:\.[0-9]+)?)", details, re.I)
            or re.search(r"Rs\.?\s*([0-9]+(?:\.[0-9]+)?)", details, re.I)
        )
        if amount_match:
            amount_value = _money(amount_match.group(1))
        client_match = re.search(r"client=(.*?)\s+amount=", details, re.I)
        if not client_match:
            client_match = re.search(r"[\"']client(?:_name)?[\"']\s*:\s*[\"']([^\"']+)", details, re.I)
        party_name = client_match.group(1).strip() if client_match else ""
        rows.append(
            RegisterRow(
                key=f"legacy_audit:{entry.id}",
                entry_type=f"Deleted {entity_type}",
                entry_label=f"Deleted {entity_type} (legacy audit)",
                record_id=f"Audit {str(entry.id)[:8]}",
                date=entry.timestamp,
                party_name=party_name,
                party_kind=entity_type,
                amount=amount_value,
                role=ROLE_AUDIT,
                status=STATUS_DELETED,
                canonical=False,
                linked_source_type=entity_type,
                linked_source_id=None,
                linked_source_label=f"{entity_type} (legacy audit)",
                description=f"{action} by {entry.username or 'unknown'}",
                note=details,
                created_by=entry.username or "",
                is_void=True,
                flags=["deleted", "audit_only", "legacy_audit"],
                exception="Deletion is visible only in the legacy audit log",
                deleted_at=entry.timestamp,
            )
        )
    return rows


# ---------------------------------------------------------------------------
# Filtering, totals, pagination, export
# ---------------------------------------------------------------------------

ENTRY_TYPE_LABELS = {
    "Payment": "Client Receipts",
    "SupplierPayment": "Supplier Payments",
    "DirectSale": "Direct Sales",
    "Booking": "Bookings",
    "MaterialReturn": "Material Returns",
    "GRN": "GRNs",
    "GRN Legacy Payment": "Legacy GRN Payments",
    "GRNCharge": "GRN Charges",
    "AccountTransaction": "Account Postings",
    "CashFlowEntry": "Cash Flow Entries",
    "FbmCashDrawerEntry": "Cash Drawer Entries",
    "PendingBill": "Receivables",
    "DeliveryRent": "Delivery Rent",
    "SaleDeliveryPerson": "Driver Rent Allocations",
    "DeliveryPersonPayment": "Driver Payments",
    "LoanMovement": "Loan Movements",
    "AccountReconciliation": "Reconciliations",
    "CashDayDifference": "Cash Day Differences",
    "WaiveOff": "Waive-offs",
    "StockAdjustment": "Stock Adjustments",
    "CementConversion": "Cement Conversions",
    "PaymentPromise": "Payment Promises",
    "FBMRental": "FBM Rentals",
}

ROLE_LABELS = {
    ROLE_SOURCE: "Source Document",
    ROLE_PARTY: "Party Subledger",
    ROLE_ACCOUNT: "Account Posting",
    ROLE_PROJECTION: "Projection",
    ROLE_EXCEPTION: "Exception",
    ROLE_AUDIT: "Deleted (Audit)",
}

STATUS_LABELS = {
    STATUS_POSTED: "Posted",
    STATUS_UNPOSTED: "Unposted",
    STATUS_PARTIAL: "Partial",
    STATUS_ORPHAN: "Orphan",
    STATUS_MISMATCH: "Mismatch",
    STATUS_VOID: "Void",
    STATUS_INFO: "Informational",
    STATUS_NOT_APPLICABLE: "Not Applicable",
    STATUS_DELETED: "Deleted",
}


def _matches_type(row: RegisterRow, type_filter: str) -> bool:
    if not type_filter:
        return True
    if type_filter == "exceptions":
        return bool(row.exception) or row.status in (STATUS_UNPOSTED, STATUS_ORPHAN, STATUS_MISMATCH)
    if type_filter == "deleted":
        return row.status in (STATUS_DELETED, STATUS_VOID) or row.is_void
    if type_filter == "canonical":
        return row.canonical
    if type_filter == "unposted":
        return row.status == STATUS_UNPOSTED
    if type_filter == "orphan":
        return row.status == STATUS_ORPHAN or "orphan_source" in row.flags
    return row.entry_type == type_filter


def _matches_role(row: RegisterRow, role_filter: str) -> bool:
    return not role_filter or row.role == role_filter


def _matches_status(row: RegisterRow, status_filter: str) -> bool:
    return not status_filter or row.status == status_filter


def _matches_account(row: RegisterRow, account_id: int | None) -> bool:
    if not account_id:
        return True
    return account_id in (row.account_id, row.account_to_id)


def _matches_party(row: RegisterRow, party_kind: str, party_id: int | None, party_name: str) -> bool:
    if party_kind and (row.party_kind or "").strip().lower() != party_kind.strip().lower():
        return False
    if party_id and row.party_id != party_id:
        return False
    if party_name:
        return party_name.strip().lower() in (row.party_name or "").strip().lower()
    return True


def build_register(
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    search: str = "",
    type_filter: str = "",
    role_filter: str = "",
    status_filter: str = "",
    account_id: int | None = None,
    party_kind: str = "",
    party_id: int | None = None,
    party_name: str = "",
    include_voided: bool = True,
    include_projections: bool = True,
    page: int = 1,
    per_page: int = 100,
) -> dict[str, Any]:
    """Return filtered register rows, KPIs, and pagination metadata."""
    rows = collect_entries()

    if date_from:
        rows = [r for r in rows if r.date and r.date.date() >= date_from]
    if date_to:
        rows = [r for r in rows if r.date and r.date.date() <= date_to]
    if not include_voided:
        rows = [r for r in rows if not r.is_void and r.status != STATUS_DELETED]
    if not include_projections:
        rows = [r for r in rows if r.role not in (ROLE_PROJECTION, ROLE_AUDIT)]

    rows = [
        r for r in rows
        if _matches_type(r, type_filter)
        and _matches_role(r, role_filter)
        and _matches_status(r, status_filter)
        and _matches_account(r, account_id)
        and _matches_party(r, party_kind, party_id, party_name)
        and _row_search_match(r, search)
    ]

    rows.sort(key=lambda r: (r.sort_date, r.key), reverse=True)

    # Money totals have one authority: AccountTransaction rows that touch a
    # cash/bank account.  Source documents and party subledgers are never
    # added to a linked account posting; doing so would double count.  Source
    # money that has no account effect is reported separately as unposted so
    # imports/legacy gaps are visible without pretending they hit cash.
    posted_money_in = 0.0
    posted_money_out = 0.0
    unposted_in = 0.0
    unposted_out = 0.0

    for row in rows:
        if row.is_void or row.status == STATUS_DELETED:
            continue
        if row.role == ROLE_ACCOUNT and row.canonical:
            posted_money_in += row.money_in
            posted_money_out += row.money_out
        elif (
            row.canonical
            and row.role in (ROLE_SOURCE, ROLE_PARTY, ROLE_EXCEPTION)
            and row.status == STATUS_UNPOSTED
        ):
            unposted_in += row.money_in
            unposted_out += row.money_out

    exception_count = sum(1 for row in rows if row.exception)

    total = len(rows)
    page = max(int(page or 1), 1)
    per_page = min(max(int(per_page or 100), 10), 500)
    pages = max(1, (total + per_page - 1) // per_page)
    # Never render a blank page when a stale link points past the end.
    page = min(page, pages)
    start = (page - 1) * per_page
    end = start + per_page
    page_rows = rows[start:end]

    type_counts = Counter(r.entry_type for r in rows)
    status_counts = Counter(r.status for r in rows)
    role_counts = Counter(r.role for r in rows)

    return {
        "rows": page_rows,
        "all_rows": rows,
        "total": total,
        "page": page,
        "per_page": per_page,
        "pages": pages,
        "has_prev": page > 1,
        "has_next": end < total,
        "totals": {
            "money_in": round(posted_money_in, 2),
            "money_out": round(posted_money_out, 2),
            "net": round(posted_money_in - posted_money_out, 2),
            "unposted_in": round(unposted_in, 2),
            "unposted_out": round(unposted_out, 2),
            "expected_in": round(posted_money_in + unposted_in, 2),
            "expected_out": round(posted_money_out + unposted_out, 2),
            "expected_net": round(
                (posted_money_in + unposted_in) - (posted_money_out + unposted_out), 2
            ),
            "exceptions": exception_count,
            "rows": total,
        },
        "type_counts": type_counts,
        "status_counts": status_counts,
        "role_counts": role_counts,
        "entry_types": sorted(
            ((key, ENTRY_TYPE_LABELS.get(key, key)) for key in type_counts),
            key=lambda item: item[1],
        ),
    }


def build_register_export(**kwargs) -> list[RegisterRow]:
    """Return every row matching the filters, without pagination."""
    rows = collect_entries()
    date_from = kwargs.get("date_from")
    date_to = kwargs.get("date_to")
    if date_from:
        rows = [r for r in rows if r.date and r.date.date() >= date_from]
    if date_to:
        rows = [r for r in rows if r.date and r.date.date() <= date_to]
    if not kwargs.get("include_voided", True):
        rows = [r for r in rows if not r.is_void and r.status != STATUS_DELETED]
    if not kwargs.get("include_projections", True):
        rows = [r for r in rows if r.role not in (ROLE_PROJECTION, ROLE_AUDIT)]
    rows = [
        r for r in rows
        if _matches_type(r, kwargs.get("type_filter", ""))
        and _matches_role(r, kwargs.get("role_filter", ""))
        and _matches_status(r, kwargs.get("status_filter", ""))
        and _matches_account(r, kwargs.get("account_id"))
        and _matches_party(
            r, kwargs.get("party_kind", ""), kwargs.get("party_id"),
            kwargs.get("party_name", ""),
        )
        and _row_search_match(r, kwargs.get("search", ""))
    ]
    rows.sort(key=lambda r: (r.sort_date, r.key), reverse=True)
    return rows


def register_csv_rows(rows: Iterable[RegisterRow]) -> list[list[Any]]:
    """Flatten register rows into CSV-safe rows (header first)."""
    header = [
        "Date", "Entry Type", "Record", "Reference", "Party", "Party Kind",
        "Account", "To Account", "Direction", "Amount", "Money In",
        "Money Out", "Role", "Status", "Canonical Money", "Linked Transaction",
        "Linked Source", "Method", "Description", "Flags", "Exception", "Created By",
    ]
    output = [header]
    for row in rows:
        output.append([
            row.sort_date.strftime("%Y-%m-%d %H:%M:%S") if row.date else "",
            row.entry_label,
            row.record_id,
            row.reference,
            row.party_name,
            row.party_kind,
            row.account_name,
            row.account_to_name,
            row.direction,
            f"{row.amount:.2f}",
            f"{row.money_in:.2f}",
            f"{row.money_out:.2f}",
            ROLE_LABELS.get(row.role, row.role),
            STATUS_LABELS.get(row.status, row.status),
            "yes" if row.canonical else "no",
            f"TX #{row.linked_tx_id}" if row.linked_tx_id else "",
            row.linked_source_label,
            row.payment_method,
            row.description,
            ", ".join(row.flags),
            row.exception,
            row.created_by,
        ])
    return output