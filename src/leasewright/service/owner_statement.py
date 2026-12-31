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
from leasewright.service.movements import movements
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
    tax_cents: Cents = 0

    @property
    def uncollected_cents(self) -> Cents:
        """What this period billed, less the credits against it, less what was paid.

        A credit note settles a bill the same way a payment does; leaving it out told an
        owner that a fully credited month was still owed, while the arrears and aging
        reports for the same property said zero.
        """
        return (
            self.billed_cents
            + self.tax_cents
            - self.credited_cents
            - self.written_off_cents
            - self.collected_cents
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
        totals = movements(
            self._database,
            """
            SELECT count(DISTINCT CASE WHEN kind='invoice' THEN lease_id END) AS leases,
            sum(CASE WHEN account='bill' AND kind='credit note'
                THEN tax_cents-amount_cents ELSE 0 END) AS credits,
            sum(CASE WHEN account='bill' THEN tax_cents ELSE 0 END) AS tax,
            sum(CASE WHEN account='loss' THEN amount_cents ELSE 0 END) AS losses,
            sum(CASE WHEN account='application' THEN amount_cents ELSE 0 END) AS collected
            FROM movements m JOIN leases l ON l.id=m.lease_id JOIN units u ON u.id=l.unit_id
            JOIN properties p ON p.id=u.property_id WHERE p.code=? AND posting_day BETWEEN ? AND ?
            """,
            window,
        )[0]
        lines = self._lines(property_code, period_start, period_end)
        return OwnerStatement(
            property_code=property_code,
            period_start=period_start,
            period_end=period_end,
            leases_billed=int(totals["leases"]),
            billed_cents=sum(line.billed_cents for line in lines),
            credited_cents=int(totals["credits"] or 0),
            written_off_cents=int(totals["losses"] or 0),
            collected_cents=int(totals["collected"] or 0),
            arrears_cents=self._arrears(property_code, period_end),
            deposits_held_cents=self._deposits(property_code, period_end),
            distributed_cents=self._distributed(property_code, period_start, period_end),
            lines=lines,
            tax_cents=int(totals["tax"] or 0),
        )

    def _lines(self, property_code: str, start: date, end: date) -> tuple[OwnerLine, ...]:
        """Billed by charge code for the periods that start inside the window."""
        rows = movements(
            self._database,
            "SELECT c.code, c.name, COALESCE(sum(il.amount_cents), 0) AS billed "
            "FROM posting_lines il JOIN invoices i ON i.id = il.invoice_id "
            "JOIN codes c ON c.id IS il.charge_code_id "
            "JOIN leases l ON l.id = i.lease_id JOIN units u ON u.id = l.unit_id "
            "JOIN properties p ON p.id = u.property_id "
            "WHERE p.code = ? AND il.kind!='credit note' "
            "AND il.line_day BETWEEN ? AND ? "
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

    def _arrears(self, property_code: str, end: date) -> Cents:
        rows = movements(
            self._database,
            "SELECT sum(b.outstanding_cents) FROM balances b "
            "JOIN leases l ON l.id=b.lease_id JOIN units u ON u.id=l.unit_id "
            "JOIN properties p ON p.id=u.property_id "
            "WHERE p.code=? AND b.status IN ('issued','part_paid')",
            (property_code,),
            through=end,
        )
        return int(rows[0][0] or 0)

    def _distributed(self, property_code: str, start: date, end: date) -> Cents:
        """Keep the full covered period and recognise later transfers on their own days."""
        value = self._database.scalar(
            """
            SELECT sum(amount) FROM (
                SELECT distributed_cents AS amount,
                       CASE WHEN substr(created_at,1,10)>period_end
                            THEN substr(created_at,1,10) ELSE period_start END AS first_day,
                       max(substr(created_at,1,10),period_end) AS last_day
                FROM owner_distributions WHERE property_code=?
                UNION ALL
                SELECT -distributed_cents,substr(reversed_on,1,10),substr(reversed_on,1,10)
                FROM owner_distributions WHERE property_code=?
            ) WHERE first_day>=? AND last_day<=?
            """,
            (property_code, property_code, start.isoformat(), end.isoformat()),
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
