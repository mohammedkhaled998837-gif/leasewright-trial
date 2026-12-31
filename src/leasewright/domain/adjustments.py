"""Invoice adjustments: a credit or a correction, always with a reason.

An adjustment moves an invoice's total without rewriting its lines, which is what
an audit needs: the original charge stays visible and the correction sits beside
it. Two rules keep the arithmetic honest — an adjustment of zero is not an
adjustment, and a total can never fall below what the tenant has already paid,
because that would turn a paid invoice into a credit nobody decided to give.
"""

from __future__ import annotations

from dataclasses import dataclass

from leasewright.errors import RuleViolation, UnusableInput
from leasewright.money import Cents


@dataclass(frozen=True)
class Adjustment:
    invoice_id: int
    amount_cents: Cents
    reason: str


def check_adjustment(
    adjustment: Adjustment, *, invoice_total_cents: Cents, applied_cents: Cents
) -> None:
    """Refuse an adjustment that is meaningless or would break the invoice."""
    if adjustment.amount_cents == 0:
        raise UnusableInput("an adjustment must not be zero", field="amount_cents")
    if not adjustment.reason.strip():
        raise UnusableInput("an adjustment must name its reason", field="reason")
    new_total = invoice_total_cents + adjustment.amount_cents
    if new_total < 0:
        raise RuleViolation(
            "the adjustment would take the invoice below zero",
            invoice_total_cents=invoice_total_cents,
            adjustment_cents=adjustment.amount_cents,
        )
    if new_total < applied_cents:
        raise RuleViolation(
            "the adjustment would leave the invoice smaller than the payments already applied; "
            "release one first with payment unapply",
            new_total_cents=new_total,
            applied_cents=applied_cents,
        )


def adjusted_total(invoice_total_cents: Cents, adjustments: list[Cents]) -> Cents:
    """The invoice total after a set of adjustments, in the order they were made."""
    return invoice_total_cents + sum(adjustments)
