"""Dunning storage: recording a reminder, duplicate protection and the portfolio view."""

from __future__ import annotations

from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.db.connection import Database
from leasewright.errors import Conflict, RuleViolation, UnusableInput
from leasewright.models.enums import InvoiceStatus
from leasewright.models.lease import Lease
from leasewright.models.money_docs import Invoice
from leasewright.service.invoicing import InvoiceService
from leasewright.store.billing import InvoiceStore
from leasewright.store.dunning import DunningStore

STAMP = "2026-01-01T09:00:00+02:00"
JANUARY = Period(date(2026, 1, 1), date(2026, 1, 31))


@pytest.fixture
def dunning(database: Database, audit: AuditTrail) -> DunningStore:
    return DunningStore(database, audit)


@pytest.fixture
def issued(active_lease: Lease, database: Database, audit: AuditTrail) -> Invoice:
    service = InvoiceService(database, audit)
    invoice = service.generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    return InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)


def test_a_reminder_is_recorded_with_its_label(dunning: DunningStore, issued: Invoice) -> None:
    event = dunning.record(
        actor="trial",
        occurred_at=STAMP,
        invoice_id=issued.id,
        level=1,
        sent_on=date(2026, 2, 10),
        note="emailed",
    )
    assert event.label == "reminder"
    assert dunning.for_invoice(issued.id)[0].level == 1


def test_the_same_level_cannot_be_recorded_twice(dunning: DunningStore, issued: Invoice) -> None:
    dunning.record(
        actor="trial", occurred_at=STAMP, invoice_id=issued.id, level=1, sent_on=date(2026, 2, 10)
    )
    with pytest.raises(Conflict):
        dunning.record(
            actor="trial",
            occurred_at=STAMP,
            invoice_id=issued.id,
            level=1,
            sent_on=date(2026, 2, 11),
        )


def test_a_level_outside_the_ladder_is_refused(dunning: DunningStore, issued: Invoice) -> None:
    with pytest.raises(UnusableInput):
        dunning.record(
            actor="trial",
            occurred_at=STAMP,
            invoice_id=issued.id,
            level=9,
            sent_on=date(2026, 2, 10),
        )


def test_a_paid_invoice_needs_no_reminder(
    dunning: DunningStore, issued: Invoice, database: Database, audit: AuditTrail
) -> None:
    InvoiceStore(database, audit).set_status(
        issued.id, InvoiceStatus.PAID, actor="trial", occurred_at=STAMP
    )
    with pytest.raises(RuleViolation):
        dunning.record(
            actor="trial",
            occurred_at=STAMP,
            invoice_id=issued.id,
            level=1,
            sent_on=date(2026, 2, 10),
        )


def test_the_portfolio_view_reports_the_earned_level(
    dunning: DunningStore, issued: Invoice
) -> None:
    rows = dunning.assess_portfolio(today=date(2026, 2, 20))
    assert [row.earned_level for row in rows] == [2]
    assert rows[0].recorded_level == 0
    assert rows[0].needs_action


def test_the_portfolio_view_clears_after_the_reminder_is_recorded(
    dunning: DunningStore, issued: Invoice
) -> None:
    dunning.record(
        actor="trial", occurred_at=STAMP, invoice_id=issued.id, level=2, sent_on=date(2026, 2, 20)
    )
    rows = dunning.assess_portfolio(today=date(2026, 2, 20))
    assert [row.needs_action for row in rows] == [False]


def test_the_portfolio_view_skips_invoices_inside_their_grace(
    dunning: DunningStore, issued: Invoice
) -> None:
    assert dunning.assess_portfolio(today=issued.due_date) == []
