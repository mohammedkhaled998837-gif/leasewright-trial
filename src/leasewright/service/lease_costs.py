"""What one lease cost the tenant in a window, split by the kind of charge it came from.

A tenant statement answers what is still owed. This answers the other half of the same question:
what the lease was billed at all, how much of it was rent, and how much of it was recovered cost.
The invoice lines already carry the kind, so the split is a read of those lines.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.errors import UnusableInput
from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

COST_SQL = (
    "SELECT l.code AS lease_code, pt.legal_name AS tenant, p.code AS property_code, "
    "COALESCE(sum(il.amount_cents), 0) AS billed_cents, "
    "COALESCE(sum(CASE WHEN cc.kind = 'rent' THEN il.amount_cents ELSE 0 END), 0) AS rent_cents, "
    "COALESCE(sum(CASE WHEN cc.kind = 'tax' THEN il.amount_cents ELSE 0 END), 0) AS tax_cents, "
    "count(il.id) AS lines "
    "FROM posting_lines il "
    "JOIN invoices i ON i.id = il.invoice_id "
    "JOIN codes cc ON cc.id IS il.charge_code_id "
    "JOIN leases l ON l.id = i.lease_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE il.posting_day BETWEEN ? AND ? "
    "AND (? IS NULL OR p.code = ?) "
    "GROUP BY l.code, pt.legal_name, p.code ORDER BY billed_cents DESC, l.code"
)


MONTHS_IN_YEAR = 12

PERIOD_SQL = (
    "SELECT substr(il.posting_day, 1, 7) AS month, count(il.id) AS lines, "
    "COALESCE(sum(il.amount_cents), 0) AS billed_cents, "
    "COALESCE(sum(CASE WHEN cc.kind = 'rent' THEN il.amount_cents ELSE 0 END), 0) AS rent_cents, "
    "COALESCE(sum(CASE WHEN cc.kind = 'tax' THEN il.amount_cents ELSE 0 END), 0) AS tax_cents "
    "FROM posting_lines il "
    "JOIN invoices i ON i.id = il.invoice_id "
    "JOIN codes cc ON cc.id IS il.charge_code_id "
    "JOIN leases l ON l.id = i.lease_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE il.posting_day BETWEEN ? AND ? "
    "AND (? IS NULL OR p.code = ?) "
    "GROUP BY month ORDER BY month"
)


@dataclass(frozen=True)
class PeriodCosts:
    """One calendar period: what the leases were billed in it and how much of that was rent."""

    period: str
    lines: int
    billed_cents: Cents
    rent_cents: Cents
    tax_cents: Cents

    @property
    def recovered_cents(self) -> Cents:
        """Everything that is not rent or tax, which is the cost the leases carried."""
        return self.billed_cents - self.rent_cents - self.tax_cents

    @property
    def rent_bp(self) -> int:
        """How much of the period's bill was rent, so two periods compare on one scale."""
        if self.billed_cents <= 0:
            return 0
        return self.rent_cents * 10_000 // self.billed_cents


def _period_of(month: str, months_per_period: int) -> str:
    if months_per_period == 1:
        return month
    if months_per_period == MONTHS_IN_YEAR:
        return month[:4]
    quarter = (int(month[5:7]) - 1) // months_per_period + 1
    return f"{month[:4]}-Q{quarter}"


@dataclass(frozen=True)
class LeaseCostRow:
    """One lease's window: what it was billed, and how much of that was rent or tax."""

    lease_code: str
    tenant: str
    property_code: str
    lines: int
    billed_cents: Cents
    rent_cents: Cents
    tax_cents: Cents

    @property
    def recovered_cents(self) -> Cents:
        """Everything that is not rent or tax: the cost the lease was made to carry."""
        return self.billed_cents - self.rent_cents - self.tax_cents

    @property
    def rent_bp(self) -> int:
        """How much of the bill was rent, which is how two leases compare on one scale."""
        if self.billed_cents <= 0:
            return 0
        return self.rent_cents * 10_000 // self.billed_cents


class LeaseCostService(AuditedComponent):
    """One grouped query over the invoice lines of a window."""

    def rows(
        self,
        *,
        from_date: date,
        to_date: date,
        property_code: str | None = None,
        min_billed_cents: int = 0,
    ) -> list[LeaseCostRow]:
        """Each lease's window, the largest bill first."""
        if to_date < from_date:
            raise UnusableInput("the window ends before it starts", field="to_date")
        found = [
            LeaseCostRow(
                lease_code=row["lease_code"],
                tenant=row["tenant"],
                property_code=row["property_code"],
                lines=int(row["lines"]),
                billed_cents=int(row["billed_cents"]),
                rent_cents=int(row["rent_cents"]),
                tax_cents=int(row["tax_cents"]),
            )
            for row in movements(
                self._database,
                COST_SQL,
                (from_date.isoformat(), to_date.isoformat(), property_code, property_code),
            )
        ]
        return [
            row for row in found if not min_billed_cents or row.billed_cents >= min_billed_cents
        ]

    def by_period(
        self,
        *,
        from_date: date,
        to_date: date,
        property_code: str | None = None,
        months_per_period: int = 3,
    ) -> list[PeriodCosts]:
        """The window per quarter or year, earliest first, so the split is read period by period."""
        if to_date < from_date:
            raise UnusableInput("the window ends before it starts", field="to_date")
        months = movements(
            self._database,
            PERIOD_SQL,
            (from_date.isoformat(), to_date.isoformat(), property_code, property_code),
        )
        grouped: dict[str, list[dict[str, int]]] = {}
        for row in months:
            key = _period_of(str(row["month"]), months_per_period)
            grouped.setdefault(key, []).append(
                {
                    "lines": int(row["lines"]),
                    "billed": int(row["billed_cents"]),
                    "rent": int(row["rent_cents"]),
                    "tax": int(row["tax_cents"]),
                }
            )
        return [
            PeriodCosts(
                period=period,
                lines=sum(item["lines"] for item in items),
                billed_cents=sum(item["billed"] for item in items),
                rent_cents=sum(item["rent"] for item in items),
                tax_cents=sum(item["tax"] for item in items),
            )
            for period, items in sorted(grouped.items())
        ]


@dataclass(frozen=True)
class PropertyCosts:
    """One property's window: what its leases were billed and how much of that was rent."""

    property_code: str
    leases: int
    billed_cents: Cents
    rent_cents: Cents
    tax_cents: Cents

    @property
    def recovered_cents(self) -> Cents:
        """Everything that is not rent or tax, which is what the property made the leases carry."""
        return self.billed_cents - self.rent_cents - self.tax_cents

    @property
    def rent_bp(self) -> int:
        """How much of the bill was rent, so two properties compare on one scale."""
        if self.billed_cents <= 0:
            return 0
        return self.rent_cents * 10_000 // self.billed_cents


def by_property(rows: list[LeaseCostRow]) -> list[PropertyCosts]:
    """The window per property, largest bill first, so the two sites compare on the same split."""
    grouped: dict[str, list[LeaseCostRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    return sorted(
        (
            PropertyCosts(
                property_code=property_code,
                leases=len(lines),
                billed_cents=sum(line.billed_cents for line in lines),
                rent_cents=sum(line.rent_cents for line in lines),
                tax_cents=sum(line.tax_cents for line in lines),
            )
            for property_code, lines in grouped.items()
        ),
        key=lambda item: (-item.billed_cents, item.property_code),
    )


@dataclass(frozen=True)
class TenantCosts:
    """One tenant's window: what its leases were billed and how much of that was rent."""

    tenant: str
    leases: int
    billed_cents: Cents
    rent_cents: Cents
    tax_cents: Cents

    @property
    def recovered_cents(self) -> Cents:
        """Everything that is not rent or tax, which is what the tenant was made to carry."""
        return self.billed_cents - self.rent_cents - self.tax_cents

    @property
    def rent_bp(self) -> int:
        """How much of the bill was rent, so two tenants compare on one scale."""
        if self.billed_cents <= 0:
            return 0
        return self.rent_cents * 10_000 // self.billed_cents


def by_tenant(rows: list[LeaseCostRow]) -> list[TenantCosts]:
    """The window per tenant, largest bill first, so a tenant with several leases is one line."""
    grouped: dict[str, list[LeaseCostRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantCosts(
                tenant=tenant,
                leases=len(lines),
                billed_cents=sum(line.billed_cents for line in lines),
                rent_cents=sum(line.rent_cents for line in lines),
                tax_cents=sum(line.tax_cents for line in lines),
            )
            for tenant, lines in grouped.items()
        ),
        key=lambda item: (-item.billed_cents, item.tenant),
    )
