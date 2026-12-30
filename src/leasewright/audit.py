"""The audit trail every mutation writes through.

One choke point, one shape: who did it, what they did, which record, and a JSON
detail payload. The actor is attribution, not authentication — the tool trusts
the caller to say who it is, and SECURITY.md says so plainly. What it does
guarantee is that no write can happen without an actor being recorded, because
the stores call this inside the same transaction as the change.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from leasewright.db.connection import Database
from leasewright.errors import UnusableInput


@dataclass(frozen=True)
class AuditEntry:
    id: int
    occurred_at: str
    actor: str
    action: str
    entity: str
    entity_id: str
    details: Mapping[str, Any]

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> AuditEntry:
        return cls(
            id=row["id"],
            occurred_at=row["occurred_at"],
            actor=row["actor"],
            action=row["action"],
            entity=row["entity"],
            entity_id=row["entity_id"],
            details=json.loads(row["details"]),
        )


class AuditTrail:
    """Appends entries to ``audit_log``; never updates or deletes."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def record(
        self,
        *,
        actor: str,
        action: str,
        entity: str,
        entity_id: str | int,
        occurred_at: str,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        """Write one entry inside the caller's transaction.

        ``actor`` and ``action`` are trimmed and refused when blank: an audit
        row that cannot name who or what is worse than no row, because it looks
        like coverage.
        """
        clean_actor = actor.strip()
        if not clean_actor:
            raise UnusableInput("an audit entry needs a non-blank actor", field="actor")
        clean_action = action.strip()
        if not clean_action:
            raise UnusableInput("an audit entry needs a non-blank action", field="action")
        payload = json.dumps(dict(details or {}), sort_keys=True, default=str)
        if not self._database.in_transaction:
            raise UnusableInput(
                "audit entries are written inside the transaction that makes the change",
                action=clean_action,
            )
        self._database.insert(
            "INSERT INTO audit_log (occurred_at, actor, action, entity, entity_id, details) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (occurred_at, clean_actor, clean_action, entity, str(entity_id), payload),
        )

    def history(self, entity: str, entity_id: str | int) -> list[AuditEntry]:
        rows = self._database.query(
            "SELECT id, occurred_at, actor, action, entity, entity_id, details "
            "FROM audit_log WHERE entity = ? AND entity_id = ? ORDER BY id",
            (entity, str(entity_id)),
        )
        return [AuditEntry.from_row(row) for row in rows]

    def recent(self, limit: int = 50) -> list[AuditEntry]:
        rows = self._database.query(
            "SELECT id, occurred_at, actor, action, entity, entity_id, details "
            "FROM audit_log ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return [AuditEntry.from_row(row) for row in rows]
