"""The term a lease states against the periods its bills cover.

A lease says when it starts and when it ends. The invoices say which periods were actually billed.
Where the bills stop before the term does the office is missing rent, and where they run past it
the tenant is paying for a month the file does not give them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

TERM_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, l.start_date, l.end_date, "
    "min(i.period_start) AS first_billed, max(i.period_end) AS last_billed, "
    "count(i.id) AS invoices "
    "FROM tenancies l JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "LEFT JOIN documents i ON i.lease_id = l.id AND i.status != 'void' AND "
    "i.cam_pool_id IS NULL AND NOT i.is_percentage "
    "WHERE ? BETWEEN l.start_date AND l.through_date "
    "GROUP BY l.id ORDER BY p.code, l.code"
)


@dataclass(frozen=True)
class TermBilledRow:
    """One running lease and the window its bills cover."""

    lease_code: str
    property_code: str
    start_date: date
    end_date: date | None
    first_billed: date | None
    last_billed: date | None
    invoices: int

    @property
    def days_unbilled(self) -> int:
        """Days of the term after the last bill, which nobody has been charged for yet."""
        if self.last_billed is None or self.end_date is None:
            return 0
        return max((self.end_date - self.last_billed).days, 0)

    @property
    def is_billed_past_the_term(self) -> bool:
        if self.last_billed is None or self.end_date is None:
            return False
        return self.last_billed > self.end_date

    @property
    def is_never_billed(self) -> bool:
        return self.invoices == 0


@dataclass(frozen=True)
class TermBilledTotal:
    """How many leases were looked at, how many were never billed, and the days unbilled."""

    leases: int
    never_billed: int
    past_the_term: int
    days_unbilled: int


class TermBilledService(AuditedComponent):
    """One query over the terms and the periods their bills cover."""

    def rows(self, *, as_of: date) -> tuple[list[TermBilledRow], TermBilledTotal]:
        found = movements(self._database, TERM_SQL, (as_of.isoformat(),), through=as_of)
        rows = [
            TermBilledRow(
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                start_date=date.fromisoformat(str(row["start_date"])),
                end_date=(
                    None if row["end_date"] is None else date.fromisoformat(str(row["end_date"]))
                ),
                first_billed=(
                    None
                    if row["first_billed"] is None
                    else date.fromisoformat(str(row["first_billed"]))
                ),
                last_billed=(
                    None
                    if row["last_billed"] is None
                    else date.fromisoformat(str(row["last_billed"]))
                ),
                invoices=int(row["invoices"]),
            )
            for row in found
        ]
        total = TermBilledTotal(
            leases=len(rows),
            never_billed=sum(1 for row in rows if row.is_never_billed),
            past_the_term=sum(1 for row in rows if row.is_billed_past_the_term),
            days_unbilled=sum(row.days_unbilled for row in rows),
        )
        return sorted(rows, key=lambda row: (-row.days_unbilled, row.lease_code)), total
