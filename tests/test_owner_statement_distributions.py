"""The statement and the distributions have to agree.

The owner's statement says what a period billed and collected; a distribution says what was
paid on to the owner. Reading one without the other is how a manager tells an owner a number
that does not match the money that moved, so the statement carries both: what was paid, and
what is still undistributed.
"""

from __future__ import annotations

from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.db.connection import Database
from leasewright.models.enums import PaymentMethod
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.service.owner_distribution import OwnerDistributionService
from leasewright.service.owner_statement import OwnerStatementService
from leasewright.store.billing import InvoiceStore
from leasewright.store.payments import PaymentStore

STAMP = "2026-01-05T09:00:00+02:00"
JANUARY = Period(date(2026, 1, 1), date(2026, 1, 31))


@pytest.fixture
def collected(active_lease: Lease, database: Database, audit: AuditTrail) -> int:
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
    return 300_000


def test_the_statement_shows_what_was_paid_to_the_owner(
    collected: int, database: Database, audit: AuditTrail
) -> None:
    OwnerDistributionService(database, audit).distribute(
        property_code="P1",
        period=JANUARY,
        management_fee_bp=500,
        reserve_cents=10_000,
        actor="trial",
        occurred_at=STAMP,
    )
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=JANUARY.start, period_end=JANUARY.end
    )
    assert statement.collected_cents == 300_000
    assert statement.distributed_cents == 275_000
    assert statement.undistributed_cents == 25_000


def test_a_period_with_no_distribution_shows_the_whole_collection_as_undistributed(
    collected: int, database: Database, audit: AuditTrail
) -> None:
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=JANUARY.start, period_end=JANUARY.end
    )
    assert statement.distributed_cents == 0
    assert statement.undistributed_cents == 300_000


def test_a_reversed_distribution_stops_counting_against_the_statement(
    collected: int, database: Database, audit: AuditTrail
) -> None:
    service = OwnerDistributionService(database, audit)
    distribution = service.distribute(
        property_code="P1",
        period=JANUARY,
        management_fee_bp=500,
        reserve_cents=10_000,
        actor="trial",
        occurred_at=STAMP,
    )
    service.reverse(
        distribution.id, reason="sent to the wrong account", actor="trial", occurred_at=STAMP
    )
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=JANUARY.start, period_end=JANUARY.end
    )
    assert statement.distributed_cents == 0
    assert statement.undistributed_cents == 300_000
