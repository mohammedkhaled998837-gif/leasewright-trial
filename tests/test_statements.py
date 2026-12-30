"""Lease statements: opening balance, lines, and the arithmetic that must add up."""

from __future__ import annotations

import json as _json
from datetime import date
from pathlib import Path

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.db.connection import Database
from leasewright.errors import NotFound
from leasewright.models.enums import InvoiceStatus
from leasewright.models.lease import Lease
from leasewright.models.money_docs import Invoice
from leasewright.service.invoicing import InvoiceService
from leasewright.service.statements import StatementService
from leasewright.service.write_off import WriteOffService
from leasewright.store.billing import InvoiceStore
from leasewright.store.payments import PaymentStore
from test_cli import run_cli, seed

STAMP = "2026-01-01T09:00:00+02:00"
YEAR = Period(date(2026, 1, 1), date(2026, 12, 31))


@pytest.fixture
def service(database: Database, audit: AuditTrail) -> StatementService:
    return StatementService(database, audit)


def issue_month(database: Database, audit: AuditTrail, lease_code: str, day: date) -> Invoice:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=lease_code, day=day, actor="trial", occurred_at=STAMP
    )
    return InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)


def test_an_empty_statement_is_zeroes(service: StatementService, active_lease: Lease) -> None:
    statement = service.build(lease_code=active_lease.code, period=YEAR)
    assert statement.opening_balance_cents == 0
    assert statement.billed_cents == 0
    assert statement.closing_balance_cents == 0
    assert statement.lines == ()


def test_a_statement_lists_invoices_and_payments(
    service: StatementService,
    database: Database,
    audit: AuditTrail,
    active_lease: Lease,
) -> None:
    issue_month(database, audit, active_lease.code, date(2026, 1, 10))
    PaymentStore(database, audit).record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=100_000,
    )
    statement = service.build(lease_code=active_lease.code, period=YEAR)
    assert statement.billed_cents == 300_000
    assert statement.paid_cents == 100_000
    assert statement.closing_balance_cents == 200_000
    assert [line.description.split(" ")[0] for line in statement.lines] == ["invoice", "payment"]


def test_the_opening_balance_carries_earlier_activity(
    service: StatementService,
    database: Database,
    audit: AuditTrail,
    active_lease: Lease,
) -> None:
    issue_month(database, audit, active_lease.code, date(2026, 1, 10))
    february = Period(date(2026, 2, 1), date(2026, 2, 28))
    statement = service.build(lease_code=active_lease.code, period=february)
    assert statement.opening_balance_cents == 300_000
    assert statement.billed_cents == 0
    assert statement.closing_balance_cents == 300_000


def test_a_voided_invoice_is_left_out(
    service: StatementService,
    database: Database,
    audit: AuditTrail,
    active_lease: Lease,
) -> None:
    invoice = issue_month(database, audit, active_lease.code, date(2026, 1, 10))
    InvoiceStore(database, audit).set_status(
        invoice.id, InvoiceStatus.VOID, actor="trial", occurred_at=STAMP
    )
    statement = service.build(lease_code=active_lease.code, period=YEAR)
    assert statement.billed_cents == 0


def test_the_statement_adds_up(
    service: StatementService,
    database: Database,
    audit: AuditTrail,
    active_lease: Lease,
) -> None:
    issue_month(database, audit, active_lease.code, date(2026, 1, 10))
    issue_month(database, audit, active_lease.code, date(2026, 2, 10))
    PaymentStore(database, audit).record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 2, 15),
        amount_cents=250_000,
    )
    statement = service.build(lease_code=active_lease.code, period=YEAR)
    assert (
        statement.opening_balance_cents + statement.billed_cents - statement.paid_cents
        == statement.closing_balance_cents
    )


def test_a_statement_for_an_unknown_lease_is_refused(service: StatementService) -> None:
    with pytest.raises(NotFound):
        service.build(lease_code="NOPE", period=YEAR)


def test_an_adjustment_appears_as_a_credit_with_a_running_balance(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    store = InvoiceStore(database, audit)
    store.issue(invoice.id, actor="trial", occurred_at=STAMP)
    # A credit is negative, as the CLI documents it: `--amount-cents -50000`.
    store.adjust(
        invoice.id,
        amount_cents=-50_000,
        reason="service charge error",
        actor="trial",
        occurred_at="2026-01-20T09:00:00+02:00",
    )
    statement = StatementService(database, audit).build(
        lease_code=active_lease.code, period=Period(date(2026, 1, 1), date(2026, 1, 31))
    )
    credit = next(line for line in statement.lines if line.description.startswith("credit note"))
    assert credit.amount_cents == -50_000
    assert "service charge error" in credit.description
    # The balance after the credit is the invoice less the credit, and the
    # statement's closing balance agrees with the last line.
    assert credit.balance_cents == statement.lines[-1].balance_cents
    assert statement.closing_balance_cents == statement.lines[-1].balance_cents


def test_a_written_off_debt_leaves_the_statement(
    service: StatementService, active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """The statement and the invoice must not disagree about what is still owed.

    A write-off clears the receivable without any money arriving, so a statement that only
    counts bills, payments and credits keeps showing a debt the business has given up on.
    """
    issue_month(database, audit, active_lease.code, date(2026, 1, 10))
    WriteOffService(database, audit).write_off(
        number="L-1/2026-01",
        amount_cents=120_000,
        reason="collection closed",
        actor="trial",
        occurred_at=STAMP,
    )

    statement = service.build(lease_code=active_lease.code, period=YEAR)

    assert statement.billed_cents == 300_000
    assert statement.written_off_cents == 120_000
    assert statement.closing_balance_cents == 180_000
    assert statement.lines[-1].amount_cents == -120_000
    assert statement.lines[-1].balance_cents == statement.closing_balance_cents
    assert sum(line.amount_cents for line in statement.lines) == statement.closing_balance_cents


def test_the_opening_balance_carries_a_write_off_from_before_the_period(
    service: StatementService, active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """A debt written off in January is not owed in February, so February opens without it."""
    issue_month(database, audit, active_lease.code, date(2026, 1, 10))
    WriteOffService(database, audit).write_off(
        number="L-1/2026-01",
        amount_cents=120_000,
        reason="collection closed",
        actor="trial",
        occurred_at="2026-01-20T09:00:00+02:00",
    )

    february = service.build(
        lease_code=active_lease.code, period=Period(date(2026, 2, 1), date(2026, 2, 28))
    )

    assert february.opening_balance_cents == 180_000
    assert february.written_off_cents == 0
    assert february.closing_balance_cents == 180_000


def test_the_opening_balance_puts_back_a_write_off_reversed_before_the_period(
    service: StatementService, active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """Reversed in January, owed again in February: the opening balance has to say so."""
    issue_month(database, audit, active_lease.code, date(2026, 1, 10))
    write_off = WriteOffService(database, audit)
    write_off.write_off(
        number="L-1/2026-01",
        amount_cents=120_000,
        reason="collection closed",
        actor="trial",
        occurred_at="2026-01-20T09:00:00+02:00",
    )
    write_off.reverse(
        number="L-1/2026-01",
        reason="paid after all",
        actor="trial",
        occurred_at="2026-01-25T09:00:00+02:00",
    )

    february = service.build(
        lease_code=active_lease.code, period=Period(date(2026, 2, 1), date(2026, 2, 28))
    )

    assert february.opening_balance_cents == 300_000
    assert february.closing_balance_cents == 300_000


def test_a_refund_appears_on_the_statement(
    service: StatementService, active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """Money sent back to the tenant is a movement the tenant can see.

    The statement counted the whole payment, so an overpayment left the tenant's balance in
    credit; the refund that cleared the credit was nowhere on the page.
    """
    issue_month(database, audit, active_lease.code, date(2026, 1, 10))
    payment = PaymentStore(database, audit).record(
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=400_000,
        method="bank_transfer",
        actor="trial",
        occurred_at=STAMP,
    )
    PaymentStore(database, audit).refund(
        payment.id,
        amount_cents=100_000,
        reason="tenant overpaid",
        actor="trial",
        occurred_at="2026-01-25T09:00:00+02:00",
    )

    statement = service.build(lease_code=active_lease.code, period=YEAR)

    assert statement.paid_cents == 400_000
    assert statement.refunded_cents == 100_000
    assert statement.closing_balance_cents == 0
    assert statement.lines[-1].amount_cents == 100_000
    assert statement.lines[-1].balance_cents == 0


def test_the_statement_command_shows_the_refund(tmp_path: Path) -> None:
    """The page a tenant is sent names the money that went back to them."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    recorded = run_cli(
        runner,
        db_path,
        "--json",
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        "2026-02-01",
        "--amount-cents",
        "100000",
        "--method",
        "cash",
    )
    assert recorded.exit_code == 0, recorded.output
    payment_id = str(_json.loads(recorded.output)["payment"]["id"])
    refunded = run_cli(
        runner,
        db_path,
        "payment",
        "refund",
        payment_id,
        "--amount-cents",
        "100000",
        "--reason",
        "returned in full",
    )
    assert refunded.exit_code == 0, refunded.output
    page = run_cli(
        runner,
        db_path,
        "report",
        "tenant-statement",
        "--lease",
        "L-1",
        "--from",
        "2026-12-01",
        "--to",
        "2026-12-31",
    )
    assert page.exit_code == 0, page.output
    assert "refunded" in page.output
    assert "returned in full" in page.output
