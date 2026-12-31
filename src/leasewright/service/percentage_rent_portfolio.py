"""Which leases passed their percentage-rent breakpoint, and what is still owed.

Percentage rent is assessed one lease at a time, so the portfolio question - who is over
the breakpoint this year, and where is the money - had no answer short of running
`assess` for every lease in turn. This walks the leases that carry a term and reports the
year each one is in, what its sales imply, what has been billed and what is still owed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.store.percentage_rent import PercentageRentStore
from leasewright.wiring import AuditedComponent

TERMS_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, pt.legal_name AS tenant, "
    "p.code AS property_code, t.lease_year_start_month AS start_month "
    "FROM percentage_rent_terms t "
    "JOIN tenancies l ON l.id = t.lease_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE ? BETWEEN l.start_date AND l.through_date "
    "ORDER BY p.code, l.code"
)


@dataclass(frozen=True)
class PortfolioRow:
    lease_code: str
    tenant: str
    property_code: str
    lease_year: str
    sales_cents: int
    computed_cents: int
    billed_cents: int
    owed_cents: int

    @property
    def over_breakpoint(self) -> bool:
        return self.computed_cents > 0


class PercentageRentPortfolioService(AuditedComponent):
    """Every running lease with a percentage-rent term, assessed for the year of ``day``."""

    def rows(self, *, day: date) -> list[PortfolioRow]:
        store = PercentageRentStore(self._database, self._audit)
        found: list[PortfolioRow] = []
        for row in self._database.query(TERMS_SQL, (day.isoformat(),)):
            assessment = store.assess(int(row["lease_id"]), day=day, known_on=day)
            found.append(
                PortfolioRow(
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    property_code=row["property_code"],
                    lease_year=(
                        f"{assessment.lease_year.start.isoformat()} to "
                        f"{assessment.lease_year.end.isoformat()}"
                    ),
                    sales_cents=assessment.cumulative_sales_cents,
                    computed_cents=assessment.computed_cents,
                    billed_cents=assessment.already_billed_cents,
                    owed_cents=assessment.adjustment_cents,
                )
            )
        return found

    def totals(self, rows: list[PortfolioRow]) -> tuple[int, int, int]:
        """Sales, billed and still owed across the rows, for the report's footer."""
        return (
            sum(row.sales_cents for row in rows),
            sum(row.billed_cents for row in rows),
            sum(row.owed_cents for row in rows),
        )
