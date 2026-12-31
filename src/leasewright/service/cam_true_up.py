"""Sending the CAM true-up: the difference the reconciliation found, put on an invoice.

`cam reconcile` says what each lease under- or over-paid against its share of the pool,
and then stops. The manager still has to bill the difference or credit it, and doing
that by hand is how a tenant gets the same true-up twice or misses it entirely. This
takes the reconciliation and applies each difference to the lease's last CAM invoice for
the pool's fiscal year, or raises a separate bill if there was no estimate. A credit larger
than the charge on that invoice goes on to the one before it.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date

from leasewright.calendar_math import Period
from leasewright.domain.billing import (
    RATE_NEEDED,
    BillingLine,
    assemble_invoice,
    separate_bill_rate,
)
from leasewright.errors import RuleViolation, UnusableInput
from leasewright.metrics import CAM_TRUE_UPS, Counters
from leasewright.models.enums import CamPoolStatus, ChargeKind
from leasewright.models.lease import Lease
from leasewright.models.money_docs import Invoice
from leasewright.models.portfolio import ChargeCode
from leasewright.service.bill_correction import BillCorrectionService
from leasewright.service.cam_reconciliation import CamReconciliationService, ReconciliationRow
from leasewright.store.billing import InvoiceStore
from leasewright.store.cam import CamPoolStore
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.leases import LeaseStore
from leasewright.wiring import AuditedComponent

TARGET_SQL = (
    "SELECT i.id AS invoice_id, i.number AS number, il.taxable, "
    "(SELECT coalesce(sum(CASE WHEN l.taxable = il.taxable THEN l.amount_cents END), 0) "
    " FROM invoice_lines l WHERE l.invoice_id = i.id) "
    "+ (SELECT coalesce(sum(CASE WHEN il.taxable THEN a.taxable_cents "
    "   ELSE a.amount_cents - a.tax_cents - a.taxable_cents END), 0) "
    " FROM invoice_adjustments a WHERE a.invoice_id = i.id) AS room "
    "FROM invoices i JOIN invoice_lines il ON il.invoice_id = i.id "
    "AND il.id = (SELECT max(l.id) FROM invoice_lines l JOIN charge_codes c "
    "ON c.id = l.charge_code_id WHERE l.invoice_id = i.id AND c.kind = ?) "
    "WHERE i.lease_id = ? AND i.status NOT IN ('draft', 'void') "
    "AND i.cam_pool_id IS NULL AND i.period_start >= ? AND i.period_end <= ? "
    "ORDER BY i.period_end DESC, i.id DESC"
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


@dataclass(frozen=True)
class _Part:
    """The part of a difference that one standing bill takes."""

    invoice_id: int
    number: str
    taxable: bool
    amount_cents: int


@dataclass(frozen=True)
class _Plan:
    """One lease's difference: the bills it corrects, or a bill of its own when there are none."""

    row: ReconciliationRow
    parts: tuple[_Part, ...]
    lease: Lease
    tax_rate_bp: int | None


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
            code = self._cam_code()
            leases = LeaseStore(self._database, self._audit)
            plans = []
            for row in result.rows:
                lease = leases.get(row.lease_id)
                rate = separate_bill_rate(lease, typed=tax_rate_bp, default=default_tax_rate_bp)
                plans.append(_Plan(row, self._parts(row, period), lease, rate))
            unknown = [plan.row.lease_code for plan in plans if self._needs_rate(plan, code)]
            if apply and unknown:
                raise RuleViolation(f"{', '.join(unknown)}: {RATE_NEEDED}", pool_id=pool.id)
            if apply and result.drafts:
                raise RuleViolation(
                    f"still a draft, so not counted in the year: {', '.join(result.drafts)}; "
                    "issue or void it first",
                    pool_id=pool.id,
                )
            if not apply:
                return [self._preview(plan, pool_id, code, occurred_at) for plan in plans]
            return [
                self._apply(
                    plan,
                    pool_id=pool_id,
                    year=period.start.year,
                    code=code,
                    actor=actor,
                    occurred_at=occurred_at,
                )
                for plan in plans
            ]

    def _cam_code(self) -> ChargeCode | None:
        """The code a separate bill uses, when there is exactly one to choose from."""
        codes = ChargeCodeStore(self._database, self._audit).all()
        matches = [code for code in codes if code.kind is ChargeKind.CAM]
        return matches[0] if len(matches) == 1 else None

    def _needs_rate(self, plan: _Plan, code: ChargeCode | None) -> bool:
        separate = bool(plan.row.difference_cents) and not plan.parts
        return separate and plan.tax_rate_bp is None and code is not None and code.taxable

    def _parts(self, row: ReconciliationRow, year: Period) -> tuple[_Part, ...]:
        """The bills a difference goes on: the last one, and earlier ones for a large credit."""
        left = row.difference_cents
        bills = self._database.query(
            TARGET_SQL,
            (ChargeKind.CAM.value, row.lease_id, year.start.isoformat(), year.end.isoformat()),
        )
        parts: list[_Part] = []
        for bill in bills:
            amount = left if left > 0 else max(left, -max(int(bill["room"]), 0))
            if amount:
                parts.append(
                    _Part(
                        int(bill["invoice_id"]), str(bill["number"]), bool(bill["taxable"]), amount
                    )
                )
                left -= amount
            if not left:
                break
        if parts and left:
            raise RuleViolation(
                f"{row.lease_code} is owed {-left} cents more than its CAM bills of the year still "
                "carry, because they were already credited",
                lease_code=row.lease_code,
            )
        return tuple(parts)

    def _separate_number(self, plan: _Plan, pool_id: int, occurred_at: str) -> str:
        return f"{plan.row.lease_code}/CAM-{pool_id}-{occurred_at[:10]}"

    def _preview(
        self, plan: _Plan, pool_id: int, code: ChargeCode | None, occurred_at: str
    ) -> TrueUpRow:
        row = plan.row
        if not row.difference_cents:
            return TrueUpRow(row.lease_code, 0, None, False, "nothing to true up")
        if plan.parts:
            numbers = ", ".join(part.number for part in plan.parts)
            return TrueUpRow(row.lease_code, row.difference_cents, numbers, False, "not applied")
        note = "would raise a CAM invoice"
        if self._needs_rate(plan, code):
            note += f"; {RATE_NEEDED}"
        number = self._separate_number(plan, pool_id, occurred_at)
        return TrueUpRow(row.lease_code, row.difference_cents, number, False, note)

    def _apply(
        self,
        plan: _Plan,
        *,
        pool_id: int,
        year: int,
        code: ChargeCode | None,
        actor: str,
        occurred_at: str,
    ) -> TrueUpRow:
        row = plan.row
        if not row.difference_cents:
            return TrueUpRow(row.lease_code, 0, None, False, "nothing to true up")
        reason = f"CAM true-up for pool {pool_id} fiscal year {year}"
        numbers: list[str] = []
        for part in plan.parts:
            invoice = BillCorrectionService(self._database, self._audit).correct(
                part.invoice_id,
                amount_cents=part.amount_cents,
                taxable=part.taxable,
                reason=reason,
                source="cam_true_up",
                actor=actor,
                occurred_at=occurred_at,
            )
            numbers.append(invoice.number)
            self._record(row, pool_id, invoice, part.amount_cents, actor, occurred_at)
        if not plan.parts:
            invoice = self._separate_bill(plan, pool_id, code, reason, actor, occurred_at)
            numbers.append(invoice.number)
            self._record(row, pool_id, invoice, row.difference_cents, actor, occurred_at)
        Counters(self._database, self._audit).bump(CAM_TRUE_UPS, occurred_at=occurred_at)
        return TrueUpRow(row.lease_code, row.difference_cents, ", ".join(numbers), True, "applied")

    def _separate_bill(
        self,
        plan: _Plan,
        pool_id: int,
        code: ChargeCode | None,
        reason: str,
        actor: str,
        occurred_at: str,
    ) -> Invoice:
        if code is None:
            raise RuleViolation("a separate true-up bill requires one CAM charge code")
        today = date.fromisoformat(occurred_at[:10])
        period = Period(today, today)
        line = BillingLine(
            code.id, reason, period, plan.row.difference_cents, code.taxable, "cam_true_up"
        )
        draft = assemble_invoice(
            lease=plan.lease,
            period=period,
            issue_date=today,
            due_date=today,
            rent=[],
            recurring=[line],
            tax_rate_bp=plan.tax_rate_bp or 0,
        )
        invoices = InvoiceStore(self._database, self._audit)
        number = self._separate_number(plan, pool_id, occurred_at)
        raised = invoices.create_from_draft(
            replace(draft, number=number, cam_pool_id=pool_id), actor=actor, occurred_at=occurred_at
        )
        return invoices.issue(raised.id, actor=actor, occurred_at=occurred_at)

    def _record(
        self,
        row: ReconciliationRow,
        pool_id: int,
        invoice: Invoice,
        amount_cents: int,
        actor: str,
        occurred_at: str,
    ) -> None:
        self._database.insert(
            "INSERT INTO cam_true_ups (pool_id,lease_id,invoice_id,amount_cents,applied_on,"
            "created_at) VALUES (?,?,?,?,?,?)",
            (pool_id, row.lease_id, invoice.id, amount_cents, occurred_at[:10], occurred_at),
        )
        self._audit.record(
            actor=actor,
            action="cam.true_up",
            entity="lease",
            entity_id=row.lease_id,
            occurred_at=occurred_at,
            details={"pool_id": pool_id, "invoice": invoice.number, "amount_cents": amount_cents},
        )
