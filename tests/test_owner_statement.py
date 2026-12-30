"""The owner statement: billed, collected and still owed, from the same rows."""

from __future__ import annotations

import csv
import io
from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.errors import NotFound, UnusableInput
from leasewright.io.exports import OWNER_STATEMENT_COLUMNS as STATEMENT_COLUMNS
from leasewright.io.exports import owner_statement_csv
from leasewright.models.enums import PaymentMethod
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.service.owner_statement import OwnerStatementService
from leasewright.store.billing import InvoiceStore
from leasewright.store.deposits import DepositStore
from leasewright.store.payments import PaymentStore

STAMP = "2026-01-05T09:00:00+02:00"


@pytest.fixture
def billed(active_lease: Lease, database: Database, audit: AuditTrail) -> str:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    return invoice.number


def test_the_statement_reports_what_was_billed_by_charge_code(
    billed: str, database: Database, audit: AuditTrail
) -> None:
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    assert statement.leases_billed == 1
    assert statement.billed_cents > 0
    assert [line.charge_code for line in statement.lines] == ["RENT"]
    assert sum(line.billed_cents for line in statement.lines) == statement.billed_cents


def test_a_payment_reduces_what_is_uncollected_but_not_what_was_billed(
    billed: str, database: Database, audit: AuditTrail
) -> None:
    invoice = InvoiceStore(database, audit).by_number(billed)
    payments = PaymentStore(database, audit)
    payment = payments.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=invoice.lease_id,
        received_on=date(2026, 1, 20),
        amount_cents=100_000,
        method=PaymentMethod.BANK_TRANSFER,
    )
    payments.apply(payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 20))
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    assert statement.billed_cents == invoice.total_cents
    assert statement.collected_cents == 100_000
    assert statement.uncollected_cents == invoice.total_cents - 100_000
    assert statement.arrears_cents == invoice.total_cents - 100_000


def test_deposits_held_are_reported_separately_from_income(
    billed: str, active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    DepositStore(database, audit).record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind="held",
        amount_cents=600_000,
        occurred_on=date(2026, 1, 1),
    )
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    assert statement.deposits_held_cents == 600_000
    assert statement.billed_cents != statement.deposits_held_cents


def test_a_period_with_no_billing_reports_zero_rather_than_failing(
    database: Database, audit: AuditTrail, portfolio: dict[str, int]
) -> None:
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=date(2025, 1, 1), period_end=date(2025, 1, 31)
    )
    assert statement.billed_cents == 0
    assert statement.lines == ()


def test_a_backwards_period_is_refused(database: Database, audit: AuditTrail) -> None:
    with pytest.raises(UnusableInput):
        OwnerStatementService(database, audit).build(
            property_code="P1", period_start=date(2026, 2, 1), period_end=date(2026, 1, 1)
        )


def test_an_unknown_property_is_refused(database: Database, audit: AuditTrail) -> None:
    with pytest.raises(NotFound):
        OwnerStatementService(database, audit).build(
            property_code="NOPE", period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
        )


def test_the_statement_writes_one_row_per_charge_code(
    billed: str, database: Database, audit: AuditTrail
) -> None:
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    text = owner_statement_csv(statement)
    rows = list(csv.DictReader(io.StringIO(text)))
    assert list(rows[0]) == list(STATEMENT_COLUMNS)
    assert [row["charge_code"] for row in rows] == ["RENT"]
    assert int(rows[0]["billed_cents"]) == statement.billed_cents
    # The totals repeat on every row so a filter still shows the period's picture.
    assert int(rows[0]["arrears_cents"]) == statement.arrears_cents
    assert rows[0]["period_start"] == "2026-01-01"


def test_an_empty_period_still_writes_a_row_that_says_so(
    database: Database, audit: AuditTrail, portfolio: dict[str, int]
) -> None:
    statement = OwnerStatementService(database, audit).build(
        property_code="P1", period_start=date(2025, 1, 1), period_end=date(2025, 1, 31)
    )
    rows = list(csv.DictReader(io.StringIO(owner_statement_csv(statement))))
    assert len(rows) == 1
    assert rows[0]["charge_name"] == "nothing billed"
    assert int(rows[0]["billed_cents"]) == 0
