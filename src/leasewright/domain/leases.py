"""The lease state machine.

Five states, and every move between them is named here. A transition that is
not in the table is refused with the current state and the attempted one, so
the CLI can explain the refusal instead of printing a constraint error.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.errors import RuleViolation
from leasewright.models.enums import LeaseStatus
from leasewright.models.lease import Lease

TERMINAL_STATES = frozenset({LeaseStatus.EXPIRED, LeaseStatus.TERMINATED})

ALLOWED_TRANSITIONS: dict[LeaseStatus, frozenset[LeaseStatus]] = {
    LeaseStatus.DRAFT: frozenset({LeaseStatus.ACTIVE}),
    LeaseStatus.ACTIVE: frozenset(
        {LeaseStatus.HOLDOVER, LeaseStatus.EXPIRED, LeaseStatus.TERMINATED}
    ),
    LeaseStatus.HOLDOVER: frozenset({LeaseStatus.EXPIRED, LeaseStatus.TERMINATED}),
    LeaseStatus.EXPIRED: frozenset(),
    LeaseStatus.TERMINATED: frozenset(),
}


@dataclass(frozen=True)
class TransitionRequest:
    """What the caller asked for, so refusals can echo it back."""

    lease: Lease
    target: LeaseStatus
    today: date


def check_transition(request: TransitionRequest) -> None:
    """Refuse a move the state machine does not allow, naming both states."""
    lease = request.lease
    target = request.target
    allowed = ALLOWED_TRANSITIONS[lease.status]
    if target not in allowed:
        raise RuleViolation(
            f"lease {lease.code} cannot go from {lease.status.value} to {target.value}",
            lease_code=lease.code,
            current=lease.status.value,
            attempted=target.value,
        )
    end_date = lease.end_date
    if target is LeaseStatus.ACTIVE and end_date is not None and end_date < request.today:
        raise RuleViolation(
            f"lease {lease.code} ended on {end_date} and cannot be activated",
            lease_code=lease.code,
            end_date=end_date.isoformat(),
        )
    if target is LeaseStatus.HOLDOVER:
        if lease.end_date is None:
            raise RuleViolation(
                f"lease {lease.code} has no end date, so it cannot be in holdover",
                lease_code=lease.code,
            )
        if request.today <= lease.end_date:
            raise RuleViolation(
                f"lease {lease.code} is still inside its term until {lease.end_date}",
                lease_code=lease.code,
                end_date=lease.end_date.isoformat(),
            )
    if target is LeaseStatus.EXPIRED:
        if lease.end_date is None:
            raise RuleViolation(
                f"lease {lease.code} is open ended and never expires on its own",
                lease_code=lease.code,
            )
        if request.today <= lease.end_date:
            raise RuleViolation(
                f"lease {lease.code} runs to {lease.end_date} and is not expired yet",
                lease_code=lease.code,
                end_date=lease.end_date.isoformat(),
            )


def check_termination(lease: Lease, terminated_on: date) -> None:
    """A termination must land inside the term and not before it starts."""
    if lease.status in TERMINAL_STATES:
        raise RuleViolation(
            f"lease {lease.code} is already {lease.status.value}", lease_code=lease.code
        )
    if terminated_on < lease.start_date:
        raise RuleViolation(
            f"lease {lease.code} cannot end before it starts on {lease.start_date}",
            lease_code=lease.code,
            start_date=lease.start_date.isoformat(),
        )
    if (
        lease.status is not LeaseStatus.HOLDOVER
        and lease.end_date is not None
        and terminated_on > lease.end_date
    ):
        raise RuleViolation(
            f"lease {lease.code} already ends on {lease.end_date}; nothing to terminate",
            lease_code=lease.code,
            end_date=lease.end_date.isoformat(),
        )


def next_status_for_expiry(lease: Lease, today: date) -> LeaseStatus | None:
    """The status a lease should carry today because its term has run out.

    Returns ``None`` when nothing is due, which is what the sweep command uses
    to skip rows instead of rewriting them.
    """
    if lease.status not in {LeaseStatus.ACTIVE, LeaseStatus.HOLDOVER}:
        return None
    if lease.end_date is None or today <= lease.end_date:
        return None
    return LeaseStatus.EXPIRED
