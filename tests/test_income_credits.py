"""Income for a month is what the month earned, credits included.

A credit note is negative revenue for the period whose bill it corrects. The monthly figure
counted the invoice lines only, so a month with a 300,000 bill and a 100,000 credit reported
300,000 of income - and disagreed with the owner statement, which nets the credit.

By charge code the credit cannot be attributed to one code, and the report says so rather
than spreading it across codes it does not belong to.
"""

from __future__ import annotations

from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.models.lease import Lease
from leasewright.service.income import IncomeService
from leasewright.service.invoicing import InvoiceService
from leasewright.store.billing import InvoiceStore

STAMP = "2026-01-05T09:00:00+02:00"


@pytest.fixture
def credited(active_lease: Lease, database: Database, audit: AuditTrail) -> int:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    InvoiceStore(database, audit).adjust(
        invoice.id,
        amount_cents=-100_000,
        reason="part of the January bill was wrong",
        actor="trial",
        occurred_at=STAMP,
    )
    return invoice.total_cents


def test_the_month_nets_the_credit(credited: int, database: Database, audit: AuditTrail) -> None:
    months = IncomeService(database, audit).monthly(
        period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    assert months == [("2026-01", credited - 100_000)]


def test_a_month_without_credits_is_unchanged(database: Database, audit: AuditTrail) -> None:
    months = IncomeService(database, audit).monthly(
        period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    assert months == []


def test_the_charge_code_view_still_reports_the_lines_it_can_attribute(
    credited: int, database: Database, audit: AuditTrail
) -> None:
    rows = IncomeService(database, audit).by_charge_code(
        period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    assert [row.charge_code for row in rows] == ["ADJUSTMENT", "RENT"]
    assert rows[0].exempt_cents == -100_000
    assert rows[1].exempt_cents == credited
    assert sum(row.total_cents for row in rows) == 200_000
