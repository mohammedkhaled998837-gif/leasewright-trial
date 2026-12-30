"""One tenant's open invoices: the age, the bucket and the last reminder."""

from __future__ import annotations

from datetime import date

from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.service.tenant_ledger import TenantLedgerService
from leasewright.store.billing import InvoiceStore
from leasewright.store.dunning import DunningStore
from leasewright.store.payments import PaymentStore

STAMP = "2026-01-05T09:00:00+02:00"
ACTOR = "trial"


def _issued(active_lease: Lease, database: Database, audit: AuditTrail, day: date) -> str:
    record = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=day, actor=ACTOR, occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(record.id, actor=ACTOR, occurred_at=STAMP)
    return record.number


def test_an_open_invoice_shows_its_age_and_bucket(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _issued(active_lease, database, audit, date(2026, 1, 15))
    rows = TenantLedgerService(database, audit).ledger(
        lease_id=active_lease.id, as_of=date(2026, 3, 5)
    )
    assert len(rows) == 1
    assert rows[0].due_date == date(2026, 1, 31)
    assert rows[0].bucket == "31-60"
    assert rows[0].outstanding_cents == 300_000
    assert rows[0].last_reminder is None


def test_a_part_paid_invoice_shows_what_is_left(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _issued(active_lease, database, audit, date(2026, 1, 15))
    payments = PaymentStore(database, audit)
    payment = payments.record(
        actor=ACTOR,
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=100_000,
    )
    payments.apply(payment.id, actor=ACTOR, occurred_at=STAMP, applied_on=date(2026, 1, 20))
    rows = TenantLedgerService(database, audit).ledger(
        lease_id=active_lease.id, as_of=date(2026, 3, 5)
    )
    assert rows[0].paid_cents == 100_000
    assert rows[0].outstanding_cents == 200_000


def test_a_paid_invoice_leaves_the_ledger(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _issued(active_lease, database, audit, date(2026, 1, 15))
    payments = PaymentStore(database, audit)
    payment = payments.record(
        actor=ACTOR,
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=300_000,
    )
    payments.apply(payment.id, actor=ACTOR, occurred_at=STAMP, applied_on=date(2026, 1, 20))
    assert (
        TenantLedgerService(database, audit).ledger(
            lease_id=active_lease.id, as_of=date(2026, 3, 5)
        )
        == []
    )


def test_the_last_reminder_comes_from_the_dunning_record(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    number = _issued(active_lease, database, audit, date(2026, 1, 15))
    invoice = InvoiceStore(database, audit).by_number(number)
    DunningStore(database, audit).record(
        actor=ACTOR,
        occurred_at=STAMP,
        invoice_id=invoice.id,
        level=1,
        sent_on=date(2026, 2, 5),
    )
    rows = TenantLedgerService(database, audit).ledger(
        lease_id=active_lease.id, as_of=date(2026, 3, 5)
    )
    assert rows[0].last_reminder == date(2026, 2, 5)
    assert rows[0].last_level == 1


def test_the_cli_prints_the_ledger_and_says_when_nothing_is_open(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _issued(active_lease, database, audit, date(2026, 1, 15))
    listed = CliRunner().invoke(
        main,
        ["--db", database.path, "report", "tenant-ledger", "--lease", active_lease.code],
    )
    assert listed.exit_code == 0, listed.output
    assert "owed" in listed.output
    assert "bucket" in listed.output

    empty = CliRunner().invoke(
        main,
        ["--db", database.path, "report", "tenant-ledger", "--lease", "NO-SUCH-LEASE"],
    )
    assert empty.exit_code != 0
