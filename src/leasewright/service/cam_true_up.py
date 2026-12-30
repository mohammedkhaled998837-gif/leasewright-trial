"""Sending the CAM true-up: the difference the reconciliation found, put on an invoice.

`cam reconcile` says what each lease under- or over-paid against its share of the pool,
and then stops. The manager still has to bill the difference or credit it, and doing
that by hand is how a tenant gets the same true-up twice or misses it entirely. This
takes the reconciliation and applies each difference to the lease's last CAM invoice for
the pool's fiscal year, with the reason on the adjustment and on the audit trail.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from leasewright.errors import LeasewrightError, RuleViolation, UnusableInput
from leasewright.metrics import CAM_TRUE_UPS, Counters
from leasewright.models.enums import CamPoolStatus
from leasewright.service.cam_reconciliation import CamReconciliationService, ReconciliationRow
from leasewright.store.billing import InvoiceStore
from leasewright.store.cam import CamPoolStore
from leasewright.wiring import AuditedComponent

TARGET_SQL = (
    "SELECT i.id AS invoice_id, i.number AS number "
    "FROM invoices i JOIN invoice_lines il ON il.invoice_id = i.id "
    "JOIN charge_codes c ON c.id = il.charge_code_id "
    "WHERE i.lease_id = ? AND c.kind = ? AND i.status != 'void' "
    "AND i.period_start >= ? AND i.period_end <= ? "
    "GROUP BY i.id ORDER BY i.period_end DESC, i.id DESC LIMIT 1"
)


HISTORY_SQL = (
    "SELECT t.id AS id, t.pool_id AS pool_id, p.name AS pool_name, p.fiscal_year AS fiscal_year, "
    "l.code AS lease_code, i.number AS invoice_number, t.amount_cents AS amount_cents, "
    "t.applied_on AS applied_on "
    "FROM cam_true_ups t "
    "JOIN cam_pools p ON p.id = t.pool_id "
    "JOIN leases l ON l.id = t.lease_id "
    "JOIN invoices i ON i.id = t.invoice_id "
    "WHERE (? IS NULL OR t.pool_id = ?) AND (? IS NULL OR l.code = ?) "
    "ORDER BY t.applied_on DESC, t.id DESC"
)


@dataclass(frozen=True)
class TrueUpRecord:
    pool_id: int
    pool_name: str
    fiscal_year: int
    lease_code: str
    invoice_number: str
    amount_cents: int
    applied_on: str


@dataclass(frozen=True)
class TrueUpRow:
    lease_code: str
    difference_cents: int
    invoice_number: str | None
    applied: bool
    note: str


class CamTrueUpService(AuditedComponent):
    """Applies a pool's reconciliation to the invoices the estimates were billed on."""

    def history(
        self, *, pool_id: int | None = None, lease_code: str | None = None
    ) -> list[TrueUpRecord]:
        """Every true-up already applied, newest first, by pool or by lease."""
        if pool_id is None and lease_code is None:
            raise UnusableInput(
                "name a pool or a lease; the history of everything is not a question",
                field="pool_id",
            )
        return [
            TrueUpRecord(
                pool_id=row["pool_id"],
                pool_name=row["pool_name"],
                fiscal_year=row["fiscal_year"],
                lease_code=row["lease_code"],
                invoice_number=row["invoice_number"],
                amount_cents=row["amount_cents"],
                applied_on=str(row["applied_on"]),
            )
            for row in self._database.query(HISTORY_SQL, (pool_id, pool_id, lease_code, lease_code))
        ]

    def true_up(
        self,
        pool_id: int,
        *,
        apply: bool,
        actor: str,
        occurred_at: str,
    ) -> list[TrueUpRow]:
        pool = CamPoolStore(self._database, self._audit).get(pool_id)
        if pool.status is CamPoolStatus.CLOSED:
            raise RuleViolation(f"pool {pool.name} is closed; its year is done", pool_id=pool.id)
        reconciliation = CamReconciliationService(self._database, self._audit).reconcile(pool_id)
        year_start = f"{reconciliation.fiscal_year}-01-01"
        year_end = f"{reconciliation.fiscal_year}-12-31"
        rows = [
            self._one_lease(
                row,
                pool_id=pool_id,
                fiscal_year=reconciliation.fiscal_year,
                year_start=year_start,
                year_end=year_end,
                apply=apply,
                actor=actor,
                occurred_at=occurred_at,
            )
            for row in reconciliation.rows
        ]
        return rows

    def _one_lease(
        self,
        row: ReconciliationRow,
        *,
        pool_id: int,
        fiscal_year: int,
        year_start: str,
        year_end: str,
        apply: bool,
        actor: str,
        occurred_at: str,
    ) -> TrueUpRow:
        """What happens to one lease's difference: nothing, nothing to adjust, or the adjustment."""
        if row.difference_cents == 0:
            return TrueUpRow(row.lease_code, 0, None, False, "nothing to true up")
        target = self._database.query_one(TARGET_SQL, (row.lease_id, "cam", year_start, year_end))
        if target is None:
            return TrueUpRow(
                row.lease_code, row.difference_cents, None, False, "no CAM invoice to adjust"
            )
        number = str(target["number"])
        if not apply:
            return TrueUpRow(row.lease_code, row.difference_cents, number, False, "not applied")
        return self._adjust(
            row,
            target=target,
            number=number,
            pool_id=pool_id,
            fiscal_year=fiscal_year,
            actor=actor,
            occurred_at=occurred_at,
        )

    def _adjust(
        self,
        row: ReconciliationRow,
        *,
        target: sqlite3.Row,
        number: str,
        pool_id: int,
        fiscal_year: int,
        actor: str,
        occurred_at: str,
    ) -> TrueUpRow:
        """Adjust the CAM invoice, record the true-up, and report the refusal if it is one."""
        try:
            Counters(self._database, self._audit).bump(CAM_TRUE_UPS, occurred_at=occurred_at)
            InvoiceStore(self._database, self._audit).adjust(
                int(target["invoice_id"]),
                amount_cents=row.difference_cents,
                reason=f"CAM true-up for pool {pool_id} fiscal year {fiscal_year}",
                actor=actor,
                occurred_at=occurred_at,
            )
        except LeasewrightError as error:
            return TrueUpRow(row.lease_code, row.difference_cents, number, False, error.message)
        with self._database.transaction():
            self._database.insert(
                "INSERT INTO cam_true_ups (pool_id, lease_id, invoice_id, amount_cents, "
                "applied_on, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    pool_id,
                    row.lease_id,
                    int(target["invoice_id"]),
                    row.difference_cents,
                    occurred_at[:10],
                    occurred_at,
                ),
            )
            self._audit.record(
                actor=actor,
                action="cam.true_up",
                entity="lease",
                entity_id=row.lease_id,
                occurred_at=occurred_at,
                details={
                    "pool_id": pool_id,
                    "invoice": number,
                    "amount_cents": row.difference_cents,
                },
            )
        return TrueUpRow(row.lease_code, row.difference_cents, number, True, "applied")
