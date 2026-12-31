"""Sending the CAM true-up: the difference the reconciliation found, put on an invoice.

`cam reconcile` says what each lease under- or over-paid against its share of the pool,
and then stops. The manager still has to bill the difference or credit it, and doing
that by hand is how a tenant gets the same true-up twice or misses it entirely. This
takes the reconciliation and applies each difference to the lease's last CAM invoice for
the pool's fiscal year, or raises a separate bill if there was no estimate.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date

from leasewright.calendar_math import Period
from leasewright.domain.billing import (
    BillingLine,
    assemble_invoice,
    separate_bill_rate,
    untaxed_note,
)
from leasewright.errors import RuleViolation, UnusableInput
from leasewright.metrics import CAM_TRUE_UPS, Counters
from leasewright.models.enums import CamPoolStatus, ChargeKind
from leasewright.service.cam_reconciliation import CamReconciliationService, ReconciliationRow
from leasewright.store.billing import InvoiceStore
from leasewright.store.cam import CamPoolStore
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.leases import LeaseStore
from leasewright.wiring import AuditedComponent

TARGET_SQL = (
    "SELECT i.id AS invoice_id, i.number AS number, il.taxable "
    "FROM invoices i JOIN invoice_lines il ON il.invoice_id = i.id "
    "JOIN charge_codes c ON c.id = il.charge_code_id "
    "WHERE i.lease_id = ? AND c.kind = ? AND i.status != 'void' "
    "AND i.cam_pool_id IS NULL AND i.period_start >= ? AND i.period_end <= ? "
    "ORDER BY i.period_end DESC, i.id DESC, il.id DESC LIMIT 1"
)


HISTORY_SQL = (
    "SELECT t.id AS id, t.pool_id AS pool_id, p.name AS pool_name, p.fiscal_year AS fiscal_year, "
    "l.code AS lease_code, i.number AS invoice_number, t.amount_cents AS amount_cents, "
    "t.applied_on AS applied_on, i.status = 'void' AS voided "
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
    voided: bool = False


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
                voided=bool(row["voided"]),
            )
            for row in self._database.query(HISTORY_SQL, (pool_id, pool_id, lease_code, lease_code))
        ]

    def true_up(
        self,
        pool_id: int,
        *,
        apply: bool,
        tax_rate_bp: int | None = None,
        default_tax_rate_bp: int = 0,
        actor: str,
        occurred_at: str,
    ) -> list[TrueUpRow]:
        with self._database.transaction():
            store = CamPoolStore(self._database, self._audit)
            pool = store.get(pool_id)
            if pool.status is CamPoolStatus.CLOSED:
                raise RuleViolation(
                    f"pool {pool.name} is closed; its year is done", pool_id=pool.id
                )
            result = CamReconciliationService(self._database, self._audit).reconcile(pool_id)
            period = store.fiscal_period(pool)
            return [
                self._one_lease(
                    row,
                    pool_id=pool_id,
                    fiscal_period=period,
                    apply=apply,
                    actor=actor,
                    occurred_at=occurred_at,
                    tax_rate_bp=tax_rate_bp,
                    default_tax_rate_bp=default_tax_rate_bp,
                )
                for row in result.rows
            ]

    def _one_lease(
        self,
        row: ReconciliationRow,
        *,
        pool_id: int,
        fiscal_period: Period,
        apply: bool,
        actor: str,
        occurred_at: str,
        tax_rate_bp: int | None,
        default_tax_rate_bp: int,
    ) -> TrueUpRow:
        if row.difference_cents == 0:
            return TrueUpRow(row.lease_code, 0, None, False, "nothing to true up")
        target = self._database.query_one(
            TARGET_SQL,
            (row.lease_id, "cam", fiscal_period.start.isoformat(), fiscal_period.end.isoformat()),
        )
        today = date.fromisoformat(occurred_at[:10])
        number = str(target["number"]) if target else f"{row.lease_code}/CAM-{pool_id}-{today}"
        if not apply:
            note = "not applied" if target else "would raise a CAM invoice"
            return TrueUpRow(row.lease_code, row.difference_cents, number, False, note)

        reason = f"CAM true-up for pool {pool_id} fiscal year {fiscal_period.start.year}"
        invoices = InvoiceStore(self._database, self._audit)
        applied = "applied"
        if target:
            invoice = invoices.adjust_supply(
                int(target["invoice_id"]),
                amount_cents=row.difference_cents,
                taxable=bool(target["taxable"]),
                reason=reason,
                source="cam_true_up",
                actor=actor,
                occurred_at=occurred_at,
            )
        else:
            lease = LeaseStore(self._database, self._audit).get(row.lease_id)
            codes = ChargeCodeStore(self._database, self._audit).all()
            matches = [code for code in codes if code.kind is ChargeKind.CAM]
            if len(matches) != 1:
                raise RuleViolation("a separate true-up bill requires one CAM charge code")
            code = matches[0]
            period = Period(today, today)
            line = BillingLine(
                code.id, reason, period, row.difference_cents, code.taxable, "cam_true_up"
            )
            draft = assemble_invoice(
                lease=lease,
                period=period,
                issue_date=today,
                due_date=today,
                rent=[],
                recurring=[line],
                tax_rate_bp=separate_bill_rate(
                    lease, typed=tax_rate_bp, default=default_tax_rate_bp
                ),
            )
            applied += untaxed_note(draft)
            raised = invoices.create_from_draft(
                replace(draft, number=number, cam_pool_id=pool_id),
                actor=actor,
                occurred_at=occurred_at,
            )
            invoice = invoices.issue(raised.id, actor=actor, occurred_at=occurred_at)
        Counters(self._database, self._audit).bump(CAM_TRUE_UPS, occurred_at=occurred_at)
        self._database.insert(
            "INSERT INTO cam_true_ups (pool_id,lease_id,invoice_id,amount_cents,applied_on,"
            "created_at) VALUES (?,?,?,?,?,?)",
            (
                pool_id,
                row.lease_id,
                invoice.id,
                row.difference_cents,
                today.isoformat(),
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
                "invoice": invoice.number,
                "amount_cents": row.difference_cents,
            },
        )
        return TrueUpRow(row.lease_code, row.difference_cents, invoice.number, True, applied)
