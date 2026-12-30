"""Calendar arithmetic: clamping, period coverage and day-count conventions."""

from __future__ import annotations

from datetime import date
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

from leasewright.calendar_math import (
    Period,
    ProrationBasis,
    add_months,
    align_to_billing_day,
    annual_fraction,
    clamp,
    days_inclusive,
    is_month_end,
    iter_month_periods,
    month_end,
    month_period,
    month_start,
    months_between,
    period_fraction,
    thirty_360_days,
)
from leasewright.errors import UnusableInput


def test_period_refuses_a_reversed_range() -> None:
    with pytest.raises(UnusableInput):
        Period(date(2026, 2, 1), date(2026, 1, 31))


def test_period_counts_both_ends() -> None:
    assert Period(date(2026, 1, 15), date(2026, 2, 14)).days == 31


def test_period_clip_returns_none_when_disjoint() -> None:
    window = Period(date(2026, 1, 1), date(2026, 1, 31))
    assert Period(date(2026, 2, 1), date(2026, 2, 28)).clip(window) is None


def test_period_clip_returns_the_overlap() -> None:
    window = Period(date(2026, 1, 10), date(2026, 1, 31))
    clipped = Period(date(2026, 1, 1), date(2026, 1, 20)).clip(window)
    assert clipped == Period(date(2026, 1, 10), date(2026, 1, 20))


def test_month_helpers() -> None:
    assert month_start(date(2026, 3, 17)) == date(2026, 3, 1)
    assert month_end(date(2026, 2, 3)) == date(2026, 2, 28)
    assert is_month_end(date(2024, 2, 29))
    assert not is_month_end(date(2026, 2, 27))


def test_month_period_refuses_an_impossible_month() -> None:
    with pytest.raises(UnusableInput):
        month_period(2026, 13)


def test_add_months_clamps_to_the_shorter_month() -> None:
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert add_months(date(2026, 3, 15), -1) == date(2026, 2, 15)
    assert add_months(date(2026, 11, 30), 3) == date(2027, 2, 28)


def test_add_months_crosses_years_both_ways() -> None:
    assert add_months(date(2026, 12, 1), 1) == date(2027, 1, 1)
    assert add_months(date(2026, 1, 1), -1) == date(2025, 12, 1)


def test_days_inclusive_refuses_a_reversed_range() -> None:
    with pytest.raises(UnusableInput):
        days_inclusive(date(2026, 2, 2), date(2026, 2, 1))


def test_iter_month_periods_covers_the_range_exactly() -> None:
    periods = list(iter_month_periods(date(2026, 1, 15), date(2026, 3, 10)))
    assert periods == [
        Period(date(2026, 1, 15), date(2026, 1, 31)),
        Period(date(2026, 2, 1), date(2026, 2, 28)),
        Period(date(2026, 3, 1), date(2026, 3, 10)),
    ]


def test_iter_month_periods_refuses_a_reversed_range() -> None:
    with pytest.raises(UnusableInput):
        list(iter_month_periods(date(2026, 2, 2), date(2026, 2, 1)))


def test_thirty_360_counts_a_full_month_as_thirty_days() -> None:
    assert thirty_360_days(month_period(2026, 1)) == 30
    assert thirty_360_days(month_period(2026, 2)) == 30
    assert thirty_360_days(Period(date(2026, 1, 1), date(2026, 12, 31))) == 360


def test_thirty_360_counts_a_half_month_as_fifteen_days() -> None:
    assert thirty_360_days(Period(date(2026, 1, 1), date(2026, 1, 15))) == 15


def test_actual_actual_uses_the_month_it_starts_in() -> None:
    january_half = Period(date(2026, 1, 16), date(2026, 1, 31))
    february_half = Period(date(2026, 2, 14), date(2026, 2, 28))
    assert period_fraction(january_half, ProrationBasis.ACTUAL_ACTUAL) == Fraction(16, 31)
    assert period_fraction(february_half, ProrationBasis.ACTUAL_ACTUAL) == Fraction(15, 28)


def test_a_full_month_is_exactly_one_where_the_basis_says_so() -> None:
    # Actual/actual and 30/360 both make a calendar month bill exactly one
    # month of rent; actual/30 deliberately does not, because its daily rate is
    # monthly rent over 30 whatever the month's length.
    for month in (1, 2, 4, 12):
        period = month_period(2026, month)
        assert period_fraction(period, ProrationBasis.ACTUAL_ACTUAL) == 1
        assert period_fraction(period, ProrationBasis.THIRTY_360) == 1


def test_actual_30_bills_a_31_day_month_above_one() -> None:
    assert period_fraction(month_period(2026, 1), ProrationBasis.ACTUAL_30) == Fraction(31, 30)
    assert period_fraction(month_period(2026, 2), ProrationBasis.ACTUAL_30) == Fraction(28, 30)


def test_actual_30_makes_half_a_month_exactly_one_half() -> None:
    half = Period(date(2026, 2, 1), date(2026, 2, 15))
    assert period_fraction(half, ProrationBasis.ACTUAL_30) == Fraction(1, 2)
    assert period_fraction(half, ProrationBasis.THIRTY_360) == Fraction(1, 2)
    assert period_fraction(half, ProrationBasis.ACTUAL_ACTUAL) == Fraction(15, 28)


def test_annual_fraction_is_a_separate_convention() -> None:
    january = month_period(2026, 1)
    assert annual_fraction(january, 360) == Fraction(31, 360)
    assert annual_fraction(january, 365) == Fraction(31, 365)
    with pytest.raises(UnusableInput):
        annual_fraction(january, 0)


def test_align_to_billing_day_rolls_forward() -> None:
    assert align_to_billing_day(date(2026, 1, 3), 15) == date(2026, 1, 15)
    assert align_to_billing_day(date(2026, 1, 20), 15) == date(2026, 2, 15)


def test_align_to_billing_day_clamps_in_short_months() -> None:
    assert align_to_billing_day(date(2026, 2, 1), 31) == date(2026, 2, 28)
    assert align_to_billing_day(date(2024, 2, 1), 31) == date(2024, 2, 29)


def test_align_to_billing_day_refuses_an_impossible_day() -> None:
    with pytest.raises(UnusableInput):
        align_to_billing_day(date(2026, 1, 1), 32)


def test_clamp_pulls_a_date_inside() -> None:
    window = Period(date(2026, 1, 10), date(2026, 1, 20))
    assert clamp(date(2026, 1, 1), window) == date(2026, 1, 10)
    assert clamp(date(2026, 2, 1), window) == date(2026, 1, 20)
    assert clamp(date(2026, 1, 15), window) == date(2026, 1, 15)


def test_months_between_ignores_the_day() -> None:
    assert months_between(date(2026, 1, 31), date(2026, 2, 1)) == 1
    assert months_between(date(2026, 1, 1), date(2027, 1, 1)) == 12
    assert months_between(date(2026, 5, 1), date(2026, 5, 30)) == 0


@given(
    start=st.dates(min_value=date(2020, 1, 1), max_value=date(2030, 12, 31)),
    months=st.integers(min_value=-240, max_value=240),
)
def test_add_months_never_produces_an_invalid_day(start: date, months: int) -> None:
    shifted = add_months(start, months)
    assert months_between(start, shifted) == months
    assert shifted.day <= month_end(shifted).day
