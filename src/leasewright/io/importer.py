"""Row-by-row import with a savepoint per row.

Every importer in this package does the same thing: take a header-checked list of
rows, apply each one inside its own savepoint, keep the good ones and report the
bad ones by line number. Writing that loop once means a new import format cannot
forget the savepoint, and a refused row cannot take the whole file down with it.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from leasewright.db.connection import Database
from leasewright.errors import LeasewrightError, UnusableInput


@dataclass(frozen=True)
class ImportOutcome:
    """What a file produced: the labels of the rows that landed, and the refusals."""

    applied: tuple[str, ...]
    failures: tuple[dict[str, Any], ...]

    @property
    def refused(self) -> int:
        return len(self.failures)


SAVEPOINTS: frozenset[str] = frozenset({"charge_import_row", "lease_import_row"})


def checked_savepoint(name: str) -> str:
    """A savepoint name the module knows, because the name goes into the SQL itself.

    SQLite takes no parameter for a savepoint name, so the name is interpolated. Keeping the
    allowed names in one set means a caller cannot put arbitrary text into the statement.
    """
    if name not in SAVEPOINTS:
        raise UnusableInput(f"{name!r} is not a savepoint this importer uses", field="savepoint")
    return name


def import_rows(
    database: Database,
    rows: Sequence[dict[str, str]],
    apply_row: Callable[[dict[str, str]], str],
    *,
    savepoint: str,
) -> ImportOutcome:
    """Apply each row in its own savepoint, collecting refusals by line number.

    ``apply_row`` returns the label that identifies what it created. Any failure
    it raises that is a LeasewrightError is recorded against the row and the loop
    carries on; anything else is a bug in the importer and is allowed to escape.
    """
    point = checked_savepoint(savepoint)
    applied: list[str] = []
    failures: list[dict[str, Any]] = []
    with database.transaction():
        for number, row in enumerate(rows, start=2):
            if not any((value or "").strip() for value in row.values()):
                # A trailing blank line in a spreadsheet is not a failed row.
                continue
            database.execute(f"SAVEPOINT {point}")
            try:
                label = apply_row(row)
            except LeasewrightError as error:
                database.execute(f"ROLLBACK TO {point}")
                database.execute(f"RELEASE {point}")
                failures.append({"row": number, "code": error.code, "message": error.message})
                continue
            database.execute(f"RELEASE {point}")
            applied.append(label)
    return ImportOutcome(tuple(applied), tuple(failures))
