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
from leasewright.wiring import AuditedComponent

ADJUSTMENTS_SQL = (
    "SELECT a.created_at AS at, i.number AS number, l.code AS lease_code, "
    "pt.legal_name AS tenant, a.amount_cents, a.reason, 'adjustment' AS kind "
    "FROM invoice_adjustments a JOIN invoices i ON i.id = a.invoice_id "
    "JOIN leases l ON l.id = i.lease_id JOIN parties pt ON pt.id = l.party_id "
    "WHERE a.created_at >= ? AND a.created_at <= ? "
    "AND (? IS NULL OR l.id IN (SELECT l2.id FROM leases l2 JOIN units u ON u.id = l2.unit_id "
    "JOIN properties p ON p.id = u.property_id WHERE p.code = ?)) "
    "ORDER BY a.created_at, a.id"
)

WRITE_OFFS_SQL = (
    "SELECT w.occurred_at AS at, i.number AS number, l.code AS lease_code, "
    "pt.legal_name AS tenant, w.amount_cents, w.reason, 'write-off' AS kind "
    "FROM write_offs w JOIN invoices i ON i.id = w.invoice_id "
    "JOIN leases l ON l.id = i.lease_id JOIN parties pt ON pt.id = l.party_id "
    "WHERE w.occurred_at >= ? AND w.occurred_at <= ? "
    "AND (? IS NULL OR l.id IN (SELECT l2.id FROM leases l2 JOIN units u ON u.id = l2.unit_id "
    "JOIN properties p ON p.id = u.property_id WHERE p.code = ?)) "
    "ORDER BY w.occurred_at, w.id"
)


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
        start = f"{from_date.isoformat()}T00:00:00"
        end = f"{to_date.isoformat()}T23:59:59"
        window = (start, end, property_code, property_code)
        found: list[AdjustmentRow] = []
        for sql in (ADJUSTMENTS_SQL, WRITE_OFFS_SQL):
            for row in self._database.query(sql, window):
                found.append(
                    AdjustmentRow(
                        at=row["at"],
                        kind=row["kind"],
                        number=row["number"],
                        lease_code=row["lease_code"],
                        tenant=row["tenant"],
                        amount_cents=int(row["amount_cents"]),
                        reason=row["reason"],
                    )
                )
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
