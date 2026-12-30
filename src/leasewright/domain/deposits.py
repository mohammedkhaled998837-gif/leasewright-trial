"""Security deposits: what is held, what was deducted, and what must go back.

A deposit is not revenue, so it never touches an invoice. It is a running balance
with three kinds of movement: money received, money deducted against damage or
arrears, and money refunded. The rules are that a deduction names its reason, a
refund cannot exceed what is left, and the balance never goes negative — the last
one matters because a deposit that has been refunded twice is a real dispute.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.errors import RuleViolation, UnusableInput
from leasewright.money import Cents


@dataclass(frozen=True)
class Movement:
    kind: str
    amount_cents: Cents
    occurred_on: date
    reason: str | None


HELD = "held"
DEDUCTION = "deduction"
REFUND = "refund"
KINDS = (HELD, DEDUCTION, REFUND)


@dataclass(frozen=True)
class Ledger:
    lease_id: int
    movements: tuple[Movement, ...]

    def _total(self, kind: str) -> Cents:
        return sum(item.amount_cents for item in self.movements if item.kind == kind)

    @property
    def held_cents(self) -> Cents:
        return self._total(HELD)

    @property
    def deducted_cents(self) -> Cents:
        return self._total(DEDUCTION)

    @property
    def refunded_cents(self) -> Cents:
        return self._total(REFUND)

    @property
    def balance_cents(self) -> Cents:
        """What is still held: received, less deductions, less refunds."""
        return self.held_cents - self.deducted_cents - self.refunded_cents


def check_movement(ledger: Ledger, movement: Movement) -> None:
    """Refuse a movement that would break the deposit's arithmetic."""
    if movement.kind not in KINDS:
        raise UnusableInput(f"deposit movement must be one of: {', '.join(KINDS)}", field="kind")
    if movement.amount_cents <= 0:
        raise UnusableInput("a deposit movement must be greater than zero", field="amount_cents")
    if movement.kind == HELD:
        return
    if movement.kind == DEDUCTION and not (movement.reason or "").strip():
        raise UnusableInput("a deduction must name its reason", field="reason")
    if movement.amount_cents > ledger.balance_cents:
        raise RuleViolation(
            f"the movement exceeds the deposit balance of {ledger.balance_cents} cents",
            balance_cents=ledger.balance_cents,
            requested_cents=movement.amount_cents,
        )


def disposition(ledger: Ledger) -> Cents:
    """The amount still owed back to the tenant."""
    return max(ledger.balance_cents, 0)


def check_refund_window(*, terminated_on: date | None, refund_on: date) -> None:
    """A deposit refund cannot be dated before the lease ends."""
    if terminated_on is None:
        raise RuleViolation("the lease has not been terminated, so the deposit is still held")
    if refund_on < terminated_on:
        raise RuleViolation(
            f"a refund cannot be dated before the termination on {terminated_on}",
            terminated_on=terminated_on.isoformat(),
        )
