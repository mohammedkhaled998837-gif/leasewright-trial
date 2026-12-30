"""A credit note settles a bill, so the statement must not call it uncollected.

An invoice credited in full is still what the period billed, and the credit is how it was
settled - not arrears. The statement counted the bill and ignored the credit, so an owner
reading it saw money outstanding that the tenant does not owe, while the arrears report and
the aging report both said zero. Two reports of the same property disagreeing about the same
month is the defect this closes.
"""

from __future__ import annotations

from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.models.lease import Lease
from leasewright.service.arrears import ArrearsService
from leasewright.service.invoicing import InvoiceService
from leasewright.service.owner_statement import OwnerStatementService
from leasewright.service.write_off import WriteOffService
from leasewright.store.billing import InvoiceStore

STAMP = "2026-01-05T09:00:00+02:00"


@pytest.fixture
def credited_in_full(active_lease: Lease, database: Database, audit: AuditTrail) -> int:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    InvoiceStore(database, audit).adjust(
        invoice.id,
        amount_cents=-invoice.total_cents,
        reason="billed in error; credited in full",
        actor="trial",
        occurred_at=STAMP,
    )
    return invoice.total_cents


def test_a_credited_bill_is_not_uncollected(
    credited_in_full: int, database: Database, audit: AuditTrail
) -> None:
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    assert statement.billed_cents == credited_in_full
    assert statement.credited_cents == credited_in_full
    assert statement.collected_cents == 0
    assert statement.uncollected_cents == 0


def test_the_statement_agrees_with_the_arrears_report(
    credited_in_full: int, database: Database, audit: AuditTrail
) -> None:
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    arrears = ArrearsService(database, audit).by_lease(as_of=date(2026, 2, 1), property_code=None)
    assert statement.arrears_cents == sum(row.outstanding_cents for row in arrears) == 0


def test_a_partial_credit_leaves_the_rest_uncollected(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    InvoiceStore(database, audit).adjust(
        invoice.id,
        amount_cents=-100_000,
        reason="part of the bill was wrong",
        actor="trial",
        occurred_at=STAMP,
    )
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    assert statement.credited_cents == 100_000
    assert statement.uncollected_cents == invoice.total_cents - 100_000


def test_a_written_off_bill_is_not_uncollected(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """A debt the business gave up on is not money the owner is still waiting for."""
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    WriteOffService(database, audit).write_off(
        number=invoice.number,
        amount_cents=invoice.total_cents,
        reason="collection closed",
        actor="trial",
        occurred_at=STAMP,
    )

    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )

    assert statement.billed_cents == invoice.total_cents
    assert statement.written_off_cents == invoice.total_cents
    assert statement.uncollected_cents == 0
    arrears = ArrearsService(database, audit).by_lease(as_of=date(2026, 2, 1), property_code=None)
    assert sum(row.outstanding_cents for row in arrears) == 0
