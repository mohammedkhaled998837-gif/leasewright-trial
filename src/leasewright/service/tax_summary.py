"""Tax charged, by month and by property.

A manager files tax from the invoices that charged it, so this report reads the
invoice totals rather than recomputing tax from the current rate: a rate that
changed in July must not rewrite what January charged. The taxable base comes
from the invoice lines, because that is where the taxable flag lives.

A credit note takes tax back at the rate its own invoice charged, which is why the
adjustment stores that tax instead of the report recomputing it: the netting here is
one subtraction, invoice tax plus credit tax, and the credit's tax is negative.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.errors import UnusableInput
from leasewright.money import Cents
from leasewright.wiring import AuditedComponent


@dataclass(frozen=True)
class TaxRow:
    month: str
    property_code: str
    invoices: int
    taxable_cents: Cents
    tax_cents: Cents
    total_cents: Cents

    @property
    def rate_bp(self) -> int:
        """The rate the tax actually came out at, in basis points.

        Zero when nothing taxable was billed, which is the honest answer for a
        month of exempt charges.
        """
        if self.taxable_cents <= 0:
            return 0
        return round(self.tax_cents * 10_000 / self.taxable_cents)


@dataclass(frozen=True)
class TaxCodeRow:
    """One charge code's share of what was billed: the taxable base and the exempt base."""

    charge_code: str
    charge_name: str
    lines: int
    taxable_cents: Cents
    exempt_cents: Cents

    @property
    def billed_cents(self) -> Cents:
        return self.taxable_cents + self.exempt_cents


class TaxSummaryService(AuditedComponent):
    """One grouped query over the invoices in the window."""

    def summary(
        self,
        *,
        period_start: date,
        period_end: date,
        property_code: str | None = None,
    ) -> list[TaxRow]:
        """Tax charged on invoices whose period starts inside the window."""
        if period_end < period_start:
            raise UnusableInput("the window ends before it starts", field="period_end")
        rows = self._database.query(
            "WITH taxable AS ("
            "  SELECT invoice_id, sum(amount_cents) AS base_cents FROM invoice_lines "
            "  WHERE taxable = 1 GROUP BY invoice_id"
            "), credits AS ("
            "  SELECT invoice_id, sum(taxable_cents) AS taxable_cents, "
            "  sum(tax_cents) AS tax_cents FROM invoice_adjustments "
            "  WHERE amount_cents < 0 GROUP BY invoice_id"
            ") "
            "SELECT p.code AS property_code, substr(i.period_start, 1, 7) AS month, "
            "count(i.id) AS invoices, "
            "COALESCE(sum(t.base_cents), 0) "
            "+ COALESCE(sum(c.taxable_cents), 0) AS taxable_cents, "
            "COALESCE(sum(i.tax_cents), 0) + COALESCE(sum(c.tax_cents), 0) AS tax_cents, "
            "COALESCE(sum(i.total_cents), 0) AS total_cents "
            "FROM invoices i "
            "JOIN leases l ON l.id = i.lease_id "
            "JOIN units u ON u.id = l.unit_id "
            "JOIN properties p ON p.id = u.property_id "
            "LEFT JOIN taxable t ON t.invoice_id = i.id "
            "LEFT JOIN credits c ON c.invoice_id = i.id "
            "WHERE i.status != 'void' AND i.period_start >= ? AND i.period_start <= ? "
            "AND (? IS NULL OR p.code = ?) "
            "GROUP BY p.code, month ORDER BY month, p.code",
            (
                period_start.isoformat(),
                period_end.isoformat(),
                property_code,
                property_code,
            ),
        )
        return [
            TaxRow(
                month=row["month"],
                property_code=row["property_code"],
                invoices=int(row["invoices"]),
                taxable_cents=int(row["taxable_cents"]),
                tax_cents=int(row["tax_cents"]),
                total_cents=int(row["total_cents"]),
            )
            for row in rows
        ]

    def by_code(
        self,
        *,
        period_start: date,
        period_end: date,
        property_code: str | None = None,
    ) -> list[TaxCodeRow]:
        """The same window cut by charge code, so a filing shows where the taxable base came from.

        Tax itself is charged on the invoice, not on the line, so this states the two bases and
        leaves the tax to the invoice total: apportioning it across codes would invent a number no
        invoice carries.
        """
        if period_end < period_start:
            raise UnusableInput("the window ends before it starts", field="period_end")
        rows = self._database.query(
            "SELECT cc.code AS charge_code, cc.name AS charge_name, count(il.id) AS lines, "
            "COALESCE(sum(CASE WHEN il.taxable = 1 THEN il.amount_cents ELSE 0 END), 0) "
            "AS taxable_cents, "
            "COALESCE(sum(CASE WHEN il.taxable = 0 THEN il.amount_cents ELSE 0 END), 0) "
            "AS exempt_cents "
            "FROM invoice_lines il "
            "JOIN invoices i ON i.id = il.invoice_id "
            "JOIN charge_codes cc ON cc.id = il.charge_code_id "
            "JOIN leases l ON l.id = i.lease_id "
            "JOIN units u ON u.id = l.unit_id "
            "JOIN properties p ON p.id = u.property_id "
            "WHERE i.status != 'void' AND i.period_start >= ? AND i.period_start <= ? "
            "AND (? IS NULL OR p.code = ?) "
            "GROUP BY cc.code, cc.name ORDER BY taxable_cents DESC, cc.code",
            (
                period_start.isoformat(),
                period_end.isoformat(),
                property_code,
                property_code,
            ),
        )
        return [
            TaxCodeRow(
                charge_code=row["charge_code"],
                charge_name=row["charge_name"],
                lines=int(row["lines"]),
                taxable_cents=int(row["taxable_cents"]),
                exempt_cents=int(row["exempt_cents"]),
            )
            for row in rows
        ]


@dataclass(frozen=True)
class PropertyTax:
    """One property's tax for the window, added up across the months it was charged in."""

    property_code: str
    months: int
    invoices: int
    taxable_cents: Cents
    tax_cents: Cents
    total_cents: Cents

    @property
    def rate_bp(self) -> int:
        """The rate the tax came out at, so two properties compare on one scale."""
        if self.taxable_cents <= 0:
            return 0
        return self.tax_cents * 10_000 // self.taxable_cents


def by_property(rows: list[TaxRow]) -> list[PropertyTax]:
    """The window's tax per property, most tax first, which is the order a filing is checked in."""
    grouped: dict[str, list[TaxRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    return sorted(
        (
            PropertyTax(
                property_code=property_code,
                months=len({line.month for line in lines}),
                invoices=sum(line.invoices for line in lines),
                taxable_cents=sum(line.taxable_cents for line in lines),
                tax_cents=sum(line.tax_cents for line in lines),
                total_cents=sum(line.total_cents for line in lines),
            )
            for property_code, lines in grouped.items()
        ),
        key=lambda item: (-item.tax_cents, item.property_code),
    )


MONTHS_IN_YEAR = 12


@dataclass(frozen=True)
class PeriodTax:
    """One calendar period (a quarter or a year): what it billed and the tax it carried."""

    period: str
    months: int
    invoices: int
    taxable_cents: Cents
    tax_cents: Cents

    @property
    def rate_bp(self) -> int:
        """The rate the tax came out at, so two periods compare on one scale."""
        if self.taxable_cents <= 0:
            return 0
        return self.tax_cents * 10_000 // self.taxable_cents


def _period_of(month: str, months_per_period: int) -> str:
    year, number = month.split("-")
    if months_per_period == MONTHS_IN_YEAR:
        return year
    quarter = (int(number) - 1) // months_per_period + 1
    return f"{year}-Q{quarter}"


def by_period(rows: list[TaxRow], *, months_per_period: int) -> list[PeriodTax]:
    """The window grouped into quarters or years, earliest period first.

    A filing is quarterly in most places and annual in a few, so the same rows answer both without a
    second query; the period is a cut of the month the invoice was charged in.
    """
    grouped: dict[str, list[TaxRow]] = {}
    for row in rows:
        grouped.setdefault(_period_of(row.month, months_per_period), []).append(row)
    return sorted(
        (
            PeriodTax(
                period=period,
                months=len({line.month for line in lines}),
                invoices=sum(line.invoices for line in lines),
                taxable_cents=sum(line.taxable_cents for line in lines),
                tax_cents=sum(line.tax_cents for line in lines),
            )
            for period, lines in grouped.items()
        ),
        key=lambda item: item.period,
    )
