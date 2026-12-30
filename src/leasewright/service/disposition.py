"""Deposit disposition: the final accounting when a lease ends.

Three numbers meet here and none of them is allowed to be adjusted to make the
others look better: what the tenant still owes on invoices, what was deducted
from the deposit, and what the deposit holds. The refund is the deposit balance
less the arrears, and it may come out negative — that is a tenant who owes money
after the deposit is used up, and the report says so instead of hiding it behind
a zero.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.domain.deposits import DEDUCTION, REFUND, Ledger
from leasewright.domain.guarantees import GuaranteeCoverage, coverage_for
from leasewright.errors import RuleViolation
from leasewright.models.enums import InvoiceStatus, LeaseStatus
from leasewright.models.lease import Lease
from leasewright.store.deposits import DepositStore
from leasewright.store.guarantees import GuarantorStore
from leasewright.store.leases import LeaseStore
from leasewright.store.payments import PaymentStore
from leasewright.wiring import AuditedComponent


@dataclass(frozen=True)
class ArrearsLine:
    number: str
    due_date: date
    outstanding_cents: int


@dataclass(frozen=True)
class Disposition:
    lease_code: str
    tenant: str
    terminated_on: date
    arrears: tuple[ArrearsLine, ...]
    arrears_cents: int
    deposit_held_cents: int
    deposit_deducted_cents: int
    deposit_balance_cents: int
    refund_due_cents: int
    guarantees: tuple[GuaranteeCoverage, ...] = ()

    @property
    def guaranteed_cents(self) -> int:
        """How much of what the tenant owes a guarantor stands behind."""
        return min(
            sum(coverage.covered_cents for coverage in self.guarantees),
            self.tenant_owes_cents,
        )

    @property
    def tenant_owes_cents(self) -> int:
        """What the tenant still owes once the deposit is applied."""
        return max(-self.refund_due_cents, 0)


class DispositionService(AuditedComponent):
    def _ended_lease(self, lease_code: str) -> tuple[Lease, date]:
        """The lease and the day it ended, once it is settled that it did."""
        lease = LeaseStore(self._database, self._audit).by_code(lease_code)
        if lease.status is not LeaseStatus.TERMINATED:
            raise RuleViolation(
                f"lease {lease.code} is {lease.status.value}; a disposition follows a termination",
                lease_code=lease.code,
            )
        if lease.terminated_on is None:
            raise RuleViolation(
                f"lease {lease.code} is terminated without a date", lease_code=lease.code
            )
        return lease, lease.terminated_on

    def _arrears(self, lease: Lease) -> tuple[ArrearsLine, ...]:
        """Open invoices with what is still owed, oldest first."""
        rows = self._database.query(
            "SELECT number, due_date, outstanding_cents AS outstanding FROM invoice_balances "
            "WHERE lease_id = ? AND status IN (?, ?) AND outstanding_cents > 0 "
            "ORDER BY due_date, number",
            (lease.id, InvoiceStatus.ISSUED.value, InvoiceStatus.PART_PAID.value),
        )
        return tuple(
            ArrearsLine(
                number=row["number"],
                due_date=date.fromisoformat(row["due_date"]),
                outstanding_cents=int(row["outstanding"]),
            )
            for row in rows
            if int(row["outstanding"]) > 0
        )

    def _guarantees(
        self, lease: Lease, *, as_of: date, uncovered_cents: int
    ) -> tuple[GuaranteeCoverage, ...]:
        """What each guarantor stands behind, measured on the uncovered balance."""
        guarantors = GuarantorStore(self._database, self._audit)
        names = guarantors.names(lease.id)
        return tuple(
            coverage_for(
                guarantor=guarantor,
                name=names.get(guarantor.party_id, ""),
                outstanding_cents=uncovered_cents,
                as_of=as_of,
            )
            for guarantor in guarantors.all(lease.id)
        )

    def build(self, *, lease_code: str) -> Disposition:
        """Assemble the final accounting for a terminated lease."""
        lease, ended_on = self._ended_lease(lease_code)
        tenant = self._database.scalar(
            "SELECT legal_name FROM parties WHERE id = ?", (lease.party_id,)
        )
        arrears = self._arrears(lease)
        ledger: Ledger = DepositStore(self._database, self._audit).ledger(lease.id)
        arrears_total = sum(line.outstanding_cents for line in arrears)
        # A guarantee is measured against what the deposit could not cover, so
        # the tenant's remaining balance is the exposure, not the gross arrears.
        guarantees = self._guarantees(
            lease, as_of=ended_on, uncovered_cents=max(arrears_total - ledger.balance_cents, 0)
        )
        return Disposition(
            lease_code=lease.code,
            tenant=str(tenant or ""),
            terminated_on=ended_on,
            arrears=arrears,
            arrears_cents=arrears_total,
            deposit_held_cents=ledger.held_cents,
            deposit_deducted_cents=ledger.deducted_cents,
            deposit_balance_cents=ledger.balance_cents,
            refund_due_cents=ledger.balance_cents - arrears_total,
            guarantees=guarantees,
        )

    def settle(
        self, *, lease_code: str, actor: str, occurred_at: str, settled_on: date
    ) -> Disposition:
        """Record the final accounting: the deposit pays the arrears, the rest goes back.

        The deposit is cash the portfolio already holds, so the part that pays the
        arrears is recorded as a payment from it and applied to the open invoices.
        Recording only a deduction would leave the invoices open while the deposit
        said they were covered, and the arrears report would count them twice.
        """
        before = self.build(lease_code=lease_code)
        if before.deposit_balance_cents <= 0:
            raise RuleViolation(
                f"lease {lease_code} holds no deposit balance to settle",
                lease_code=lease_code,
            )
        if settled_on < before.terminated_on:
            raise RuleViolation(
                f"a disposition cannot be dated before the termination on {before.terminated_on}",
                lease_code=lease_code,
            )
        lease = LeaseStore(self._database, self._audit).by_code(lease_code)
        deposits = DepositStore(self._database, self._audit)
        applied = min(before.arrears_cents, before.deposit_balance_cents)
        if applied > 0:
            payments = PaymentStore(self._database, self._audit)
            payment = payments.record(
                actor=actor,
                occurred_at=occurred_at,
                lease_id=lease.id,
                received_on=settled_on,
                amount_cents=applied,
                method="other",
                reference="deposit applied at disposition",
            )
            payments.apply(payment.id, actor=actor, occurred_at=occurred_at, applied_on=settled_on)
            deposits.record(
                actor=actor,
                occurred_at=occurred_at,
                lease_id=lease.id,
                kind=DEDUCTION,
                amount_cents=applied,
                occurred_on=settled_on,
                reason="arrears at disposition",
            )
        refund = before.deposit_balance_cents - applied
        if refund > 0:
            deposits.record(
                actor=actor,
                occurred_at=occurred_at,
                lease_id=lease.id,
                kind=REFUND,
                amount_cents=refund,
                occurred_on=settled_on,
                reason="deposit balance returned",
            )
        return self.build(lease_code=lease_code)
