"""What a renewal did to the rent: the rent before, the rent after, and the uplift between.

An asset manager reports a renewal by its uplift, not by its count: ten renewals at flat rent is a
worse year than three at five percent. The rent the predecessor carried on its last day is read
off its schedule, and the successor's base rent is read from its own row, so the uplift is the
difference between two amounts the tool already bills rather than a number typed into a sheet.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.domain.escalations import build_schedule, rent_on
from leasewright.errors import RuleViolation
from leasewright.models.enums import OptionKind, OptionStatus
from leasewright.money import Cents
from leasewright.store.cpi import CpiStore
from leasewright.store.lease_terms import EscalationStore
from leasewright.wiring import AuditedComponent

EXERCISED_SQL = (
    "SELECT o.exercised_on, l.id AS lease_id, l.code AS lease_code, l.start_date, "
    "l.end_date, l.base_rent_cents, pt.legal_name AS tenant, p.code AS property_code, "
    "s.code AS successor_code, s.base_rent_cents AS successor_rent "
    "FROM lease_options o "
    "JOIN leases l ON l.id = o.lease_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "LEFT JOIN leases s ON s.unit_id = l.unit_id "
    "AND s.start_date = date(l.end_date, '+1 day') "
    "WHERE o.kind = ? AND o.status = ? "
    "AND substr(o.exercised_on, 1, 10) >= ? AND substr(o.exercised_on, 1, 10) <= ? "
    "AND (? IS NULL OR p.code = ?) "
    "ORDER BY o.exercised_on, l.code"
)

BASIS_POINTS = 10_000


@dataclass(frozen=True)
class UpliftRow:
    """One renewal: the rent it left behind and the rent it starts at."""

    exercised_on: date
    lease_code: str
    successor_code: str | None
    tenant: str
    property_code: str
    rent_before_cents: Cents
    rent_after_cents: Cents

    @property
    def uplift_cents(self) -> Cents:
        """What the renewal added to a month's rent; negative when it renewed downward."""
        return self.rent_after_cents - self.rent_before_cents

    @property
    def uplift_bp(self) -> int:
        """The uplift as a share of the rent it replaced, so a percent and an amount compare."""
        if self.rent_before_cents <= 0:
            return 0
        return self.uplift_cents * BASIS_POINTS // self.rent_before_cents

    @property
    def is_flat(self) -> bool:
        """A renewal at the same rent is the one an asset manager asks about."""
        return self.uplift_cents == 0

    @property
    def has_successor(self) -> bool:
        return self.successor_code is not None


class RenewalUpliftService(AuditedComponent):
    """The renewals exercised in a window, priced either side of the renewal date."""

    def rows(
        self,
        *,
        from_date: date,
        to_date: date,
        property_code: str | None = None,
    ) -> list[UpliftRow]:
        if to_date < from_date:
            raise RuleViolation("the window ends before it starts")
        readings = CpiStore(self._database, self._audit).readings()
        escalations = EscalationStore(self._database, self._audit)
        found: list[UpliftRow] = []
        for row in self._database.query(
            EXERCISED_SQL,
            (
                OptionKind.RENEWAL.value,
                OptionStatus.EXERCISED.value,
                from_date.isoformat(),
                to_date.isoformat(),
                property_code,
                property_code,
            ),
        ):
            term_end = None if row["end_date"] is None else date.fromisoformat(row["end_date"])
            before = self._rent_at_end(int(row["lease_id"]), row, term_end, escalations, readings)
            after = int(row["successor_rent"]) if row["successor_rent"] is not None else before
            found.append(
                UpliftRow(
                    exercised_on=date.fromisoformat(row["exercised_on"]),
                    lease_code=row["lease_code"],
                    successor_code=row["successor_code"],
                    tenant=row["tenant"],
                    property_code=row["property_code"],
                    rent_before_cents=before,
                    rent_after_cents=after,
                )
            )
        return sorted(found, key=lambda item: (-item.uplift_cents, item.lease_code))

    def _rent_at_end(
        self,
        lease_id: int,
        row: object,
        term_end: date | None,
        escalations: EscalationStore,
        readings: dict[date, int],
    ) -> Cents:
        """The rent on the last day, or the base rent when no schedule prices the term."""
        data = row
        if term_end is None:
            return int(data["base_rent_cents"])  # type: ignore[index]
        try:
            schedule = build_schedule(
                lease_code=data["lease_code"],  # type: ignore[index]
                start_date=date.fromisoformat(data["start_date"]),  # type: ignore[index]
                base_rent_cents=int(data["base_rent_cents"]),  # type: ignore[index]
                escalations=escalations.all(lease_id),
                term_end=term_end,
                cpi_readings=readings,
            )
            return rent_on(schedule, term_end)
        except RuleViolation:
            return int(data["base_rent_cents"])  # type: ignore[index]

    def totals(self, rows: list[UpliftRow]) -> tuple[int, Cents, Cents, int]:
        """How many renewals, what they added a month, what they added over the year, flat ones."""
        added = sum(row.uplift_cents for row in rows)
        return len(rows), added, added * 12, sum(1 for row in rows if row.is_flat)


@dataclass(frozen=True)
class PropertyUplift:
    """One property's renewals: how many, what they added, and what share of the old rent."""

    property_code: str
    renewals: int
    rent_before_cents: Cents
    rent_after_cents: Cents

    @property
    def uplift_cents(self) -> Cents:
        """What the renewals added in total, which is the number a budget is set against."""
        return self.rent_after_cents - self.rent_before_cents

    @property
    def uplift_bp(self) -> int:
        """The uplift as a share of the rent it replaced, so properties compare on one scale."""
        if self.rent_before_cents <= 0:
            return 0
        return self.uplift_cents * 10_000 // self.rent_before_cents


def by_property(rows: list[UpliftRow]) -> list[PropertyUplift]:
    """The renewals per property, largest uplift first, so the roll reads property by property."""
    grouped: dict[str, list[UpliftRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    return sorted(
        (
            PropertyUplift(
                property_code=property_code,
                renewals=len(lines),
                rent_before_cents=sum(line.rent_before_cents for line in lines),
                rent_after_cents=sum(line.rent_after_cents for line in lines),
            )
            for property_code, lines in grouped.items()
        ),
        key=lambda item: (-item.uplift_cents, item.property_code),
    )


@dataclass(frozen=True)
class TenantUplift:
    """One tenant's renewals: how many, and what they added to a month's rent."""

    tenant: str
    renewals: int
    flat: int
    rent_before_cents: Cents
    rent_after_cents: Cents

    @property
    def uplift_cents(self) -> Cents:
        return self.rent_after_cents - self.rent_before_cents

    @property
    def uplift_bp(self) -> int:
        if self.rent_before_cents <= 0:
            return 0
        return self.uplift_cents * BASIS_POINTS // self.rent_before_cents


def by_tenant(rows: list[UpliftRow]) -> list[TenantUplift]:
    """The renewals added up per tenant, the largest uplift first."""
    grouped: dict[str, list[UpliftRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantUplift(
                tenant=tenant,
                renewals=len(items),
                flat=sum(1 for item in items if item.is_flat),
                rent_before_cents=sum(item.rent_before_cents for item in items),
                rent_after_cents=sum(item.rent_after_cents for item in items),
            )
            for tenant, items in grouped.items()
        ),
        key=lambda item: (-item.uplift_cents, item.tenant),
    )
