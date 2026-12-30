"""The spreadsheets carry the same figures as the screens.

Two gaps of the same kind: the owner statement's sheet was written before the statement
learned what the owner was paid, so it silently dropped two columns; and the distributions
had no sheet at all, while every other report has one. A manager who exports the statement
for the accountant must get the numbers the command printed.
"""

from __future__ import annotations

import csv
import io
from datetime import date
from pathlib import Path

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.io.exports import distributions_csv, owner_statement_csv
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
def distributed(active_lease: Lease, database: Database, audit: AuditTrail) -> None:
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
    OwnerDistributionService(database, audit).distribute(
        property_code="P1",
        period=JANUARY,
        management_fee_bp=500,
        reserve_cents=10_000,
        actor="trial",
        occurred_at=STAMP,
    )


def test_the_statement_sheet_carries_what_the_owner_was_paid(
    distributed: None, database: Database, audit: AuditTrail
) -> None:
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=JANUARY.start, period_end=JANUARY.end
    )
    rows = list(csv.DictReader(io.StringIO(owner_statement_csv(statement))))
    assert rows[0]["distributed_cents"] == "275000"
    assert rows[0]["undistributed_cents"] == "25000"


def test_the_distributions_sheet_has_one_row_per_distribution(
    distributed: None, database: Database, audit: AuditTrail
) -> None:
    rows = list(
        csv.DictReader(io.StringIO(distributions_csv(OwnerDistributionService(database, audit))))
    )
    assert len(rows) == 1
    assert rows[0]["property_code"] == "P1"
    assert rows[0]["distributed_cents"] == "275000"
    assert rows[0]["status"] == "paid"


def test_a_reversed_distribution_says_so_in_the_sheet(
    distributed: None, database: Database, audit: AuditTrail
) -> None:
    service = OwnerDistributionService(database, audit)
    service.reverse(service.all()[0].id, reason="wrong account", actor="trial", occurred_at=STAMP)
    rows = list(csv.DictReader(io.StringIO(distributions_csv(service))))
    assert rows[0]["status"] == "reversed"
    assert rows[0]["reversal_reason"] == "wrong account"


def test_the_owner_export_command_writes_the_sheet(tmp_path: Path) -> None:
    target = tmp_path / "distributions.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            str(tmp_path / "roll.db"),
            "--actor",
            "trial",
            "owner",
            "export",
            "--path",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    header = target.read_text(encoding="utf-8").splitlines()[0]
    assert header.startswith("id,property_code,period_start")
