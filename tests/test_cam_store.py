"""CAM pool storage: participants, allocation, posting and the audit trail."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.errors import Conflict, RuleViolation, UnusableInput
from leasewright.models.enums import CamPoolStatus, LeaseStatus
from leasewright.models.lease import Lease
from leasewright.store.cam import CamPoolStore
from leasewright.store.leases import LeaseStore

STAMP = "2026-01-01T09:00:00+02:00"
YEAR_END = date(2026, 12, 31)


@pytest.fixture
def pools(database: Database, audit: AuditTrail) -> CamPoolStore:
    return CamPoolStore(database, audit)


@pytest.fixture
def two_leases(
    make_lease: Callable[..., Lease], leases: LeaseStore, portfolio: dict[str, int]
) -> list[Lease]:
    first = make_lease()
    second = make_lease(code="L-2", unit_id=portfolio["unit_b"], base_rent_cents=600_000)
    for lease in (first, second):
        leases.set_status(lease.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP)
    return [first, second]


def test_create_and_read_a_pool(pools: CamPoolStore, portfolio: dict[str, int]) -> None:
    pool = pools.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=portfolio["property"],
        fiscal_year=2026,
        name="CAM 2026",
        total_cents=1_000_000,
    )
    assert pool.status is CamPoolStatus.DRAFT
    assert pools.by_name(portfolio["property"], 2026, "CAM 2026").id == pool.id
    assert [item.name for item in pools.all(property_id=portfolio["property"])] == ["CAM 2026"]


def test_a_negative_pool_is_refused(pools: CamPoolStore, portfolio: dict[str, int]) -> None:
    with pytest.raises(UnusableInput):
        pools.create(
            actor="trial",
            occurred_at=STAMP,
            property_id=portfolio["property"],
            fiscal_year=2026,
            name="CAM 2026",
            total_cents=-1,
        )


def test_participants_are_the_leases_in_force(
    pools: CamPoolStore, portfolio: dict[str, int], two_leases: list[Lease]
) -> None:
    pool = pools.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=portfolio["property"],
        fiscal_year=2026,
        name="CAM 2026",
        total_cents=1_000_000,
    )
    participants = pools.participants_for(pool.id, as_of=date(2026, 6, 1))
    assert [item.lease_id for item in participants] == [lease.id for lease in two_leases]
    assert [item.area_milli_sqm for item in participants] == [100_000, 250_000]


def test_allocation_splits_by_area_and_audits(
    pools: CamPoolStore, portfolio: dict[str, int], two_leases: list[Lease], audit: AuditTrail
) -> None:
    pool = pools.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=portfolio["property"],
        fiscal_year=2026,
        name="CAM 2026",
        total_cents=700_000,
    )
    result = pools.allocate(pool.id, actor="trial", occurred_at=STAMP, as_of=date(2026, 6, 1))
    assert [item.amount_cents for item in result.allocations] == [200_000, 500_000]
    stored = pools.allocations(pool.id)
    assert [item.amount_cents for item in stored] == [200_000, 500_000]
    assert pools.get(pool.id).status is CamPoolStatus.ALLOCATED
    actions = [entry.action for entry in audit.history("cam_pool", pool.id)]
    assert actions == ["cam_pool.create", "cam_pool.allocate"]


def test_a_cap_is_honoured_in_the_stored_allocation(
    pools: CamPoolStore, portfolio: dict[str, int], two_leases: list[Lease]
) -> None:
    pool = pools.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=portfolio["property"],
        fiscal_year=2026,
        name="CAM 2026",
        total_cents=700_000,
    )
    result = pools.allocate(
        pool.id,
        actor="trial",
        occurred_at=STAMP,
        as_of=date(2026, 6, 1),
        caps={two_leases[0].id: 100_000},
    )
    assert result.allocations[0].amount_cents == 100_000
    assert result.allocations[1].amount_cents == 600_000


def test_reallocating_replaces_the_previous_run(
    pools: CamPoolStore, portfolio: dict[str, int], two_leases: list[Lease]
) -> None:
    pool = pools.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=portfolio["property"],
        fiscal_year=2026,
        name="CAM 2026",
        total_cents=700_000,
    )
    pools.allocate(pool.id, actor="trial", occurred_at=STAMP, as_of=date(2026, 6, 1))
    pools.allocate(pool.id, actor="trial", occurred_at=STAMP, as_of=date(2026, 6, 1))
    assert len(pools.allocations(pool.id)) == 2


def test_allocating_a_pool_with_no_occupant_is_refused(
    pools: CamPoolStore, portfolio: dict[str, int]
) -> None:
    pool = pools.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=portfolio["property"],
        fiscal_year=2026,
        name="CAM 2026",
        total_cents=1_000,
    )
    with pytest.raises(RuleViolation):
        pools.allocate(pool.id, actor="trial", occurred_at=STAMP, as_of=date(2026, 6, 1))


def test_posting_requires_an_allocation(
    pools: CamPoolStore, portfolio: dict[str, int], two_leases: list[Lease]
) -> None:
    pool = pools.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=portfolio["property"],
        fiscal_year=2026,
        name="CAM 2026",
        total_cents=700_000,
    )
    with pytest.raises(RuleViolation):
        pools.post(pool.id, actor="trial", occurred_at=STAMP)


def test_a_posted_pool_cannot_be_reallocated(
    pools: CamPoolStore, portfolio: dict[str, int], two_leases: list[Lease]
) -> None:
    pool = pools.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=portfolio["property"],
        fiscal_year=2026,
        name="CAM 2026",
        total_cents=700_000,
    )
    pools.allocate(pool.id, actor="trial", occurred_at=STAMP, as_of=date(2026, 6, 1))
    pools.post(pool.id, actor="trial", occurred_at=STAMP)
    with pytest.raises(RuleViolation):
        pools.allocate(pool.id, actor="trial", occurred_at=STAMP, as_of=date(2026, 6, 1))
    with pytest.raises(Conflict):
        pools.post(pool.id, actor="trial", occurred_at=STAMP)


def test_a_second_pool_of_the_same_name_in_the_same_year_is_refused(
    pools: CamPoolStore, portfolio: dict[str, int]
) -> None:
    """The same pool entered twice allocates the same cost to the tenants from both."""
    pools.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=portfolio["property"],
        fiscal_year=2026,
        name="Common area",
        total_cents=1_000_000,
    )
    with pytest.raises(Conflict):
        pools.create(
            actor="trial",
            occurred_at=STAMP,
            property_id=portfolio["property"],
            fiscal_year=2026,
            name="Common area",
            total_cents=1_000_000,
        )


def test_a_pool_of_zero_is_refused(pools: CamPoolStore, portfolio: dict[str, int]) -> None:
    """A pool of zero allocates zero, so the year reads as recovered when nothing was entered."""
    with pytest.raises(UnusableInput):
        pools.create(
            actor="trial",
            occurred_at=STAMP,
            property_id=portfolio["property"],
            fiscal_year=2026,
            name="Common area",
            total_cents=0,
        )
