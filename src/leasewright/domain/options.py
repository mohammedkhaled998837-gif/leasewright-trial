"""Lease options: a right that expires if nobody exercises it in time.

An option has a window and a notice period. The notice deadline is the window end
minus the notice days, because a tenant who must give ninety days' notice has to
decide ninety days before the window closes. Two consequences the code keeps
straight:

* a right is *open* until its notice deadline and *lapsed* after it, which is a
  function of the date, not a stored flag that someone has to remember to flip;
* exercising after the deadline is refused, and exercising twice is refused,
  because both are the cases a manager later has to defend.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from leasewright.calendar_math import Period
from leasewright.errors import RuleViolation, UnusableInput
from leasewright.models.enums import OptionKind, OptionStatus


@dataclass(frozen=True)
class Option:
    id: int
    lease_id: int
    kind: OptionKind
    window: Period
    notice_days: int
    status: OptionStatus
    exercised_on: date | None

    def __post_init__(self) -> None:
        if self.notice_days < 0:
            raise UnusableInput("notice days must not be negative", field="notice_days")

    @property
    def notice_deadline(self) -> date:
        """The last day on which the option can still be exercised."""
        return self.window.end - timedelta(days=self.notice_days)

    def state_on(self, today: date) -> OptionStatus:
        """The status the option carries on ``today``, derived from its dates."""
        if self.status is OptionStatus.EXERCISED:
            return OptionStatus.EXERCISED
        return OptionStatus.OPEN if today <= self.notice_deadline else OptionStatus.LAPSED


def check_exercise(option: Option, *, on: date) -> None:
    """Refuse an exercise that is late, early, or a repeat."""
    if option.status is OptionStatus.EXERCISED:
        raise RuleViolation(
            f"option {option.id} was already exercised on {option.exercised_on}",
            option_id=option.id,
        )
    if on < option.window.start:
        raise RuleViolation(
            f"option {option.id} cannot be exercised before {option.window.start}",
            option_id=option.id,
            window_start=option.window.start.isoformat(),
        )
    if on > option.notice_deadline:
        raise RuleViolation(
            f"option {option.id} lapsed on {option.notice_deadline}",
            option_id=option.id,
            notice_deadline=option.notice_deadline.isoformat(),
        )


def days_to_decide(option: Option, *, today: date) -> int:
    """Days left before the notice deadline; negative once it has passed."""
    return (option.notice_deadline - today).days


def is_expiring(option: Option, *, today: date, within_days: int) -> bool:
    """Whether an open option reaches its deadline inside the next ``within_days``."""
    if within_days < 0:
        raise UnusableInput("the horizon must not be negative", field="within_days")
    if option.state_on(today) is not OptionStatus.OPEN:
        return False
    return 0 <= days_to_decide(option, today=today) <= within_days
