"""Every adjustment to billed money in a window: credits, write-offs and their reversals.

An invoice total is not what was billed; it is what was billed plus every credit and write-off
that touched it afterwards. The invoice list shows the total and the reason lives in a table
nobody reads, so reconciling a month against the ledger means finding those rows by hand. This
walks the adjustments and the write-offs in one window, with the reason each one gives, and adds
them up, which is the evidence an auditor asks for.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

ADJUSTMENTS_SQL = """
SELECT m.day AS at,m.number,l.code AS lease_code,pt.legal_name AS tenant,
       m.amount_cents,m.reason,
       CASE WHEN m.account='loss' OR m.kind='void' THEN m.kind ELSE 'adjustment' END AS kind
FROM through_day m JOIN leases l ON l.id=m.lease_id JOIN parties pt ON pt.id=l.party_id
JOIN units u ON u.id=l.unit_id JOIN properties p ON p.id=u.property_id
WHERE m.account IN ('bill','loss') AND m.kind!='invoice' AND m.day BETWEEN ? AND ?
AND (? IS NULL OR p.code=?) ORDER BY m.day,m.ref
"""


@dataclass(frozen=True)
class AdjustmentRow:
    """One change to billed money, with the reason the person who made it gave."""

    at: str
    kind: str
    number: str
    lease_code: str
    tenant: str
    amount_cents: Cents
    reason: str


@dataclass(frozen=True)
class AdjustmentTotal:
    kind: str
    count: int
    amount_cents: Cents


class AdjustmentRegisterService(AuditedComponent):
    """Two tables read in one window, because a credit and a write-off are the same question."""

    def rows(
        self, *, from_date: date, to_date: date, property_code: str | None = None
    ) -> list[AdjustmentRow]:
        window = (from_date.isoformat(), to_date.isoformat(), property_code, property_code)
        found = [
            AdjustmentRow(**dict(row)) for row in movements(self._database, ADJUSTMENTS_SQL, window)
        ]
        return sorted(found, key=lambda item: (item.at, item.number))

    def totals(self, rows: list[AdjustmentRow]) -> list[AdjustmentTotal]:
        """The window added up per kind, which is the line the register closes on."""
        by_kind: dict[str, list[AdjustmentRow]] = {}
        for row in rows:
            by_kind.setdefault(row.kind, []).append(row)
        return [
            AdjustmentTotal(
                kind=kind,
                count=len(items),
                amount_cents=sum(item.amount_cents for item in items),
            )
            for kind, items in sorted(by_kind.items())
        ]


@dataclass(frozen=True)
class TenantAdjustment:
    """One tenant's adjustments: how many were made and what they took off what it owes."""

    tenant: str
    adjustments: int
    amount_cents: Cents


def by_tenant(rows: list[AdjustmentRow]) -> list[TenantAdjustment]:
    """The adjustments added up per tenant, the largest amount first."""
    grouped: dict[str, list[AdjustmentRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantAdjustment(
                tenant=tenant,
                adjustments=len(items),
                amount_cents=sum(item.amount_cents for item in items),
            )
            for tenant, items in grouped.items()
        ),
        key=lambda item: (-item.amount_cents, item.tenant),
    )


@dataclass(frozen=True)
class MonthAdjustment:
    """One month's adjustments: how many were made and what they took off the billed money."""

    period: str
    adjustments: int
    amount_cents: Cents


def by_month(rows: list[AdjustmentRow]) -> list[MonthAdjustment]:
    """The adjustments added up per month, the oldest month first."""
    grouped: dict[str, list[AdjustmentRow]] = {}
    for row in rows:
        grouped.setdefault(row.at[:7], []).append(row)
    return [
        MonthAdjustment(
            period=period,
            adjustments=len(items),
            amount_cents=sum(item.amount_cents for item in items),
        )
        for period, items in sorted(grouped.items())
    ]
