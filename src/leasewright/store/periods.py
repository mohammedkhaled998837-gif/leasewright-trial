"""Closed accounting periods: the months nobody may post into any more.

A period close is only worth having if every money write is refused, so the
refusal is not a rule each command remembers: it is installed once on the
database's insert path, which reads the business date out of the row being
written. A month is closed when its latest event is a close, so the history of
who opened it, who shut it and why survives every reopen.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from leasewright.db.connection import Database
from leasewright.errors import RuleViolation, UnusableInput
from leasewright.wiring import AuditedComponent

# Which column of which table carries the date a posting is dated. A table that
# is not here has no business date of its own and is guarded by its store.
DATED_COLUMNS: Mapping[str, tuple[str, ...]] = {
    "invoices": ("issue_date",),
    "invoice_adjustments": ("posted_on",),
    "released_applications": ("released_on",),
    "write_offs": ("occurred_at",),
    "payment_refunds": ("occurred_at",),
    "owner_distributions": ("created_at",),
    "payments": ("received_on",),
    "payment_applications": ("applied_on",),
    "dunning_events": ("sent_on",),
    "deposit_movements": ("occurred_on",),
    "abatement_windows": ("start_date",),
}

MONTH_LENGTH = 7
MONTHS_IN_YEAR = 12

TABLE_NOUNS: Mapping[str, str] = {
    "invoices": "an invoice",
    "invoice_adjustments": "an adjustment",
    "released_applications": "a payment release",
    "write_offs": "a write-off",
    "payment_refunds": "a refund",
    "owner_distributions": "an owner distribution",
    "payments": "a payment",
    "payment_applications": "a payment application",
    "dunning_events": "a dunning event",
    "deposit_movements": "a deposit movement",
    "abatement_windows": "an abatement window",
}

_INSERT = re.compile(r"INSERT\s+INTO\s+(\w+)\s*\(([^)]*)\)", re.IGNORECASE)


def month_of(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def parse_month(text: str) -> str:
    """Accept ``YYYY-MM`` and refuse anything that is not a real month."""
    cleaned = text.strip()
    if len(cleaned) != MONTH_LENGTH or cleaned[4] != "-" or not cleaned[:4].isdigit():
        raise UnusableInput(f"a month is written YYYY-MM, got {text!r}", field="month")
    year, month = int(cleaned[:4]), int(cleaned[5:])
    if not 1 <= month <= MONTHS_IN_YEAR:
        raise UnusableInput(f"{text!r} is not a month", field="month")
    return f"{year:04d}-{month:02d}"


@dataclass(frozen=True)
class PeriodEvent:
    id: int
    month: str
    action: str
    actor: str
    occurred_at: str
    reason: str | None

    @property
    def closes(self) -> bool:
        return self.action == "close"


class PeriodStore(AuditedComponent):
    """Close and reopen months, and answer whether one is shut."""

    def close(
        self, *, actor: str, occurred_at: str, month: str, note: str | None = None
    ) -> PeriodEvent:
        target = parse_month(month)
        if self.is_closed(target):
            raise RuleViolation(f"{target} is already closed", month=target)
        with self._database.transaction():
            event_id = self.insert_audited(
                table="period_events",
                values={
                    "month": target,
                    "action": "close",
                    "actor": actor,
                    "occurred_at": occurred_at,
                    "reason": note,
                },
                actor=actor,
                occurred_at=occurred_at,
                entity="period",
                entity_id=target,
                action="period.close",
                stamp=False,
                details={"month": target, "note": note},
            )
        return self.get(event_id)

    def reopen(self, *, actor: str, occurred_at: str, month: str, reason: str) -> PeriodEvent:
        target = parse_month(month)
        if not (reason or "").strip():
            raise UnusableInput("reopening a period needs a reason", field="reason")
        if not self.is_closed(target):
            raise RuleViolation(f"{target} is not closed", month=target)
        with self._database.transaction():
            event_id = self.insert_audited(
                table="period_events",
                values={
                    "month": target,
                    "action": "reopen",
                    "actor": actor,
                    "occurred_at": occurred_at,
                    "reason": reason.strip(),
                },
                actor=actor,
                occurred_at=occurred_at,
                entity="period",
                entity_id=target,
                action="period.reopen",
                stamp=False,
                details={"month": target, "reason": reason.strip()},
            )
        return self.get(event_id)

    def get(self, event_id: int) -> PeriodEvent:
        row = self._database.query_one("SELECT * FROM period_events WHERE id = ?", (event_id,))
        if row is None:
            raise RuleViolation(f"no period event {event_id}", event_id=event_id)
        return _event(row)

    def events(self, month: str | None = None) -> list[PeriodEvent]:
        if month is None:
            rows = self._database.query("SELECT * FROM period_events ORDER BY id")
        else:
            rows = self._database.query(
                "SELECT * FROM period_events WHERE month = ? ORDER BY id", (parse_month(month),)
            )
        return [_event(row) for row in rows]

    def closed_months(self) -> list[str]:
        """Every month whose latest event is a close."""
        rows = self._database.query(
            "SELECT month FROM period_events e WHERE action = 'close' AND id = "
            "(SELECT max(id) FROM period_events WHERE month = e.month) ORDER BY month"
        )
        return [row["month"] for row in rows]

    def is_closed(self, month: str) -> bool:
        latest = self._database.query_one(
            "SELECT action FROM period_events WHERE month = ? ORDER BY id DESC LIMIT 1",
            (parse_month(month),),
        )
        return latest is not None and latest["action"] == "close"

    def assert_open(self, day: date, *, what: str) -> None:
        """Refuse a posting dated inside a closed month, naming both."""
        month = month_of(day)
        if self.is_closed(month):
            raise RuleViolation(
                f"{what} is dated {day.isoformat()}, inside {month}, which is closed; "
                "reopen the period first",
                month=month,
                day=day.isoformat(),
            )


def _event(row: Any) -> PeriodEvent:
    return PeriodEvent(
        id=row["id"],
        month=row["month"],
        action=row["action"],
        actor=row["actor"],
        occurred_at=row["occurred_at"],
        reason=row["reason"],
    )


def install_guard(database: Database, periods: PeriodStore, *, today: date | None = None) -> None:
    """Make every dated insert on ``database`` refuse a closed month.

    One hook on the insert path, so a money write cannot skip the rule by being
    written from a path nobody remembered to update.
    """

    def guard(sql: str, parameters: Sequence[Any] | Mapping[str, Any]) -> None:
        match = _INSERT.match(sql.strip())
        if match is None:
            return
        table, columns = match.group(1).lower(), match.group(2)
        dated = DATED_COLUMNS.get(table)
        if not dated:
            return
        names = [name.strip().strip('"') for name in columns.split(",")]
        values = parameters if isinstance(parameters, Mapping) else list(parameters)
        for name in dated:
            if name not in names:
                continue
            raw = values[name] if isinstance(values, Mapping) else values[names.index(name)]
            if not isinstance(raw, str) or len(raw) < MONTH_LENGTH:
                continue
            day = posting_date(raw)
            if day is not None:
                noun = TABLE_NOUNS[table]
                periods.assert_open(day, what=noun)
                if today and day > today and table != "abatement_windows":
                    raise RuleViolation(f"{noun} dated {day} is in the future (today is {today})")

    database.set_write_guard(guard)


def posting_date(raw: str) -> date | None:
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None
