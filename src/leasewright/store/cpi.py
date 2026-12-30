"""Published CPI changes, recorded once against the date they apply from.

A lease that escalates with an index needs the index's own number, and the domain refuses to
guess one: a missing reading billed as zero quietly keeps last year's rent. This is where the
number comes in - one row per effective date, with the source it came from, so a later
question about an escalation can be answered by the record rather than by memory.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from leasewright.errors import Conflict, UnusableInput
from leasewright.store.base import require_row
from leasewright.wiring import AuditedComponent

MAX_CHANGE_BP = 10_000


@dataclass(frozen=True)
class CpiReading:
    effective: date
    change_bp: int
    source: str | None
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Any) -> CpiReading:
        return cls(
            effective=date.fromisoformat(row["effective_date"]),
            change_bp=int(row["change_bp"]),
            source=row["source"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


class CpiStore(AuditedComponent):
    """The index changes the billing run reads, keyed by the date they apply from."""

    def record(
        self,
        *,
        actor: str,
        occurred_at: str,
        effective: date,
        change_bp: int,
        source: str | None = None,
        replace: bool = False,
    ) -> CpiReading:
        """Record the published change for one date.

        Recording the same change twice is the same reading, not a second one, so a nightly
        job that repeats is harmless. A different number for a date that already has one is
        a conflict: a provisional reading that a statistical office revised is corrected
        with ``replace``, which is a decision someone makes on the record.
        """
        if change_bp > MAX_CHANGE_BP or change_bp < -MAX_CHANGE_BP:
            raise UnusableInput(
                "a CPI change is a percentage in basis points, so within 10000",
                field="change_bp",
                change_bp=change_bp,
            )
        cleaned = (source or "").strip() or None
        with self._database.transaction():
            existing = self._find(effective)
            if existing is not None and existing.change_bp == change_bp:
                return existing
            if existing is not None and not replace:
                raise Conflict(
                    f"a CPI reading for {effective} is already recorded at "
                    f"{existing.change_bp} basis points; replace it explicitly",
                    effective=effective.isoformat(),
                    recorded_bp=existing.change_bp,
                )
            if existing is None:
                self._database.insert(
                    "INSERT INTO cpi_readings (effective_date, change_bp, source, created_at, "
                    "updated_at) VALUES (?, ?, ?, ?, ?)",
                    (effective.isoformat(), change_bp, cleaned, occurred_at, occurred_at),
                )
            else:
                self._database.execute(
                    "UPDATE cpi_readings SET change_bp = ?, source = ?, updated_at = ? "
                    "WHERE effective_date = ?",
                    (change_bp, cleaned, occurred_at, effective.isoformat()),
                )
            self._audit.record(
                actor=actor,
                action="cpi.record",
                entity="cpi_reading",
                entity_id=effective.isoformat(),
                occurred_at=occurred_at,
                details={
                    "effective": effective.isoformat(),
                    "change_bp": change_bp,
                    "source": cleaned,
                    "replaced": existing is not None,
                },
            )
        return self.get(effective)

    def get(self, effective: date) -> CpiReading:
        row = self._database.query_one(
            "SELECT * FROM cpi_readings WHERE effective_date = ?", (effective.isoformat(),)
        )
        return CpiReading.from_row(require_row(row, "cpi reading", str(effective)))

    def readings(self) -> dict[date, int]:
        """Every reading, in the shape the rent schedule takes."""
        return {
            date.fromisoformat(row["effective_date"]): int(row["change_bp"])
            for row in self._database.query(
                "SELECT effective_date, change_bp FROM cpi_readings ORDER BY effective_date"
            )
        }

    def all(self) -> list[CpiReading]:
        return [
            CpiReading.from_row(row)
            for row in self._database.query("SELECT * FROM cpi_readings ORDER BY effective_date")
        ]

    def _find(self, effective: date) -> CpiReading | None:
        row = self._database.query_one(
            "SELECT * FROM cpi_readings WHERE effective_date = ?", (effective.isoformat(),)
        )
        return None if row is None else CpiReading.from_row(row)
