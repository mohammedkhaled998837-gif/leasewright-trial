"""The tenants' deposits are not the owner's money.

A property holds deposits it has to give back, and the cash it collects includes them. If a
distribution reserves nothing by default, the first month with a deposit in it hands the
tenant's money to the owner, and the refund later comes out of the manager's own pocket.
So the reserve defaults to the deposit liability the property is carrying, and a manager who
keeps the deposits in a separate trust account says so explicitly with zero.
"""

from __future__ import annotations

from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.db.connection import Database
from leasewright.domain import deposits as deposits_module
from leasewright.errors import RuleViolation
from leasewright.models.enums import PaymentMethod
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.service.owner_distribution import OwnerDistributionService
from leasewright.store.billing import InvoiceStore
from leasewright.store.deposits import DepositStore
from leasewright.store.payments import PaymentStore

STAMP = "2026-01-05T09:00:00+02:00"
JANUARY = Period(date(2026, 1, 1), date(2026, 1, 31))


@pytest.fixture
def collected_with_deposit(active_lease: Lease, database: Database, audit: AuditTrail) -> int:
    """300,000 collected in January, and a 60,000 deposit held against the lease."""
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
    DepositStore(database, audit).record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind=deposits_module.HELD,
        amount_cents=60_000,
        occurred_on=date(2026, 1, 15),
    )
    return 60_000


def test_the_reserve_defaults_to_the_deposits_the_property_holds(
    collected_with_deposit: int, database: Database, audit: AuditTrail
) -> None:
    distribution = OwnerDistributionService(database, audit).distribute(
        property_code="P1",
        period=JANUARY,
        management_fee_bp=500,
        reserve_cents=None,
        actor="trial",
        occurred_at=STAMP,
    )
    assert distribution.collected_cents == 300_000
    assert distribution.management_fee_cents == 15_000
    assert distribution.reserve_cents == 60_000
    assert distribution.distributed_cents == 225_000


def test_a_manager_who_holds_the_deposits_elsewhere_says_zero(
    collected_with_deposit: int, database: Database, audit: AuditTrail
) -> None:
    distribution = OwnerDistributionService(database, audit).distribute(
        property_code="P1",
        period=JANUARY,
        management_fee_bp=500,
        reserve_cents=0,
        actor="trial",
        occurred_at=STAMP,
    )
    assert distribution.reserve_cents == 0
    assert distribution.distributed_cents == 285_000


def test_the_default_reserve_can_leave_nothing_to_distribute(
    collected_with_deposit: int, database: Database, audit: AuditTrail
) -> None:
    with pytest.raises(RuleViolation):
        OwnerDistributionService(database, audit).distribute(
            property_code="P1",
            period=JANUARY,
            management_fee_bp=8_000,
            reserve_cents=None,
            actor="trial",
            occurred_at=STAMP,
        )
