"""The deposit each lease agreed to and the deposit actually held, side by side.

A lease states a deposit in its terms; the deposit ledger states what the tenant actually paid. The
two drift: a deposit taken in instalments, a deduction for damage never topped up, or a lease signed
before the ledger was kept at all. A shortfall is the landlord carrying more risk than the lease
agreed, so this names it per lease rather than leaving it to a reconciliation nobody runs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.store.deposits import DepositStore
from leasewright.wiring import AuditedComponent

RUNNING_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, l.start_date, l.end_date, l.deposit_cents, "
    "pt.legal_name AS tenant, p.code AS property_code "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE l.status IN ('active', 'holdover') AND l.start_date <= ? "
    "AND (l.end_date IS NULL OR l.end_date >= ?) AND (? IS NULL OR p.code = ?) "
    "ORDER BY p.code, l.code"
)


@dataclass(frozen=True)
class DepositGapRow:
    """One lease: what its terms ask for, what is held, and the difference between them."""

    lease_code: str
    tenant: str
    property_code: str
    agreed_cents: Cents
    held_cents: Cents

    @property
    def gap_cents(self) -> Cents:
        """Positive when the lease asks for more than is held, which is the risk."""
        return self.agreed_cents - self.held_cents

    @property
    def is_short(self) -> bool:
        return self.gap_cents > 0

    @property
    def held_bp(self) -> int:
        """How much of the agreed deposit is actually held, so a shortfall reads as a share."""
        if self.agreed_cents <= 0:
            return 10_000
        return self.held_cents * 10_000 // self.agreed_cents


class DepositGapService(AuditedComponent):
    """The running leases, with their agreed deposit read against the ledger behind it."""

    def rows(self, *, as_of: date, property_code: str | None = None) -> list[DepositGapRow]:
        deposits = DepositStore(self._database, self._audit)
        found: list[DepositGapRow] = []
        for row in self._database.query(
            RUNNING_SQL, (as_of.isoformat(), as_of.isoformat(), property_code, property_code)
        ):
            agreed = int(row["deposit_cents"])
            held = deposits.ledger(int(row["lease_id"])).balance_cents
            if agreed == 0 and held == 0:
                continue
            found.append(
                DepositGapRow(
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    property_code=row["property_code"],
                    agreed_cents=agreed,
                    held_cents=held,
                )
            )
        return sorted(found, key=lambda item: (-item.gap_cents, item.lease_code))

    def totals(self, rows: list[DepositGapRow]) -> tuple[Cents, Cents, int]:
        """What the leases agreed, what is held, and how many are short of their own terms."""
        return (
            sum(row.agreed_cents for row in rows),
            sum(row.held_cents for row in rows),
            sum(1 for row in rows if row.is_short),
        )


@dataclass(frozen=True)
class GapBand:
    """One band of shortfall: how many leases sit in it and what the gap comes to."""

    band: str
    leases: int
    gap_cents: Cents


BANDS = ((0, "covered"), (1, "up to a month"), (3, "up to a quarter"))


def band_for(gap_cents: Cents, agreed_cents: Cents) -> str:
    """Which band a shortfall falls in, measured in the months of rent it stands for."""
    if gap_cents <= 0 or agreed_cents <= 0:
        return BANDS[0][1]
    months = (gap_cents * 10) // agreed_cents
    for limit, label in BANDS[1:]:
        if months <= limit:
            return label
    return "over a quarter"


def by_band(rows: list[DepositGapRow]) -> list[GapBand]:
    """The leases banded by how far their deposit falls short, the worst band last."""
    grouped: dict[str, list[DepositGapRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.gap_cents, row.agreed_cents), []).append(row)
    order = [label for _, label in BANDS] + ["over a quarter"]
    return [
        GapBand(
            band=band,
            leases=len(grouped[band]),
            gap_cents=sum(item.gap_cents for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]


@dataclass(frozen=True)
class PropertyDepositGap:
    """One property's deposits: what its leases agreed to, what is held, and what is missing."""

    property_code: str
    leases: int
    agreed_cents: Cents
    held_cents: Cents
    short_leases: int

    @property
    def gap_cents(self) -> Cents:
        """What the property is short across every lease, which is the exposure to chase."""
        return self.agreed_cents - self.held_cents


def by_property(rows: list[DepositGapRow]) -> list[PropertyDepositGap]:
    """The deposit gap per property, the largest shortfall first, so the chase has an order."""
    grouped: dict[str, list[DepositGapRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    return sorted(
        (
            PropertyDepositGap(
                property_code=property_code,
                leases=len(lines),
                agreed_cents=sum(line.agreed_cents for line in lines),
                held_cents=sum(line.held_cents for line in lines),
                short_leases=sum(1 for line in lines if line.is_short),
            )
            for property_code, lines in grouped.items()
        ),
        key=lambda item: (-item.gap_cents, item.property_code),
    )


@dataclass(frozen=True)
class TenantDepositGap:
    """One tenant's leases: what they agreed to, what is held, and what is missing."""

    tenant: str
    leases: int
    agreed_cents: Cents
    held_cents: Cents

    @property
    def gap_cents(self) -> Cents:
        """What the tenant is short across every lease, which is the amount to ask for."""
        return self.agreed_cents - self.held_cents


def by_tenant(rows: list[DepositGapRow]) -> list[TenantDepositGap]:
    """The deposit gap per tenant, largest shortfall first, so the ask has an order."""
    grouped: dict[str, list[DepositGapRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantDepositGap(
                tenant=tenant,
                leases=len(lines),
                agreed_cents=sum(line.agreed_cents for line in lines),
                held_cents=sum(line.held_cents for line in lines),
            )
            for tenant, lines in grouped.items()
        ),
        key=lambda item: (-item.gap_cents, item.tenant),
    )
