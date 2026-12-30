"""Percentage rent: lease years, cumulative sales and the monthly adjustment."""

from __future__ import annotations

from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.db.connection import Database
from leasewright.domain.percentage_rent import (
    SalesReport,
    Term,
    compute,
    lease_year_for,
    month_of,
)
from leasewright.errors import RuleViolation, UnusableInput
from leasewright.models.lease import Lease
from leasewright.service.percentage_rent_billing import PercentageRentBillingService
from leasewright.service.percentage_rent_portfolio import PercentageRentPortfolioService
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.percentage_rent import PercentageRentStore

STAMP = "2026-01-01T09:00:00+02:00"


def term(**overrides: int) -> Term:
    payload: dict[str, int] = {
        "lease_id": 1,
        "breakpoint_cents": 5_000_000,
        "rate_bp": 600,
        "lease_year_start_month": 1,
    }
    payload.update(overrides)
    return Term(
        lease_id=int(payload["lease_id"]),
        breakpoint_cents=int(payload["breakpoint_cents"]),
        rate_bp=int(payload["rate_bp"]),
        lease_year_start_month=int(payload["lease_year_start_month"]),
    )


def report(month: int, sales: int, *, lease_id: int = 1) -> SalesReport:
    return SalesReport(
        lease_id=lease_id,
        period=Period(date(2026, month, 1), month_of(date(2026, month, 1)).end),
        gross_sales_cents=sales,
    )


def test_the_lease_year_calendar_year_matches_the_lease() -> None:
    assert lease_year_for(date(2026, 5, 1), 1) == Period(date(2026, 1, 1), date(2026, 12, 31))


def test_a_lease_year_can_start_mid_year() -> None:
    assert lease_year_for(date(2026, 5, 1), 7) == Period(date(2025, 7, 1), date(2026, 6, 30))
    assert lease_year_for(date(2026, 9, 1), 7) == Period(date(2026, 7, 1), date(2027, 6, 30))


def test_no_percentage_rent_below_the_breakpoint() -> None:
    result = compute(
        term(),
        [report(1, 1_000_000), report(2, 2_000_000)],
        day=date(2026, 3, 1),
        already_billed_cents=0,
    )
    assert result.cumulative_sales_cents == 3_000_000
    assert result.computed_cents == 0
    assert result.adjustment_cents == 0


def test_percentage_rent_applies_only_to_the_excess() -> None:
    result = compute(term(), [report(1, 6_000_000)], day=date(2026, 2, 1), already_billed_cents=0)
    assert result.computed_cents == 60_000
    assert result.adjustment_cents == 60_000


def test_the_adjustment_is_the_difference_from_what_was_billed() -> None:
    result = compute(
        term(),
        [report(1, 6_000_000), report(2, 500_000)],
        day=date(2026, 3, 1),
        already_billed_cents=60_000,
    )
    assert result.computed_cents == 90_000
    assert result.adjustment_cents == 30_000
    assert not result.is_credit


def test_a_revised_downward_year_reports_a_credit() -> None:
    result = compute(
        term(), [report(1, 5_500_000)], day=date(2026, 2, 1), already_billed_cents=60_000
    )
    assert result.computed_cents == 30_000
    assert result.adjustment_cents == -30_000
    assert result.is_credit


def test_a_report_outside_the_lease_year_is_refused() -> None:
    next_january = SalesReport(
        lease_id=1,
        period=Period(date(2027, 1, 1), date(2027, 1, 31)),
        gross_sales_cents=1_000,
    )
    with pytest.raises(RuleViolation):
        compute(term(), [next_january], day=date(2026, 6, 15), already_billed_cents=0)


def test_a_report_for_another_lease_is_refused() -> None:
    with pytest.raises(RuleViolation):
        compute(
            term(), [report(1, 1_000, lease_id=2)], day=date(2026, 2, 1), already_billed_cents=0
        )


def test_a_negative_breakpoint_is_refused() -> None:
    with pytest.raises(UnusableInput):
        term(breakpoint_cents=-1)


def test_a_rate_above_one_hundred_percent_is_refused() -> None:
    with pytest.raises(UnusableInput):
        term(rate_bp=10_001)


def test_an_impossible_lease_year_start_is_refused() -> None:
    with pytest.raises(UnusableInput):
        term(lease_year_start_month=13)


def test_negative_reported_sales_are_refused() -> None:
    with pytest.raises(UnusableInput):
        SalesReport(
            lease_id=1, period=Period(date(2026, 1, 1), date(2026, 1, 31)), gross_sales_cents=-1
        )


def test_a_negative_already_billed_amount_is_refused() -> None:
    with pytest.raises(UnusableInput):
        compute(term(), [], day=date(2026, 1, 1), already_billed_cents=-1)


def test_billing_the_percentage_rent_raises_one_invoice_for_the_year(
    active_lease: Lease,
    database: Database,
    audit: AuditTrail,
    charge_codes: dict[int, object],
) -> None:
    """The assessment's adjustment has to reach the tenant, not only the screen."""
    ChargeCodeStore(database, audit).create(
        actor="trial",
        occurred_at=STAMP,
        code="PCT",
        name="Percentage rent",
        kind="percentage_rent",
    )
    PercentageRentStore(database, audit).set_term(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        breakpoint_cents=10_000_000,
        rate_bp=600,
        lease_year_start_month=1,
    )
    PercentageRentStore(database, audit).record_sales(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        period=Period(date(2026, 1, 1), date(2026, 6, 30)),
        gross_sales_cents=12_000_000,
    )
    service = PercentageRentBillingService(database, audit)
    preview = service.bill(
        lease_code=active_lease.code,
        day=date(2026, 7, 1),
        apply=False,
        actor="trial",
        occurred_at=STAMP,
    )
    assert preview.adjustment_cents == 120_000
    assert preview.applied is False

    applied = service.bill(
        lease_code=active_lease.code,
        day=date(2026, 7, 1),
        apply=True,
        actor="trial",
        occurred_at=STAMP,
    )
    assert applied.applied is True
    assert applied.invoice_number
    assessment = PercentageRentStore(database, audit).assess(active_lease.id, day=date(2026, 7, 1))
    assert assessment.already_billed_cents == 120_000
    assert assessment.adjustment_cents == 0


def test_the_portfolio_view_prices_every_lease_with_a_term(
    active_lease: Lease,
    database: Database,
    audit: AuditTrail,
    charge_codes: dict[int, object],
) -> None:
    """The portfolio question is who is over the breakpoint, and where the money is."""
    store = PercentageRentStore(database, audit)
    store.set_term(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        breakpoint_cents=10_000_000,
        rate_bp=600,
        lease_year_start_month=1,
    )
    store.record_sales(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        period=Period(date(2026, 1, 1), date(2026, 6, 30)),
        gross_sales_cents=12_000_000,
    )
    service = PercentageRentPortfolioService(database, audit)
    rows = service.rows(day=date(2026, 7, 1))
    assert len(rows) == 1
    assert rows[0].lease_code == active_lease.code
    assert rows[0].computed_cents == 120_000
    assert rows[0].owed_cents == 120_000
    assert rows[0].over_breakpoint
    assert service.totals(rows) == (12_000_000, 0, 120_000)
