"""The status a lease carries against the dates it states.

A lease says where it is: draft, running, in holdover, ended. The dates say where it should be.
Where the two disagree the rent roll bills a tenancy the file has not started, or leaves one
running past the day it ended, and nobody sees it because both records are internally consistent.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.wiring import AuditedComponent

STATUS_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, l.status, l.start_date, l.end_date, "
    "l.terminated_on "
    "FROM leases l JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "ORDER BY p.code, l.code"
)


@dataclass(frozen=True)
class LeaseStatusRow:
    """One lease, the status it carries and the dates that should decide it."""

    lease_code: str
    property_code: str
    status: str
    start_date: date
    end_date: date | None
    terminated_on: date | None

    def disagrees(self, as_of: date) -> bool:
        """Whether the status contradicts the dates on the day asked about."""
        return bool(self.explanation(as_of))

    def explanation(self, as_of: date) -> str:
        """What the disagreement is, in the words an operator would use."""
        if self.status == "draft" and self.start_date <= as_of:
            return "started in the past and never activated"
        if self.status in {"active", "holdover"} and self.terminated_on is not None:
            return "terminated but still running"
        if self.status == "active" and self.end_date is not None and self.end_date < as_of:
            return "term ended and the lease is still active"
        if self.status == "holdover" and self.end_date is not None and self.end_date >= as_of:
            return "in holdover before the term ended"
        return ""


@dataclass(frozen=True)
class LeaseStatusTotal:
    """How many leases were looked at and how many disagree with their own dates."""

    leases: int
    disagreeing: int


class LeaseStatusGapService(AuditedComponent):
    """One query over the leases and the dates they carry."""

    def rows(self, *, as_of: date) -> tuple[list[LeaseStatusRow], LeaseStatusTotal]:
        found = self._database.query(STATUS_SQL)
        rows = [
            LeaseStatusRow(
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                status=str(row["status"]),
                start_date=date.fromisoformat(str(row["start_date"])),
                end_date=(
                    None if row["end_date"] is None else date.fromisoformat(str(row["end_date"]))
                ),
                terminated_on=(
                    None
                    if row["terminated_on"] is None
                    else date.fromisoformat(str(row["terminated_on"]))
                ),
            )
            for row in found
        ]
        total = LeaseStatusTotal(
            leases=len(rows),
            disagreeing=sum(1 for row in rows if row.disagrees(as_of)),
        )
        return sorted(rows, key=lambda row: (not row.disagrees(as_of), row.lease_code)), total
