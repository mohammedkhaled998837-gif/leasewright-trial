"""CAM reconciliation: what each lease was allocated against what it was billed.

The allocation is the year's true share; the billed amount is whatever the
monthly estimates collected. The difference is the true-up a manager sends at the
end of the year — positive to bill, negative to credit — and it is computed from
one query per side so the two numbers cannot disagree about which leases exist.
"""

from __future__ import annotations

from dataclasses import dataclass

from leasewright.calendar_math import Period
from leasewright.errors import RuleViolation
from leasewright.models.enums import CamPoolStatus, ChargeKind, InvoiceStatus
from leasewright.store.cam import CamPoolStore
from leasewright.wiring import AuditedComponent


@dataclass(frozen=True)
class ReconciliationRow:
    lease_id: int
    lease_code: str
    allocated_cents: int
    billed_cents: int
    true_up_cents: int = 0

    @property
    def difference_cents(self) -> int:
        """Positive means the lease under-paid and still owes the difference."""
        return self.allocated_cents - self.billed_cents - self.true_up_cents


@dataclass(frozen=True)
class Reconciliation:
    pool_id: int
    fiscal_year: int
    total_cents: int
    rows: tuple[ReconciliationRow, ...]
    drafts: tuple[str, ...] = ()

    @property
    def billed_cents(self) -> int:
        return sum(row.billed_cents for row in self.rows)

    @property
    def true_up_cents(self) -> int:
        return sum(row.true_up_cents for row in self.rows)

    @property
    def difference_cents(self) -> int:
        return sum(row.difference_cents for row in self.rows)


class CamReconciliationService(AuditedComponent):
    def reconcile(self, pool_id: int) -> Reconciliation:
        """Compare each lease's allocation with what its invoices collected."""
        pool = CamPoolStore(self._database, self._audit).get(pool_id)
        if pool.status is CamPoolStatus.DRAFT:
            raise RuleViolation(f"pool {pool.name} has not been allocated yet", pool_id=pool.id)
        period = CamPoolStore(self._database, self._audit).fiscal_period(pool)
        billed = {
            row["lease_id"]: int(row["billed"])
            for row in self._database.query(
                "SELECT i.lease_id, COALESCE(sum(il.amount_cents), 0) AS billed "
                "FROM invoice_lines il JOIN invoices i ON i.id = il.invoice_id "
                "JOIN charge_codes c ON c.id = il.charge_code_id "
                "WHERE c.kind = ? AND i.cam_pool_id IS NULL AND i.status NOT IN (?, ?) "
                "AND i.period_start >= ? "
                "AND i.period_end <= ? AND i.lease_id IN ("
                "SELECT lease_id FROM cam_allocations WHERE pool_id = ?) "
                "GROUP BY i.lease_id",
                (
                    ChargeKind.CAM.value,
                    InvoiceStatus.DRAFT.value,
                    InvoiceStatus.VOID.value,
                    period.start.isoformat(),
                    period.end.isoformat(),
                    pool_id,
                ),
            )
        }
        allocations = CamPoolStore(self._database, self._audit).allocations(pool_id)
        codes = {
            row["lease_id"]: row["code"]
            for row in self._database.query(
                "SELECT l.id AS lease_id, l.code FROM leases l WHERE l.id IN ("
                "SELECT lease_id FROM cam_allocations WHERE pool_id = ?)",
                (pool_id,),
            )
        }
        applied = {
            row["lease_id"]: int(row["applied"])
            for row in self._database.query(
                "SELECT t.lease_id, sum(t.amount_cents) AS applied FROM cam_true_ups t "
                "JOIN invoices i ON i.id=t.invoice_id "
                "WHERE t.pool_id = ? AND i.status!='void' GROUP BY t.lease_id",
                (pool_id,),
            )
        }
        rows = tuple(
            ReconciliationRow(
                lease_id=allocation.lease_id,
                lease_code=codes.get(allocation.lease_id, str(allocation.lease_id)),
                allocated_cents=allocation.amount_cents,
                billed_cents=billed.get(allocation.lease_id, 0),
                true_up_cents=applied.get(allocation.lease_id, 0),
            )
            for allocation in allocations
        )
        return Reconciliation(
            pool_id=pool_id,
            fiscal_year=pool.fiscal_year,
            total_cents=pool.total_cents,
            rows=rows,
            drafts=self._drafts(pool_id, period),
        )

    def _drafts(self, pool_id: int, period: Period) -> tuple[str, ...]:
        """Estimates written for the year and never sent, which no tenant has been billed for."""
        rows = self._database.query(
            "SELECT DISTINCT i.number FROM invoice_lines il "
            "JOIN invoices i ON i.id = il.invoice_id "
            "JOIN charge_codes c ON c.id = il.charge_code_id "
            "WHERE c.kind = ? AND i.cam_pool_id IS NULL AND i.status = ? "
            "AND i.period_start >= ? AND i.period_end <= ? AND i.lease_id IN ("
            "SELECT lease_id FROM cam_allocations WHERE pool_id = ?) ORDER BY i.number",
            (
                ChargeKind.CAM.value,
                InvoiceStatus.DRAFT.value,
                period.start.isoformat(),
                period.end.isoformat(),
                pool_id,
            ),
        )
        return tuple(str(row["number"]) for row in rows)
