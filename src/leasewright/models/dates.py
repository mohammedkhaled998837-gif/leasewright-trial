"""One place that turns stored text into dates, and back.

Every table keeps dates as ISO text so string order is chronological. The
conversion lives here so a null column and a null value mean the same thing in
every mapper.
"""

from __future__ import annotations

from datetime import date


def parse_date(value: str) -> date:
    """Parse a required ISO date column."""
    return date.fromisoformat(value)


def parse_optional_date(value: str | None) -> date | None:
    """Parse a nullable ISO date column."""
    return None if value is None else date.fromisoformat(value)


def to_text(value: date) -> str:
    return value.isoformat()


def to_optional_text(value: date | None) -> str | None:
    return None if value is None else value.isoformat()
