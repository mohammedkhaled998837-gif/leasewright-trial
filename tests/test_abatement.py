"""Rent abatement: the window, its arithmetic, and the invoice it reduces."""

from __future__ import annotations

from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period, ProrationBasis
from leasewright.db.connection import Database
from leasewright.domain.abatement import abatement_lines, total_abated
from leasewright.domain.billing import rent_lines
from leasewright.domain.escalations import build_schedule
from leasewright.errors import UnusableInput
from leasewright.models.lease import Abatement, Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.store.billing import InvoiceStore
from leasewright.store.lease_terms import AbatementStore

STAMP = "2026-01-05T09:00:00+02:00"


@pytest.fixture
def abatements(database: Database, audit: AuditTrail) -> AbatementStore:
    return AbatementStore(database, audit)


def _abatement(start: date, end: date, percent_bp: int = 10_000) -> Abatement:
    return Abatement(
        id=1,
        lease_id=1,
        start_date=start,
        end_date=end,
        percent_bp=percent_bp,
        reason="free rent",
        created_at=STAMP,
    )


def _rent(amount: int, period: Period, basis: ProrationBasis = ProrationBasis.ACTUAL_ACTUAL):  # type: ignore[no-untyped-def]
    schedule = build_schedule(
        lease_code="L-1",
        start_date=date(2026, 1, 1),
        base_rent_cents=amount,
        escalations=[],
        term_end=date(2026, 12, 31),
    )
    return rent_lines(schedule=schedule, period=period, basis=basis, charge_code_id=7)


def test_a_full_month_of_free_rent_credits_the_whole_month() -> None:
    period = Period(date(2026, 1, 1), date(2026, 1, 31))
    credits = abatement_lines(
        rent=_rent(310_000, period),
        abatements=[_abatement(date(2026, 1, 1), date(2026, 1, 31))],
        charge_code_id=7,
        basis=ProrationBasis.ACTUAL_ACTUAL,
    )
    assert total_abated(credits) == 310_000
    assert credits[0].amount_cents == -310_000


def test_half_a_month_is_half_the_month_not_half_of_thirty_days() -> None:
    # January has 31 days, so 1-16 January is 16/31 of the month.
    period = Period(date(2026, 1, 1), date(2026, 1, 31))
    credits = abatement_lines(
        rent=_rent(310_000, period),
        abatements=[_abatement(date(2026, 1, 1), date(2026, 1, 16))],
        charge_code_id=7,
        basis=ProrationBasis.ACTUAL_ACTUAL,
    )
    assert total_abated(credits) == 160_000


def test_a_partial_abatement_takes_its_percentage_only() -> None:
    period = Period(date(2026, 2, 1), date(2026, 2, 28))
    credits = abatement_lines(
        rent=_rent(280_000, period),
        abatements=[_abatement(date(2026, 2, 1), date(2026, 2, 28), percent_bp=2_500)],
        charge_code_id=7,
        basis=ProrationBasis.ACTUAL_ACTUAL,
    )
    assert total_abated(credits) == 70_000


def test_an_abatement_outside_the_period_credits_nothing() -> None:
    period = Period(date(2026, 3, 1), date(2026, 3, 31))
    credits = abatement_lines(
        rent=_rent(310_000, period),
        abatements=[_abatement(date(2026, 1, 1), date(2026, 1, 31))],
        charge_code_id=7,
        basis=ProrationBasis.ACTUAL_ACTUAL,
    )
    assert credits == []


def test_an_abatement_must_end_after_it_starts(
    abatements: AbatementStore, active_lease: Lease
) -> None:
    with pytest.raises(UnusableInput):
        abatements.create(
            actor="trial",
            occurred_at=STAMP,
            lease_id=active_lease.id,
            start_date=date(2026, 3, 1),
            end_date=date(2026, 2, 1),
            percent_bp=10_000,
            reason="typo",
        )


def test_an_abatement_must_start_inside_the_term(
    abatements: AbatementStore, active_lease: Lease
) -> None:
    with pytest.raises(UnusableInput):
        abatements.create(
            actor="trial",
            occurred_at=STAMP,
            lease_id=active_lease.id,
            start_date=date(2027, 1, 1),
            end_date=date(2027, 1, 31),
            percent_bp=10_000,
            reason="outside",
        )


def test_a_recorded_abatement_can_be_listed_and_removed(
    abatements: AbatementStore, active_lease: Lease
) -> None:
    created = abatements.create(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        start_date=date(2026, 2, 1),
        end_date=date(2026, 2, 28),
        percent_bp=10_000,
        reason="tenant fit-out",
    )
    assert [row.id for row in abatements.all(active_lease.id)] == [created.id]
    abatements.remove(created.id, actor="trial", occurred_at=STAMP)
    assert abatements.all(active_lease.id) == []


def test_the_invoice_carries_the_credit_and_a_lower_total(
    active_lease: Lease,
    abatements: AbatementStore,
    database: Database,
    audit: AuditTrail,
) -> None:
    abatements.create(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
        percent_bp=10_000,
        reason="free rent",
    )
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    lines = InvoiceStore(database, audit).lines(invoice.id)
    credit = next(line for line in lines if line.source == "abatement")
    assert credit.amount_cents == -active_lease.base_rent_cents
    assert invoice.total_cents == 0


def test_an_abatement_may_straddle_the_term_end(
    abatements: AbatementStore, active_lease: Lease
) -> None:
    """A concession that straddles the end is carried to the successor, so it is kept."""
    record = abatements.create(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        start_date=date(2026, 11, 1),
        end_date=date(2027, 3, 31),
        percent_bp=5_000,
        reason="fit-out concession",
    )
    assert record.end_date == date(2027, 3, 31)
