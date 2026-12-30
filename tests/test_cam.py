"""CAM allocation: pro rata, equal, fixed share, gross-up and caps."""

from __future__ import annotations

import pytest

from leasewright.domain.cam import Participant, compute_allocation, gross_up
from leasewright.errors import UnusableInput
from leasewright.models.enums import AllocationBasis


def test_area_allocation_adds_back_to_the_pool() -> None:
    result = compute_allocation(
        100_000,
        [Participant(1, area_milli_sqm=120_000), Participant(2, area_milli_sqm=80_000)],
    )
    assert [item.amount_cents for item in result.allocations] == [60_000, 40_000]
    assert result.unallocated_cents == 0
    assert [item.share_bp for item in result.allocations] == [6_000, 4_000]


def test_area_allocation_is_exact_when_it_does_not_divide() -> None:
    result = compute_allocation(
        100_001,
        [
            Participant(1, area_milli_sqm=120_000),
            Participant(2, area_milli_sqm=80_000),
            Participant(3, area_milli_sqm=50_000),
        ],
    )
    assert result.allocated_cents == 100_001
    # Largest remainder: the leftover cent goes to the biggest fractional share,
    # which is lease 1 at 0.48 of a cent.
    assert [item.amount_cents for item in result.allocations] == [48_001, 32_000, 20_000]


def test_equal_basis_ignores_area() -> None:
    result = compute_allocation(
        10_000,
        [Participant(1, area_milli_sqm=1), Participant(2, area_milli_sqm=999)],
        basis=AllocationBasis.EQUAL,
    )
    assert [item.amount_cents for item in result.allocations] == [5_000, 5_000]


def test_fixed_share_uses_the_declared_basis_points() -> None:
    result = compute_allocation(
        200_000,
        [
            Participant(1, fixed_share_bp=7_500),
            Participant(2, fixed_share_bp=2_500),
        ],
        basis=AllocationBasis.FIXED_SHARE,
    )
    assert [item.amount_cents for item in result.allocations] == [150_000, 50_000]


def test_fixed_share_refuses_a_participant_without_one() -> None:
    with pytest.raises(UnusableInput):
        compute_allocation(
            100_000,
            [Participant(1, fixed_share_bp=5_000), Participant(2)],
            basis=AllocationBasis.FIXED_SHARE,
        )


def test_area_basis_refuses_a_zero_area() -> None:
    with pytest.raises(UnusableInput):
        compute_allocation(100_000, [Participant(1, area_milli_sqm=0)])


def test_a_negative_pool_is_refused() -> None:
    with pytest.raises(UnusableInput):
        compute_allocation(-1, [Participant(1, area_milli_sqm=1)])


def test_an_empty_pool_is_refused() -> None:
    with pytest.raises(UnusableInput):
        compute_allocation(100, [])


def test_a_cap_binds_and_the_excess_moves_to_the_other_lease() -> None:
    result = compute_allocation(
        100_000,
        [
            Participant(1, area_milli_sqm=50_000, cap_cents=20_000),
            Participant(2, area_milli_sqm=50_000),
        ],
    )
    assert [item.amount_cents for item in result.allocations] == [20_000, 80_000]
    assert result.unallocated_cents == 0


def test_two_caps_that_both_bind_leave_the_rest_unallocated() -> None:
    result = compute_allocation(
        100_000,
        [
            Participant(1, area_milli_sqm=50_000, cap_cents=10_000),
            Participant(2, area_milli_sqm=50_000, cap_cents=15_000),
        ],
    )
    assert [item.amount_cents for item in result.allocations] == [10_000, 15_000]
    assert result.unallocated_cents == 75_000


def test_a_redistributed_share_that_hits_its_own_cap_is_capped_too() -> None:
    result = compute_allocation(
        100_000,
        [
            Participant(1, area_milli_sqm=80_000, cap_cents=50_000),
            Participant(2, area_milli_sqm=15_000, cap_cents=16_000),
            Participant(3, area_milli_sqm=5_000),
        ],
    )
    amounts = [item.amount_cents for item in result.allocations]
    assert amounts[0] == 50_000
    assert amounts[1] <= 16_000
    assert result.allocated_cents + result.unallocated_cents == 100_000


def test_gross_up_scales_to_full_occupancy() -> None:
    assert gross_up(85_000, 8_500) == 100_000
    assert gross_up(100_000, 10_000) == 100_000


def test_gross_up_refuses_an_impossible_occupancy() -> None:
    with pytest.raises(UnusableInput):
        gross_up(1_000, 0)
    with pytest.raises(UnusableInput):
        gross_up(1_000, 10_001)


def test_share_basis_points_of_a_zero_pool_are_zero() -> None:
    result = compute_allocation(0, [Participant(1, area_milli_sqm=1_000)])
    assert result.allocations[0].share_bp == 0
    assert result.allocations[0].amount_cents == 0
