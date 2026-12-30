"""What the billing in a window was made of, by the kind of charge it came from.

A rent roll says what the rent is. A manager looking at a month asks a different question: how much
of what we billed was rent, how much was recovered cost, how much was tax or insurance, and how much
of it carried tax. The invoice lines already say which code each amount belongs to, so the mix is a
read of those lines rather than a second calculation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.errors import UnusableInput
from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

MIX_SQL = (
    "SELECT cc.kind AS kind, count(il.id) AS lines, count(DISTINCT i.lease_id) AS leases, "
    "COALESCE(sum(il.amount_cents), 0) AS billed_cents, "
    "COALESCE(sum(CASE WHEN il.taxable = 1 THEN il.amount_cents ELSE 0 END), 0) AS taxable_cents "
    "FROM invoice_lines il "
    "JOIN invoices i ON i.id = il.invoice_id "
    "JOIN charge_codes cc ON cc.id = il.charge_code_id "
    "JOIN leases l ON l.id = i.lease_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE i.status != 'void' AND i.period_start >= ? AND i.period_start <= ? "
    "AND (? IS NULL OR p.code = ?) "
    "GROUP BY cc.kind ORDER BY billed_cents DESC, cc.kind"
)

PROPERTY_MIX_SQL = (
    "SELECT p.code AS property_code, count(il.id) AS lines, "
    "count(DISTINCT i.lease_id) AS leases, "
    "COALESCE(sum(il.amount_cents), 0) AS billed_cents, "
    "COALESCE(sum(CASE WHEN il.taxable = 1 THEN il.amount_cents ELSE 0 END), 0) AS taxable_cents, "
    "COALESCE(sum(CASE WHEN cc.kind = 'rent' THEN il.amount_cents ELSE 0 END), 0) AS rent_cents "
    "FROM invoice_lines il "
    "JOIN invoices i ON i.id = il.invoice_id "
    "JOIN charge_codes cc ON cc.id = il.charge_code_id "
    "JOIN leases l ON l.id = i.lease_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE i.status != 'void' AND i.period_start >= ? AND i.period_start <= ? "
    "AND (? IS NULL OR p.code = ?) "
    "GROUP BY p.code ORDER BY billed_cents DESC, p.code"
)

PERIOD_MIX_SQL = (
    "SELECT substr(i.period_start, 1, 7) AS month, count(il.id) AS lines, "
    "count(DISTINCT i.lease_id) AS leases, "
    "COALESCE(sum(il.amount_cents), 0) AS billed_cents, "
    "COALESCE(sum(CASE WHEN il.taxable = 1 THEN il.amount_cents ELSE 0 END), 0) AS taxable_cents "
    "FROM invoice_lines il "
    "JOIN invoices i ON i.id = il.invoice_id "
    "JOIN charge_codes cc ON cc.id = il.charge_code_id "
    "JOIN leases l ON l.id = i.lease_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE i.status != 'void' AND i.period_start >= ? AND i.period_start <= ? "
    "AND (? IS NULL OR p.code = ?) "
    "GROUP BY month ORDER BY month"
)

BASIS_POINTS = 10_000
MONTHS_IN_YEAR = 12


@dataclass(frozen=True)
class KindRow:
    """One kind of charge: what it billed, how many leases carried it, how much of it is taxable."""

    kind: str
    lines: int
    leases: int
    billed_cents: Cents
    taxable_cents: Cents

    @property
    def exempt_cents(self) -> Cents:
        return self.billed_cents - self.taxable_cents

    @property
    def taxable_bp(self) -> int:
        """How much of this kind carried tax, which is what a filing asks first."""
        if self.billed_cents <= 0:
            return 0
        return self.taxable_cents * BASIS_POINTS // self.billed_cents


@dataclass(frozen=True)
class PropertyMix:
    """One property's window: what it billed, how much of it was rent, and how much carried tax."""

    property_code: str
    lines: int
    leases: int
    billed_cents: Cents
    taxable_cents: Cents
    rent_cents: Cents

    @property
    def recovered_cents(self) -> Cents:
        """Everything that is not rent: the recovered cost, tax and fees the property billed."""
        return self.billed_cents - self.rent_cents

    @property
    def rent_bp(self) -> int:
        """How much of the billing was rent, which is how the mix compares across properties."""
        if self.billed_cents <= 0:
            return 0
        return self.rent_cents * BASIS_POINTS // self.billed_cents


@dataclass(frozen=True)
class PeriodMix:
    """One calendar period's billing: how much of it carried tax and how many leases it covered."""

    period: str
    lines: int
    leases: int
    billed_cents: Cents
    taxable_cents: Cents

    @property
    def taxable_bp(self) -> int:
        """How much of the period's billing carried tax, which is what a filing asks first."""
        if self.billed_cents <= 0:
            return 0
        return self.taxable_cents * BASIS_POINTS // self.billed_cents


def period_of(month: str, months_per_period: int) -> str:
    """The quarter or year a month falls in, written the way a filing names it."""
    if months_per_period == 1:
        return month
    if months_per_period == MONTHS_IN_YEAR:
        return month[:4]
    quarter = (int(month[5:7]) - 1) // months_per_period + 1
    return f"{month[:4]}-Q{quarter}"


@dataclass(frozen=True)
class MixTotal:
    """The window added up, with each kind's share of it."""

    billed_cents: Cents
    lines: int

    def share_bp(self, amount: Cents) -> int:
        """One kind's share of the window in basis points, so the mix reads as a share."""
        if self.billed_cents <= 0:
            return 0
        return amount * BASIS_POINTS // self.billed_cents


class RevenueMixService(AuditedComponent):
    """The invoice lines of a window, added up by the kind of charge they came from."""

    def rows(
        self, *, from_date: date, to_date: date, property_code: str | None = None
    ) -> list[KindRow]:
        if to_date < from_date:
            raise UnusableInput("the window ends before it starts", field="to_date")
        return [
            KindRow(
                kind=row["kind"],
                lines=int(row["lines"]),
                leases=int(row["leases"]),
                billed_cents=int(row["billed_cents"]),
                taxable_cents=int(row["taxable_cents"]),
            )
            for row in self._database.query(
                MIX_SQL,
                (from_date.isoformat(), to_date.isoformat(), property_code, property_code),
            )
        ]

    def by_period(
        self,
        *,
        from_date: date,
        to_date: date,
        property_code: str | None = None,
        months_per_period: int = 3,
    ) -> list[PeriodMix]:
        """The window per quarter or year, earliest first, so the mix is read per filed period."""
        if to_date < from_date:
            raise UnusableInput("the window ends before it starts", field="to_date")
        months = self._database.query(
            PERIOD_MIX_SQL,
            (from_date.isoformat(), to_date.isoformat(), property_code, property_code),
        )
        grouped: dict[str, list[tuple[int, int, int, int]]] = {}
        for row in months:
            key = period_of(str(row["month"]), months_per_period)
            grouped.setdefault(key, []).append(
                (
                    int(row["lines"]),
                    int(row["leases"]),
                    int(row["billed_cents"]),
                    int(row["taxable_cents"]),
                )
            )
        return [
            PeriodMix(
                period=period,
                lines=sum(item[0] for item in items),
                leases=max(item[1] for item in items),
                billed_cents=sum(item[2] for item in items),
                taxable_cents=sum(item[3] for item in items),
            )
            for period, items in sorted(grouped.items())
        ]

    def by_property(
        self, *, from_date: date, to_date: date, property_code: str | None = None
    ) -> list[PropertyMix]:
        """The window per property, so two sites compare on the same mix rather than on size."""
        if to_date < from_date:
            raise UnusableInput("the window ends before it starts", field="to_date")
        return [
            PropertyMix(
                property_code=row["property_code"],
                lines=int(row["lines"]),
                leases=int(row["leases"]),
                billed_cents=int(row["billed_cents"]),
                taxable_cents=int(row["taxable_cents"]),
                rent_cents=int(row["rent_cents"]),
            )
            for row in self._database.query(
                PROPERTY_MIX_SQL,
                (from_date.isoformat(), to_date.isoformat(), property_code, property_code),
            )
        ]

    def total(self, rows: list[KindRow]) -> MixTotal:
        """What the window billed and how many lines it took, so a footer cannot disagree."""
        return MixTotal(
            billed_cents=sum(row.billed_cents for row in rows),
            lines=sum(row.lines for row in rows),
        )
