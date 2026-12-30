"""Adding rows up by one field, which two reports and a third will need."""

from __future__ import annotations

from dataclasses import dataclass

from leasewright.service.totals import Total, sum_by


@dataclass(frozen=True)
class Row:
    property_code: str
    amount: int


def test_rows_are_added_up_per_key_in_key_order() -> None:
    """The same data prints the same page twice, whatever order it arrived in."""
    rows = [
        Row(property_code="P2", amount=100),
        Row(property_code="P1", amount=50),
        Row(property_code="P1", amount=25),
    ]
    assert sum_by(rows, key="property_code", value="amount") == [
        _total("P1", 2, 75),
        _total("P2", 1, 100),
    ]


def test_no_rows_is_an_empty_summary() -> None:
    """Nothing to add up is not an error, it is an empty page."""
    assert sum_by([], key="property_code", value="amount") == []


def _total(key: str, rows: int, total: int) -> Total:
    return Total(key=key, rows=rows, total=total)
