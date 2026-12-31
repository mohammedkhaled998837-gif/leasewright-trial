"""How much each let unit is behind, which is how arrears compare between properties.

Total arrears cannot compare two properties: a larger one is behind by more on the same behaviour.
What a manager can act on is the arrears a unit carries, so a property with a handful of deep debts
separates from one where every unit is a little late. This divides the open money by the units that
are let.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

ARREARS_SQL = (
    "SELECT p.code AS property_code, COALESCE(sum(b.outstanding_cents), 0) AS outstanding, "
    "count(DISTINCT i.id) AS invoices "
    "FROM balances b JOIN invoices i ON i.id = b.invoice_id "
    "JOIN leases l ON l.id = i.lease_id JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE b.status NOT IN ('draft', 'void') AND b.outstanding_cents > 0 "
    "AND b.due_date <= ? AND (? IS NULL OR p.code = ?) "
    "GROUP BY p.code"
)

LET_SQL = (
    "SELECT p.code AS property_code, count(*) AS units "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE l.status IN ('active', 'holdover') AND l.start_date <= ? "
    "AND (l.end_date IS NULL OR l.end_date >= ?) AND (? IS NULL OR p.code = ?) "
    "GROUP BY p.code"
)


@dataclass(frozen=True)
class IntensityRow:
    """One property's open money against the units that are let."""

    property_code: str
    units: int
    invoices: int
    outstanding_cents: Cents

    @property
    def per_unit_cents(self) -> Cents:
        """What each let unit is behind by, in cents."""
        if self.units <= 0:
            return 0
        return self.outstanding_cents // self.units


@dataclass(frozen=True)
class IntensityTotal:
    """The book's open money against the units let across it."""

    units: int
    invoices: int
    outstanding_cents: Cents

    @property
    def per_unit_cents(self) -> Cents:
        if self.units <= 0:
            return 0
        return self.outstanding_cents // self.units


class ArrearsIntensityService(AuditedComponent):
    """Two grouped queries: the open money and the units it sits on."""

    def rows(
        self, *, as_of: date, property_code: str | None = None
    ) -> tuple[list[IntensityRow], IntensityTotal]:
        day = as_of.isoformat()
        arrears = {
            row["property_code"]: (int(row["outstanding"]), int(row["invoices"]))
            for row in movements(
                self._database, ARREARS_SQL, (day, property_code, property_code), through=as_of
            )
        }
        let = {
            row["property_code"]: int(row["units"])
            for row in self._database.query(LET_SQL, (day, day, property_code, property_code))
        }
        found = [
            IntensityRow(
                property_code=code,
                units=let.get(code, 0),
                invoices=arrears.get(code, (0, 0))[1],
                outstanding_cents=arrears.get(code, (0, 0))[0],
            )
            for code in sorted(let)
        ]
        total = IntensityTotal(
            units=sum(row.units for row in found),
            invoices=sum(row.invoices for row in found),
            outstanding_cents=sum(row.outstanding_cents for row in found),
        )
        return sorted(found, key=lambda row: (-row.per_unit_cents, row.property_code)), total
