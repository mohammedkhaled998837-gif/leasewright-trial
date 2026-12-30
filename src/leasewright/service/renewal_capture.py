"""How much of the rent that came up for expiry was actually kept.

A renewal count says how many tenancies renewed; it does not say whether the office kept the rent
that mattered. Ten small renewals and one large departure read the same on a count and very
differently on the roll. This weighs the renewals by the rent they carried against the rent that
reached its end in the same window, so the answer is a share of the roll, not a number of files.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.renewal_uplift import RenewalUpliftService
from leasewright.wiring import AuditedComponent

BASIS_POINTS = 10_000

EXPIRING_SQL = (
    "SELECT l.code AS lease_code, l.base_rent_cents, p.code AS property_code "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE l.end_date IS NOT NULL AND l.end_date BETWEEN ? AND ? "
    "AND (? IS NULL OR p.code = ?) "
    "ORDER BY p.code, l.code"
)


@dataclass(frozen=True)
class CaptureRow:
    """One property: the rent that reached its end and the rent the renewals kept."""

    property_code: str
    expiring_leases: int
    expiring_cents: Cents
    renewed_leases: int
    renewed_cents: Cents

    @property
    def lost_cents(self) -> Cents:
        """The rent that ended and was not renewed, which is what the roll gave up."""
        return max(self.expiring_cents - self.renewed_cents, 0)

    @property
    def capture_bp(self) -> int:
        """The share of the expiring rent that renewed, in basis points."""
        if self.expiring_cents <= 0:
            return 0
        return min(self.renewed_cents * BASIS_POINTS // self.expiring_cents, BASIS_POINTS)


@dataclass(frozen=True)
class CaptureTotal:
    """The whole book: expiring rent, renewed rent and the share kept."""

    expiring_leases: int
    expiring_cents: Cents
    renewed_leases: int
    renewed_cents: Cents

    @property
    def lost_cents(self) -> Cents:
        return max(self.expiring_cents - self.renewed_cents, 0)

    @property
    def capture_bp(self) -> int:
        if self.expiring_cents <= 0:
            return 0
        return min(self.renewed_cents * BASIS_POINTS // self.expiring_cents, BASIS_POINTS)


class RenewalCaptureService(AuditedComponent):
    """The leases that reached their end, weighed against the renewals that carried them on."""

    def rows(self, *, start: date, end: date, property_code: str | None = None) -> list[CaptureRow]:
        expiring = self._database.query(
            EXPIRING_SQL, (start.isoformat(), end.isoformat(), property_code, property_code)
        )
        renewed = RenewalUpliftService(self._database, self._audit).rows(
            from_date=start, to_date=end, property_code=property_code
        )
        by_property: dict[str, dict[str, int]] = {}
        for ended in expiring:
            bucket = by_property.setdefault(
                ended["property_code"], {"el": 0, "ec": 0, "rl": 0, "rc": 0}
            )
            bucket["el"] += 1
            bucket["ec"] += int(ended["base_rent_cents"])
        for renewal in renewed:
            bucket = by_property.setdefault(
                renewal.property_code, {"el": 0, "ec": 0, "rl": 0, "rc": 0}
            )
            bucket["rl"] += 1
            bucket["rc"] += renewal.rent_before_cents
        found = [
            CaptureRow(
                property_code=property_code,
                expiring_leases=counts["el"],
                expiring_cents=counts["ec"],
                renewed_leases=counts["rl"],
                renewed_cents=counts["rc"],
            )
            for property_code, counts in by_property.items()
        ]
        return sorted(found, key=lambda item: (item.capture_bp, item.property_code))

    def total(self, rows: list[CaptureRow]) -> CaptureTotal:
        return CaptureTotal(
            expiring_leases=sum(row.expiring_leases for row in rows),
            expiring_cents=sum(row.expiring_cents for row in rows),
            renewed_leases=sum(row.renewed_leases for row in rows),
            renewed_cents=sum(row.renewed_cents for row in rows),
        )
