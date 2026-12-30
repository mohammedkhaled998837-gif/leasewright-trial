"""The rules an owner distribution is refused by."""

from __future__ import annotations

from leasewright.calendar_math import Period
from leasewright.errors import RuleViolation, UnusableInput
from leasewright.money import Cents
from leasewright.service.owner_statement import OwnerStatement

BASE_POINTS = 10_000


def _check_fee_and_reserve(management_fee_bp: int, reserve_cents: Cents | None) -> None:
    """The fee is a percentage and the reserve is money, so neither can be negative."""
    if management_fee_bp < 0 or management_fee_bp > BASE_POINTS:
        raise UnusableInput(
            "a management fee is a percentage in basis points, so within 10000",
            field="management_fee_bp",
        )
    if reserve_cents is not None and reserve_cents < 0:
        raise UnusableInput("a reserve must not be negative", field="reserve_cents")


def _distributable(
    statement: OwnerStatement, *, fee: Cents, reserve: Cents, period: Period
) -> Cents:
    """What is left for the owner, refusing a period that collected nothing or leaves nothing."""
    if statement.collected_cents <= 0:
        raise RuleViolation(
            f"{statement.property_code} collected nothing in {period.start} to {period.end}; "
            "there is nothing to distribute",
            property_code=statement.property_code,
        )
    distributable = statement.collected_cents - fee - reserve
    if distributable <= 0:
        raise RuleViolation(
            f"the fee and the reserve leave nothing to distribute: collected "
            f"{statement.collected_cents}, fee {fee}, reserve {reserve}",
            property_code=statement.property_code,
            collected_cents=statement.collected_cents,
        )
    return distributable


def _refusal(statement: OwnerStatement, distributable: Cents, period: Period) -> str | None:
    """The reason the posting path would refuse this property, or nothing when it would pay."""
    if statement.collected_cents <= 0:
        return f"nothing was collected in {period.start} to {period.end}"
    if distributable <= 0:
        return "the fee and the reserve leave nothing for the owner"
    return None
