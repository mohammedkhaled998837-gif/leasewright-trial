"""Deposit movements dated after the lease ended that are not a settlement.

A hold or an interest posting after the tenancy is over is a movement against a lease that no
longer runs. A refund or a deduction settles the deposit; anything else keeps it alive, and the
ledger then shows a deposit on a lease that has ended.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

AFTER_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, l.terminated_on, dm.kind, "
    "dm.occurred_on, dm.amount_cents "
    "FROM deposit_movements dm JOIN leases l ON l.id = dm.lease_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE l.terminated_on IS NOT NULL AND dm.occurred_on > l.terminated_on "
    "AND dm.kind NOT IN ('refund', 'deduction') AND dm.occurred_on <= ? "
    "ORDER BY dm.occurred_on, l.code"
)


@dataclass(frozen=True)
class AfterEndRow:
    """One movement on a lease that had already ended."""

    lease_code: str
    property_code: str
    terminated_on: date
    kind: str
    occurred_on: date
    amount_cents: Cents


@dataclass(frozen=True)
class AfterEndTotal:
    """How many movements were found and what they add to."""

    movements: int
    amount_cents: Cents


class DepositAfterEndService(AuditedComponent):
    """One query over the movements and the day their lease ended."""

    def rows(self, *, as_of: date) -> tuple[list[AfterEndRow], AfterEndTotal]:
        found = self._database.query(AFTER_SQL, (as_of.isoformat(),))
        rows = [
            AfterEndRow(
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                terminated_on=date.fromisoformat(str(row["terminated_on"])),
                kind=str(row["kind"]),
                occurred_on=date.fromisoformat(str(row["occurred_on"])),
                amount_cents=int(row["amount_cents"]),
            )
            for row in found
        ]
        total = AfterEndTotal(
            movements=len(rows),
            amount_cents=sum(row.amount_cents for row in rows),
        )
        return rows, total
