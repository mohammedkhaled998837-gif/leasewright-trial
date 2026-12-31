"""Cash received in a window, and how much of it is still unapplied.

The tenant statement shows one lease; this shows the bank. A payment that came in
but has not been applied to an invoice is money the portfolio holds and has not
allocated, so the unapplied column is the point of the report rather than an extra.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from leasewright.errors import UnusableInput
from leasewright.models.enums import PaymentMethod
from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent


@dataclass(frozen=True)
class CashReceiptRow:
    payment_id: int
    received_on: date
    lease_code: str
    tenant: str
    method: str
    reference: str | None
    amount_cents: Cents
    unapplied_cents: Cents


MONTHS_IN_YEAR = 12


class CashReceiptsService(AuditedComponent):
    """One query, one row per payment, oldest first."""

    def receipts(
        self,
        *,
        period_start: date,
        period_end: date,
        method: str | None = None,
        property_code: str | None = None,
    ) -> list[CashReceiptRow]:
        """Payments received between the two dates, both ends included."""
        if period_end < period_start:
            raise UnusableInput("the window ends before it starts", field="period_end")
        wanted = None if method is None else PaymentMethod.coerce(method, field="method").value
        rows = movements(
            self._database,
            "SELECT pay.id, m.day AS received_on, pay.method, pay.reference, m.amount_cents, "
            "CASE WHEN m.kind='payment' THEN c.unapplied_cents ELSE 0 END AS unapplied_cents, "
            "l.code AS lease_code, pt.legal_name AS tenant "
            "FROM through_day m JOIN payments pay ON pay.id=m.payment_id "
            "JOIN cash c ON c.payment_id=pay.id "
            "JOIN leases l ON l.id = pay.lease_id "
            "JOIN parties pt ON pt.id = l.party_id "
            "JOIN units u ON u.id = l.unit_id JOIN properties pr ON pr.id = u.property_id "
            "WHERE m.kind IN ('payment','reversal') AND m.day BETWEEN ? AND ? "
            "AND (? IS NULL OR pay.method = ?) AND (? IS NULL OR pr.code = ?) "
            "ORDER BY m.day, pay.id",
            (
                period_start.isoformat(),
                period_end.isoformat(),
                wanted,
                wanted,
                property_code,
                property_code,
            ),
            through=period_end,
        )
        return [
            CashReceiptRow(
                payment_id=int(row["id"]),
                received_on=date.fromisoformat(row["received_on"]),
                lease_code=row["lease_code"],
                tenant=row["tenant"],
                method=row["method"],
                reference=row["reference"],
                amount_cents=int(row["amount_cents"]),
                unapplied_cents=int(row["unapplied_cents"]),
            )
            for row in rows
        ]

    def payment_properties(
        self, *, period_start: date, period_end: date, method: str | None = None
    ) -> dict[int, str]:
        """Which property each payment in the window came from, keyed by payment id.

        The receipt row carries the lease, not the property, and a report that shows the money per
        property needs the second join the receipt list does not do.
        """
        wanted = None if method is None else PaymentMethod.coerce(method, field="method").value
        rows = movements(
            self._database,
            "SELECT pay.id, pr.code AS property_code "
            "FROM through_day m JOIN payments pay ON pay.id=m.payment_id "
            "JOIN cash c ON c.payment_id=pay.id "
            "JOIN leases l ON l.id = pay.lease_id "
            "JOIN units u ON u.id = l.unit_id JOIN properties pr ON pr.id = u.property_id "
            "WHERE m.kind IN ('payment','reversal') AND m.day BETWEEN ? AND ? "
            "AND (? IS NULL OR pay.method = ?) ",
            (period_start.isoformat(), period_end.isoformat(), wanted, wanted),
        )
        return {int(row["id"]): row["property_code"] for row in rows}

    def refunds(
        self,
        *,
        period_start: date,
        period_end: date,
        method: str | None = None,
        property_code: str | None = None,
    ) -> list[dict[str, Any]]:
        """Money sent back to tenants in the window, which came in and did not stay."""
        if period_end < period_start:
            raise UnusableInput("the window ends before it starts", field="period_end")
        rows = movements(
            self._database,
            "SELECT r.id, r.payment_id, r.amount_cents, r.reason, r.occurred_at, "
            "l.code AS lease_code, pt.legal_name AS tenant "
            "FROM through_day m JOIN payment_refunds r ON m.ref=r.id "
            "JOIN payments pay ON pay.id=r.payment_id JOIN leases l ON l.id=pay.lease_id "
            "JOIN parties pt ON pt.id=l.party_id JOIN units u ON u.id=l.unit_id "
            "JOIN properties p ON p.id=u.property_id "
            "WHERE m.kind='refund' AND m.day BETWEEN ? AND ? "
            "AND (? IS NULL OR p.code=?) AND (? IS NULL OR pay.method=?) "
            "ORDER BY r.occurred_at,r.id",
            (
                period_start.isoformat(),
                period_end.isoformat(),
                property_code,
                property_code,
                method,
                method,
            ),
        )
        return [
            {
                "refund_id": int(row["id"]),
                "payment_id": int(row["payment_id"]),
                "refunded_on": str(row["occurred_at"])[:10],
                "lease_code": row["lease_code"],
                "tenant": row["tenant"],
                "amount_cents": int(row["amount_cents"]),
                "reason": row["reason"],
            }
            for row in rows
        ]


def totals_by_method(rows: list[CashReceiptRow]) -> list[tuple[str, Cents, Cents]]:
    """Cash received and still unapplied per method, so the totals tie to the rows."""
    sums: dict[str, tuple[int, int]] = {}
    for row in rows:
        received, unapplied = sums.get(row.method, (0, 0))
        sums[row.method] = (received + row.amount_cents, unapplied + row.unapplied_cents)
    return [(method, received, unapplied) for method, (received, unapplied) in sorted(sums.items())]


@dataclass(frozen=True)
class PropertyReceipts:
    """One property's cash: what arrived, how much is still unapplied, how many payments."""

    property_code: str
    payments: int
    received_cents: Cents
    unapplied_cents: Cents

    @property
    def applied_bp(self) -> int:
        """How much of the cash has been put against an invoice, which is the reconciliation gap."""
        if self.received_cents <= 0:
            return 0
        return (self.received_cents - self.unapplied_cents) * 10_000 // self.received_cents


def by_property(rows: list[CashReceiptRow], codes: dict[int, str]) -> list[PropertyReceipts]:
    """The cash per property, most received first, so the bank reconciles a property at a time."""
    grouped: dict[str, list[CashReceiptRow]] = {}
    for row in rows:
        grouped.setdefault(codes.get(row.payment_id, ""), []).append(row)
    return sorted(
        (
            PropertyReceipts(
                property_code=property_code,
                payments=len(lines),
                received_cents=sum(line.amount_cents for line in lines),
                unapplied_cents=sum(line.unapplied_cents for line in lines),
            )
            for property_code, lines in grouped.items()
            if property_code
        ),
        key=lambda item: (-item.received_cents, item.property_code),
    )


@dataclass(frozen=True)
class MethodReceipts:
    """One payment method in the window: how many payments and what they carried."""

    method: str
    payments: int
    received_cents: Cents
    unapplied_cents: Cents


def by_method(rows: list[CashReceiptRow]) -> list[MethodReceipts]:
    """The window per payment method, most received first, which is how the bank is reconciled."""
    grouped: dict[str, list[CashReceiptRow]] = {}
    for row in rows:
        grouped.setdefault(row.method, []).append(row)
    return sorted(
        (
            MethodReceipts(
                method=method,
                payments=len(lines),
                received_cents=sum(line.amount_cents for line in lines),
                unapplied_cents=sum(line.unapplied_cents for line in lines),
            )
            for method, lines in grouped.items()
        ),
        key=lambda item: (-item.received_cents, item.method),
    )


@dataclass(frozen=True)
class PeriodReceipts:
    """One calendar period: the cash that arrived in it and how much of it is unapplied."""

    period: str
    payments: int
    received_cents: Cents
    unapplied_cents: Cents

    @property
    def applied_bp(self) -> int:
        """How much of the period's cash has been put against an invoice."""
        if self.received_cents <= 0:
            return 0
        return (self.received_cents - self.unapplied_cents) * 10_000 // self.received_cents


def period_of(day: date, months_per_period: int) -> str:
    """The quarter or year a day falls in, written the way a filing names it."""
    if months_per_period == MONTHS_IN_YEAR:
        return str(day.year)
    quarter = (day.month - 1) // months_per_period + 1
    return f"{day.year}-Q{quarter}"


def by_period(rows: list[CashReceiptRow], *, months_per_period: int) -> list[PeriodReceipts]:
    """The window per quarter or year, earliest first, so a period is reconciled at a glance."""
    grouped: dict[str, list[CashReceiptRow]] = {}
    for row in rows:
        grouped.setdefault(period_of(row.received_on, months_per_period), []).append(row)
    return sorted(
        (
            PeriodReceipts(
                period=period,
                payments=len(lines),
                received_cents=sum(line.amount_cents for line in lines),
                unapplied_cents=sum(line.unapplied_cents for line in lines),
            )
            for period, lines in grouped.items()
        ),
        key=lambda item: item.period,
    )
