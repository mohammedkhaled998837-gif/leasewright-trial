"""Money parsing, rounding and allocation, including the awkward cases."""

from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from leasewright.errors import UnusableInput
from leasewright.money import (
    RoundingMode,
    allocate,
    apply_rate,
    apply_ratio,
    format_cents,
    parse_cents,
    parse_rate,
    split_evenly,
    sum_cents,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0", 0),
        ("0.00", 0),
        ("-0.00", 0),
        ("1", 100),
        ("1.5", 150),
        ("1.05", 105),
        ("-12.34", -1234),
        ("+7.25", 725),
        (" 3.10 ", 310),
        ("0.01", 1),
    ],
)
def test_parse_cents_accepts_plain_decimals(raw: str, expected: int) -> None:
    assert parse_cents(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["", "   ", "-", "+", ".", "1.", ".5", "1,000.00", "1e3", "12.345", "1 000", "abc", "1.2.3"],
)
def test_parse_cents_refuses_ambiguous_input(raw: str) -> None:
    with pytest.raises(UnusableInput):
        parse_cents(raw)


def test_parse_cents_refuses_out_of_range() -> None:
    with pytest.raises(UnusableInput):
        parse_cents("100000000000000.00")


def test_parse_cents_names_the_field_in_the_failure() -> None:
    with pytest.raises(UnusableInput) as caught:
        parse_cents("nope", field="deposit")
    assert caught.value.details["field"] == "deposit"


@pytest.mark.parametrize(
    ("value", "expected"),
    [(0, "0.00"), (1, "0.01"), (-1, "-0.01"), (123456, "1234.56"), (-5, "-0.05")],
)
def test_format_cents_pads_and_signs(value: int, expected: str) -> None:
    assert format_cents(value) == expected


def test_format_cents_appends_currency() -> None:
    assert format_cents(250, currency="USD") == "2.50 USD"


def test_round_trip_through_text_is_lossless() -> None:
    for cents in (-999, -1, 0, 1, 7, 12345, 10**9):
        assert parse_cents(format_cents(cents)) == cents


def test_apply_rate_rounds_half_up() -> None:
    assert apply_rate(1000, Decimal("0.075")) == 75
    assert apply_rate(333, Decimal("0.5")) == 167
    assert apply_rate(334, Decimal("0.5")) == 167


def test_apply_rate_half_even_moves_to_the_even_cent() -> None:
    assert apply_rate(333, Decimal("0.5"), mode=RoundingMode.HALF_EVEN) == 166
    assert apply_rate(334, Decimal("0.5"), mode=RoundingMode.HALF_EVEN) == 167


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        (RoundingMode.FLOOR, -51),
        (RoundingMode.CEILING, -50),
        (RoundingMode.DOWN, -50),
        (RoundingMode.UP, -51),
        (RoundingMode.HALF_UP, -51),
        (RoundingMode.HALF_EVEN, -50),
    ],
)
def test_rounding_modes_disagree_only_where_they_should(mode: RoundingMode, expected: int) -> None:
    assert apply_ratio(-101, 1, 2, mode=mode) == expected


def test_apply_ratio_refuses_zero_denominator() -> None:
    with pytest.raises(UnusableInput):
        apply_ratio(100, 1, 0)


@pytest.mark.parametrize("raw", ["-0.01", "nan", "Infinity", "abc"])
def test_parse_rate_refuses_unusable_rates(raw: str) -> None:
    with pytest.raises(UnusableInput):
        parse_rate(raw)


def test_parse_rate_accepts_decimal_and_text() -> None:
    assert parse_rate(Decimal("0.0325")) == Decimal("0.0325")
    assert parse_rate(" 0.10 ") == Decimal("0.10")


def test_allocate_sums_exactly_on_an_awkward_split() -> None:
    parts = allocate(1000, [1, 1, 1])
    assert parts == [334, 333, 333]
    assert sum(parts) == 1000


def test_allocate_breaks_ties_by_position() -> None:
    assert allocate(5, [1, 1, 1, 1]) == [2, 1, 1, 1]


def test_allocate_handles_a_negative_total_symmetrically() -> None:
    assert allocate(-1000, [1, 1, 1]) == [-334, -333, -333]


def test_allocate_by_area_weights() -> None:
    assert allocate(10001, [120, 80, 50]) == [4801, 3200, 2000]


def test_allocate_refuses_zero_weights_with_a_total() -> None:
    with pytest.raises(UnusableInput):
        allocate(500, [0, 0])


def test_allocate_returns_zeros_when_both_sides_are_zero() -> None:
    assert allocate(0, [0, 0, 0]) == [0, 0, 0]


def test_allocate_refuses_negative_weights_and_empty_weights() -> None:
    with pytest.raises(UnusableInput):
        allocate(100, [1, -1])
    with pytest.raises(UnusableInput):
        allocate(100, [])


def test_split_evenly_refuses_zero_parts() -> None:
    with pytest.raises(UnusableInput):
        split_evenly(100, 0)


@given(
    total=st.integers(min_value=-(10**9), max_value=10**9),
    weights=st.lists(st.integers(min_value=0, max_value=500), min_size=1, max_size=40).filter(
        lambda items: sum(items) > 0
    ),
)
def test_allocation_always_adds_back_to_the_total(total: int, weights: list[int]) -> None:
    parts = allocate(total, weights)
    assert sum(parts) == total
    assert all(isinstance(part, int) for part in parts)


@given(
    cents=st.integers(min_value=-(10**12), max_value=10**12),
    rate=st.decimals(min_value=Decimal("0"), max_value=Decimal("3"), places=6),
)
def test_rate_application_never_returns_a_float(cents: int, rate: Decimal) -> None:
    assert isinstance(apply_rate(cents, rate), int)


def test_sum_cents_refuses_to_overflow() -> None:
    with pytest.raises(UnusableInput):
        sum_cents([10**15, 10**15])
