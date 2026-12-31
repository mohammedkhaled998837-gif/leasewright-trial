"""How much of the debt given up on came back, which is what a write-off policy is judged on.

A write-off is not always final: a tenant sometimes pays after the debt was written off, and the
reversal records it. The bad-debt reports state the net loss and never the share that returned, so
nothing said whether the office writes off too early or too late. This reads the reversals against
what was written off in the same window.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

BASIS_POINTS = 10_000

WINDOW_SQL = """
SELECT substr(day,1,7) AS period,
       sum(CASE WHEN kind='write-off' THEN amount_cents ELSE 0 END) AS written,
       sum(CASE WHEN kind='write-off reversed' THEN -amount_cents ELSE 0 END) AS recovered
FROM through_day WHERE account='loss' AND day BETWEEN ? AND ?
GROUP BY period ORDER BY period
"""


@dataclass(frozen=True)
class RecoveryRow:
    """One month's write-offs and how much of them came back."""

    period: str
    written_off_cents: Cents
    recovered_cents: Cents

    @property
    def recovery_bp(self) -> int:
        if self.written_off_cents <= 0:
            return 0
        return self.recovered_cents * BASIS_POINTS // self.written_off_cents


@dataclass(frozen=True)
class RecoveryTotal:
    """The window's write-offs and the share that came back."""

    written_off_cents: Cents
    recovered_cents: Cents

    @property
    def recovery_bp(self) -> int:
        if self.written_off_cents <= 0:
            return 0
        return self.recovered_cents * BASIS_POINTS // self.written_off_cents


class WriteOffRecoveryService(AuditedComponent):
    """One query over the write-offs, read month by month."""

    def rows(self, *, start: date, end: date) -> list[RecoveryRow]:
        found = movements(self._database, WINDOW_SQL, (start.isoformat(), end.isoformat()))
        return [
            RecoveryRow(row["period"], int(row["written"]), int(row["recovered"])) for row in found
        ]

    def total(self, rows: list[RecoveryRow]) -> RecoveryTotal:
        return RecoveryTotal(
            written_off_cents=sum(row.written_off_cents for row in rows),
            recovered_cents=sum(row.recovered_cents for row in rows),
        )
