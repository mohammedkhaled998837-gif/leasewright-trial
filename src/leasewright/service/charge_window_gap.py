"""The days between one charge on a code ending and the next one starting.

A charge is ended and a new one added when the amount or the service changes. Done as two steps,
the days between them bill nothing, and the tenant gets a month with a service the file says they
still have.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.wiring import AuditedComponent

WINDOWS_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, cc.code AS charge_code, "
    "lc.start_date, lc.end_date "
    "FROM lease_charges lc JOIN tenancies l ON l.id = lc.lease_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN charge_codes cc ON cc.id = lc.charge_code_id "
    "WHERE ? BETWEEN l.start_date AND l.through_date "
    "ORDER BY l.code, cc.code, lc.start_date"
)


@dataclass(frozen=True)
class ChargeGapRow:
    """One hole between two charges on the same code for the same lease."""

    lease_code: str
    property_code: str
    charge_code: str
    gap_start: date
    gap_end: date

    @property
    def days(self) -> int:
        return (self.gap_end - self.gap_start).days + 1


@dataclass(frozen=True)
class ChargeGapTotal:
    """How many codes were looked at, how many holes were found and how many days."""

    windows: int
    gaps: int
    days: int


class ChargeWindowGapService(AuditedComponent):
    """One query over every charge window, then the holes between them."""

    def rows(self, *, as_of: date) -> tuple[list[ChargeGapRow], ChargeGapTotal]:
        found = self._database.query(WINDOWS_SQL, (as_of.isoformat(),))
        windows = [
            (
                str(row["lease_code"]),
                str(row["property_code"]),
                str(row["charge_code"]),
                date.fromisoformat(str(row["start_date"])),
                None if row["end_date"] is None else date.fromisoformat(str(row["end_date"])),
            )
            for row in found
        ]
        gaps: list[ChargeGapRow] = []
        previous: dict[tuple[str, str], tuple[date, date | None]] = {}
        for lease_code, property_code, charge_code, start, end in windows:
            key = (lease_code, charge_code)
            before = previous.get(key)
            if before is not None and before[1] is not None:
                gap_start = date.fromordinal(before[1].toordinal() + 1)
                gap_end = date.fromordinal(start.toordinal() - 1)
                if gap_start <= gap_end:
                    gaps.append(
                        ChargeGapRow(
                            lease_code=lease_code,
                            property_code=property_code,
                            charge_code=charge_code,
                            gap_start=gap_start,
                            gap_end=gap_end,
                        )
                    )
            previous[key] = (start, end)
        total = ChargeGapTotal(
            windows=len(windows),
            gaps=len(gaps),
            days=sum(row.days for row in gaps),
        )
        return sorted(gaps, key=lambda row: (-row.days, row.lease_code)), total
