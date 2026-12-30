"""Charge codes nobody bills: configuration that costs money by sitting unused.

A code is set up once and then attached to leases; a code with no charge and no invoice line is
either a leftover or a bill the office meant to raise and did not. The second is money, so the
report lists both and says which is which.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from leasewright.errors import UnusableInput
from leasewright.wiring import AuditedComponent

IDLE_SQL = (
    "SELECT c.code, c.name, c.kind, "
    "(SELECT count(*) FROM lease_charges lc WHERE lc.charge_code_id = c.id "
    "AND lc.start_date <= ? AND (lc.end_date IS NULL OR lc.end_date >= ?)) AS live_charges, "
    "(SELECT count(*) FROM invoice_lines il WHERE il.charge_code_id = c.id "
    "AND il.period_start <= ? AND il.period_end >= ?) AS lines "
    "FROM charge_codes c "
    "ORDER BY c.code"
)


@dataclass(frozen=True)
class IdleCodeRow:
    """One configured code and what the window says it billed."""

    code: str
    name: str
    kind: str
    live_charges: int
    lines: int

    @property
    def is_idle(self) -> bool:
        """A code with no live charge and no line billed anything in the window."""
        return self.live_charges == 0 and self.lines == 0


@dataclass(frozen=True)
class IdleCodeTotal:
    """How many codes were looked at and how many of them billed nothing."""

    codes: int
    idle: int


class ChargeIdleService(AuditedComponent):
    """One query over every configured code and the window it was asked about."""

    def rows(self, *, as_of: date, days: int = 90) -> tuple[list[IdleCodeRow], IdleCodeTotal]:
        if days < 1:
            raise UnusableInput("the window needs at least one day", field="days")
        start = as_of - timedelta(days=days - 1)
        found = self._database.query(
            IDLE_SQL,
            (
                as_of.isoformat(),
                start.isoformat(),
                as_of.isoformat(),
                start.isoformat(),
            ),
        )
        rows = [
            IdleCodeRow(
                code=str(row["code"]),
                name=str(row["name"]),
                kind=str(row["kind"]),
                live_charges=int(row["live_charges"]),
                lines=int(row["lines"]),
            )
            for row in found
        ]
        total = IdleCodeTotal(codes=len(rows), idle=sum(1 for row in rows if row.is_idle))
        return sorted(rows, key=lambda row: (not row.is_idle, row.code)), total
