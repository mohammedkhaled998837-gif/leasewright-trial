"""The two collaborators every store and service needs, injected once.

Stores and services differ in what they do, not in what they hold: a database
handle and an audit trail. Keeping that in one class means the constructor
exists once, and a new store cannot forget the audit trail.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database

COLUMN_NAME = re.compile(r"^[a-z_][a-z0-9_]*$")


class AuditedComponent:
    """Base for anything that reads and writes through the audited database."""

    def __init__(self, database: Database, audit: AuditTrail) -> None:
        self._database = database
        self._audit = audit

    @property
    def database(self) -> Database:
        return self._database

    def insert_audited(  # noqa: PLR0913 - one row plus its audit entry, all required
        self,
        *,
        table: str,
        values: Mapping[str, Any],
        actor: str,
        occurred_at: str,
        entity: str,
        entity_id: str | int | None = None,
        action: str,
        details: Mapping[str, Any] | None = None,
        stamp: bool = True,
    ) -> int:
        """Insert one row and record the audit entry that explains it.

        Every store method that adds a record was writing the same insert and
        the same audit call, so the pair lives here once. Callers keep their own
        transaction: this does not open one, because a store often inserts two
        related rows and wants both to land or neither. Leaving ``entity_id`` out
        audits the row this call just created, which is the common case.
        """
        # The created-at stamp is not optional on any table that takes one, so it
        # is added here rather than spelled out by every store; ``stamp=False`` is
        # for the rare table that has no such column.
        row_values = {**values, "created_at": occurred_at} if stamp else dict(values)
        if not row_values:
            raise ValueError("an insert needs at least one column")
        columns = list(row_values)
        for column in columns:
            if not COLUMN_NAME.match(column):
                raise ValueError(f"column name {column!r} is not a plain identifier")
        placeholders = ", ".join("?" for _ in columns)
        # Every identifier was matched against COLUMN_NAME above, and the values
        # still travel as bound parameters.
        row_id = self._database.insert(
            f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",  # noqa: S608
            tuple(row_values[column] for column in columns),
        )
        self._audit.record(
            actor=actor,
            occurred_at=occurred_at,
            entity=entity,
            entity_id=row_id if entity_id is None else entity_id,
            action=action,
            details=details,
        )
        return row_id
