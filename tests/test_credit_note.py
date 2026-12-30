"""A credit note is its own command, and it lands where the tenant sees it."""

from __future__ import annotations

from datetime import date

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.errors import RuleViolation
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.service.statements import StatementService
from leasewright.store.billing import InvoiceStore
from leasewright.store.payments import PaymentStore
from leasewright.store.periods import PeriodStore

STAMP = "2026-01-05T09:00:00+02:00"
ACTOR = "trial"


def _issued(active_lease: Lease, database: Database, audit: AuditTrail) -> str:
    record = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 15), actor=ACTOR, occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(record.id, actor=ACTOR, occurred_at=STAMP)
    return record.number


def _credit(
    database: Database, number: str, amount: int, reason: str = "service charge error"
) -> str:
    return (
        CliRunner()
        .invoke(
            main,
            [
                "--db",
                database.path,
                "--actor",
                ACTOR,
                "invoice",
                "credit-note",
                number,
                "--amount-cents",
                str(amount),
                "--reason",
                reason,
            ],
        )
        .output
    )


def test_a_credit_note_reduces_the_invoice(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    number = _issued(active_lease, database, audit)
    output = _credit(database, number, 50_000)
    assert "credited" in output
    record = InvoiceStore(database, audit).by_number(number)
    assert record.total_cents == 300_000 - 50_000


def test_a_credit_note_cannot_take_the_invoice_below_what_was_paid(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    number = _issued(active_lease, database, audit)
    payments = PaymentStore(database, audit)
    payment = payments.record(
        actor=ACTOR,
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=200_000,
    )
    payments.apply(payment.id, actor=ACTOR, occurred_at=STAMP, applied_on=date(2026, 1, 20))
    result = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "--actor",
            ACTOR,
            "invoice",
            "credit-note",
            number,
            "--amount-cents",
            "150000",
            "--reason",
            "too much",
        ],
    )
    assert result.exit_code != 0


def test_a_credit_note_must_be_a_positive_amount(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    number = _issued(active_lease, database, audit)
    result = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "--actor",
            ACTOR,
            "invoice",
            "credit-note",
            number,
            "--amount-cents",
            "0",
            "--reason",
            "nothing",
        ],
    )
    assert result.exit_code != 0


def test_the_credit_shows_on_the_statement_as_its_own_line(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    number = _issued(active_lease, database, audit)
    store = InvoiceStore(database, audit)
    store.adjust(
        store.by_number(number).id,
        amount_cents=-50_000,
        reason="service charge error",
        actor=ACTOR,
        occurred_at=STAMP,
    )
    statement = StatementService(database, audit).build(
        lease_code=active_lease.code, period=Period(date(2026, 1, 1), date(2026, 1, 31))
    )
    assert statement.credited_cents == 50_000
    assert any("credit note" in line.description for line in statement.lines)
    assert (
        statement.opening_balance_cents
        + statement.billed_cents
        - statement.paid_cents
        - statement.credited_cents
        == statement.closing_balance_cents
    )


def test_a_closed_month_refuses_a_credit_note(
    active_lease: Lease, database: Database, audit: AuditTrail, periods: PeriodStore
) -> None:
    number = _issued(active_lease, database, audit)
    periods.close(actor=ACTOR, occurred_at=STAMP, month="2026-01")
    with pytest.raises(RuleViolation):
        InvoiceStore(database, audit).adjust(
            InvoiceStore(database, audit).by_number(number).id,
            amount_cents=-1000,
            reason="late credit",
            actor=ACTOR,
            occurred_at=STAMP,
        )
