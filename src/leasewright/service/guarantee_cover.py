"""How many months of rent the guarantees behind the roll would pay, capped ones counted as capped.

The exposure report counts a guarantee as cover and the expiry report watches when one lapses.
Neither says what the guarantees are worth against the rent they secure, and an uncapped one is
not the same cover as one capped at two months. This states the cover in months of rent, with the
uncapped counted apart, so a cap cannot be read as money that is there.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

BASIS_POINTS = 10_000

GUARANTEE_SQL = (
    "SELECT p.code AS property_code, g.cap_cents, g.expires_on, l.base_rent_cents "
    "FROM lease_guarantors g JOIN leases l ON l.id = g.lease_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE l.status IN ('active', 'holdover') AND l.start_date <= ? "
    "AND (l.end_date IS NULL OR l.end_date >= ?) AND (? IS NULL OR p.code = ?) "
    "ORDER BY p.code, l.code"
)


@dataclass(frozen=True)
class CoverRow:
    """One property's guarantees against the rent they secure."""

    property_code: str
    guarantees: int
    uncapped: int
    capped_cents: Cents
    rent_cents: Cents

    @property
    def cover_bp(self) -> int:
        """The capped cover as a share of the monthly rent, in basis points of a month."""
        if self.rent_cents <= 0:
            return 0
        return self.capped_cents * BASIS_POINTS // self.rent_cents


@dataclass(frozen=True)
class CoverTotal:
    """The roll's guarantees and the rent they secure."""

    guarantees: int
    uncapped: int
    capped_cents: Cents
    rent_cents: Cents

    @property
    def cover_bp(self) -> int:
        if self.rent_cents <= 0:
            return 0
        return self.capped_cents * BASIS_POINTS // self.rent_cents


class GuaranteeCoverService(AuditedComponent):
    """One query over the guarantors of the running leases."""

    def rows(
        self, *, as_of: date, property_code: str | None = None
    ) -> tuple[list[CoverRow], CoverTotal]:
        day = as_of.isoformat()
        found = self._database.query(GUARANTEE_SQL, (day, day, property_code, property_code))
        grouped: dict[str, list[tuple[Cents, bool]]] = {}
        for row in found:
            cap = row["cap_cents"]
            grouped.setdefault(row["property_code"], []).append(
                (int(row["base_rent_cents"]), cap is None)
            )
        rows: list[CoverRow] = []
        for code, items in sorted(grouped.items()):
            caps = [
                int(row["cap_cents"])
                for row in found
                if row["property_code"] == code and row["cap_cents"] is not None
            ]
            rows.append(
                CoverRow(
                    property_code=code,
                    guarantees=len(items),
                    uncapped=sum(1 for _, uncapped in items if uncapped),
                    capped_cents=sum(caps),
                    rent_cents=sum(rent for rent, _ in items),
                )
            )
        total = CoverTotal(
            guarantees=sum(row.guarantees for row in rows),
            uncapped=sum(row.uncapped for row in rows),
            capped_cents=sum(row.capped_cents for row in rows),
            rent_cents=sum(row.rent_cents for row in rows),
        )
        return sorted(rows, key=lambda row: (-row.cover_bp, row.property_code)), total
