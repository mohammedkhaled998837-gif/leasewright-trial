"""The cash position is the statement, read once and answered in one place.

A manager asks one question at month end and the tool answered it in four reports. This
command is the answer, and it is built from the owner statement so the two can never
disagree - the test compares every figure against the statement for the same window.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.models.enums import PaymentMethod
from leasewright.models.lease import Lease
from leasewright.service.cash_position import CashPositionService
from leasewright.service.invoicing import InvoiceService
from leasewright.service.owner_distribution import OwnerDistributionService
from leasewright.service.owner_statement import OwnerStatementService
from leasewright.store.billing import InvoiceStore
from leasewright.store.payments import PaymentStore

STAMP = "2026-01-05T09:00:00+02:00"
JANUARY = Period(date(2026, 1, 1), date(2026, 1, 31))


@pytest.fixture
def month_end(active_lease: Lease, database: Database, audit: AuditTrail) -> None:
    """A January invoice, a partial credit, a payment and a distribution."""
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    InvoiceStore(database, audit).adjust(
        invoice.id,
        amount_cents=-20_000,
        reason="part of the bill was wrong",
        actor="trial",
        occurred_at=STAMP,
    )
    payment = PaymentStore(database, audit).record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=200_000,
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


def test_every_figure_is_the_statement_figure(
    month_end: None, database: Database, audit: AuditTrail
) -> None:
    position = CashPositionService(database, audit).build(property_code="P1", period=JANUARY)
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=JANUARY.start, period_end=JANUARY.end
    )
    assert position.billed_cents == statement.billed_cents
    assert position.credited_cents == statement.credited_cents
    assert position.collected_cents == statement.collected_cents
    assert position.uncollected_cents == statement.uncollected_cents
    assert position.distributed_cents == statement.distributed_cents
    assert position.undistributed_cents == statement.undistributed_cents
    assert position.deposits_held_cents == statement.deposits_held_cents
    assert position.arrears_cents == statement.arrears_cents


def test_the_figures_add_up(month_end: None, database: Database, audit: AuditTrail) -> None:
    position = CashPositionService(database, audit).build(property_code="P1", period=JANUARY)
    assert position.net_billed_cents == position.billed_cents - 20_000
    assert position.uncollected_cents == position.net_billed_cents - position.collected_cents
    assert position.undistributed_cents == (position.collected_cents - position.distributed_cents)


def test_the_command_answers_from_the_parser(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            str(tmp_path / "roll.db"),
            "--actor",
            "trial",
            "report",
            "cash",
            "--property",
            "P1",
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
        ],
    )
    assert result.exit_code == 2, result.output
    assert "E_NOT_FOUND" in result.stderr
