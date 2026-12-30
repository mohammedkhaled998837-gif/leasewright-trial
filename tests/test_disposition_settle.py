"""Settling a terminated lease: the deposit pays the arrears and the rest goes back."""

from __future__ import annotations

from datetime import date

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.errors import RuleViolation
from leasewright.models.lease import Lease
from leasewright.service.disposition import DispositionService
from leasewright.service.invoicing import InvoiceService
from leasewright.store.billing import InvoiceStore
from leasewright.store.deposits import DepositStore
from leasewright.store.leases import LeaseStore

STAMP = "2026-01-05T09:00:00+02:00"
ACTOR = "trial"


def _terminated_lease(database: Database, audit: AuditTrail, lease: Lease) -> Lease:
    return LeaseStore(database, audit).terminate(
        lease.id,
        terminated_on=date(2026, 6, 30),
        reason="tenant moved out",
        actor=ACTOR,
        occurred_at=STAMP,
    )


def _hold(database: Database, audit: AuditTrail, lease_id: int, amount: int) -> None:
    DepositStore(database, audit).record(
        actor=ACTOR,
        occurred_at=STAMP,
        lease_id=lease_id,
        kind="held",
        amount_cents=amount,
        occurred_on=date(2026, 1, 2),
        reason="deposit received",
    )


def _open_invoice(active_lease: Lease, database: Database, audit: AuditTrail) -> None:
    record = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 15), actor=ACTOR, occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(record.id, actor=ACTOR, occurred_at=STAMP)


def test_settling_applies_the_deposit_and_refunds_the_rest(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _hold(database, audit, active_lease.id, 500_000)
    _open_invoice(active_lease, database, audit)
    ended = _terminated_lease(database, audit, active_lease)

    result = DispositionService(database, audit).settle(
        lease_code=ended.code,
        actor=ACTOR,
        occurred_at=STAMP,
        settled_on=date(2026, 7, 5),
    )
    assert result.deposit_balance_cents == 0
    assert result.refund_due_cents == 0
    assert result.deposit_deducted_cents == 300_000
    assert result.arrears_cents == 0


def test_settling_marks_the_invoices_paid(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _hold(database, audit, active_lease.id, 500_000)
    _open_invoice(active_lease, database, audit)
    ended = _terminated_lease(database, audit, active_lease)
    DispositionService(database, audit).settle(
        lease_code=ended.code, actor=ACTOR, occurred_at=STAMP, settled_on=date(2026, 7, 5)
    )
    invoices = InvoiceStore(database, audit)
    open_rows = invoices.open_invoices(lease_id=ended.id)
    assert open_rows == []


def test_a_deposit_smaller_than_the_arrears_leaves_the_tenant_owing(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _hold(database, audit, active_lease.id, 100_000)
    _open_invoice(active_lease, database, audit)
    ended = _terminated_lease(database, audit, active_lease)
    result = DispositionService(database, audit).settle(
        lease_code=ended.code, actor=ACTOR, occurred_at=STAMP, settled_on=date(2026, 7, 5)
    )
    assert result.tenant_owes_cents == 200_000
    # A negative refund due is the documented way to say the deposit ran out.
    assert result.refund_due_cents == -200_000


def test_settling_a_lease_with_no_deposit_is_refused(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _open_invoice(active_lease, database, audit)
    ended = _terminated_lease(database, audit, active_lease)
    with pytest.raises(RuleViolation) as caught:
        DispositionService(database, audit).settle(
            lease_code=ended.code, actor=ACTOR, occurred_at=STAMP, settled_on=date(2026, 7, 5)
        )
    assert "no deposit balance" in str(caught.value)


def test_a_disposition_cannot_be_dated_before_the_termination(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _hold(database, audit, active_lease.id, 500_000)
    ended = _terminated_lease(database, audit, active_lease)
    with pytest.raises(RuleViolation):
        DispositionService(database, audit).settle(
            lease_code=ended.code, actor=ACTOR, occurred_at=STAMP, settled_on=date(2026, 5, 1)
        )


def test_the_cli_settles_only_when_asked(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _hold(database, audit, active_lease.id, 500_000)
    _open_invoice(active_lease, database, audit)
    ended = _terminated_lease(database, audit, active_lease)

    reported = CliRunner().invoke(
        main, ["--db", database.path, "--actor", ACTOR, "lease", "disposition", ended.code]
    )
    assert reported.exit_code == 0, reported.output
    assert "refund due" in reported.output
    assert DepositStore(database, audit).ledger(ended.id).balance_cents == 500_000

    settled = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "--actor",
            ACTOR,
            "lease",
            "disposition",
            ended.code,
            "--apply",
            "--on",
            "2026-07-05",
        ],
    )
    assert settled.exit_code == 0, settled.output
    assert DepositStore(database, audit).ledger(ended.id).balance_cents == 0
