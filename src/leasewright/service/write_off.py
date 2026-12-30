"""Debt written off: the loss recorded without rewriting what was billed.

A tenant who will not pay leaves two different facts behind. The rent was earned, so the bill
stands. The money will not arrive, so the receivable goes. Recording that as a credit would
say the bill was wrong and would take the rent out of income, which is why a write-off is its
own row and its own report.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.models.money_docs import Invoice
from leasewright.store.billing import InvoiceStore


@dataclass(frozen=True)
class WriteOffRow:
    """One movement of a debt: the loss, or the recovery when it came back."""

    invoice_number: str
    lease_code: str
    tenant: str
    kind: str
    amount_cents: int
    reason: str
    occurred_on: date


@dataclass(frozen=True)
class PropertyWriteOff:
    """One property's bad debt: what was lost, what came back, and the net of the two."""

    property_code: str
    movements: int
    written_off_cents: int
    recovered_cents: int

    @property
    def net_cents(self) -> int:
        """The loss that stands on this property, which is what a budget is set against."""
        return self.written_off_cents - self.recovered_cents


@dataclass(frozen=True)
class WriteOffReport:
    """What was written off and what came back in a window, and the net of the two."""

    rows: tuple[WriteOffRow, ...]
    written_off_cents: int
    recovered_cents: int

    @property
    def net_cents(self) -> int:
        """The loss that stands: what was written off less what was recovered."""
        return self.written_off_cents - self.recovered_cents


@dataclass(frozen=True)
class MonthWriteOff:
    """One month's bad debt: what was lost, what came back, and how many movements."""

    period: str
    movements: int
    written_off_cents: int
    recovered_cents: int


@dataclass(frozen=True)
class ReasonWriteOff:
    """One stated reason for a write-off: how many movements gave it and what they cost."""

    reason: str
    movements: int
    written_off_cents: int
    recovered_cents: int


@dataclass(frozen=True)
class TenantWriteOff:
    """One tenant's bad debt: what was lost, what came back, and the net of the two."""

    tenant: str
    movements: int
    written_off_cents: int
    recovered_cents: int

    @property
    def net_cents(self) -> int:
        return self.written_off_cents - self.recovered_cents


class WriteOffService:
    """Write a debt off, and report what was written off in a window."""

    def __init__(self, database: Database, audit: AuditTrail) -> None:
        self._database = database
        self._audit = audit

    def write_off(
        self,
        *,
        number: str,
        amount_cents: int,
        reason: str,
        actor: str,
        occurred_at: str,
    ) -> Invoice:
        store = InvoiceStore(self._database, self._audit)
        invoice = store.by_number(number)
        return store.write_off(
            invoice.id,
            amount_cents=amount_cents,
            reason=reason,
            actor=actor,
            occurred_at=occurred_at,
        )

    def reverse(
        self,
        *,
        number: str,
        reason: str,
        actor: str,
        occurred_at: str,
    ) -> Invoice:
        store = InvoiceStore(self._database, self._audit)
        invoice = store.by_number(number)
        return store.reverse_write_off(
            invoice.id, reason=reason, actor=actor, occurred_at=occurred_at
        )

    def by_property(self, *, start: date, end: date) -> list[PropertyWriteOff]:
        """The window's bad debt per property, largest net loss first, so it is read where it is."""
        rows = self._database.query(
            "SELECT p.code AS property_code, w.amount_cents, w.occurred_at, w.reversed_on "
            "FROM write_offs w JOIN invoices i ON i.id = w.invoice_id "
            "JOIN leases l ON l.id = i.lease_id JOIN units u ON u.id = l.unit_id "
            "JOIN properties p ON p.id = u.property_id "
            "WHERE substr(w.occurred_at, 1, 10) BETWEEN ? AND ? "
            "   OR (w.reversed_on IS NOT NULL AND substr(w.reversed_on, 1, 10) BETWEEN ? AND ?) "
            "ORDER BY w.occurred_at, w.id",
            (start.isoformat(), end.isoformat(), start.isoformat(), end.isoformat()),
        )
        totals: dict[str, list[int]] = {}
        for row in rows:
            amount = int(row["amount_cents"])
            bucket = totals.setdefault(row["property_code"], [0, 0, 0])
            written_on = date.fromisoformat(str(row["occurred_at"])[:10])
            if start <= written_on <= end:
                bucket[0] += 1
                bucket[1] += amount
            reversed_on = row["reversed_on"]
            if (
                reversed_on is not None
                and start <= date.fromisoformat(str(reversed_on)[:10]) <= end
            ):
                bucket[0] += 1
                bucket[2] += amount
        return sorted(
            (
                PropertyWriteOff(
                    property_code=property_code,
                    movements=counts[0],
                    written_off_cents=counts[1],
                    recovered_cents=counts[2],
                )
                for property_code, counts in totals.items()
            ),
            key=lambda item: (-item.net_cents, item.property_code),
        )

    def report(self, *, start: date, end: date) -> WriteOffReport:
        """Both sides of a written-off debt in a window: the loss and the recovery."""
        rows = self._database.query(
            "SELECT i.number, l.code AS lease_code, pt.legal_name AS tenant, "
            "w.amount_cents, w.reason, w.occurred_at, w.reversed_on, w.reversal_reason "
            "FROM write_offs w JOIN invoices i ON i.id = w.invoice_id "
            "JOIN leases l ON l.id = i.lease_id JOIN parties pt ON pt.id = l.party_id "
            "WHERE substr(w.occurred_at, 1, 10) BETWEEN ? AND ? "
            "   OR (w.reversed_on IS NOT NULL AND substr(w.reversed_on, 1, 10) BETWEEN ? AND ?) "
            "ORDER BY w.occurred_at, w.id",
            (start.isoformat(), end.isoformat(), start.isoformat(), end.isoformat()),
        )
        movements: list[WriteOffRow] = []
        for row in rows:
            amount = int(row["amount_cents"])
            written_on = date.fromisoformat(str(row["occurred_at"])[:10])
            if start <= written_on <= end:
                movements.append(
                    WriteOffRow(
                        invoice_number=row["number"],
                        lease_code=row["lease_code"],
                        tenant=row["tenant"],
                        kind="write-off",
                        amount_cents=amount,
                        reason=row["reason"],
                        occurred_on=written_on,
                    )
                )
            reversed_on = row["reversed_on"]
            if reversed_on is not None:
                back = date.fromisoformat(str(reversed_on)[:10])
                if start <= back <= end:
                    movements.append(
                        WriteOffRow(
                            invoice_number=row["number"],
                            lease_code=row["lease_code"],
                            tenant=row["tenant"],
                            kind="reversal",
                            amount_cents=amount,
                            reason=row["reversal_reason"],
                            occurred_on=back,
                        )
                    )
        # On one day the loss comes before the recovery it explains.
        movements.sort(key=lambda item: (item.occurred_on, item.kind != "write-off"))
        return WriteOffReport(
            rows=tuple(movements),
            written_off_cents=sum(r.amount_cents for r in movements if r.kind == "write-off"),
            recovered_cents=sum(r.amount_cents for r in movements if r.kind == "reversal"),
        )

    def by_tenant(self, *, start: date, end: date) -> list[TenantWriteOff]:
        """The window's bad debt per tenant, largest net loss first, so it is read where it is."""
        rows = self._database.query(
            "SELECT pt.legal_name AS tenant, w.amount_cents, w.occurred_at, w.reversed_on "
            "FROM write_offs w JOIN invoices i ON i.id = w.invoice_id "
            "JOIN leases l ON l.id = i.lease_id JOIN parties pt ON pt.id = l.party_id "
            "WHERE substr(w.occurred_at, 1, 10) BETWEEN ? AND ? "
            "   OR (w.reversed_on IS NOT NULL AND substr(w.reversed_on, 1, 10) BETWEEN ? AND ?) "
            "ORDER BY w.occurred_at, w.id",
            (start.isoformat(), end.isoformat(), start.isoformat(), end.isoformat()),
        )
        totals: dict[str, list[int]] = {}
        for row in rows:
            amount = int(row["amount_cents"])
            bucket = totals.setdefault(row["tenant"], [0, 0, 0])
            written_on = date.fromisoformat(str(row["occurred_at"])[:10])
            if start <= written_on <= end:
                bucket[0] += 1
                bucket[1] += amount
            reversed_on = row["reversed_on"]
            if (
                reversed_on is not None
                and start <= date.fromisoformat(str(reversed_on)[:10]) <= end
            ):
                bucket[2] += amount
        found = [
            TenantWriteOff(
                tenant=tenant,
                movements=counts[0],
                written_off_cents=counts[1],
                recovered_cents=counts[2],
            )
            for tenant, counts in totals.items()
        ]
        return sorted(found, key=lambda item: (-item.net_cents, item.tenant))

    def by_reason(self, *, start: date, end: date) -> list[ReasonWriteOff]:
        """The window's bad debt per stated reason, the largest loss first."""
        rows = self._database.query(
            "SELECT w.reason, w.amount_cents, w.occurred_at, w.reversed_on "
            "FROM write_offs w "
            "WHERE substr(w.occurred_at, 1, 10) BETWEEN ? AND ? "
            "   OR (w.reversed_on IS NOT NULL AND substr(w.reversed_on, 1, 10) BETWEEN ? AND ?) "
            "ORDER BY w.occurred_at, w.id",
            (start.isoformat(), end.isoformat(), start.isoformat(), end.isoformat()),
        )
        totals: dict[str, list[int]] = {}
        for row in rows:
            amount = int(row["amount_cents"])
            reason = str(row["reason"] or "no reason given")
            bucket = totals.setdefault(reason, [0, 0, 0])
            written_on = date.fromisoformat(str(row["occurred_at"])[:10])
            if start <= written_on <= end:
                bucket[0] += 1
                bucket[1] += amount
            reversed_on = row["reversed_on"]
            if (
                reversed_on is not None
                and start <= date.fromisoformat(str(reversed_on)[:10]) <= end
            ):
                bucket[2] += amount
        found = [
            ReasonWriteOff(
                reason=reason,
                movements=counts[0],
                written_off_cents=counts[1],
                recovered_cents=counts[2],
            )
            for reason, counts in totals.items()
        ]
        return sorted(found, key=lambda item: (-item.written_off_cents, item.reason))

    def by_month(self, *, start: date, end: date) -> list[MonthWriteOff]:
        """The window's bad debt per month it was written off in, the oldest month first."""
        rows = self._database.query(
            "SELECT w.amount_cents, w.occurred_at, w.reversed_on FROM write_offs w "
            "WHERE substr(w.occurred_at, 1, 10) BETWEEN ? AND ? "
            "   OR (w.reversed_on IS NOT NULL AND substr(w.reversed_on, 1, 10) BETWEEN ? AND ?) "
            "ORDER BY w.occurred_at, w.id",
            (start.isoformat(), end.isoformat(), start.isoformat(), end.isoformat()),
        )
        totals: dict[str, list[int]] = {}
        for row in rows:
            amount = int(row["amount_cents"])
            written_on = date.fromisoformat(str(row["occurred_at"])[:10])
            if not (start <= written_on <= end):
                continue
            bucket = totals.setdefault(written_on.strftime("%Y-%m"), [0, 0, 0])
            bucket[0] += 1
            bucket[1] += amount
            reversed_on = row["reversed_on"]
            if (
                reversed_on is not None
                and start <= date.fromisoformat(str(reversed_on)[:10]) <= end
            ):
                bucket[2] += amount
        found = [
            MonthWriteOff(
                period=period,
                movements=counts[0],
                written_off_cents=counts[1],
                recovered_cents=counts[2],
            )
            for period, counts in sorted(totals.items())
        ]
        return found
