"""The stored form of a lease option."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from leasewright.calendar_math import Period
from leasewright.domain.options import Option
from leasewright.models.dates import parse_date, parse_optional_date
from leasewright.models.enums import OptionKind, OptionStatus


@dataclass(frozen=True)
class OptionRecord:
    id: int
    lease_id: int
    kind: OptionKind
    window_start: date
    window_end: date
    notice_days: int
    status: OptionStatus
    exercised_on: date | None
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> OptionRecord:
        return cls(
            id=row["id"],
            lease_id=row["lease_id"],
            kind=OptionKind(row["kind"]),
            window_start=parse_date(row["window_start"]),
            window_end=parse_date(row["window_end"]),
            notice_days=row["notice_days"],
            status=OptionStatus(row["status"]),
            exercised_on=parse_optional_date(row["exercised_on"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def as_option(self) -> Option:
        """The domain view, so the rules never read a row directly."""
        return Option(
            id=self.id,
            lease_id=self.lease_id,
            kind=self.kind,
            window=Period(self.window_start, self.window_end),
            notice_days=self.notice_days,
            status=self.status,
            exercised_on=self.exercised_on,
        )
