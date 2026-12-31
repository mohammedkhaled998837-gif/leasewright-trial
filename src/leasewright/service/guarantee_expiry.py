"""The guarantees that run out inside a window, and what they were standing behind.

A guarantee expiring is a quiet loss of cover: the lease runs on, the arrears stay possible, and
the cap that made the tenant acceptable is gone. Nothing on the roll states when a guarantee
lapses, so this walks the guarantors with an expiry date inside a window and puts the lease's
current arrears and rent beside each one, which is the list a credit review works from.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

GUARANTEES_SQL = (
    "SELECT g.expires_on, g.cap_cents, l.code AS lease_code, l.end_date, "
    "p.code AS property_code, pt.legal_name AS tenant, gp.legal_name AS guarantor "
    "FROM lease_guarantors g JOIN leases l ON l.id = g.lease_id "
    "JOIN parties pt ON pt.id = l.party_id JOIN parties gp ON gp.id = g.party_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE g.expires_on IS NOT NULL AND g.expires_on >= ? AND g.expires_on <= ? "
    "AND (? IS NULL OR p.code = ?) "
    "ORDER BY g.expires_on, l.code"
)

ARREARS_SQL = (
    "SELECT COALESCE(sum(b.outstanding_cents), 0) AS outstanding FROM balances b "
    "JOIN leases l ON l.id = b.lease_id "
    "WHERE l.code = ? AND b.status IN ('issued', 'part_paid')"
)


@dataclass(frozen=True)
class GuaranteeExpiryRow:
    """One guarantee running out, and what the lease behind it still owes."""

    expires_on: date
    guarantor: str
    lease_code: str
    tenant: str
    property_code: str
    cap_cents: Cents | None
    lease_ends_on: date | None
    outstanding_cents: Cents
    days_left: int

    @property
    def is_uncapped(self) -> bool:
        return self.cap_cents is None


@dataclass(frozen=True)
class GuaranteeBand:
    """One band of days left on a guarantee: how many lapse and what they cover."""

    band: str
    guarantees: int
    uncapped: int
    outstanding_cents: Cents


BANDS = ((30, "inside 30 days"), (60, "31 to 60 days"), (90, "61 to 90 days"))


def band_for(days_left: int) -> str:
    """Which band a lapse falls in, the nearest band first and the rest after it."""
    for limit, label in BANDS:
        if days_left <= limit:
            return label
    return "over 90 days"


@dataclass(frozen=True)
class GuaranteeExpiryTotal:
    """The guarantees of one property: how many lapse and how much they were covering."""

    property_code: str
    guarantees: int
    uncapped: int
    outstanding_cents: Cents


class GuaranteeExpiryService(AuditedComponent):
    """One query for the guarantees, one per row for the arrears they stand behind."""

    def expiring(
        self,
        *,
        as_of: date,
        from_date: date,
        to_date: date,
        property_code: str | None = None,
    ) -> list[GuaranteeExpiryRow]:
        found: list[GuaranteeExpiryRow] = []
        for row in self._database.query(
            GUARANTEES_SQL,
            (from_date.isoformat(), to_date.isoformat(), property_code, property_code),
        ):
            expires_on = date.fromisoformat(row["expires_on"])
            found.append(
                GuaranteeExpiryRow(
                    expires_on=expires_on,
                    guarantor=row["guarantor"],
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    property_code=row["property_code"],
                    cap_cents=None if row["cap_cents"] is None else int(row["cap_cents"]),
                    lease_ends_on=None
                    if row["end_date"] is None
                    else date.fromisoformat(row["end_date"]),
                    outstanding_cents=int(
                        movements(self._database, ARREARS_SQL, (row["lease_code"],), through=as_of)[
                            0
                        ][0]
                        or 0
                    ),
                    days_left=(expires_on - as_of).days,
                )
            )
        return found

    def by_property(self, rows: list[GuaranteeExpiryRow]) -> list[GuaranteeExpiryTotal]:
        """The lapsing guarantees added up per property, which is who has to chase the guarantor."""
        grouped: dict[str, list[GuaranteeExpiryRow]] = {}
        for row in rows:
            grouped.setdefault(row.property_code, []).append(row)
        return [
            GuaranteeExpiryTotal(
                property_code=property_code,
                guarantees=len(items),
                uncapped=sum(1 for item in items if item.is_uncapped),
                outstanding_cents=sum(item.outstanding_cents for item in items),
            )
            for property_code, items in sorted(grouped.items())
        ]


def by_band(rows: list[GuaranteeExpiryRow]) -> list[GuaranteeBand]:
    """The lapsing guarantees banded by how soon they lapse, nearest band first."""
    grouped: dict[str, list[GuaranteeExpiryRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.days_left), []).append(row)
    order = [label for _, label in BANDS] + ["over 90 days"]
    return [
        GuaranteeBand(
            band=band,
            guarantees=len(grouped[band]),
            uncapped=sum(1 for item in grouped[band] if item.is_uncapped),
            outstanding_cents=sum(item.outstanding_cents for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]


@dataclass(frozen=True)
class TenantGuarantee:
    """One tenant's lapses: how many guarantees go and what is owed behind them."""

    tenant: str
    guarantees: int
    uncapped: int
    outstanding_cents: Cents


def by_tenant(rows: list[GuaranteeExpiryRow]) -> list[TenantGuarantee]:
    """The lapses added up per tenant, the most owed behind them first."""
    grouped: dict[str, list[GuaranteeExpiryRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantGuarantee(
                tenant=tenant,
                guarantees=len(items),
                uncapped=sum(1 for item in items if item.is_uncapped),
                outstanding_cents=sum(item.outstanding_cents for item in items),
            )
            for tenant, items in grouped.items()
        ),
        key=lambda item: (-item.outstanding_cents, item.tenant),
    )


@dataclass(frozen=True)
class MonthGuarantee:
    """One month a guarantee lapses in: how many go and what is owed behind them."""

    period: str
    guarantees: int
    uncapped: int
    outstanding_cents: Cents


def by_month(rows: list[GuaranteeExpiryRow]) -> list[MonthGuarantee]:
    """The lapses added up per month they fall in, the soonest month first."""
    grouped: dict[str, list[GuaranteeExpiryRow]] = {}
    for row in rows:
        grouped.setdefault(row.expires_on.strftime("%Y-%m"), []).append(row)
    return [
        MonthGuarantee(
            period=period,
            guarantees=len(items),
            uncapped=sum(1 for item in items if item.is_uncapped),
            outstanding_cents=sum(item.outstanding_cents for item in items),
        )
        for period, items in sorted(grouped.items())
    ]
