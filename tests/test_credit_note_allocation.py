"""Credit notes and payments meeting on one invoice.

A credit note is an adjustment that reduces the invoice total, and a payment is applied
against what is left after it. These pin that meeting: the payment may not take an invoice
below what the credit left, the order of the two does not change the answer, and an invoice
a credit has already settled is not a place to park the next payment.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.models.enums import InvoiceStatus
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.store.billing import InvoiceStore
from leasewright.store.payments import PaymentStore

STAMP = "2026-01-05T09:00:00+02:00"


def issued(
    lease: Lease, database: Database, audit: AuditTrail, day: date = date(2026, 1, 10)
) -> Any:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=lease.code, day=day, actor="trial", occurred_at=STAMP
    )
    return InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)


def test_a_credit_note_reduces_what_the_next_payment_settles(
    active_lease: Lease,
    database: Database,
    audit: AuditTrail,
    payments: PaymentStore,
) -> None:
    invoices = InvoiceStore(database, audit)
    invoice = issued(active_lease, database, audit)
    invoices.adjust(
        invoice.id,
        amount_cents=-50_000,
        reason="credit note for overbilled CAM",
        actor="trial",
        occurred_at=STAMP,
    )
    assert invoices.outstanding(invoice.id) == 250_000

    payment = payments.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=250_000,
    )
    payments.apply(payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 20))

    settled = invoices.get(invoice.id)
    assert invoices.outstanding(invoice.id) == 0
    assert settled.status is InvoiceStatus.PAID
    assert payments.get(payment.id).unapplied_cents == 0


def test_a_payment_then_a_credit_note_lands_in_the_same_place(
    active_lease: Lease,
    database: Database,
    audit: AuditTrail,
    payments: PaymentStore,
) -> None:
    invoices = InvoiceStore(database, audit)
    invoice = issued(active_lease, database, audit)
    payment = payments.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=250_000,
    )
    payments.apply(payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 20))
    assert invoices.get(invoice.id).status is InvoiceStatus.PART_PAID
    assert invoices.outstanding(invoice.id) == 50_000

    invoices.adjust(
        invoice.id,
        amount_cents=-50_000,
        reason="credit note for overbilled CAM",
        actor="trial",
        occurred_at=STAMP,
    )
    assert invoices.outstanding(invoice.id) == 0


def test_a_credited_invoice_does_not_swallow_the_next_payment(
    active_lease: Lease,
    database: Database,
    audit: AuditTrail,
    payments: PaymentStore,
    make_lease: Callable[..., Lease],
) -> None:
    """The credit already settled the January invoice; February is where the money goes."""
    invoices = InvoiceStore(database, audit)
    january = issued(active_lease, database, audit)
    invoices.adjust(
        january.id,
        amount_cents=-300_000,
        reason="January billed twice; credited in full",
        actor="trial",
        occurred_at=STAMP,
    )
    assert invoices.outstanding(january.id) == 0
    february = issued(active_lease, database, audit, day=date(2026, 2, 10))

    payment = payments.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 2, 20),
        amount_cents=100_000,
    )
    payments.apply(payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 2, 20))

    applied = payments.applications(payment.id)
    assert [item.invoice_id for item in applied] == [february.id]
    assert invoices.outstanding(january.id) == 0
    assert invoices.outstanding(february.id) == 200_000
