"""One way to turn a row of a report into a spreadsheet row.

Most of the sheet exports in this package are the same three steps: name the columns, copy a field
per column, hand the rows to the sheet writer. Written out fifty times, that is fifty places to
change when the way a date or an empty value is written changes, so it lives here once.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from datetime import date
from typing import Any

from leasewright.io.sheet import write_sheet


def cell(value: Any) -> Any:
    """What a field looks like in a sheet: a date as text, an empty value as nothing."""
    if value is None:
        return ""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return "yes" if value else ""
    return value


def sheet_export(
    columns: Sequence[str],
    rows: Iterable[Any],
    values: Callable[[Any], dict[str, Any]] | None = None,
) -> str:
    """A sheet of ``columns``, one per field of the row unless ``values`` says otherwise.

    ``values`` is for the reports whose sheet column is not a field of the row: a computed gap, a
    count that only exists after a date is applied. Everything else reads the field of the same
    name, which is what makes the fifty exports one shape.
    """
    if values is None:
        return write_sheet(
            columns, ({name: cell(getattr(row, name)) for name in columns} for row in rows)
        )
    return write_sheet(columns, (values(row) for row in rows))
