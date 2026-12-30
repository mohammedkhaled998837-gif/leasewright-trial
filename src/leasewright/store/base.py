"""Shared write helpers: allowlisted updates, timestamps and row counts.

Every store update goes through :func:`apply_updates`, so the set of writable
columns is declared in one place per table, unknown keys are refused instead of
ignored, and a zero-row update is a conflict rather than a silent success.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date
from typing import Any

from leasewright.constants import MAX_PAGE_SIZE, MIN_PAGE_SIZE
from leasewright.db.connection import Database
from leasewright.errors import Conflict, NotFound, UnusableInput
from leasewright.store.sql_safety import checked_column

Coercer = Callable[[Any], Any]


def as_text(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise UnusableInput(f"expected a non-blank string, got {value!r}")
    return value.strip()


def as_optional_text(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise UnusableInput(f"expected text, got {value!r}")
    return value.strip() or None


def as_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise UnusableInput(f"expected a whole number, got {value!r}")
    return value


def as_bool(value: Any) -> int:
    if not isinstance(value, bool):
        raise UnusableInput(f"expected a boolean, got {value!r}")
    return int(value)


def as_date_text(value: Any) -> str:
    if isinstance(value, date):
        return value.isoformat()
    raise UnusableInput(f"expected a date, got {value!r}")


def as_optional_date_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value.isoformat()
    raise UnusableInput(f"expected a date, got {value!r}")


def apply_updates(
    database: Database,
    *,
    table: str,
    entity: str,
    entity_id: int,
    changes: Mapping[str, Any],
    coercers: Mapping[str, Coercer],
    stamp_field: str = "updated_at",
    stamp: str | None = None,
) -> None:
    """Write an allowlisted set of columns to one row, refusing empty or unknown input."""
    if not changes:
        raise UnusableInput(f"no fields to update on {entity} {entity_id}")
    assignments: list[str] = []
    values: list[Any] = []
    for field_name, raw_value in changes.items():
        column = checked_column(field_name, coercers, field="field")
        assignments.append(f"{column} = ?")
        values.append(coercers[column](raw_value))
    if stamp is not None and stamp_field not in changes:
        assignments.append(f"{stamp_field} = ?")
        values.append(stamp)
    values.append(entity_id)
    cursor = database.query_one(
        f"UPDATE {table} SET {', '.join(assignments)} WHERE id = ? RETURNING id",  # noqa: S608
        values,
    )
    if cursor is None:
        raise Conflict(f"no {entity} with id {entity_id} to update", entity=entity)


def require_row(row: Any, entity: str, identifier: object) -> Any:
    """Turn a missing row into a not-found failure instead of a ``None`` leak."""
    if row is None:
        raise NotFound(entity, identifier)
    return row


def paginate(limit: int, offset: int) -> tuple[int, int]:
    """Validate pagination, keeping a hard ceiling so a listing cannot exhaust memory."""
    if limit < MIN_PAGE_SIZE or limit > MAX_PAGE_SIZE:
        raise UnusableInput(f"limit must be between 1 and 1000, got {limit}")
    if offset < 0:
        raise UnusableInput(f"offset must not be negative, got {offset}")
    return limit, offset
