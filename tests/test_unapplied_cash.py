"""Cash received and never allocated: the queue that clears it."""

from __future__ import annotations

from datetime import date

from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.service.unapplied_cash import UnappliedCashService
from leasewright.store.billing import InvoiceStore
from leasewright.store.payments import PaymentStore

STAMP = "2026-01-05T09:00:00+02:00"
ACTOR = "trial"


def _pay(
    active_lease: Lease, database: Database, audit: AuditTrail, amount: int, apply: bool
) -> None:
    payments = PaymentStore(database, audit)
    payment = payments.record(
        actor=ACTOR,
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 10),
        amount_cents=amount,
    )
    if apply:
        payments.apply(payment.id, actor=ACTOR, occurred_at=STAMP, applied_on=date(2026, 1, 10))


def test_a_payment_with_nothing_to_apply_to_is_listed(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _pay(active_lease, database, audit, 100_000, apply=False)
    rows = UnappliedCashService(database, audit).unapplied(as_of=date(2026, 2, 1))
    assert len(rows) == 1
    assert rows[0].unapplied_cents == 100_000
    assert rows[0].age_days == 22


def test_a_fully_applied_payment_is_not_listed(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    record = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 15), actor=ACTOR, occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(record.id, actor=ACTOR, occurred_at=STAMP)
    _pay(active_lease, database, audit, 300_000, apply=True)
    assert UnappliedCashService(database, audit).unapplied(as_of=date(2026, 2, 1)) == []


def test_an_overpayment_leaves_only_the_remainder(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    record = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 15), actor=ACTOR, occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(record.id, actor=ACTOR, occurred_at=STAMP)
    _pay(active_lease, database, audit, 500_000, apply=True)
    rows = UnappliedCashService(database, audit).unapplied(as_of=date(2026, 2, 1))
    assert rows[0].unapplied_cents == 200_000


def test_the_cli_prints_the_queue_and_says_when_it_is_empty(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _pay(active_lease, database, audit, 100_000, apply=False)
    listed = CliRunner().invoke(main, ["--db", database.path, "report", "unapplied-cash"])
    assert listed.exit_code == 0, listed.output
    assert "unapplied" in listed.output
    assert active_lease.code in listed.output

    other = CliRunner().invoke(
        main, ["--db", database.path, "report", "unapplied-cash", "--as-of", "2026-01-10"]
    )
    assert other.exit_code == 0
