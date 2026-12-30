"""Shared reading and writing for the CSV surfaces.

Every export writes a header and then one row per record, and every import refuses
unknown or missing columns before it writes anything. Both halves live here so a
new sheet cannot quietly drift from the others: an import that accepts a
misspelled column looks like a successful import of nothing.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Mapping, Sequence

from leasewright.errors import UnusableInput

Row = Mapping[str, object]


def write_sheet(columns: Sequence[str], records: Iterable[Row]) -> str:
    """Render ``records`` as CSV with ``columns`` as the header, in that order."""
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer, fieldnames=list(columns), lineterminator="\n", extrasaction="ignore"
    )
    writer.writeheader()
    for record in records:
        writer.writerow(record)
    return buffer.getvalue()


def read_sheet(
    text: str,
    columns: Sequence[str],
    required: Sequence[str],
    *,
    label: str,
) -> list[dict[str, str]]:
    """Parse ``text``, refusing unknown or missing columns before any write.

    ``label`` names the sheet in the message, so a refusal says which file the
    person has to fix.
    """
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise UnusableInput(f"the {label} has no header row")
    unknown = [name for name in reader.fieldnames if name not in columns]
    if unknown:
        raise UnusableInput(
            f"unknown columns in the {label}: {', '.join(sorted(unknown))}",
            columns=unknown,
        )
    missing = [name for name in required if name not in reader.fieldnames]
    if missing:
        raise UnusableInput(
            f"missing columns in the {label}: {', '.join(missing)}", columns=missing
        )
    return [dict(row) for row in reader]
