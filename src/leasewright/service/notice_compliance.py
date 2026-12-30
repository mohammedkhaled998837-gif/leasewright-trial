"""Whether the office decided in time, which the due-option list cannot say after the fact.

An expiring report looks forward: what is due. It cannot say whether the deadlines that already
passed were met. A renewal decided a week after its notice date is a negotiation the office started
from behind, and no report counted those. This compares each decided option's decision date with the
deadline it had, and states the share that was met.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

BASIS_POINTS = 10_000
DECIDED = ("exercised", "lapsed")

DECIDED_SQL = (
    "SELECT o.id AS option_id, l.code AS lease_code, pt.legal_name AS tenant, "
    "p.code AS property_code, o.kind, o.window_end, o.notice_days, o.status, o.exercised_on, "
    "l.base_rent_cents "
    "FROM lease_options o JOIN leases l ON l.id = o.lease_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE o.status IN (?, ?) AND o.window_end BETWEEN ? AND ? "
    "AND (? IS NULL OR p.code = ?) "
    "ORDER BY o.window_end, l.code"
)


@dataclass(frozen=True)
class ComplianceRow:
    """One decided option, the deadline it had and the day it was decided."""

    lease_code: str
    tenant: str
    property_code: str
    kind: str
    decide_by: date
    decided_on: date
    rent_cents: Cents

    @property
    def days_late(self) -> int:
        """How many days after the deadline the decision came; zero or less is in time."""
        return (self.decided_on - self.decide_by).days

    @property
    def is_late(self) -> bool:
        return self.days_late > 0


@dataclass(frozen=True)
class ComplianceTotal:
    """How many decisions were made and how many met their deadline."""

    decisions: int
    late: int
    worst_days_late: int
    late_rent_cents: Cents

    @property
    def on_time_bp(self) -> int:
        if self.decisions <= 0:
            return 0
        return (self.decisions - self.late) * BASIS_POINTS // self.decisions


class NoticeComplianceService(AuditedComponent):
    """One query over the options already decided, compared with the deadline each had."""

    def rows(
        self, *, start: date, end: date, property_code: str | None = None
    ) -> list[ComplianceRow]:
        found = self._database.query(
            DECIDED_SQL,
            (
                DECIDED[0],
                DECIDED[1],
                start.isoformat(),
                end.isoformat(),
                property_code,
                property_code,
            ),
        )
        rows: list[ComplianceRow] = []
        for row in found:
            window_end = date.fromisoformat(str(row["window_end"]))
            decide_by = window_end - timedelta(days=int(row["notice_days"]))
            decided_raw = row["exercised_on"] or row["window_end"]
            rows.append(
                ComplianceRow(
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    property_code=row["property_code"],
                    kind=row["kind"],
                    decide_by=decide_by,
                    decided_on=date.fromisoformat(str(decided_raw)),
                    rent_cents=int(row["base_rent_cents"]),
                )
            )
        return sorted(rows, key=lambda item: (-item.days_late, item.lease_code))

    def total(self, rows: list[ComplianceRow]) -> ComplianceTotal:
        late = [row for row in rows if row.is_late]
        return ComplianceTotal(
            decisions=len(rows),
            late=len(late),
            worst_days_late=max((row.days_late for row in late), default=0),
            late_rent_cents=sum(row.rent_cents for row in late),
        )
