"""The two statements for the same month tell the same story.

A tenant's statement and the owner's statement answer different questions about the same
money: what this lease owes, and what this property collected. On a one-lease property they
must agree on the three figures they share - billed, credited and paid - or one of them is
wrong. This pins the agreement so a future change to either report breaks here first.
"""

from __future__ import annotations

from datetime import date

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.db.connection import Database
from leasewright.models.enums import PaymentMethod
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.service.owner_statement import OwnerStatementService
from leasewright.service.statements import StatementService
from leasewright.store.billing import InvoiceStore
from leasewright.store.payments import PaymentStore

STAMP = "2026-01-05T09:00:00+02:00"
JANUARY = Period(date(2026, 1, 1), date(2026, 1, 31))


def test_a_credit_and_a_payment_read_the_same_on_both_statements(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    InvoiceStore(database, audit).adjust(
        invoice.id,
        amount_cents=-20_000,
        reason="part of the bill was wrong",
        actor="trial",
        occurred_at=STAMP,
    )
    payment = PaymentStore(database, audit).record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=200_000,
        method=PaymentMethod.BANK_TRANSFER,
    )
    PaymentStore(database, audit).apply(
        payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 20)
    )

    tenant = StatementService(database, audit).build(lease_code=active_lease.code, period=JANUARY)
    owner = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=JANUARY.start, period_end=JANUARY.end
    )

    assert tenant.billed_cents == owner.billed_cents == 300_000
    assert tenant.credited_cents == owner.credited_cents == 20_000
    assert tenant.paid_cents == owner.collected_cents == 200_000
    assert tenant.closing_balance_cents == owner.uncollected_cents == 80_000


def test_a_reversed_payment_leaves_both_statements_agreeing(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    payment = PaymentStore(database, audit).record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=300_000,
        method=PaymentMethod.BANK_TRANSFER,
    )
    PaymentStore(database, audit).apply(
        payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 20)
    )
    PaymentStore(database, audit).reverse(
        payment.id, actor="trial", occurred_at=STAMP, reason="cheque bounced"
    )

    tenant = StatementService(database, audit).build(lease_code=active_lease.code, period=JANUARY)
    owner = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=JANUARY.start, period_end=JANUARY.end
    )
    assert tenant.paid_cents == owner.collected_cents == 0
    assert tenant.closing_balance_cents == owner.uncollected_cents
