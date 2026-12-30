"""Reminder letters: the words, the amount, and the next rung of the ladder."""

from __future__ import annotations

from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.domain.dunning import DEFAULT_LADDER
from leasewright.errors import RuleViolation
from leasewright.models.enums import PaymentMethod
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.service.letters import LetterService
from leasewright.store.billing import InvoiceStore
from leasewright.store.payments import PaymentStore

STAMP = "2026-01-05T09:00:00+02:00"


@pytest.fixture
def issued(active_lease: Lease, database: Database, audit: AuditTrail) -> str:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    return invoice.number


def test_the_letter_names_the_invoice_the_amount_and_the_days_late(
    issued: str, database: Database, audit: AuditTrail
) -> None:
    notice = LetterService(database, audit).build(
        invoice_number=issued, level=1, as_of=date(2026, 3, 20), ladder=DEFAULT_LADDER
    )
    assert notice.invoice_number == issued
    assert notice.outstanding_cents > 0
    assert issued in notice.body
    assert "day(s) after it fell due" in notice.body
    assert str(notice.days_past_due) in notice.body


def test_the_letter_says_what_happens_next_and_when(
    issued: str, database: Database, audit: AuditTrail
) -> None:
    notice = LetterService(database, audit).build(
        invoice_number=issued, level=1, as_of=date(2026, 3, 20), ladder=DEFAULT_LADDER
    )
    following = DEFAULT_LADDER.next_after(1)
    assert following is not None
    assert notice.next_step_on is not None
    assert following.label in notice.body
    assert notice.next_step_on.isoformat() in notice.body


def test_the_top_of_the_ladder_promises_nothing_further(
    issued: str, database: Database, audit: AuditTrail
) -> None:
    notice = LetterService(database, audit).build(
        invoice_number=issued,
        level=DEFAULT_LADDER.top_level,
        as_of=date(2026, 9, 20),
        ladder=DEFAULT_LADDER,
    )
    assert notice.next_step_on is None
    assert "next step on our collection ladder" not in notice.body
    assert f"level {DEFAULT_LADDER.top_level} of {DEFAULT_LADDER.top_level}" in notice.body


def test_a_level_the_ladder_does_not_have_is_refused(
    issued: str, database: Database, audit: AuditTrail
) -> None:
    with pytest.raises(RuleViolation):
        LetterService(database, audit).build(
            invoice_number=issued, level=9, as_of=date(2026, 3, 20), ladder=DEFAULT_LADDER
        )


def test_a_settled_invoice_has_nothing_to_chase(
    issued: str, database: Database, audit: AuditTrail
) -> None:
    invoice = InvoiceStore(database, audit).by_number(issued)
    payments = PaymentStore(database, audit)
    payment = payments.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=invoice.lease_id,
        received_on=date(2026, 1, 20),
        amount_cents=invoice.total_cents,
        method=PaymentMethod.BANK_TRANSFER,
    )
    payments.apply(payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 20))
    with pytest.raises(RuleViolation):
        LetterService(database, audit).build(
            invoice_number=issued, level=1, as_of=date(2026, 3, 20), ladder=DEFAULT_LADDER
        )
