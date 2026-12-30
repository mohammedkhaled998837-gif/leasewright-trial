"""Helpers every export module shares: one record per row, one sum per group."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict
from typing import Any


def _record(row: Any, *, dates: Sequence[str] = (), empty: Sequence[str] = ()) -> dict[str, object]:
    """A row as a sheet record: its own fields, dates as ISO text, blanks for missing values.

    Every writer below was the same dictionary built by hand, which is the kind of copy that
    drifts: one of them formats a date differently and the sheet stops matching the screen.
    """
    data: dict[str, Any] = asdict(row)
    for name in dates:
        value = data.get(name)
        data[name] = "" if value is None else value.isoformat()
    for name in empty:
        data[name] = data.get(name) or ""
    return data
