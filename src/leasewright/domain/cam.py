"""CAM pools: spreading a property's common-area cost across its leases.

Three allocation bases, one exactness rule and one awkward case.

The rule: the shares always add back to the amount actually allocated, using the
same largest-remainder allocation as every other split in the tool.

The awkward case: a lease with a cap. When a capped share binds, the excess is
redistributed across the uncapped leases pro rata, repeatedly, because
redistributing can push another lease into its own cap. If every lease is capped
and money is still left, the remainder is reported as unallocated rather than
pushed onto a lease that did not agree to it.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from leasewright.constants import BASIS_POINTS
from leasewright.errors import RuleViolation, UnusableInput
from leasewright.models.enums import AllocationBasis
from leasewright.money import Cents, allocate, apply_rate


@dataclass(frozen=True)
class Participant:
    """One lease's claim on the pool."""

    lease_id: int
    area_milli_sqm: int = 0
    fixed_share_bp: int | None = None
    cap_cents: Cents | None = None


@dataclass(frozen=True)
class Allocation:
    lease_id: int
    share_bp: int
    amount_cents: Cents


@dataclass(frozen=True)
class AllocationResult:
    allocations: tuple[Allocation, ...]
    unallocated_cents: Cents

    @property
    def allocated_cents(self) -> Cents:
        return sum(item.amount_cents for item in self.allocations)


def gross_up(total_cents: Cents, occupancy_bp: int) -> Cents:
    """Scale a pool to what it would have cost at full occupancy.

    A landlord whose leases allow gross-up recovers the fixed part of a cost that
    a half-empty building understates. ``occupancy_bp`` is basis points of
    occupancy, so 85% is 8500.
    """
    if not 1 <= occupancy_bp <= BASIS_POINTS:
        raise UnusableInput(
            f"occupancy must be between 1 and {BASIS_POINTS} basis points",
            field="occupancy_bp",
        )
    return apply_rate(total_cents, Decimal(BASIS_POINTS) / Decimal(occupancy_bp))


def compute_allocation(
    total_cents: Cents,
    participants: list[Participant],
    *,
    basis: AllocationBasis = AllocationBasis.AREA,
) -> AllocationResult:
    """Split ``total_cents`` across the participants on ``basis``, honouring caps."""
    if total_cents < 0:
        raise UnusableInput("a CAM pool cannot be negative", field="total_cents")
    if not participants:
        raise UnusableInput("a CAM pool needs at least one participant")
    weights = _weights(participants, basis)
    if sum(weights) == 0:
        raise UnusableInput("the participants carry no weight to allocate by")
    shares = allocate(total_cents, weights)
    capped = _apply_caps(participants, shares, weights)
    return AllocationResult(
        allocations=tuple(
            Allocation(
                lease_id=participant.lease_id,
                share_bp=_share_bp(amount, total_cents),
                amount_cents=amount,
            )
            for participant, amount in zip(participants, capped, strict=True)
        ),
        unallocated_cents=total_cents - sum(capped),
    )


def _weights(participants: list[Participant], basis: AllocationBasis) -> list[int]:
    if basis is AllocationBasis.EQUAL:
        return [1 for _ in participants]
    if basis is AllocationBasis.FIXED_SHARE:
        shares = [participant.fixed_share_bp for participant in participants]
        if any(share is None for share in shares):
            raise UnusableInput(
                "every participant needs a fixed share when allocating by fixed share"
            )
        return [int(share) for share in shares if share is not None]
    areas = [participant.area_milli_sqm for participant in participants]
    if any(area <= 0 for area in areas):
        raise UnusableInput("every participant needs a positive area when allocating by area")
    return areas


def _apply_caps(
    participants: list[Participant], shares: list[Cents], weights: list[int]
) -> list[Cents]:
    """Cap the shares that exceed their limit and spread the excess, until stable.

    One pass is not enough: the money pushed off a capped lease can push another
    lease past its own cap. The loop ends when no uncapped share is above its
    cap, which is the only stable state.
    """
    result = list(shares)
    capped_ids = _over_cap(participants, result)
    while capped_ids:
        excess = _cap_them(participants, result, capped_ids)
        open_indices = _still_open(participants, result, capped_ids)
        if not open_indices or excess == 0:
            break
        newly_capped = _spread(participants, result, open_indices, weights, excess)
        if newly_capped is None:
            break
        capped_ids = newly_capped
    return result


def _over_cap(participants: list[Participant], shares: list[Cents]) -> set[int]:
    """The participants whose share is already past their cap."""
    return {
        index
        for index, participant in enumerate(participants)
        if participant.cap_cents is not None and shares[index] > participant.cap_cents
    }


def _cap_them(participants: list[Participant], result: list[Cents], capped_ids: set[int]) -> Cents:
    """Hold each capped participant at its cap and return the money that came off."""
    excess = 0
    for index in capped_ids:
        cap = participants[index].cap_cents
        if cap is None:  # pragma: no cover - the set only holds capped participants
            raise RuleViolation("a capped participant lost its cap", index=index)
        excess += result[index] - cap
        result[index] = cap
    return excess


def _still_open(
    participants: list[Participant], result: list[Cents], capped_ids: set[int]
) -> list[int]:
    """The participants that can still take money: uncapped, or under their cap."""
    return [
        index
        for index, participant in enumerate(participants)
        if index not in capped_ids
        and (participant.cap_cents is None or result[index] < participant.cap_cents)
    ]


def _spread(
    participants: list[Participant],
    result: list[Cents],
    open_indices: list[int],
    weights: list[int],
    excess: Cents,
) -> set[int] | None:
    """Hand the excess out by weight and return whoever it pushed past their cap.

    ``None`` means there is no weight to spread by, which ends the loop: money that cannot be
    allocated anywhere is left where the caps put it rather than invented for a participant.
    """
    open_weights = [weights[index] for index in open_indices]
    if sum(open_weights) == 0:
        return None
    extra = allocate(excess, open_weights)
    for position, index in enumerate(open_indices):
        result[index] += extra[position]
    capped: set[int] = set()
    for index in open_indices:
        cap = participants[index].cap_cents
        if cap is not None and result[index] > cap:
            capped.add(index)
    return capped


def _share_bp(amount: Cents, total: Cents) -> int:
    """The share in basis points, rounded down so it never overstates a lease's claim."""
    if total == 0:
        return 0
    return int(Decimal(amount) * Decimal(BASIS_POINTS) / Decimal(total))
