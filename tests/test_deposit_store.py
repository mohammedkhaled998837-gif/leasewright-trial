"""Deposit storage: movements, refusals and the balances query."""

from __future__ import annotations

from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.errors import RuleViolation, UnusableInput
from leasewright.models.enums import LeaseStatus
from leasewright.models.lease import Lease
from leasewright.store.deposits import DepositStore
from leasewright.store.leases import LeaseStore

STAMP = "2026-01-01T09:00:00+02:00"


@pytest.fixture
def deposits(database: Database, audit: AuditTrail) -> DepositStore:
    return DepositStore(database, audit)


def test_a_deposit_is_held_and_read_back(deposits: DepositStore, active_lease: Lease) -> None:
    book = deposits.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind="held",
        amount_cents=600_000,
        occurred_on=date(2026, 1, 1),
    )
    assert book.balance_cents == 600_000


def test_a_deduction_needs_a_reason(deposits: DepositStore, active_lease: Lease) -> None:
    deposits.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind="held",
        amount_cents=600_000,
        occurred_on=date(2026, 1, 1),
    )
    with pytest.raises(UnusableInput):
        deposits.record(
            actor="trial",
            occurred_at=STAMP,
            lease_id=active_lease.id,
            kind="deduction",
            amount_cents=1_000,
            occurred_on=date(2026, 6, 1),
        )


def test_a_refund_before_termination_is_refused(
    deposits: DepositStore, active_lease: Lease
) -> None:
    deposits.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind="held",
        amount_cents=600_000,
        occurred_on=date(2026, 1, 1),
    )
    with pytest.raises(RuleViolation):
        deposits.record(
            actor="trial",
            occurred_at=STAMP,
            lease_id=active_lease.id,
            kind="refund",
            amount_cents=600_000,
            occurred_on=date(2026, 12, 1),
        )


def test_a_refund_after_termination_clears_the_deposit(
    deposits: DepositStore, active_lease: Lease, leases: LeaseStore
) -> None:
    deposits.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind="held",
        amount_cents=600_000,
        occurred_on=date(2026, 1, 1),
    )
    leases.terminate(
        active_lease.id,
        terminated_on=date(2026, 6, 30),
        reason="tenant relocated",
        actor="trial",
        occurred_at=STAMP,
    )
    deposits.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind="deduction",
        amount_cents=100_000,
        occurred_on=date(2026, 7, 1),
        reason="damaged door",
    )
    book = deposits.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind="refund",
        amount_cents=500_000,
        occurred_on=date(2026, 7, 5),
    )
    assert book.balance_cents == 0
    assert leases.get(active_lease.id).status is LeaseStatus.TERMINATED


def test_the_balances_query_reports_each_lease(deposits: DepositStore, active_lease: Lease) -> None:
    deposits.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind="held",
        amount_cents=250_000,
        occurred_on=date(2026, 1, 1),
    )
    assert deposits.balances() == [(active_lease.id, active_lease.code, 250_000)]
