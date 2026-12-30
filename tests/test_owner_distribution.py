"""Paying the owner: the cash a period collected, less the fee and the reserve.

A manager collects rent on someone else's behalf, so the money has to leave again: the
owner's statement says what came in, and a distribution says what was sent on and when.
The rule that matters is that a distribution can never exceed what the period collected
less the fee and the reserve - paying the owner money that is not there is how a management
account goes wrong - and that one period is distributed once, with a reversal on the record
if it has to be undone.
"""

from __future__ import annotations

from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.db.connection import Database
from leasewright.errors import Conflict, RuleViolation
from leasewright.models.enums import PaymentMethod
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.service.owner_distribution import OwnerDistributionService
from leasewright.store.billing import InvoiceStore
from leasewright.store.payments import PaymentStore

STAMP = "2026-01-05T09:00:00+02:00"
JANUARY = Period(date(2026, 1, 1), date(2026, 1, 31))


@pytest.fixture
def collected(active_lease: Lease, database: Database, audit: AuditTrail) -> int:
    """One January invoice for 300,000, paid in full, so the property has cash."""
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


def test_the_owner_is_paid_what_the_period_collected_less_the_fee_and_reserve(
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
    assert distribution.collected_cents == 300_000
    assert distribution.management_fee_cents == 15_000
    assert distribution.reserve_cents == 10_000
    assert distribution.distributed_cents == 275_000


def test_one_period_is_distributed_once(
    collected: int, database: Database, audit: AuditTrail
) -> None:
    service = OwnerDistributionService(database, audit)
    service.distribute(
        property_code="P1",
        period=JANUARY,
        management_fee_bp=500,
        reserve_cents=10_000,
        actor="trial",
        occurred_at=STAMP,
    )
    with pytest.raises(Conflict):
        service.distribute(
            property_code="P1",
            period=JANUARY,
            management_fee_bp=500,
            reserve_cents=10_000,
            actor="trial",
            occurred_at=STAMP,
        )


def test_a_distribution_cannot_exceed_what_the_period_collected(
    collected: int, database: Database, audit: AuditTrail
) -> None:
    with pytest.raises(RuleViolation):
        OwnerDistributionService(database, audit).distribute(
            property_code="P1",
            period=JANUARY,
            management_fee_bp=500,
            reserve_cents=400_000,
            actor="trial",
            occurred_at=STAMP,
        )


def test_a_period_with_no_collections_has_nothing_to_distribute(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    with pytest.raises(RuleViolation):
        OwnerDistributionService(database, audit).distribute(
            property_code="P1",
            period=JANUARY,
            management_fee_bp=500,
            reserve_cents=0,
            actor="trial",
            occurred_at=STAMP,
        )


def test_a_reversal_frees_the_period_and_leaves_the_reason_on_the_record(
    collected: int, database: Database, audit: AuditTrail
) -> None:
    service = OwnerDistributionService(database, audit)
    first = service.distribute(
        property_code="P1",
        period=JANUARY,
        management_fee_bp=500,
        reserve_cents=10_000,
        actor="trial",
        occurred_at=STAMP,
    )
    reversed_row = service.reverse(
        first.id, reason="sent to the wrong account", actor="trial", occurred_at=STAMP
    )
    assert reversed_row.is_reversed
    assert service.paid_total(property_code="P1") == 0

    second = service.distribute(
        property_code="P1",
        period=JANUARY,
        management_fee_bp=500,
        reserve_cents=10_000,
        actor="trial",
        occurred_at=STAMP,
    )
    assert second.id != first.id
    assert service.paid_total(property_code="P1") == 275_000


def test_distributing_is_audited(collected: int, database: Database, audit: AuditTrail) -> None:
    OwnerDistributionService(database, audit).distribute(
        property_code="P1",
        period=JANUARY,
        management_fee_bp=500,
        reserve_cents=10_000,
        actor="trial",
        occurred_at=STAMP,
    )
    actions = [row["action"] for row in database.query("SELECT action FROM audit_log")]
    assert "owner.distribute" in actions
