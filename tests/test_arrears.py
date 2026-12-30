"""Arrears per lease: one line per tenant, the oldest unpaid invoice, and the last payment."""

from __future__ import annotations

import csv
import io
from collections.abc import Callable
from datetime import date

from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.io.exports import ARREARS_COLUMNS, arrears_csv
from leasewright.models.lease import Lease
from leasewright.service.arrears import ArrearsService, total_outstanding
from leasewright.service.invoicing import InvoiceService
from leasewright.store.billing import InvoiceStore
from leasewright.store.leases import LeaseStore
from leasewright.store.payments import PaymentStore

STAMP = "2026-01-05T09:00:00+02:00"
ACTOR = "trial"


def _invoice(active_lease: Lease, database: Database, audit: AuditTrail, day: date) -> None:
    record = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=day, actor=ACTOR, occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(record.id, actor=ACTOR, occurred_at=STAMP)


def test_a_lease_with_two_open_invoices_is_one_row(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _invoice(active_lease, database, audit, date(2026, 1, 15))
    _invoice(active_lease, database, audit, date(2026, 2, 15))
    rows = ArrearsService(database, audit).by_lease(as_of=date(2026, 3, 5))
    assert len(rows) == 1
    assert rows[0].open_invoices == 2
    assert rows[0].outstanding_cents == 600_000
    assert rows[0].oldest_due == date(2026, 1, 31)
    assert rows[0].days_late == (date(2026, 3, 5) - date(2026, 1, 31)).days


def test_a_fully_paid_lease_is_not_in_arrears(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _invoice(active_lease, database, audit, date(2026, 1, 15))
    payments = PaymentStore(database, audit)
    payment = payments.record(
        actor=ACTOR,
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=300_000,
    )
    payments.apply(payment.id, actor=ACTOR, occurred_at=STAMP, applied_on=date(2026, 1, 20))
    assert ArrearsService(database, audit).by_lease(as_of=date(2026, 3, 5)) == []


def test_the_last_payment_date_comes_from_the_payments(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _invoice(active_lease, database, audit, date(2026, 1, 15))
    payments = PaymentStore(database, audit)
    payment = payments.record(
        actor=ACTOR,
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=100_000,
    )
    payments.apply(payment.id, actor=ACTOR, occurred_at=STAMP, applied_on=date(2026, 1, 20))
    rows = ArrearsService(database, audit).by_lease(as_of=date(2026, 3, 5))
    assert rows[0].last_paid_on == date(2026, 1, 20)
    assert rows[0].outstanding_cents == 200_000


def test_a_lease_that_never_paid_says_so(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _invoice(active_lease, database, audit, date(2026, 1, 15))
    rows = ArrearsService(database, audit).by_lease(as_of=date(2026, 3, 5))
    assert rows[0].last_paid_on is None


def test_the_total_is_the_sum_of_the_rows(
    active_lease: Lease,
    make_lease: Callable[..., Lease],
    portfolio: dict[str, int],
    database: Database,
    audit: AuditTrail,
) -> None:
    second = make_lease(code="L-2", unit_id=portfolio["unit_b"])
    LeaseStore(database, audit).set_status(second.id, "active", actor=ACTOR, occurred_at=STAMP)
    _invoice(active_lease, database, audit, date(2026, 1, 15))
    record = InvoiceService(database, audit).generate_for_lease(
        lease_code=second.code, day=date(2026, 1, 15), actor=ACTOR, occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(record.id, actor=ACTOR, occurred_at=STAMP)
    rows = ArrearsService(database, audit).by_lease(as_of=date(2026, 3, 5))
    assert len(rows) == 2
    assert total_outstanding(rows) == sum(row.outstanding_cents for row in rows)


def test_the_spreadsheet_has_the_columns_and_the_dates(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _invoice(active_lease, database, audit, date(2026, 1, 15))
    text = arrears_csv(database, audit, as_of=date(2026, 3, 5))
    rows = list(csv.DictReader(io.StringIO(text)))
    assert list(rows[0]) == list(ARREARS_COLUMNS)
    assert rows[0]["oldest_due"] == "2026-01-31"
    assert rows[0]["last_paid_on"] == ""


def test_the_cli_prints_the_rows_and_the_total(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _invoice(active_lease, database, audit, date(2026, 1, 15))
    result = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "--actor",
            ACTOR,
            "report",
            "arrears",
            "--as-of",
            "2026-03-05",
        ],
    )
    assert result.exit_code == 0, result.output
    assert active_lease.code in result.output
    assert "total owed" in result.output


def test_the_cli_says_so_when_nothing_is_owed(database: Database) -> None:
    result = CliRunner().invoke(main, ["--db", database.path, "report", "arrears"])
    assert result.exit_code == 0, result.output
    assert "nothing in arrears" in result.output
