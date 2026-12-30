"""A distribution belongs to a statement when the statement's window covers it.

Matching a distribution to a statement by exact dates only worked when both were asked for
the same month. A quarterly statement showed nothing paid to the owner, though January,
February and March had each been distributed - the statement and the bank account told two
different stories, which is exactly what the statement exists to prevent.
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
FEBRUARY = Period(date(2026, 2, 1), date(2026, 2, 28))
QUARTER = (date(2026, 1, 1), date(2026, 3, 31))


def collect(database: Database, audit: AuditTrail, lease: Lease, day: date) -> None:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=lease.code, day=day, actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    payment = PaymentStore(database, audit).record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        received_on=day,
        amount_cents=300_000,
        method=PaymentMethod.BANK_TRANSFER,
    )
    PaymentStore(database, audit).apply(
        payment.id, actor="trial", occurred_at=STAMP, applied_on=day
    )


@pytest.fixture
def two_months(active_lease: Lease, database: Database, audit: AuditTrail) -> None:
    collect(database, audit, active_lease, date(2026, 1, 20))
    collect(database, audit, active_lease, date(2026, 2, 20))
    service = OwnerDistributionService(database, audit)
    for period in (JANUARY, FEBRUARY):
        service.distribute(
            property_code="P1",
            period=period,
            management_fee_bp=500,
            reserve_cents=10_000,
            actor="trial",
            occurred_at=STAMP,
        )


def test_a_quarterly_statement_shows_every_distribution_it_covers(
    two_months: None, database: Database, audit: AuditTrail
) -> None:
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=QUARTER[0], period_end=QUARTER[1]
    )
    assert statement.collected_cents == 600_000
    assert statement.distributed_cents == 550_000
    assert statement.undistributed_cents == 50_000


def test_a_monthly_statement_still_shows_only_its_own_month(
    two_months: None, database: Database, audit: AuditTrail
) -> None:
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=JANUARY.start, period_end=JANUARY.end
    )
    assert statement.distributed_cents == 275_000


def test_a_statement_that_only_partly_covers_a_distribution_does_not_claim_it(
    two_months: None, database: Database, audit: AuditTrail
) -> None:
    """The cash is in the window, but the distribution is for a longer period than this."""
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=date(2026, 1, 1), period_end=date(2026, 1, 30)
    )
    assert statement.collected_cents == 300_000
    assert statement.distributed_cents == 0
    assert statement.undistributed_cents == 300_000
