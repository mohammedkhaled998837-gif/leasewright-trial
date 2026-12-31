"""Percentage rent beside the monthly rent, and a sales figure corrected after both.

Breakpoint 10,000.00 and 6%. Sales of 15,000.00 bill 300.00; audited sales of 14,000.00 bill
240.00, so the correction is worth 60.00 to the tenant on the day it is made.
"""

from __future__ import annotations

from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.db.connection import Database
from leasewright.errors import Conflict, NotFound, UnusableInput
from leasewright.models.enums import InvoiceStatus
from leasewright.models.lease import Lease
from leasewright.service.billing_gaps import BillingGapService
from leasewright.service.invoicing import InvoiceService
from leasewright.service.percentage_rent_billing import (
    PercentageRentBill,
    PercentageRentBillingService,
)
from leasewright.service.percentage_rent_portfolio import PercentageRentPortfolioService
from leasewright.service.register import RegisterService
from leasewright.store.billing import InvoiceStore
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.percentage_rent import PercentageRentStore
from leasewright.store.periods import PeriodStore

JANUARY = Period(date(2026, 1, 1), date(2026, 1, 31))
JAN_END = "2026-01-31T10:00:00+02:00"
FEB_3 = "2026-02-03T10:00:00+02:00"
FEB_10 = "2026-02-10T10:00:00+02:00"


@pytest.fixture
def sales(database: Database, audit: AuditTrail, active_lease: Lease) -> PercentageRentStore:
    ChargeCodeStore(database, audit).create(
        actor="trial",
        occurred_at=JAN_END,
        code="PCT",
        name="Percentage rent",
        kind="percentage_rent",
    )
    store = PercentageRentStore(database, audit)
    store.set_term(
        actor="trial",
        occurred_at=JAN_END,
        lease_id=active_lease.id,
        breakpoint_cents=1_000_000,
        rate_bp=600,
    )
    store.record_sales(
        actor="trial",
        occurred_at=JAN_END,
        lease_id=active_lease.id,
        period=JANUARY,
        gross_sales_cents=1_500_000,
    )
    return store


def _bill(
    database: Database, audit: AuditTrail, lease: Lease, stamp: str, day: date | None = None
) -> PercentageRentBill:
    return PercentageRentBillingService(database, audit).bill(
        lease_code=lease.code,
        day=day or date.fromisoformat(stamp[:10]),
        apply=True,
        actor="trial",
        occurred_at=stamp,
    )


def _rent(database: Database, audit: AuditTrail, lease: Lease, day: date, stamp: str) -> str:
    return (
        InvoiceService(database, audit)
        .generate_for_lease(lease_code=lease.code, day=day, actor="trial", occurred_at=stamp)
        .number
    )


@pytest.mark.parametrize("rent_first", [True, False])
def test_the_year_and_the_month_it_starts_in_are_both_billed(
    database: Database,
    audit: AuditTrail,
    active_lease: Lease,
    sales: PercentageRentStore,
    rent_first: bool,
) -> None:
    """The lease year starts on the first day of January's rent bill; neither blocks the other."""
    if rent_first:
        rent = _rent(database, audit, active_lease, date(2026, 1, 1), JAN_END)
    raised = _bill(database, audit, active_lease, JAN_END)
    if not rent_first:
        gaps = BillingGapService(database, audit).rows(day=date(2026, 1, 31))
        assert [row.lease_code for row in gaps] == [active_lease.code]
        rent = _rent(database, audit, active_lease, date(2026, 1, 1), JAN_END)
    assert raised.adjustment_cents == 30_000
    assert raised.invoice_number == f"{rent}-PR"


def test_a_late_percentage_bill_stands_on_its_own_day(
    database: Database, audit: AuditTrail, active_lease: Lease, sales: PercentageRentStore
) -> None:
    """January is closed on 3 February; the bill raised on 10 February belongs to February."""
    _rent(database, audit, active_lease, date(2026, 1, 1), JAN_END)
    register = RegisterService(database, audit)
    january = register.register(from_date=JANUARY.start, to_date=JANUARY.end)
    PeriodStore(database, audit).close(month="2026-01", actor="trial", occurred_at=FEB_3)
    raised = _bill(database, audit, active_lease, FEB_10, day=date(2026, 1, 31))
    invoices = InvoiceStore(database, audit)
    late = invoices.by_number(str(raised.invoice_number))
    invoices.issue(late.id, actor="trial", occurred_at=FEB_10)
    assert register.register(from_date=JANUARY.start, to_date=JANUARY.end) == january
    february = register.register(from_date=date(2026, 2, 1), to_date=date(2026, 2, 28))
    assert [row.invoices for row in february] == [1]


def test_corrected_sales_credit_the_difference_and_leave_january_alone(
    database: Database, audit: AuditTrail, active_lease: Lease, sales: PercentageRentStore
) -> None:
    raised = _bill(database, audit, active_lease, JAN_END)
    portfolio = PercentageRentPortfolioService(database, audit)
    january = portfolio.rows(day=JANUARY.end)
    sales.correct_sales(
        actor="trial",
        occurred_at=FEB_10,
        lease_id=active_lease.id,
        period=JANUARY,
        gross_sales_cents=1_400_000,
        reason="audited figure",
    )
    corrected = _bill(database, audit, active_lease, FEB_10)
    assert (corrected.invoice_number, corrected.adjustment_cents) == (raised.invoice_number, -6_000)
    assert _bill(database, audit, active_lease, FEB_10).adjustment_cents == 0
    assert portfolio.rows(day=JANUARY.end) == january
    assert [(r.sales_cents, r.billed_cents) for r in january] == [(1_500_000, 30_000)]
    now = portfolio.rows(day=date(2026, 2, 28))
    assert [(r.sales_cents, r.billed_cents) for r in now] == [(1_400_000, 24_000)]


def test_a_second_correction_keeps_what_each_day_knew(
    database: Database, audit: AuditTrail, active_lease: Lease, sales: PercentageRentStore
) -> None:
    for stamp, cents in ((FEB_3, 1_400_000), (FEB_10, 1_300_000)):
        sales.correct_sales(
            actor="trial",
            occurred_at=stamp,
            lease_id=active_lease.id,
            period=JANUARY,
            gross_sales_cents=cents,
            reason="recount",
        )
    known = [
        sales.assess(active_lease.id, day=day, known_on=day).cumulative_sales_cents
        for day in (date(2026, 1, 31), date(2026, 2, 3), date(2026, 2, 10))
    ]
    assert known == [1_500_000, 1_400_000, 1_300_000]


def test_a_voided_percentage_bill_is_billed_again_in_full(
    database: Database, audit: AuditTrail, active_lease: Lease, sales: PercentageRentStore
) -> None:
    raised = _bill(database, audit, active_lease, JAN_END)
    invoices = InvoiceStore(database, audit)
    first = invoices.by_number(str(raised.invoice_number))
    invoices.set_status(first.id, InvoiceStatus.VOID, actor="trial", occurred_at=FEB_3)
    again = _bill(database, audit, active_lease, FEB_10)
    assert again.adjustment_cents == 30_000
    assert again.invoice_number == f"{raised.invoice_number}-R"


def test_a_correction_needs_a_filed_period_a_new_figure_and_a_reason(
    active_lease: Lease, sales: PercentageRentStore
) -> None:
    def correct(period: Period, cents: int, reason: str = "recount") -> None:
        sales.correct_sales(
            actor="trial",
            occurred_at=FEB_10,
            lease_id=active_lease.id,
            period=period,
            gross_sales_cents=cents,
            reason=reason,
        )

    with pytest.raises(NotFound):
        correct(Period(date(2026, 2, 1), date(2026, 2, 28)), 100)
    with pytest.raises(Conflict):
        correct(JANUARY, 1_500_000)
    with pytest.raises(UnusableInput):
        correct(JANUARY, -1)
    with pytest.raises(UnusableInput):
        correct(JANUARY, 100, reason=" ")
