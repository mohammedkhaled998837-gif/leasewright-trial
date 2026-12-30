"""Deposit disposition: arrears, deposit balance and the refund it implies."""

from __future__ import annotations

from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.errors import RuleViolation
from leasewright.models.lease import Lease
from leasewright.service.disposition import DispositionService
from leasewright.service.invoicing import InvoiceService
from leasewright.store.billing import InvoiceStore
from leasewright.store.deposits import DepositStore
from leasewright.store.leases import LeaseStore

STAMP = "2026-01-01T09:00:00+02:00"


@pytest.fixture
def service(database: Database, audit: AuditTrail) -> DispositionService:
    return DispositionService(database, audit)


@pytest.fixture
def terminated(active_lease: Lease, leases: LeaseStore, deposits: DepositStore) -> Lease:
    deposits.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind="held",
        amount_cents=600_000,
        occurred_on=date(2026, 1, 1),
    )
    return leases.terminate(
        active_lease.id,
        terminated_on=date(2026, 6, 30),
        reason="tenant relocated",
        actor="trial",
        occurred_at=STAMP,
    )


def test_a_deposit_with_no_arrears_is_refunded_in_full(
    service: DispositionService, terminated: Lease
) -> None:
    result = service.build(lease_code=terminated.code)
    assert result.arrears_cents == 0
    assert result.refund_due_cents == 600_000
    assert result.tenant_owes_cents == 0


def test_arrears_are_taken_out_of_the_deposit(
    service: DispositionService,
    active_lease: Lease,
    leases: LeaseStore,
    deposits: DepositStore,
    database: Database,
    audit: AuditTrail,
) -> None:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    deposits.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind="held",
        amount_cents=600_000,
        occurred_on=date(2026, 1, 1),
    )
    terminated = leases.terminate(
        active_lease.id,
        terminated_on=date(2026, 6, 30),
        reason="tenant relocated",
        actor="trial",
        occurred_at=STAMP,
    )
    result = service.build(lease_code=terminated.code)
    assert result.arrears_cents == 300_000
    assert result.refund_due_cents == 300_000


def test_arrears_beyond_the_deposit_report_a_balance_owed(
    service: DispositionService,
    active_lease: Lease,
    leases: LeaseStore,
    deposits: DepositStore,
    database: Database,
    audit: AuditTrail,
) -> None:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    deposits.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind="held",
        amount_cents=600_000,
        occurred_on=date(2026, 1, 1),
    )
    deposits.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind="deduction",
        amount_cents=500_000,
        occurred_on=date(2026, 6, 20),
        reason="damage",
    )
    terminated = leases.terminate(
        active_lease.id,
        terminated_on=date(2026, 6, 30),
        reason="tenant relocated",
        actor="trial",
        occurred_at=STAMP,
    )
    result = service.build(lease_code=terminated.code)
    assert result.deposit_balance_cents == 100_000
    assert result.refund_due_cents == -200_000
    assert result.tenant_owes_cents == 200_000


def test_a_running_lease_has_no_disposition(
    service: DispositionService, active_lease: Lease
) -> None:
    with pytest.raises(RuleViolation):
        service.build(lease_code=active_lease.code)
