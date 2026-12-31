"""The months a lease's term covers against the months its bills cover.

The ends of a term are easy to see and the middle is not. A lease billed in January and again in
June has four months nobody charged for, and neither the first bill nor the last one shows it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

MONTHS_IN_YEAR = 12

MONTHS_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, l.start_date, l.end_date, "
    "l.status, (SELECT group_concat(substr(i.period_start, 1, 7), ',') FROM documents i "
    "WHERE i.lease_id = l.id AND i.status != 'void' AND i.cam_pool_id IS NULL "
    "AND NOT i.is_percentage) AS billed_months "
    "FROM tenancies l JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE ? BETWEEN l.start_date AND l.through_date "
    "ORDER BY p.code, l.code"
)


def month_keys(start: date, end: date) -> list[str]:
    """Every month between two days, as the ``YYYY-MM`` keys the invoices carry."""
    keys: list[str] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        keys.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == MONTHS_IN_YEAR + 1:
            year, month = year + 1, 1
    return keys


@dataclass(frozen=True)
class BillingMonthRow:
    """One running lease and the months of its term no bill covered."""

    lease_code: str
    property_code: str
    start_date: date
    end_date: date | None
    billed_months: tuple[str, ...]
    missing_months: tuple[str, ...]

    @property
    def is_gapped(self) -> bool:
        return bool(self.missing_months)


@dataclass(frozen=True)
class BillingMonthTotal:
    """How many leases were looked at, how many have a hole, and how many months are missing."""

    leases: int
    gapped: int
    missing_months: int


class BillingMonthService(AuditedComponent):
    """One query over the terms and the months the invoices carry."""

    def rows(self, *, as_of: date) -> tuple[list[BillingMonthRow], BillingMonthTotal]:
        found = movements(self._database, MONTHS_SQL, (as_of.isoformat(),), through=as_of)
        rows: list[BillingMonthRow] = []
        for row in found:
            start = date.fromisoformat(str(row["start_date"]))
            raw_end = row["end_date"]
            term_end = as_of if raw_end is None else min(date.fromisoformat(str(raw_end)), as_of)
            billed = tuple(
                sorted({key for key in str(row["billed_months"] or "").split(",") if key})
            )
            missing = tuple(key for key in month_keys(start, term_end) if key not in billed)
            rows.append(
                BillingMonthRow(
                    lease_code=str(row["lease_code"]),
                    property_code=str(row["property_code"]),
                    start_date=start,
                    end_date=None if raw_end is None else date.fromisoformat(str(raw_end)),
                    billed_months=billed,
                    missing_months=missing,
                )
            )
        total = BillingMonthTotal(
            leases=len(rows),
            gapped=sum(1 for row in rows if row.is_gapped),
            missing_months=sum(len(row.missing_months) for row in rows),
        )
        return sorted(rows, key=lambda row: (-len(row.missing_months), row.lease_code)), total
