"""What changed in a window, who changed it, and how often each action was used.

`report audit` answers a question about one record. An auditor closing a period asks the other
question: what changed in these months, who changed it, and which actions were used at all. That
answer is a read over the audit log, grouped so a person can see the shape of the change before
reading a single row.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.wiring import AuditedComponent

WINDOW_SQL = (
    "SELECT id, occurred_at, actor, action, entity, entity_id, details FROM audit_log "
    "WHERE occurred_at >= ? AND occurred_at <= ? "
    "AND (? IS NULL OR actor = ?) AND (? IS NULL OR entity = ?) AND (? IS NULL OR action = ?) "
    "ORDER BY occurred_at, id"
)


@dataclass(frozen=True)
class TrailEntry:
    """One change, as the audit log recorded it."""

    occurred_at: str
    actor: str
    action: str
    entity: str
    entity_id: str
    details: str

    @property
    def day(self) -> str:
        """The day the change landed, which is how an auditor asks for it."""
        return self.occurred_at[:10]


@dataclass(frozen=True)
class ActionTotal:
    """One action across the window: how many times, by how many people."""

    action: str
    entries: int
    actors: int


class AuditTrailService(AuditedComponent):
    """The audit log read as a window, with the filters an auditor actually uses."""

    def entries(
        self,
        *,
        from_date: date,
        to_date: date,
        actor: str | None = None,
        entity: str | None = None,
        action: str | None = None,
    ) -> list[TrailEntry]:
        """Every change in the window, oldest first, narrowed by the filters given."""
        found: list[TrailEntry] = []
        for row in self._database.query(
            WINDOW_SQL,
            (
                _start_of(from_date),
                _end_of(to_date),
                actor,
                actor,
                entity,
                entity,
                action,
                action,
            ),
        ):
            found.append(
                TrailEntry(
                    occurred_at=row["occurred_at"],
                    actor=row["actor"],
                    action=row["action"],
                    entity=row["entity"],
                    entity_id=str(row["entity_id"]),
                    details=row["details"],
                )
            )
        return found

    def by_action(self, entries: list[TrailEntry]) -> list[ActionTotal]:
        """The window added up by action, busiest first, which is the shape of the change."""
        grouped: dict[str, list[TrailEntry]] = {}
        for entry in entries:
            grouped.setdefault(entry.action, []).append(entry)
        totals = [
            ActionTotal(
                action=action,
                entries=len(rows),
                actors=len({row.actor for row in rows}),
            )
            for action, rows in grouped.items()
        ]
        return sorted(totals, key=lambda total: (-total.entries, total.action))

    def totals(self, entries: list[TrailEntry]) -> tuple[int, int, int]:
        """How many changes, how many people made them, and how many days they fall on."""
        return (
            len(entries),
            len({entry.actor for entry in entries}),
            len({entry.day for entry in entries}),
        )


def _start_of(day: date) -> str:
    """The first instant of the day, so a window includes everything that landed on it."""
    return f"{day.isoformat()}T00:00:00"


def _end_of(day: date) -> str:
    """The last instant of the day; the log stores offsets, so the bound stays wide."""
    return f"{day.isoformat()}T23:59:59.999999+14:00"
