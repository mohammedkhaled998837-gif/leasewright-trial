"""The notice a lease asks for against the term it runs.

Notice is the warning a tenant gives before leaving. A notice period longer than the term means the
tenant would have had to give it before moving in, which no tenant can do, and the clause reads as
a term the office can rely on.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.wiring import AuditedComponent

NOTICE_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, l.start_date, l.end_date, "
    "l.notice_days "
    "FROM leases l JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE (l.status='draft' OR l.id IN (SELECT id FROM tenancies "
    "WHERE ? BETWEEN start_date AND through_date)) AND l.end_date IS NOT NULL "
    "AND l.notice_days > 0 "
    "ORDER BY p.code, l.code"
)


@dataclass(frozen=True)
class NoticeTermRow:
    """One lease, the notice it asks for and the days its term actually runs."""

    lease_code: str
    property_code: str
    start_date: date
    end_date: date
    notice_days: int

    @property
    def term_days(self) -> int:
        return (self.end_date - self.start_date).days + 1

    @property
    def is_impossible(self) -> bool:
        return self.notice_days > self.term_days


@dataclass(frozen=True)
class NoticeTermTotal:
    """How many leases ask for notice, and how many ask for more than their term."""

    leases: int
    impossible: int


class NoticeTermService(AuditedComponent):
    """One query over the leases that ask for notice."""

    def rows(self, *, as_of: date) -> tuple[list[NoticeTermRow], NoticeTermTotal]:
        found = self._database.query(NOTICE_SQL, (as_of.isoformat(),))
        rows = [
            NoticeTermRow(
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                start_date=date.fromisoformat(str(row["start_date"])),
                end_date=date.fromisoformat(str(row["end_date"])),
                notice_days=int(row["notice_days"]),
            )
            for row in found
        ]
        total = NoticeTermTotal(
            leases=len(rows),
            impossible=sum(1 for row in rows if row.is_impossible),
        )
        return sorted(rows, key=lambda row: (not row.is_impossible, row.lease_code)), total
