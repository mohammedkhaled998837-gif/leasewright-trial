"""Percentage rent storage: terms, sales reports, duplicate protection and assessment."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.db.connection import Database
from leasewright.errors import Conflict, NotFound, RuleViolation, UnusableInput
from leasewright.models.lease import Lease
from leasewright.store.leases import LeaseStore
from leasewright.store.percentage_rent import PercentageRentStore

STAMP = "2026-01-01T09:00:00+02:00"
JANUARY = Period(date(2026, 1, 1), date(2026, 1, 31))


@pytest.fixture
def store(database: Database, audit: AuditTrail) -> PercentageRentStore:
    return PercentageRentStore(database, audit)


def test_a_term_is_stored_and_read_back(
    store: PercentageRentStore, make_lease: Callable[..., Lease]
) -> None:
    lease = make_lease()
    store.set_term(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        breakpoint_cents=5_000_000,
        rate_bp=600,
    )
    term = store.term_for(lease.id)
    assert term is not None
    assert term.breakpoint_cents == 5_000_000
    assert term.rate_bp == 600


def test_setting_a_term_twice_replaces_it(
    store: PercentageRentStore, make_lease: Callable[..., Lease]
) -> None:
    lease = make_lease()
    for rate in (500, 700):
        store.set_term(
            actor="trial",
            occurred_at=STAMP,
            lease_id=lease.id,
            breakpoint_cents=1_000,
            rate_bp=rate,
        )
    term = store.term_for(lease.id)
    assert term is not None
    assert term.rate_bp == 700


def test_a_term_needs_a_real_lease(store: PercentageRentStore) -> None:
    with pytest.raises(NotFound):
        store.set_term(
            actor="trial", occurred_at=STAMP, lease_id=999, breakpoint_cents=1, rate_bp=1
        )


def test_sales_reports_are_stored_per_period(
    store: PercentageRentStore, make_lease: Callable[..., Lease]
) -> None:
    lease = make_lease()
    store.record_sales(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        period=JANUARY,
        gross_sales_cents=2_000_000,
    )
    reports = store.reports_for(lease.id, Period(date(2026, 1, 1), date(2026, 12, 31)))
    assert [item.gross_sales_cents for item in reports] == [2_000_000]


def test_a_duplicate_sales_report_is_a_conflict(
    store: PercentageRentStore, make_lease: Callable[..., Lease]
) -> None:
    lease = make_lease()
    store.record_sales(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        period=JANUARY,
        gross_sales_cents=1_000,
    )
    with pytest.raises(Conflict):
        store.record_sales(
            actor="trial",
            occurred_at=STAMP,
            lease_id=lease.id,
            period=JANUARY,
            gross_sales_cents=2_000,
        )


def test_negative_sales_are_refused(
    store: PercentageRentStore, make_lease: Callable[..., Lease]
) -> None:
    lease = make_lease()
    with pytest.raises(UnusableInput):
        store.record_sales(
            actor="trial",
            occurred_at=STAMP,
            lease_id=lease.id,
            period=JANUARY,
            gross_sales_cents=-1,
        )


def test_assess_uses_reported_sales_and_nothing_billed_yet(
    store: PercentageRentStore, make_lease: Callable[..., Lease]
) -> None:
    lease = make_lease()
    store.set_term(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        breakpoint_cents=5_000_000,
        rate_bp=600,
    )
    store.record_sales(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        period=JANUARY,
        gross_sales_cents=6_000_000,
    )
    assessment = store.assess(lease.id, day=date(2026, 2, 1))
    assert assessment.computed_cents == 60_000
    assert assessment.already_billed_cents == 0
    assert assessment.adjustment_cents == 60_000


def test_assess_refuses_a_lease_without_a_term(
    store: PercentageRentStore, make_lease: Callable[..., Lease]
) -> None:
    lease = make_lease()
    with pytest.raises(RuleViolation):
        store.assess(lease.id, day=date(2026, 2, 1))


def test_an_overlapping_sales_report_is_refused(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    store = PercentageRentStore(database, audit)
    store.record_sales(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        period=Period(date(2026, 1, 1), date(2026, 3, 31)),
        gross_sales_cents=9_000_000,
    )
    with pytest.raises(Conflict):
        store.record_sales(
            actor="trial",
            occurred_at=STAMP,
            lease_id=active_lease.id,
            period=Period(date(2026, 2, 1), date(2026, 4, 30)),
            gross_sales_cents=6_000_000,
        )
    # A window that starts the day after the first one ends is fine.
    store.record_sales(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        period=Period(date(2026, 4, 1), date(2026, 6, 30)),
        gross_sales_cents=6_000_000,
    )


def test_the_assessment_counts_only_the_lease_year_that_contains_the_day(
    make_lease: Callable[..., Lease],
    leases: LeaseStore,
    database: Database,
    audit: AuditTrail,
) -> None:
    """Sales in the lease year that ends in March must not leak into the next one."""
    lease = make_lease(code="L-Y", end_date=date(2027, 12, 31))
    active = leases.set_status(lease.id, "active", actor="trial", occurred_at=STAMP)
    store = PercentageRentStore(database, audit)
    store.set_term(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active.id,
        breakpoint_cents=5_000_000,
        rate_bp=600,
        lease_year_start_month=4,
    )
    store.record_sales(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active.id,
        period=Period(date(2026, 1, 1), date(2026, 3, 31)),
        gross_sales_cents=9_000_000,
    )
    store.record_sales(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active.id,
        period=Period(date(2026, 4, 1), date(2026, 9, 30)),
        gross_sales_cents=9_000_000,
    )
    ending = store.assess(lease_id=active.id, day=date(2026, 3, 31))
    starting = store.assess(lease_id=active.id, day=date(2026, 10, 15))
    assert ending.lease_year.end == date(2026, 3, 31)
    assert starting.lease_year.start == date(2026, 4, 1)
    # Each year sees one 90,000 report against a 50,000 breakpoint at 6%.
    assert ending.computed_cents == 240_000
    assert starting.computed_cents == 240_000
