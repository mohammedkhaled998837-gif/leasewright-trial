"""Every movement of tenant deposit money in a window, with the reason each one gives.

The deposits report states what is held today and the return report states what ended tenancies are
owed; neither says what moved and why, which is the evidence an auditor asks for when the liability
changed. This walks the deposit ledger over a window and states each hold, deduction and refund with
the reason beside it, added up per kind.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

MOVEMENTS_SQL = (
    "SELECT m.occurred_on, m.kind, m.amount_cents, m.reason, l.code AS lease_code, "
    "pt.legal_name AS tenant, p.code AS property_code "
    "FROM deposit_movements m JOIN leases l ON l.id = m.lease_id "
    "JOIN parties pt ON pt.id = l.party_id JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE m.occurred_on >= ? AND m.occurred_on <= ? AND (? IS NULL OR p.code = ?) "
    "ORDER BY m.occurred_on, m.id"
)

HELD = "held"
DEDUCTED = "deducted"
REFUNDED = "refunded"


@dataclass(frozen=True)
class DepositMovementRow:
    """One movement of a tenant's deposit, and the reason the person who made it gave."""

    occurred_on: date
    kind: str
    lease_code: str
    tenant: str
    property_code: str
    amount_cents: Cents
    reason: str | None


@dataclass(frozen=True)
class DepositMovementTotal:
    kind: str
    movements: int
    amount_cents: Cents


@dataclass(frozen=True)
class DepositMovementProperty:
    """One property's deposit movements over the window, netted into a single number."""

    property_code: str
    movements: int
    amount_cents: Cents


class DepositMovementsService(AuditedComponent):
    """One query over the ledger, added up per kind the way the liability moves."""

    def rows(
        self, *, from_date: date, to_date: date, property_code: str | None = None
    ) -> list[DepositMovementRow]:
        return [
            DepositMovementRow(
                occurred_on=date.fromisoformat(row["occurred_on"]),
                kind=row["kind"],
                lease_code=row["lease_code"],
                tenant=row["tenant"],
                property_code=row["property_code"],
                amount_cents=int(row["amount_cents"]),
                reason=row["reason"],
            )
            for row in self._database.query(
                MOVEMENTS_SQL,
                (from_date.isoformat(), to_date.isoformat(), property_code, property_code),
            )
        ]

    def totals(self, rows: list[DepositMovementRow]) -> list[DepositMovementTotal]:
        """The window added up per kind, which is how the liability moved over it."""
        by_kind: dict[str, list[DepositMovementRow]] = {}
        for row in rows:
            by_kind.setdefault(row.kind, []).append(row)
        return [
            DepositMovementTotal(
                kind=kind,
                movements=len(items),
                amount_cents=sum(item.amount_cents for item in items),
            )
            for kind, items in sorted(by_kind.items())
        ]

    def by_property(self, rows: list[DepositMovementRow]) -> list[DepositMovementProperty]:
        """The window added up per property, which is where the deposit liability sits."""
        grouped: dict[str, list[DepositMovementRow]] = {}
        for row in rows:
            grouped.setdefault(row.property_code, []).append(row)
        return [
            DepositMovementProperty(
                property_code=property_code,
                movements=len(items),
                amount_cents=sum(item.amount_cents for item in items),
            )
            for property_code, items in sorted(grouped.items())
        ]


@dataclass(frozen=True)
class MovementMonth:
    """One month of deposit movements: how many and what they moved."""

    month: str
    movements: int
    amount_cents: Cents


def by_month(rows: list[DepositMovementRow]) -> list[MovementMonth]:
    """The movements added up by the month they happened in, earliest month first."""
    grouped: dict[str, list[DepositMovementRow]] = {}
    for row in rows:
        grouped.setdefault(row.occurred_on.strftime("%Y-%m"), []).append(row)
    return sorted(
        (
            MovementMonth(
                month=month,
                movements=len(items),
                amount_cents=sum(item.amount_cents for item in items),
            )
            for month, items in grouped.items()
        ),
        key=lambda item: item.month,
    )


@dataclass(frozen=True)
class MovementTenant:
    """One tenant's deposit ledger: how many movements and what they add up to."""

    tenant: str
    movements: int
    in_cents: Cents
    out_cents: Cents


def by_tenant(rows: list[DepositMovementRow]) -> list[MovementTenant]:
    """The deposit ledger added up per tenant, the largest movement first."""
    grouped: dict[str, list[DepositMovementRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            MovementTenant(
                tenant=tenant,
                movements=len(items),
                in_cents=sum(item.amount_cents for item in items if item.amount_cents > 0),
                out_cents=sum(-item.amount_cents for item in items if item.amount_cents < 0),
            )
            for tenant, items in grouped.items()
        ),
        key=lambda item: (-(item.in_cents + item.out_cents), item.tenant),
    )
