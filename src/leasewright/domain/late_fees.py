"""Late fee assessment on overdue invoices.

The policy is data, not code: grace days, a flat fee, a percentage and an
optional cap. An invoice inside its grace period, or one that is already paid
or void, is not assessed, and the caller gets zero rather than a made-up fee.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from leasewright.constants import BASIS_POINTS
from leasewright.errors import UnusableInput
from leasewright.models.enums import InvoiceStatus
from leasewright.models.money_docs import Invoice
from leasewright.money import Cents, apply_rate

BASE_POINTS = Decimal(10_000)


@dataclass(frozen=True)
class LateFeePolicy:
    grace_days: int = 5
    percent_bp: int = 0
    flat_cents: Cents = 0
    cap_cents: Cents | None = None

    def __post_init__(self) -> None:
        if self.grace_days < 0:
            raise UnusableInput("grace days must not be negative", field="grace_days")
        if self.percent_bp < 0 or self.percent_bp > BASIS_POINTS:
            raise UnusableInput("late fee percent must be between 0 and 10000 basis points")
        if self.flat_cents < 0:
            raise UnusableInput("flat late fee must not be negative")
        if self.cap_cents is not None and self.cap_cents < 0:
            raise UnusableInput("late fee cap must not be negative")
        if self.cap_cents is not None and self.cap_cents < self.flat_cents:
            # A cap below the flat fee would mean the policy never charges what
            # it says it charges; that is a mistake in the policy, not a policy.
            raise UnusableInput(
                "the late fee cap is below the flat fee, so the flat fee could never "
                "be charged in full",
                cap_cents=self.cap_cents,
                flat_cents=self.flat_cents,
            )

    @property
    def is_disabled(self) -> bool:
        return self.percent_bp == 0 and self.flat_cents == 0


def due_date_with_grace(invoice: Invoice, policy: LateFeePolicy) -> date:
    return invoice.due_date + timedelta(days=policy.grace_days)


def assess_late_fee(
    invoice: Invoice, outstanding_cents: Cents, today: date, policy: LateFeePolicy
) -> Cents:
    """The fee owed on ``today`` for one invoice, or zero when none applies."""
    if policy.is_disabled:
        return 0
    if invoice.status not in {InvoiceStatus.ISSUED, InvoiceStatus.PART_PAID}:
        return 0
    if outstanding_cents <= 0:
        return 0
    if today <= due_date_with_grace(invoice, policy):
        return 0
    fee = policy.flat_cents + apply_rate(
        outstanding_cents, Decimal(policy.percent_bp) / BASE_POINTS
    )
    if policy.cap_cents is not None:
        fee = min(fee, policy.cap_cents)
    # A penalty may not be larger than the debt it is charged on: a 5,000-cent
    # fee on a 100-cent balance is a complaint, not a collection.
    return min(fee, outstanding_cents)


def days_overdue(invoice: Invoice, today: date) -> int:
    """Whole days past the due date; zero when the invoice is not yet late."""
    delta = (today - invoice.due_date).days
    return max(delta, 0)
