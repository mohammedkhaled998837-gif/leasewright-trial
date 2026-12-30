"""The dunning ladder: shape rules, earned level and the action decision."""

from __future__ import annotations

import pytest

from leasewright.domain.dunning import DEFAULT_LADDER, Ladder, Step, assess
from leasewright.errors import RuleViolation, UnusableInput


def test_the_default_ladder_is_well_formed() -> None:
    assert DEFAULT_LADDER.top_level == 4
    assert DEFAULT_LADDER.step_for(1).label == "reminder"  # type: ignore[union-attr]
    assert DEFAULT_LADDER.step_for(29).level == 2  # type: ignore[union-attr]
    assert DEFAULT_LADDER.step_for(365).level == 4  # type: ignore[union-attr]


def test_an_empty_ladder_is_refused() -> None:
    with pytest.raises(UnusableInput):
        Ladder(steps=())


def test_levels_must_be_numbered_from_one() -> None:
    with pytest.raises(RuleViolation):
        Ladder(steps=(Step(level=2, days_past_due=5, label="x"),))


def test_thresholds_must_increase() -> None:
    with pytest.raises(RuleViolation):
        Ladder(
            steps=(
                Step(level=1, days_past_due=10, label="a"),
                Step(level=2, days_past_due=10, label="b"),
            )
        )


def test_a_negative_threshold_is_refused() -> None:
    with pytest.raises(UnusableInput):
        Ladder(steps=(Step(level=1, days_past_due=-1, label="a"),))


def test_next_after_stops_at_the_top() -> None:
    assert DEFAULT_LADDER.next_after(1).level == 2  # type: ignore[union-attr]
    assert DEFAULT_LADDER.next_after(4) is None


def test_an_invoice_not_late_enough_earns_nothing() -> None:
    assert assess(invoice_id=1, days_past_due=0, recorded_level=0, ladder=DEFAULT_LADDER) is None


def test_an_invoice_earns_the_highest_step_its_lateness_reaches() -> None:
    result = assess(invoice_id=1, days_past_due=45, recorded_level=1, ladder=DEFAULT_LADDER)
    assert result is not None
    assert result.earned_level == 3
    assert result.label == "formal notice"
    assert result.needs_action


def test_no_action_when_the_earned_step_is_already_recorded() -> None:
    result = assess(invoice_id=1, days_past_due=45, recorded_level=3, ladder=DEFAULT_LADDER)
    assert result is not None
    assert not result.needs_action


def test_a_recorded_level_outside_the_ladder_is_refused() -> None:
    with pytest.raises(UnusableInput):
        assess(invoice_id=1, days_past_due=45, recorded_level=9, ladder=DEFAULT_LADDER)
