"""Adding a list of rows up by one of their fields.

Two reports needed the same thing - one line per property with a count and a total - and a
third would have written it again. The rule is here once: the key is the field the report groups
by, the value is the field it adds, and the result is ordered by the key so two runs of the same
data print the same page.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Total:
    """One line of a summary: the key, how many rows carried it, and what they add up to."""

    key: str
    rows: int
    total: int


def sum_by(rows: Sequence[Any], *, key: str, value: str) -> list[Total]:
    """Add ``value`` up per ``key`` across ``rows``, ordered by the key."""
    found: dict[str, Total] = {}
    for row in rows:
        name = str(getattr(row, key))
        amount = int(getattr(row, value))
        current = found.get(name)
        found[name] = (
            Total(key=name, rows=1, total=amount)
            if current is None
            else Total(key=name, rows=current.rows + 1, total=current.total + amount)
        )
    return [found[name] for name in sorted(found)]
