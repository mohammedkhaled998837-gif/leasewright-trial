"""Where a property stands for a period: one answer, built from the statement.

A manager asks one question at month end - what came in, what went out, what is still owed,
what is being held - and the tool answered it in four reports that had to be read together.
This is that answer, and it is derived from the owner statement rather than recomputed, so
the summary cannot drift from the report it summarises.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.calendar_math import Period
from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.service.owner_statement import OwnerStatementService
from leasewright.wiring import AuditedComponent


@dataclass(frozen=True)
class CashPosition:
    property_code: str
    period_start: date
    period_end: date
    billed_cents: Cents
    credited_cents: Cents
    written_off_cents: Cents
    refunded_cents: Cents
    collected_cents: Cents
    uncollected_cents: Cents
    distributed_cents: Cents
    undistributed_cents: Cents
    deposits_held_cents: Cents
    arrears_cents: Cents
    tax_cents: Cents = 0

    @property
    def net_billed_cents(self) -> Cents:
        """What the period billed after the credits against it."""
        return self.billed_cents - self.credited_cents

    @property
    def owner_share_cents(self) -> Cents:
        """What has left for the owner, which is what the distributions paid out."""
        return self.distributed_cents


class CashPositionService(AuditedComponent):
    def _refunded(self, property_code: str, period: Period) -> Cents:
        """Money sent back to tenants of this property in the period.

        A refund is cash out. It is not part of the statement's billed-collected arithmetic,
        because it returns a surplus that was never applied to a bill, but a cash position that
        leaves it out says the property still holds money it has already returned.
        """
        rows = movements(
            self._database,
            "SELECT -sum(m.amount_cents) FROM movements m "
            "JOIN leases l ON l.id=m.lease_id JOIN units u ON u.id=l.unit_id "
            "JOIN properties p ON p.id=u.property_id WHERE p.code=? AND m.kind='refund' "
            "AND m.day BETWEEN ? AND ?",
            (property_code, period.start.isoformat(), period.end.isoformat()),
        )
        return int(rows[0][0] or 0)

    def build(self, *, property_code: str, period: Period) -> CashPosition:
        statement = OwnerStatementService(self._database, self._audit).build(
            property_code=property_code,
            period_start=period.start,
            period_end=period.end,
        )
        return CashPosition(
            property_code=statement.property_code,
            period_start=statement.period_start,
            period_end=statement.period_end,
            billed_cents=statement.billed_cents,
            credited_cents=statement.credited_cents,
            written_off_cents=statement.written_off_cents,
            refunded_cents=self._refunded(property_code, period),
            collected_cents=statement.collected_cents,
            uncollected_cents=statement.uncollected_cents,
            distributed_cents=statement.distributed_cents,
            undistributed_cents=statement.undistributed_cents,
            deposits_held_cents=statement.deposits_held_cents,
            arrears_cents=statement.arrears_cents,
            tax_cents=statement.tax_cents,
        )
