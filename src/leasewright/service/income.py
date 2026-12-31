"""Income by charge code for a period.

A property manager reconciles the rent roll against the ledger by asking which
charge codes produced the income and how much of it carried tax. The report
follows the original service lines and the signed corrections posted later,
including the reversal of a voided bill.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent


@dataclass(frozen=True)
class IncomeRow:
    charge_code: str
    name: str
    kind: str
    line_count: int
    taxable_cents: Cents
    exempt_cents: Cents

    @property
    def total_cents(self) -> Cents:
        return self.taxable_cents + self.exempt_cents


@dataclass(frozen=True)
class KindIncome:
    """One kind of charge read together: how many lines and what it billed."""

    kind: str
    codes: int
    lines: int
    taxable_cents: Cents
    exempt_cents: Cents


class IncomeService(AuditedComponent):
    """One grouped query; no per-code follow-up."""

    @staticmethod
    def _window(period_start: date, period_end: date, property_code: str | None) -> tuple[Any, ...]:
        """The parameters both queries bind, so a window cannot drift between them."""
        return (
            period_start.isoformat(),
            period_end.isoformat(),
            property_code,
            property_code,
        )

    def by_charge_code(
        self,
        *,
        period_start: date,
        period_end: date,
        property_code: str | None = None,
    ) -> list[IncomeRow]:
        """Supply by charge code, with corrections on their own dated lines."""
        if period_end < period_start:
            raise ValueError("period_end must not fall before period_start")
        rows = movements(
            self._database,
            "SELECT c.code, c.name, c.kind, count(il.id) AS line_count, "
            "COALESCE(sum(CASE WHEN il.taxable = 1 THEN il.amount_cents END), 0) AS taxable, "
            "COALESCE(sum(CASE WHEN il.taxable = 0 THEN il.amount_cents END), 0) AS exempt "
            "FROM posting_lines il "
            "JOIN invoices i ON i.id = il.invoice_id "
            "JOIN codes c ON c.id IS il.charge_code_id "
            "JOIN leases l ON l.id = i.lease_id "
            "JOIN units u ON u.id = l.unit_id "
            "JOIN properties p ON p.id = u.property_id "
            "WHERE il.line_day BETWEEN ? AND ? "
            "AND (? IS NULL OR p.code = ?) "
            "GROUP BY c.id, c.code, c.name, c.kind "
            "HAVING sum(il.amount_cents)!=0 OR sum(il.kind='void')=0 "
            "OR min(substr(il.line_day,1,7)) != max(substr(il.line_day,1,7)) ORDER BY c.code",
            self._window(period_start, period_end, property_code),
        )
        return [
            IncomeRow(
                charge_code=row["code"],
                name=row["name"],
                kind=row["kind"],
                line_count=int(row["line_count"]),
                taxable_cents=int(row["taxable"]),
                exempt_cents=int(row["exempt"]),
            )
            for row in rows
        ]

    def monthly(
        self, *, period_start: date, period_end: date, property_code: str | None = None
    ) -> list[tuple[str, Cents]]:
        """Income by service month, with subsequent postings on their own days."""
        rows = movements(
            self._database,
            "SELECT substr(il.line_day,1,7) AS month,sum(il.amount_cents) AS billed "
            "FROM posting_lines il JOIN invoices i ON i.id=il.invoice_id "
            "JOIN leases l ON l.id=i.lease_id JOIN units u ON u.id=l.unit_id "
            "JOIN properties p ON p.id=u.property_id WHERE il.line_day BETWEEN ? AND ? "
            "AND (? IS NULL OR p.code=?) GROUP BY month ORDER BY month",
            self._window(period_start, period_end, property_code),
        )
        return [(row["month"], int(row["billed"])) for row in rows]

    def by_kind(self, rows: list[IncomeRow]) -> list[KindIncome]:
        """The income read by kind of charge, which is how a revenue report is written."""
        grouped: dict[str, list[IncomeRow]] = {}
        for row in rows:
            grouped.setdefault(row.kind, []).append(row)
        return [
            KindIncome(
                kind=kind,
                codes=len(items),
                lines=sum(item.line_count for item in items),
                taxable_cents=sum(item.taxable_cents for item in items),
                exempt_cents=sum(item.exempt_cents for item in items),
            )
            for kind, items in sorted(grouped.items())
        ]
