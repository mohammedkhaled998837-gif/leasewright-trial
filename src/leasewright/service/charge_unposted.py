"""Recurring charges that are live on a lease and never reached an invoice.

A charge is attached to a lease once, and from then on the bill should carry it every period. One
that is live and absent from the invoices of the window is money the office meant to collect and
did not, which no arrears report can show because nothing was ever billed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

UNPOSTED_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, cc.code AS charge_code, "
    "lc.amount_cents, lc.frequency, lc.start_date, "
    "(SELECT count(*) FROM invoice_lines il JOIN documents i ON i.id = il.invoice_id "
    "WHERE i.lease_id = l.id AND il.charge_code_id = lc.charge_code_id "
    "AND i.status!='void' AND i.cam_pool_id IS NULL AND il.period_end >= ?) AS lines_in_window "
    "FROM lease_charges lc "
    "JOIN tenancies l ON l.id = lc.lease_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "JOIN charge_codes cc ON cc.id = lc.charge_code_id "
    "WHERE ? BETWEEN l.start_date AND l.through_date AND lc.start_date <= ? "
    "AND (lc.end_date IS NULL OR lc.end_date >= ?) "
    "ORDER BY p.code, l.code, cc.code"
)


@dataclass(frozen=True)
class UnpostedChargeRow:
    """One live charge and whether the window's invoices carried it."""

    lease_code: str
    property_code: str
    charge_code: str
    amount_cents: Cents
    frequency: str
    start_date: date
    lines_in_window: int

    @property
    def is_unposted(self) -> bool:
        """A live charge with no invoice line in the window never reached a bill."""
        return self.lines_in_window == 0


@dataclass(frozen=True)
class UnpostedChargeTotal:
    """How many live charges were looked at, how many never billed, and what they are worth."""

    charges: int
    unposted: int
    unposted_cents: Cents


class UnpostedChargeService(AuditedComponent):
    """One query over every live charge and the lines the window raised."""

    def rows(
        self, *, as_of: date, days: int = 90, property_code: str | None = None
    ) -> tuple[list[UnpostedChargeRow], UnpostedChargeTotal]:
        start = as_of - timedelta(days=days - 1)
        found = movements(
            self._database,
            UNPOSTED_SQL,
            through=as_of,
            parameters=(start.isoformat(), as_of.isoformat(), as_of.isoformat(), start.isoformat()),
        )
        rows = [
            UnpostedChargeRow(
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                charge_code=str(row["charge_code"]),
                amount_cents=int(row["amount_cents"]),
                frequency=str(row["frequency"]),
                start_date=date.fromisoformat(str(row["start_date"])),
                lines_in_window=int(row["lines_in_window"]),
            )
            for row in found
        ]
        if property_code is not None:
            rows = [row for row in rows if row.property_code == property_code]
        total = UnpostedChargeTotal(
            charges=len(rows),
            unposted=sum(1 for row in rows if row.is_unposted),
            unposted_cents=sum(row.amount_cents for row in rows if row.is_unposted),
        )
        return sorted(rows, key=lambda row: (not row.is_unposted, row.lease_code)), total
