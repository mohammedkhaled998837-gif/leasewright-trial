"""Deposits still held on leases that have ended.

A terminated lease is a tenancy that is over, and the deposit it took should be on its way back or
kept against a deduction. One still sitting in the ledger after the termination is money the
tenant is waiting for, and the office owes an answer for every day it stays.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

OPEN_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, pt.legal_name AS tenant, "
    "l.terminated_on, "
    "COALESCE((SELECT sum(dm.amount_cents) FROM deposit_movements dm "
    "WHERE dm.lease_id = l.id AND dm.occurred_on <= ? AND dm.kind = 'held'), 0) "
    "- COALESCE((SELECT sum(dm.amount_cents) FROM deposit_movements dm "
    "WHERE dm.lease_id = l.id AND dm.occurred_on <= ? AND dm.kind IN "
    "('deduction', 'refund')), 0) AS held_cents "
    "FROM tenancies l JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE l.terminated_on IS NOT NULL AND l.terminated_on <= ? "
    "ORDER BY l.terminated_on, l.code"
)


@dataclass(frozen=True)
class OpenDepositRow:
    """One ended lease and the deposit still in the ledger for it."""

    lease_code: str
    property_code: str
    tenant: str
    terminated_on: date
    held_cents: Cents

    def days_waiting(self, as_of: date) -> int:
        """How long the money has sat there since the tenancy ended."""
        return max((as_of - self.terminated_on).days, 0)


@dataclass(frozen=True)
class OpenDepositTotal:
    """How many ended leases were looked at, how many still hold money, and how much."""

    leases: int
    open: int
    held_cents: Cents
    oldest_days: int


class OpenDepositService(AuditedComponent):
    """One query over the ended leases and the movements that settle them."""

    def rows(self, *, as_of: date) -> tuple[list[OpenDepositRow], OpenDepositTotal]:
        found = self._database.query(OPEN_SQL, (as_of.isoformat(),) * 3)
        rows = [
            OpenDepositRow(
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                tenant=str(row["tenant"]),
                terminated_on=date.fromisoformat(str(row["terminated_on"])),
                held_cents=int(row["held_cents"]),
            )
            for row in found
        ]
        open_rows = [row for row in rows if row.held_cents != 0]
        total = OpenDepositTotal(
            leases=len(rows),
            open=len(open_rows),
            held_cents=sum(row.held_cents for row in open_rows),
            oldest_days=max((row.days_waiting(as_of) for row in open_rows), default=0),
        )
        return sorted(open_rows, key=lambda row: (-row.days_waiting(as_of), row.lease_code)), total
