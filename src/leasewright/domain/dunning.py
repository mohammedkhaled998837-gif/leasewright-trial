"""Dunning: which reminder an overdue invoice has earned, and which it has had.

The ladder is data — levels with a days-past-due threshold — so a manager can
change their collection policy without a code change. The rule the code owns is
that a ladder must be well formed (levels numbered from one, thresholds strictly
increasing) and that an invoice is only ever at the highest level its lateness has
earned, never a level someone typed by hand.
"""

from __future__ import annotations

from dataclasses import dataclass

from leasewright.errors import LeasewrightError, RuleViolation, UnusableInput


@dataclass(frozen=True)
class Step:
    level: int
    days_past_due: int
    label: str


@dataclass(frozen=True)
class Ladder:
    steps: tuple[Step, ...]

    def __post_init__(self) -> None:
        if not self.steps:
            raise UnusableInput("a dunning ladder needs at least one step")
        previous_days = -1
        for position, step in enumerate(self.steps, start=1):
            if step.level != position:
                raise RuleViolation(
                    "dunning levels must be numbered from 1; "
                    f"found {step.level} at position {position}",
                    level=step.level,
                )
            if step.days_past_due < 0:
                raise UnusableInput("a dunning threshold cannot be negative", level=step.level)
            if step.days_past_due <= previous_days:
                raise RuleViolation(
                    "dunning thresholds must increase strictly",
                    level=step.level,
                    days_past_due=step.days_past_due,
                )
            previous_days = step.days_past_due

    @property
    def top_level(self) -> int:
        return self.steps[-1].level

    @classmethod
    def from_text(cls, text: str, *, source: str = "the ladder file") -> Ladder:
        """Read a ladder from a manager's own policy file.

        One step per line: the days past due, then the label. Blank lines and
        lines starting with ``#`` are ignored, so a policy file can carry its own
        explanation. Levels are numbered by position: the ladder's order is the
        policy, and a hand-typed level number could disagree with it.
        """
        steps: list[Step] = []
        for number, raw in enumerate(text.splitlines(), start=1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            days, _, label = line.partition(" ")
            label = label.strip()
            if not days.isdigit():
                raise UnusableInput(
                    f"{source} line {number}: a step starts with whole days past due, "
                    f"got {raw.strip()!r}",
                    line=number,
                )
            if not label:
                raise UnusableInput(
                    f"{source} line {number}: a step needs a label after the days",
                    line=number,
                )
            steps.append(Step(level=len(steps) + 1, days_past_due=int(days), label=label))
        if not steps:
            raise UnusableInput(f"{source} has no steps")
        try:
            return cls(steps=tuple(steps))
        except LeasewrightError as error:
            # The ladder's own rules stay in the domain; naming the file here is
            # what makes a refusal actionable, because a manager has several.
            error.message = f"{source}: {error.message}"
            raise

    def to_text(self) -> str:
        """The ladder as the same policy file it was read from."""
        return "".join(f"{step.days_past_due} {step.label}\n" for step in self.steps)

    def step_for(self, days_past_due: int) -> Step | None:
        """The highest step the lateness has earned, or ``None`` when not late enough."""
        earned = [step for step in self.steps if days_past_due >= step.days_past_due]
        return earned[-1] if earned else None

    def next_after(self, level: int) -> Step | None:
        """The step after ``level``, or ``None`` at the top of the ladder."""
        if level >= self.top_level:
            return None
        return self.steps[level]


DEFAULT_LADDER = Ladder(
    steps=(
        Step(level=1, days_past_due=1, label="reminder"),
        Step(level=2, days_past_due=15, label="second reminder"),
        Step(level=3, days_past_due=30, label="formal notice"),
        Step(level=4, days_past_due=60, label="final notice"),
    )
)


@dataclass(frozen=True)
class Assessment:
    invoice_id: int
    days_past_due: int
    earned_level: int
    recorded_level: int
    label: str

    @property
    def needs_action(self) -> bool:
        return self.earned_level > self.recorded_level


def assess(
    *, invoice_id: int, days_past_due: int, recorded_level: int, ladder: Ladder
) -> Assessment | None:
    """Assess one invoice; ``None`` when it is not late enough for any step."""
    if recorded_level < 0 or recorded_level > ladder.top_level:
        raise UnusableInput(
            f"recorded dunning level {recorded_level} is outside the ladder", field="recorded_level"
        )
    step = ladder.step_for(days_past_due)
    if step is None:
        return None
    return Assessment(
        invoice_id=invoice_id,
        days_past_due=days_past_due,
        earned_level=step.level,
        recorded_level=recorded_level,
        label=step.label,
    )
