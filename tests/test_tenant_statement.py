"""A lease statement has to add up: opening + billed - paid - credited = closing.

The bug this pins: a credit note from an earlier period used to be left out of the
opening balance, so the statement's own numbers did not reconcile.
"""

from __future__ import annotations

import csv
import io
from datetime import date
from pathlib import Path

from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.io.exports import STATEMENT_LINE_COLUMNS as STATEMENT_COLUMNS
from leasewright.io.exports import statement_csv
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.service.statements import StatementService
from leasewright.store.billing import InvoiceStore
from leasewright.store.payments import PaymentStore

STAMP = "2026-01-05T09:00:00+02:00"
ACTOR = "trial"


def _invoice(active_lease: Lease, database: Database, audit: AuditTrail, day: date) -> str:
    record = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=day, actor=ACTOR, occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(record.id, actor=ACTOR, occurred_at=STAMP)
    return record.number


def test_the_identity_holds_for_a_plain_month(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _invoice(active_lease, database, audit, date(2026, 1, 15))
    PaymentStore(database, audit).record(
        actor=ACTOR,
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=100_000,
    )
    statement = StatementService(database, audit).build(
        lease_code=active_lease.code, period=Period(date(2026, 1, 1), date(2026, 1, 31))
    )
    assert (
        statement.opening_balance_cents
        + statement.billed_cents
        - statement.paid_cents
        - statement.credited_cents
        == statement.closing_balance_cents
    )
    assert statement.lines[-1].balance_cents == statement.closing_balance_cents


def test_a_credit_from_an_earlier_period_reaches_the_opening_balance(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """The defect this file exists for: the opening ignored earlier credits."""
    number = _invoice(active_lease, database, audit, date(2026, 1, 15))
    store = InvoiceStore(database, audit)
    store.adjust(
        store.by_number(number).id,
        amount_cents=-50_000,
        reason="goodwill",
        actor=ACTOR,
        occurred_at="2026-01-20T09:00:00+02:00",
    )
    _invoice(active_lease, database, audit, date(2026, 2, 15))
    statement = StatementService(database, audit).build(
        lease_code=active_lease.code, period=Period(date(2026, 2, 1), date(2026, 2, 28))
    )
    assert statement.opening_balance_cents == 300_000 - 50_000
    assert (
        statement.opening_balance_cents
        + statement.billed_cents
        - statement.paid_cents
        - statement.credited_cents
        == statement.closing_balance_cents
    )


def test_a_credit_inside_the_period_shows_as_a_credit(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    number = _invoice(active_lease, database, audit, date(2026, 1, 15))
    store = InvoiceStore(database, audit)
    store.adjust(
        store.by_number(number).id,
        amount_cents=-10_000,
        reason="goodwill",
        actor=ACTOR,
        occurred_at="2026-01-20T09:00:00+02:00",
    )
    statement = StatementService(database, audit).build(
        lease_code=active_lease.code, period=Period(date(2026, 1, 1), date(2026, 1, 31))
    )
    assert statement.credited_cents == 10_000
    assert statement.closing_balance_cents == 300_000 - 10_000
    assert any("credit note" in line.description for line in statement.lines)


def test_the_spreadsheet_carries_the_running_balance(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _invoice(active_lease, database, audit, date(2026, 1, 15))
    statement = StatementService(database, audit).build(
        lease_code=active_lease.code, period=Period(date(2026, 1, 1), date(2026, 1, 31))
    )
    rows = list(csv.DictReader(io.StringIO(statement_csv(statement))))
    assert list(rows[0]) == list(STATEMENT_COLUMNS)
    assert rows[-1]["balance_cents"] == str(statement.closing_balance_cents)


def test_the_cli_prints_the_statement_and_its_totals(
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
            "tenant-statement",
            "--lease",
            active_lease.code,
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "opening" in result.output
    assert "credited" in result.output
    assert "closing" in result.output


def test_the_cli_writes_the_spreadsheet(
    active_lease: Lease, database: Database, audit: AuditTrail, tmp_path: Path
) -> None:
    _invoice(active_lease, database, audit, date(2026, 1, 15))
    target = tmp_path / "statement.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "--actor",
            ACTOR,
            "report",
            "tenant-statement",
            "--lease",
            active_lease.code,
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
            "--csv",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text(encoding="utf-8").startswith("date,reference")
