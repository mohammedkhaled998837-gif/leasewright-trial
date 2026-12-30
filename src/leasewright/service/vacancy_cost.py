"""What the empty days cost in money, which the vacancy reports never priced.

A unit empty for sixty days reads the same whether it is the smallest or the largest unit on the
property. The cost of a gap is the rent the unit asks for those days, so pricing the gap at the
unit's own market rent turns days into the number a letting decision is made on: what the empty
stretch cost, and which unit has cost the most this year.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.unit_vacancy import UnitVacancyService
from leasewright.wiring import AuditedComponent

DAYS_A_YEAR = 365
MONTHS_A_YEAR = 12

MARKET_SQL = (
    "SELECT u.code AS unit_code, p.code AS property_code, u.market_rent_cents "
    "FROM units u JOIN properties p ON p.id = u.property_id "
    "WHERE (? IS NULL OR p.code = ?)"
)


@dataclass(frozen=True)
class VacancyCostRow:
    """One unit's empty days priced at what the unit asks a month."""

    property_code: str
    unit_code: str
    days: int
    gaps: int
    market_rent_cents: Cents

    @property
    def lost_cents(self) -> Cents:
        """The rent the empty days gave up, at the unit's own market rent."""
        return self.days * self.market_rent_cents * MONTHS_A_YEAR // DAYS_A_YEAR


@dataclass(frozen=True)
class VacancyCostTotal:
    """One property's empty days and what they cost."""

    property_code: str
    units: int
    days: int
    lost_cents: Cents


def by_property(rows: list[VacancyCostRow]) -> list[VacancyCostTotal]:
    """The cost added up per property, the most expensive first."""
    grouped: dict[str, list[VacancyCostRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    found = [
        VacancyCostTotal(
            property_code=property_code,
            units=len(items),
            days=sum(item.days for item in items),
            lost_cents=sum(item.lost_cents for item in items),
        )
        for property_code, items in grouped.items()
    ]
    return sorted(found, key=lambda item: (-item.lost_cents, item.property_code))


class VacancyCostService(AuditedComponent):
    """The gaps the vacancy service already walks, priced at the unit's market rent."""

    def rows(
        self,
        *,
        from_date: date,
        to_date: date,
        property_code: str | None = None,
    ) -> list[VacancyCostRow]:
        gaps = UnitVacancyService(self._database, self._audit).rows(
            from_date=from_date, to_date=to_date, property_code=property_code
        )
        market = {
            (row["property_code"], row["unit_code"]): int(row["market_rent_cents"])
            for row in self._database.query(MARKET_SQL, (property_code, property_code))
        }
        priced: list[VacancyCostRow] = []
        for gap in gaps:
            rent = market.get((gap.property_code, gap.unit_code))
            if rent is None:
                continue
            priced.append(
                VacancyCostRow(
                    property_code=gap.property_code,
                    unit_code=gap.unit_code,
                    days=gap.days,
                    gaps=gap.gaps,
                    market_rent_cents=rent,
                )
            )
        return sorted(priced, key=lambda item: (-item.lost_cents, item.unit_code))
