"""Where an unexpected error goes so someone can find it later.

A crash that only prints a traceback and exits leaves nothing behind: by the time the
operator asks why last night's billing run stopped, the terminal is gone. Every unexpected
error is written here, in the same database it happened against, with the command, the
code and the traceback; `admin errors` reads it back and the nightly health check fails
while recent entries exist.
"""

from __future__ import annotations

import traceback
from dataclasses import dataclass

from leasewright.metrics import ERRORS_RECORDED, Counters
from leasewright.wiring import AuditedComponent


@dataclass(frozen=True)
class JournalEntry:
    id: int
    occurred_at: str
    command: str
    error_code: str
    message: str
    detail: str | None


class ErrorJournal(AuditedComponent):
    """The install's own record of what went wrong."""

    def record(
        self,
        *,
        occurred_at: str,
        command: str,
        error_code: str,
        message: str,
        error: BaseException | None = None,
    ) -> int:
        detail = None
        if error is not None:
            detail = "".join(traceback.format_exception(type(error), error, error.__traceback__))[
                -4000:
            ]
        with self._database.transaction():
            Counters(self._database, self._audit).bump(ERRORS_RECORDED, occurred_at=occurred_at)
            return self._database.insert(
                "INSERT INTO error_journal (occurred_at, command, error_code, message, detail) "
                "VALUES (?, ?, ?, ?, ?)",
                (occurred_at, command, error_code, message[:2000], detail),
            )

    def recent(self, *, limit: int = 20) -> list[JournalEntry]:
        rows = self._database.query(
            "SELECT id, occurred_at, command, error_code, message, detail "
            "FROM error_journal ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return [
            JournalEntry(
                id=int(row["id"]),
                occurred_at=row["occurred_at"],
                command=row["command"],
                error_code=row["error_code"],
                message=row["message"],
                detail=row["detail"],
            )
            for row in rows
        ]

    def count_since(self, *, since: str) -> int:
        value = self._database.scalar(
            "SELECT count(*) FROM error_journal WHERE occurred_at >= ?", (since,)
        )
        return int(value or 0)
