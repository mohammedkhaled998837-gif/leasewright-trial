"""A payment that came back: the applications go, the invoice owes again, reports forget it."""

from __future__ import annotations

from datetime import date

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.errors import RuleViolation, UnusableInput
from leasewright.models.lease import Lease
from leasewright.service.cash_receipts import CashReceiptsService
from leasewright.service.invoicing import InvoiceService
from leasewright.service.statements import StatementService
from leasewright.service.unapplied_cash import UnappliedCashService
from leasewright.store.billing import InvoiceStore
from leasewright.store.payments import PaymentStore

STAMP = "2026-01-05T09:00:00+02:00"
ACTOR = "trial"


def _issued(active_lease: Lease, database: Database, audit: AuditTrail) -> str:
    record = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 15), actor=ACTOR, occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(record.id, actor=ACTOR, occurred_at=STAMP)
    return record.number


def _paid_invoice(
    active_lease: Lease, database: Database, audit: AuditTrail, amount: int = 300_000
) -> tuple[str, int]:
    number = _issued(active_lease, database, audit)
    payments = PaymentStore(database, audit)
    payment = payments.record(
        actor=ACTOR,
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=amount,
    )
    payments.apply(payment.id, actor=ACTOR, occurred_at=STAMP, applied_on=date(2026, 1, 20))
    return number, payment.id


def test_a_reversal_puts_the_invoice_back_to_owing(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    number, payment_id = _paid_invoice(active_lease, database, audit)
    store = InvoiceStore(database, audit)
    assert store.by_number(number).status.value == "paid"

    PaymentStore(database, audit).reverse(
        payment_id, actor=ACTOR, occurred_at=STAMP, reason="cheque bounced"
    )
    record = store.by_number(number)
    assert record.status.value == "issued"
    assert store.outstanding(record.id) == 300_000


def test_a_part_payment_reversal_leaves_the_invoice_part_paid(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    number = _issued(active_lease, database, audit)
    payments = PaymentStore(database, audit)
    first = payments.record(
        actor=ACTOR,
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 20),
        amount_cents=100_000,
    )
    payments.apply(first.id, actor=ACTOR, occurred_at=STAMP, applied_on=date(2026, 1, 20))
    second = payments.record(
        actor=ACTOR,
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 21),
        amount_cents=200_000,
    )
    payments.apply(second.id, actor=ACTOR, occurred_at=STAMP, applied_on=date(2026, 1, 21))

    payments.reverse(second.id, actor=ACTOR, occurred_at=STAMP, reason="returned transfer")
    store = InvoiceStore(database, audit)
    assert store.by_number(number).status.value == "part_paid"
    assert store.outstanding(store.by_number(number).id) == 200_000


def test_a_reversed_payment_leaves_the_cash_reports(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _, payment_id = _paid_invoice(active_lease, database, audit)
    PaymentStore(database, audit).reverse(
        payment_id, actor=ACTOR, occurred_at=STAMP, reason="cheque bounced"
    )
    rows = CashReceiptsService(database, audit).receipts(
        period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    assert [(row.received_on, row.amount_cents) for row in rows] == [
        (date.fromisoformat(STAMP[:10]), -300_000),
        (date(2026, 1, 20), 300_000),
    ]
    assert sum(row.amount_cents for row in rows) == 0
    assert UnappliedCashService(database, audit).unapplied(as_of=date(2026, 2, 1)) == []


def test_reversing_twice_is_refused(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _, payment_id = _paid_invoice(active_lease, database, audit)
    payments = PaymentStore(database, audit)
    payments.reverse(payment_id, actor=ACTOR, occurred_at=STAMP, reason="cheque bounced")
    with pytest.raises(RuleViolation) as caught:
        payments.reverse(payment_id, actor=ACTOR, occurred_at=STAMP, reason="again")
    assert "already reversed" in str(caught.value)


def test_a_reversal_needs_a_reason(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _, payment_id = _paid_invoice(active_lease, database, audit)
    with pytest.raises(UnusableInput):
        PaymentStore(database, audit).reverse(
            payment_id, actor=ACTOR, occurred_at=STAMP, reason="  "
        )


def test_a_reversed_payment_cannot_be_applied_again(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _, payment_id = _paid_invoice(active_lease, database, audit)
    payments = PaymentStore(database, audit)
    payments.reverse(payment_id, actor=ACTOR, occurred_at=STAMP, reason="cheque bounced")
    with pytest.raises(RuleViolation):
        payments.apply(payment_id, actor=ACTOR, occurred_at=STAMP, applied_on=date(2026, 2, 1))


def test_the_statement_still_adds_up_after_a_reversal(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _, payment_id = _paid_invoice(active_lease, database, audit)
    PaymentStore(database, audit).reverse(
        payment_id, actor=ACTOR, occurred_at="2026-01-25T09:00:00+02:00", reason="cheque bounced"
    )
    statement = StatementService(database, audit).build(
        lease_code=active_lease.code, period=Period(date(2026, 1, 1), date(2026, 1, 31))
    )
    assert statement.paid_cents == 0
    assert statement.closing_balance_cents == 300_000
    assert (
        statement.opening_balance_cents
        + statement.billed_cents
        - statement.paid_cents
        - statement.credited_cents
        == statement.closing_balance_cents
    )


def test_the_cli_reverses_with_a_reason(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _, payment_id = _paid_invoice(active_lease, database, audit)
    result = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "--actor",
            ACTOR,
            "payment",
            "reverse",
            str(payment_id),
            "--reason",
            "cheque bounced",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "cheque bounced" in result.output
    assert PaymentStore(database, audit).get(payment_id).is_reversed
