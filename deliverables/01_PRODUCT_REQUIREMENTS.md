# 01 · Product requirements document (PRD)

**Status:** Reconstructed as-is baseline; proposed outcomes and roadmap require approval.  
**Related:** [SRS](02_SOFTWARE_REQUIREMENTS.md) · [business processes](03_BUSINESS_PROCESSES.md) · [traceability](22_REQUIREMENTS_TRACEABILITY.md)

## 1. Product summary

AMS v6 is a **single-store building-materials trading ERP**, with source defaults branded for Fazal Building Materials. It supports a shop/yard that receives purchased stock, takes advance bookings, supplies cash/credit customers, tracks delivery costs, receives and pays money, reconciles cash/bank positions, and prints English/Urdu transaction documents.

Its distinguishing business concerns are **booked versus supplied quantities**, **delivered versus undelivered financial obligations**, **landed FIFO inventory cost**, and **separating a commercial document from its money settlement**. Isolated tracking boards support delivery deadlines, supplier/party payment promises and private client follow-up without automatically posting accounting entries.

Evidence: [`RELEASE_METADATA.json`](../RELEASE_METADATA.json), [`models/catalog.py`](../models/catalog.py), [`grn_costing.py`](../app/services/grn_costing.py), [`financial_ledgers.py`](../app/services/financial_ledgers.py), [`profit_loss.py`](../app/services/profit_loss.py).

## 2. Problem and intended value

**Inferred from implementation, not a stakeholder interview:** staff need a consistent operational record across paper bills, yard dispatches, bookings, supplier obligations, stock, cash and customer balances. Without consistent linkage, the same receipt can be counted twice, a booking can be mistaken for revenue, an advance can be mistaken for a delivered-goods receivable, or a return can reverse stock without reversing the correct cost.

The product should make the following questions answerable from traceable records:

- What stock is physically available, in its own unit, and what did it cost?
- What has each customer ordered, paid, received, returned or cancelled?
- What does the business owe suppliers, charge recipients and delivery people?
- Which cash/bank movement settled which obligation?
- Why does physical cash differ from the ledger, and where is that difference posted?
- Which profit figures are supported by recorded cost, and which are estimates/unresolved?
- Who changed a record, when, and with what visible effect?

## 3. Users and access boundaries

| Persona | Jobs | Implemented access concept |
|---|---|---|
| Owner/store administrator | Configure masters, users, financial accounts, imports, backup and corrections | `admin`; many local role guards; broad module access |
| Sales/cash counter operator | Book orders, create sales/receipts, print bills | `user` with individual `can_*` flags |
| Purchasing/yard operator | Receive stock, dispatch, inspect history, count stock | Module permissions; no separate built-in occupational roles |
| Accountant | Accounts, supplier/driver payments, cash flow, reconciliation, reports | Accounts/payment/cash-flow/report permissions; some master actions remain admin-only |
| Read-only reviewer | Inspect permitted modules without normal POST changes | `access_mode='read_only'` plus module permissions; GET-side effects remain a design caveat |
| Delivery team member | Advance Tasker stages and acknowledge work | Any authenticated user for normal Tasker stages |
| Private follow-up user | Manage private tabbed follow-up notes | Username allowlist, not a general configurable CRM role |
| External recipient | Read one shared bill or live client ledger | Bearer/signed QR URL; no application account |

`root` is recognized as privileged in several helpers, but root/tenant administration is deliberately disabled by `require_root()` returning 404. This is not an active multi-tenant SaaS product. Import/Export blueprint access specifically checks `role == 'admin'`; a generic “root can do everything” claim would be inaccurate.

## 4. Goals and success measures

These are **proposed measures**, not measured production baselines or promised SLAs.

| Goal | Proposed measure | Acceptance evidence |
|---|---|---|
| Reliable transaction posting | No partial document/stock/account state after failed controlled tests | Transaction fault injection and invariants |
| Consistent finances | Source, party ledger, account posting and report agree to the paisa | Reconciliation/UAT fixture and register drill-down |
| Accurate stock | IN − OUT equals closing per material/unit; every correction has a source | Stock, conversion, return and adjustment tests |
| Faster daily close | All counted account differences explained, posted or explicitly open | Reconciliation checklist and owner approval |
| Recoverability | Verified independent backup; staged restore meets approved objectives | Restore drill, not just “backup sent” status |
| Clear operational work | Every overdue task/promise/note is visible to the intended user | Browser/alarm UAT and stage audit |
| Maintainability | Each changed requirement has a source, test and runbook impact review | Traceability and release gates |

Collect actual save latency, incident rates, restore duration and reconciliation time before setting numeric business KPIs.

## 5. In-scope capability groups

| Capability | As-is product scope | SRS IDs |
|---|---|---|
| Access and configuration | Login, suspended users, permissions, read-only mode, themes/sidebar/settings | FR-001–002, FR-041 |
| Directories | Clients, suppliers, material categories/materials, non-stock services, delivery people | FR-003–006, FR-023 |
| Purchase-to-stock | GRN, landed charge allocation, supplier-billing choices, payment obligations | FR-007–009 |
| Order-to-delivery | Five sale categories, bookings, fulfilment, cancellation/revert, drafts, returns | FR-010–014, FR-022 |
| Receivables and payments | Client receipts/refunds/waives, pending bills, financial ledgers/payables | FR-015–016, FR-024–026 |
| Accounts and cash | Classification, transfers, expense/receipt posting, loans, cash flow and daily close | FR-017–019, FR-027–028 |
| Inventory control | Stock summary, physical counts, Lost Ledger, bag-to-open-cement conversion | FR-020–021 |
| Delivery remuneration | Driver allocations, outstanding rent, payments and ledger | FR-023 |
| Reporting | P&L, transaction explorer, unified register, exports | FR-029–030 |
| Documents and sharing | Bills, English/Urdu print/PDF, configurable Urdu terms, bill/client QR links | FR-031–032 |
| Collections and isolated reminders | Receivable reminders, Tasker, Payment Promises, private Client Follow Up | FR-033–036 |
| Data administration | Spreadsheet flows, Data Lab, full SQLite snapshots, controlled legacy templates | FR-037–039 |
| Governance and support | Activity/audit/presence/logs, backups, diagnostics and controlled repair/wipe | FR-040, FR-042–043 |

The presence of models for rentals, historical root backup or old tenant flows does not establish an active user-facing module. See the architecture/source scan for dormant surfaces.

## 6. Non-negotiable business rules

1. **A GRN receives and costs goods; it does not pay anyone.** New payments originate from Accounts. Legacy paid-at-GRN fields remain compatibility data.
2. **Supplier credit = material quantity × supplier rate + individually selected supplier-billed charges.** It is not automatically the landed inventory cost or the document's old tax/discount total.
3. **Capitalized charges enter inventory cost; separately expensed GRN charges enter P&L once at receipt.** Supplier payment is settlement, not a second expense.
4. **Booking creation is not earned revenue.** Supplied quantities recognize booking revenue/cost; customer advances and undelivered values remain separately explainable.
5. **Services can be billed/booked but are not stock.** Do not receive, value, count or convert them as physical material.
6. **A return is not necessarily a cash refund.** Return credit, actual refund and waive-off are distinct effects.
7. **Tasker delivery, a completed payment promise or a completed follow-up note does not post a sale/payment.** Tasker “Open in Sale” only prefills the existing sale screen and records a tracking event.
8. **Units must not be combined into a misleading quantity total.** Bags, KG, tons and pieces are separate dimensions, particularly in the Decision Ledger and conversion reconciliation.
9. **A QR client ledger is a live data disclosure to anyone holding the link.** Revocation/rotation and recipient consent are operational responsibilities.
10. **Correcting history must preserve linked identity and reverse financial/stock effects exactly once.** Use domain operations, not ad hoc row deletion.

These rules are grounded in the named domain services; detailed formulas are in the [glossary and accounting policy](26_GLOSSARY_DATA_POLICY.md).

## 7. Explicitly out of scope / not demonstrated

- Active multi-store tenancy, subscriptions or tenant isolation.
- Native mobile application, offline-first sync or offline browser transaction posting.
- An external versioned REST API with OAuth/service accounts.
- Payment gateway, bank feed, SMS/WhatsApp delivery or e-commerce storefront.
- A certified general ledger, statutory financial statements, tax filing or automated tax compliance.
- Manufacturing/BOM planning beyond the specific cement conversion workflow.
- Guaranteed production scale, high availability, load capacity or disaster recovery time.
- Full legacy transaction-template import: most such templates are validation/dry-run only.
- Browser audio delivery when the browser blocks autoplay or the app is closed.

## 8. Constraints and dependencies

- Python/Flask/Jinja server-rendered modular monolith; SQLite file-backed persistence.
- Shared-host deployment guidance targets PythonAnywhere/network storage and one writer-serving app process; local/LAN use is also supported.
- Core runtime has no Node build step. Node/jsdom are optional test tools.
- Pandas and native PDF/Urdu shaping stacks are optional extras with degraded/fallback behavior.
- Dates are predominantly naive Pakistan time; money uses a mix of legacy floats, Decimal helpers and authoritative minor-unit fields.
- SMTP, host/proxy origin, filesystem durability, fonts and browser print/audio require environment validation.
- Source-level fallback credentials, maintenance CLI failure and journal-mode drift are release-readiness risks, not satisfied requirements.

## 9. Prioritized roadmap (proposed)

| Priority | Outcome | Dependency / release gate |
|---|---|---|
| P0 | Restore the maintenance CLI; prove backup, verification and restore scheduling | AUD-001 plus dedicated smoke tests |
| P0 | Verify existing database journal mode on the target filesystem | AUD-002; backup and offline maintenance if changing mode |
| P0 | Eliminate public boot tracebacks and unsafe initial credential exposure | Security review and failure-mode tests |
| P1 | Rehearse complete source→posting→report and backup→restore flows | QA/UAT + finance owner |
| P1 | Review upload storage/backup alignment and sensitive repository artifacts | Data owner + operations |
| P1 | Resolve private-board identity/role policy and broad helper data exposure | Security/product approval |
| P2 | Reduce legacy name linkage, float mirrors, wildcard wiring and very large views | Incremental characterization tests first |
| P2 | Establish CI, dependency locks, browser/a11y tests and performance budgets | Agreed supported environments |

No schedule, budget or implementation commitment is implied by this roadmap.

## 10. Product approval questions

Who owns accounting policy? Are the current GRN expense recognition rules approved? Who may see party balances through reminder-board pickers? Should private follow-up access require both an immutable user identity and an admin role? What constitutes an authorized destructive correction? How long must financial documents/audit trails/backups be retained? Which RPO/RTO and working-hour availability are acceptable? These must be answered before production sign-off.
