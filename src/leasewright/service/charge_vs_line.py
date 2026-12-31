"""The amount a recurring charge states against the amount the last bill charged for it.

A charge is revised and the next invoice should carry the new figure. Where the last bill still
carries the old one, the revision never reached the tenant and the difference repeats every month
until somebody notices.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

COMPARE_SQL = (
    "SELECT l.code AS lease_code, cc.code AS charge_code, lc.amount_cents AS charge_cents, "
    "lc.frequency, (SELECT il.amount_cents FROM invoice_lines il "
    "JOIN documents i ON i.id = il.invoice_id "
    "WHERE i.lease_id = l.id AND il.charge_code_id = lc.charge_code_id "
    "AND i.status != 'void' AND i.cam_pool_id IS NULL AND il.period_end <= ? "
    "ORDER BY il.period_end DESC, il.id DESC LIMIT 1) AS line_cents "
    "FROM lease_charges lc JOIN tenancies l ON l.id = lc.lease_id "
    "JOIN charge_codes cc ON cc.id = lc.charge_code_id "
    "WHERE ? BETWEEN l.start_date AND l.through_date AND lc.start_date <= ? "
    "AND (lc.end_date IS NULL OR lc.end_date >= ?) "
    "ORDER BY l.code, cc.code"
)


@dataclass(frozen=True)
class ChargeLineRow:
    """One live charge and what the last bill charged for it, when it billed at all."""

    lease_code: str
    charge_code: str
    frequency: str
    charge_cents: Cents
    line_cents: Cents | None

    @property
    def gap_cents(self) -> Cents:
        """What the charge states beyond what the last bill charged, zero when it never billed."""
        if self.line_cents is None:
            return 0
        return self.charge_cents - self.line_cents

    @property
    def is_behind(self) -> bool:
        """A bill that carried a different figure than the charge now states."""
        return self.line_cents is not None and self.gap_cents != 0


@dataclass(frozen=True)
class ChargeLineTotal:
    """How many charges were compared, how many are behind, and the gap a period."""

    charges: int
    behind: int
    gap_cents: Cents


class ChargeLineService(AuditedComponent):
    """One query over every live charge and the last line that billed it."""

    def rows(self, *, as_of: date) -> tuple[list[ChargeLineRow], ChargeLineTotal]:
        day = as_of.isoformat()
        found = movements(self._database, COMPARE_SQL, (day, day, day, day), through=as_of)
        rows = [
            ChargeLineRow(
                lease_code=str(row["lease_code"]),
                charge_code=str(row["charge_code"]),
                frequency=str(row["frequency"]),
                charge_cents=int(row["charge_cents"]),
                line_cents=None if row["line_cents"] is None else int(row["line_cents"]),
            )
            for row in found
        ]
        total = ChargeLineTotal(
            charges=len(rows),
            behind=sum(1 for row in rows if row.is_behind),
            gap_cents=sum(row.gap_cents for row in rows if row.is_behind),
        )
        return sorted(rows, key=lambda row: (not row.is_behind, row.lease_code)), total
