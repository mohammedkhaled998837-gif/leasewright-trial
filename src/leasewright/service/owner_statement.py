"""The owner statement: one property, one period, the money that moved.

An owner asks three questions about a month: what was billed, what came in, and
what is still owed. The statement answers them from the same rows the invoices
and payments were written from, so it cannot disagree with the ledger it
summarises.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.errors import NotFound, UnusableInput
from leasewright.money import Cents
from leasewright.wiring import AuditedComponent


@dataclass(frozen=True)
class OwnerLine:
    charge_code: str
    name: str
    billed_cents: Cents


@dataclass(frozen=True)
class OwnerStatement:
    property_code: str
    period_start: date
    period_end: date
    leases_billed: int
    billed_cents: Cents
    credited_cents: Cents
    written_off_cents: Cents
    collected_cents: Cents
    arrears_cents: Cents
    deposits_held_cents: Cents
    distributed_cents: Cents
    lines: tuple[OwnerLine, ...]

    @property
    def uncollected_cents(self) -> Cents:
        """What this period billed, less the credits against it, less what was paid.

        A credit note settles a bill the same way a payment does; leaving it out told an
        owner that a fully credited month was still owed, while the arrears and aging
        reports for the same property said zero.
        """
        return (
            self.billed_cents - self.credited_cents - self.written_off_cents - self.collected_cents
        )

    @property
    def undistributed_cents(self) -> Cents:
        """The period's cash that has not been paid on to the owner.

        The fee and the reserve live on the distribution itself, so this is the collected
        cash less what the live distributions for the same period actually paid out.
        """
        return self.collected_cents - self.distributed_cents


class OwnerStatementService(AuditedComponent):
    def build(self, *, property_code: str, period_start: date, period_end: date) -> OwnerStatement:
        if period_end < period_start:
            raise UnusableInput("the statement period ends before it starts", field="period_end")
        property_id = self._database.scalar(
            "SELECT id FROM properties WHERE code = ?", (property_code,)
        )
        if property_id is None:
            raise NotFound("property", property_code)
        window = (property_code, period_start.isoformat(), period_end.isoformat())
        lines = self._lines(property_code, period_start, period_end)
        return OwnerStatement(
            property_code=property_code,
            period_start=period_start,
            period_end=period_end,
            leases_billed=self._leases_billed(*window),
            billed_cents=sum(line.billed_cents for line in lines),
            credited_cents=self._credited(property_code, period_start, period_end),
            written_off_cents=self._written_off(property_code, period_start, period_end),
            collected_cents=self._collected(*window),
            arrears_cents=self._arrears(property_code),
            deposits_held_cents=self._deposits(property_code, period_end),
            distributed_cents=self._distributed(property_code, period_start, period_end),
            lines=lines,
        )

    def _lines(self, property_code: str, start: date, end: date) -> tuple[OwnerLine, ...]:
        """Billed by charge code for the periods that start inside the window."""
        rows = self._database.query(
            "SELECT c.code, c.name, COALESCE(sum(il.amount_cents), 0) AS billed "
            "FROM invoice_lines il JOIN invoices i ON i.id = il.invoice_id "
            "JOIN charge_codes c ON c.id = il.charge_code_id "
            "JOIN leases l ON l.id = i.lease_id JOIN units u ON u.id = l.unit_id "
            "JOIN properties p ON p.id = u.property_id "
            "WHERE p.code = ? AND i.status != 'void' "
            "AND il.period_start >= ? AND il.period_start <= ? "
            "GROUP BY c.id, c.code, c.name ORDER BY c.code",
            (property_code, start.isoformat(), end.isoformat()),
        )
        return tuple(
            OwnerLine(
                charge_code=row["code"],
                name=row["name"],
                billed_cents=int(row["billed"]),
            )
            for row in rows
        )

    def _leases_billed(self, property_code: str, start: str, end: str) -> int:
        value = self._database.scalar(
            "SELECT count(DISTINCT i.lease_id) FROM invoices i "
            "JOIN leases l ON l.id = i.lease_id JOIN units u ON u.id = l.unit_id "
            "JOIN properties p ON p.id = u.property_id "
            "WHERE p.code = ? AND i.status != 'void' "
            "AND i.period_start >= ? AND i.period_start <= ?",
            (property_code, start, end),
        )
        return int(value or 0)

    def _collected(self, property_code: str, start: str, end: str) -> Cents:
        value = self._database.scalar(
            "SELECT COALESCE(sum(a.amount_cents), 0) FROM payment_applications a "
            "JOIN payments pay ON pay.id = a.payment_id "
            "JOIN leases l ON l.id = pay.lease_id JOIN units u ON u.id = l.unit_id "
            "JOIN properties p ON p.id = u.property_id "
            "WHERE p.code = ? AND a.applied_on >= ? AND a.applied_on <= ?",
            (property_code, start, end),
        )
        return int(value or 0)

    def _arrears(self, property_code: str) -> Cents:
        value = self._database.scalar(
            "SELECT COALESCE(sum(b.outstanding_cents), 0) FROM invoice_balances b "
            "JOIN leases l ON l.id = b.lease_id "
            "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
            "WHERE p.code = ? AND b.status IN ('issued', 'part_paid')",
            (property_code,),
        )
        return int(value or 0)

    def _written_off(self, property_code: str, start: date, end: date) -> Cents:
        """What was given up on this period, net of the write-offs reversed in it.

        A written-off debt is not money the owner is waiting for, so the statement cannot
        leave it in what is still uncollected while the arrears report for the same property
        says zero.
        """
        value = self._database.scalar(
            "SELECT COALESCE(sum(CASE WHEN w.reversed_on IS NULL "
            "   OR substr(w.reversed_on, 1, 10) > ? THEN w.amount_cents ELSE 0 END), 0) "
            "FROM write_offs w JOIN invoices i ON i.id = w.invoice_id "
            "JOIN leases l ON l.id = i.lease_id JOIN units u ON u.id = l.unit_id "
            "JOIN properties p ON p.id = u.property_id "
            "WHERE p.code = ? AND substr(w.occurred_at, 1, 10) BETWEEN ? AND ?",
            (end.isoformat(), property_code, start.isoformat(), end.isoformat()),
        )
        return int(value or 0)

    def _credited(self, property_code: str, start: date, end: date) -> Cents:
        """The credits raised against the invoices this period billed."""
        value = self._database.scalar(
            "SELECT COALESCE(-sum(a.amount_cents), 0) FROM invoice_adjustments a "
            "JOIN invoices i ON i.id = a.invoice_id "
            "JOIN leases l ON l.id = i.lease_id JOIN units u ON u.id = l.unit_id "
            "JOIN properties p ON p.id = u.property_id "
            "WHERE p.code = ? AND a.amount_cents < 0 AND i.status != 'void' "
            "AND i.period_start >= ? AND i.period_start <= ?",
            (property_code, start.isoformat(), end.isoformat()),
        )
        return int(value or 0)

    def _distributed(self, property_code: str, start: date, end: date) -> Cents:
        """What the live distributions inside this window paid out.

        A distribution belongs to a statement whose window covers it entirely. Asking for a
        quarter shows the three months it contains; asking for a window that only partly
        covers a month does not claim that month's distribution, because the cash and the
        payment are for different spans and pretending otherwise would overstate what left.
        """
        value = self._database.scalar(
            "SELECT COALESCE(sum(distributed_cents), 0) FROM owner_distributions "
            "WHERE property_code = ? AND period_start >= ? AND period_end <= ? "
            "AND reversed_on IS NULL",
            (property_code, start.isoformat(), end.isoformat()),
        )
        return int(value or 0)

    def _deposits(self, property_code: str, as_of: date) -> Cents:
        """The deposit liability the property carries at the end of the period.

        Movement by movement up to that day, not everything ever recorded: a January
        statement must not report a deposit taken in February.
        """
        value = self._database.scalar(
            "SELECT COALESCE(sum(CASE WHEN d.kind = 'held' THEN d.amount_cents END), 0) "
            "- COALESCE(sum(CASE WHEN d.kind IN ('deduction', 'refund') "
            "THEN d.amount_cents END), 0) FROM deposit_movements d "
            "JOIN leases l ON l.id = d.lease_id JOIN units u ON u.id = l.unit_id "
            "JOIN properties p ON p.id = u.property_id "
            "WHERE p.code = ? AND d.occurred_on <= ?",
            (property_code, as_of.isoformat()),
        )
        return int(value or 0)
