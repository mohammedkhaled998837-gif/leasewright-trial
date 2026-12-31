"""The tax flag on an invoice line against the tax flag on the charge code behind it.

A charge code says whether what it bills is taxable. The line says what the invoice actually did.
Where the two disagree the tenant is charged tax on something the office treats as exempt, or pays
no tax on a charge the code marks taxable, and the tax return is wrong either way.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

FLAG_SQL = (
    "SELECT i.number, l.code AS lease_code, cc.code AS charge_code, cc.taxable AS code_taxable, "
    "il.taxable AS line_taxable, il.amount_cents, il.period_start "
    "FROM invoice_lines il JOIN documents i ON i.id = il.invoice_id "
    "JOIN leases l ON l.id = i.lease_id "
    "JOIN charge_codes cc ON cc.id = il.charge_code_id "
    "WHERE i.status != 'void' AND il.period_end <= ? "
    "ORDER BY il.period_start DESC, i.number"
)


@dataclass(frozen=True)
class TaxFlagRow:
    """One invoice line whose tax flag disagrees with its charge code."""

    number: str
    lease_code: str
    charge_code: str
    code_taxable: bool
    line_taxable: bool
    amount_cents: Cents
    period_start: date

    @property
    def explanation(self) -> str:
        """Which way the two records disagree, in the words an operator would use."""
        if self.line_taxable and not self.code_taxable:
            return "taxed, but the code is exempt"
        return "exempt, but the code is taxable"


@dataclass(frozen=True)
class TaxFlagTotal:
    """How many lines were read, how many disagree and what they are worth."""

    lines: int
    disagreeing: int
    amount_cents: Cents


class TaxFlagService(AuditedComponent):
    """One query over the lines and the codes they bill against."""

    def rows(self, *, as_of: date) -> tuple[list[TaxFlagRow], TaxFlagTotal]:
        found = movements(self._database, FLAG_SQL, (as_of.isoformat(),), through=as_of)
        rows = [
            TaxFlagRow(
                number=str(row["number"]),
                lease_code=str(row["lease_code"]),
                charge_code=str(row["charge_code"]),
                code_taxable=bool(row["code_taxable"]),
                line_taxable=bool(row["line_taxable"]),
                amount_cents=int(row["amount_cents"]),
                period_start=date.fromisoformat(str(row["period_start"])),
            )
            for row in found
        ]
        disagreeing = [row for row in rows if row.code_taxable != row.line_taxable]
        total = TaxFlagTotal(
            lines=len(rows),
            disagreeing=len(disagreeing),
            amount_cents=sum(row.amount_cents for row in disagreeing),
        )
        return (
            sorted(
                disagreeing,
                key=lambda row: (-row.amount_cents, row.number),
            ),
            total,
        )
