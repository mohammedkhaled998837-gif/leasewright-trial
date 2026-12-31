"""Payments: money received, how it is applied, and what is left over.

A payment is applied oldest invoice first and keeps its unapplied remainder, so a
partial payment is a state the tool can describe rather than a rounding error.
It lives apart from the invoice store because it is the other side of the ledger.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from leasewright.domain.payments import plan_application
from leasewright.errors import Conflict, RuleViolation, UnusableInput
from leasewright.metrics import PAYMENTS_APPLIED, Counters
from leasewright.models.enums import InvoiceStatus, LeaseStatus, PaymentMethod
from leasewright.models.money_docs import Payment, PaymentApplication
from leasewright.money import Cents
from leasewright.store.base import require_row
from leasewright.store.billing import InvoiceStore
from leasewright.store.leases import LeaseStore
from leasewright.store.periods import PeriodStore
from leasewright.wiring import AuditedComponent


class PaymentStore(AuditedComponent):
    def record(
        self,
        *,
        actor: str,
        occurred_at: str,
        lease_id: int,
        received_on: date,
        amount_cents: Cents,
        method: PaymentMethod | str = PaymentMethod.BANK_TRANSFER,
        reference: str | None = None,
    ) -> Payment:
        if amount_cents <= 0:
            raise UnusableInput("a payment must be greater than zero", field="amount_cents")
        with self._database.transaction():
            lease = LeaseStore(self._database, self._audit).get(lease_id)
            if lease.status is LeaseStatus.DRAFT:
                raise RuleViolation(
                    f"lease {lease.code} is a draft; a payment needs a running tenancy",
                    lease_code=lease.code,
                )
            if reference:
                # The same cheque entered twice is the commonest double count in a cash book, and
                # the reference is the only thing that says the two rows are one payment.
                same = self._database.query_one(
                    "SELECT id FROM payments WHERE lease_id = ? AND reference = ? "
                    "AND reversed_on IS NULL",
                    (lease_id, reference),
                )
                if same is not None:
                    raise Conflict(
                        f"lease {lease.code} already has payment {same['id']} with reference "
                        f"{reference!r}",
                        lease_code=lease.code,
                        payment_id=same["id"],
                    )
            if received_on < lease.start_date:
                raise RuleViolation(
                    f"cash received on {received_on.isoformat()} is before lease "
                    f"{lease.code} starts on {lease.start_date.isoformat()}",
                    lease_code=lease.code,
                )
            payment_id = self._database.insert(
                "INSERT INTO payments (lease_id, received_on, amount_cents, unapplied_cents, "
                "method, reference, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    lease_id,
                    received_on.isoformat(),
                    amount_cents,
                    amount_cents,
                    PaymentMethod.coerce(method, field="method").value,
                    reference,
                    occurred_at,
                ),
            )
            self._audit.record(
                actor=actor,
                action="payment.record",
                entity="payment",
                entity_id=payment_id,
                occurred_at=occurred_at,
                details={"lease_id": lease_id, "amount_cents": amount_cents},
            )
            Counters(self._database, self._audit).bump(PAYMENTS_APPLIED, occurred_at=occurred_at)
        return self.get(payment_id)

    def get(self, payment_id: int) -> Payment:
        row = self._database.query_one("SELECT * FROM payments WHERE id = ?", (payment_id,))
        return Payment.from_row(require_row(row, "payment", payment_id))

    def applications(self, payment_id: int) -> list[PaymentApplication]:
        rows = self._database.query(
            "SELECT * FROM payment_applications WHERE payment_id = ? ORDER BY id", (payment_id,)
        )
        return [PaymentApplication.from_row(row) for row in rows]

    def release_excess(
        self, invoice_id: int, *, total_cents: int, reason: str, actor: str, occurred_at: str
    ) -> None:
        """Keep earlier applications against the bill and release only its overpayment."""
        invoices = InvoiceStore(self._database, self._audit)
        excess = invoices.applied(invoice_id) - total_cents
        if excess <= 0:
            return
        rows = self._database.query(
            "SELECT * FROM payment_applications WHERE invoice_id = ? "
            "ORDER BY applied_on DESC, id DESC",
            (invoice_id,),
        )
        for row in rows:
            application = PaymentApplication.from_row(row)
            amount = min(excess, application.amount_cents)
            self.unapply(
                application.id,
                amount_cents=amount,
                actor=actor,
                occurred_at=occurred_at,
                reason=reason,
            )
            excess -= amount
            if not excess:
                break

    def unapply(
        self,
        application_id: int,
        *,
        actor: str,
        occurred_at: str,
        reason: str,
        amount_cents: int | None = None,
    ) -> Payment:
        """Return all or part of an application to the payment balance.

        A reversal says the money never arrived; this says it arrived and was matched to the wrong
        bill. The application goes, the invoice it paid returns to the status its remaining payments
        say it is in, and the amount returns to the payment's unapplied balance so it can be matched
        again. Both halves move inside one transaction: half of this leaves the ledger lying.
        """
        cleaned = (reason or "").strip()
        if not cleaned:
            raise UnusableInput("taking an application back needs a reason", field="reason")
        with self._database.transaction():
            row = self._database.query_one(
                "SELECT * FROM payment_applications WHERE id = ?", (application_id,)
            )
            application = PaymentApplication.from_row(
                require_row(row, "application", application_id)
            )
            payment = self.get(application.payment_id)
            PeriodStore(self._database, self._audit).assert_open(
                date.fromisoformat(occurred_at[:10]), what="changing a payment"
            )
            if payment.is_reversed:
                raise RuleViolation(
                    f"payment {payment.id} is reversed; its applications are gone with it",
                    payment_id=payment.id,
                )
            amount = application.amount_cents if amount_cents is None else amount_cents
            if not 0 < amount <= application.amount_cents:
                raise RuleViolation("the amount must be within the applied payment")
            self._release(application.id, amount, occurred_at)
            if amount == application.amount_cents:
                self._database.execute(
                    "DELETE FROM payment_applications WHERE id = ?", (application_id,)
                )
            else:
                self._database.execute(
                    "UPDATE payment_applications SET amount_cents = amount_cents - ? WHERE id = ?",
                    (amount, application_id),
                )
            paid = self._database.scalar(
                "SELECT COALESCE(sum(amount_cents), 0) FROM payment_applications "
                "WHERE invoice_id = ?",
                (application.invoice_id,),
            )
            outstanding = self._database.scalar(
                "SELECT outstanding_cents FROM invoice_balances WHERE invoice_id = ?",
                (application.invoice_id,),
            )
            if int(outstanding or 0) <= 0:
                status = InvoiceStatus.PAID
            elif int(paid or 0) > 0:
                status = InvoiceStatus.PART_PAID
            else:
                status = InvoiceStatus.ISSUED
            self._database.execute(
                "UPDATE invoices SET status = ?, updated_at = ? WHERE id = ? AND status != ?",
                (
                    status.value,
                    occurred_at,
                    application.invoice_id,
                    InvoiceStatus.VOID.value,
                ),
            )
            self._database.execute(
                "UPDATE payments SET unapplied_cents = unapplied_cents + ? WHERE id = ?",
                (amount, application.payment_id),
            )
            self._audit.record(
                actor=actor,
                action="payment.unapply",
                entity="payment",
                entity_id=application.payment_id,
                occurred_at=occurred_at,
                details={
                    "application_id": application_id,
                    "invoice_id": application.invoice_id,
                    "amount_cents": amount,
                    "reason": cleaned,
                },
            )
        return self.get(application.payment_id)

    def _release(self, application_id: int, amount: int, occurred_at: str) -> None:
        """Keep the matched portion and its original day before reducing the live match."""
        self._database.execute(
            "INSERT INTO released_applications (payment_id,invoice_id,amount_cents,applied_on,"
            "released_on,recorded_at) SELECT payment_id,invoice_id,?,applied_on,?,recorded_at "
            "FROM payment_applications WHERE id=?",
            (amount, occurred_at[:10], application_id),
        )

    def reverse(self, payment_id: int, *, actor: str, occurred_at: str, reason: str) -> Payment:
        """Take a payment back: a cheque bounced, or a transfer was returned.

        The applications go with it, and every invoice it paid is put back to the
        status its remaining payments say it is in. Without this a returned cheque
        leaves the tenant looking settled and the ledger wrong for good.
        """
        cleaned = (reason or "").strip()
        if not cleaned:
            raise UnusableInput("reversing a payment needs a reason", field="reason")
        with self._database.transaction():
            payment = self.get(payment_id)
            PeriodStore(self._database, self._audit).assert_open(
                date.fromisoformat(occurred_at[:10]), what="changing a payment"
            )
            if payment.is_reversed:
                raise RuleViolation(
                    f"payment {payment.id} is already reversed", payment_id=payment.id
                )
            if self.refunds(payment_id):
                raise RuleViolation("a refunded payment cannot also be reversed")
            matches = self.applications(payment_id)
            for item in matches:
                self._release(item.id, item.amount_cents, occurred_at)
            touched = [item.invoice_id for item in matches]
            self._database.execute(
                "DELETE FROM payment_applications WHERE payment_id = ?", (payment_id,)
            )
            for invoice_id in touched:
                paid = self._database.scalar(
                    "SELECT COALESCE(sum(amount_cents), 0) FROM payment_applications "
                    "WHERE invoice_id = ?",
                    (invoice_id,),
                )
                status = InvoiceStatus.ISSUED if int(paid or 0) == 0 else InvoiceStatus.PART_PAID
                self._database.execute(
                    "UPDATE invoices SET status = ?, updated_at = ? WHERE id = ? AND status != ?",
                    (status.value, occurred_at, invoice_id, InvoiceStatus.VOID.value),
                )
            self._database.execute(
                "UPDATE payments SET unapplied_cents = 0, reversed_on = ?, reversal_reason = ? "
                "WHERE id = ?",
                (occurred_at, cleaned, payment_id),
            )
            self._audit.record(
                actor=actor,
                action="payment.reverse",
                entity="payment",
                entity_id=payment_id,
                occurred_at=occurred_at,
                details={
                    "reason": cleaned,
                    "amount_cents": payment.amount_cents,
                    "invoices": touched,
                },
            )
        return self.get(payment_id)

    def refund(
        self,
        payment_id: int,
        *,
        amount_cents: int,
        reason: str,
        actor: str,
        occurred_at: str,
    ) -> Payment:
        """Send part of an unapplied payment back to the tenant.

        A reversal says the money never arrived; a refund says it arrived and went back. The
        payment stays in the history, the refund is its own row, and the unapplied remainder
        falls by what was returned, because the portfolio no longer holds it.
        """
        cleaned = (reason or "").strip()
        if not cleaned:
            raise UnusableInput("a refund needs a reason", field="reason")
        if amount_cents <= 0:
            raise UnusableInput("a refund is a positive amount", field="amount_cents")
        with self._database.transaction():
            payment = self.get(payment_id)
            PeriodStore(self._database, self._audit).assert_open(
                date.fromisoformat(occurred_at[:10]), what="changing a payment"
            )
            if payment.is_reversed:
                raise RuleViolation(
                    f"payment {payment.id} was reversed; there is nothing to refund",
                    payment_id=payment.id,
                )
            if amount_cents > payment.unapplied_cents:
                raise RuleViolation(
                    f"refunding {amount_cents} is more than the {payment.unapplied_cents} "
                    f"still unapplied on payment {payment.id}",
                    payment_id=payment.id,
                    unapplied_cents=payment.unapplied_cents,
                    amount_cents=amount_cents,
                )
            self._database.insert(
                "INSERT INTO payment_refunds (payment_id, amount_cents, reason, actor, "
                "occurred_at) VALUES (?, ?, ?, ?, ?)",
                (payment_id, amount_cents, cleaned, actor, occurred_at),
            )
            self._database.execute(
                "UPDATE payments SET unapplied_cents = unapplied_cents - ? WHERE id = ?",
                (amount_cents, payment_id),
            )
            self._audit.record(
                actor=actor,
                action="payment.refund",
                entity="payment",
                entity_id=payment_id,
                occurred_at=occurred_at,
                details={
                    "amount_cents": amount_cents,
                    "reason": cleaned,
                    "unapplied_before_cents": payment.unapplied_cents,
                },
            )
        return self.get(payment_id)

    def refunds(self, payment_id: int) -> list[dict[str, Any]]:
        """Every refund against a payment, newest last."""
        rows = self._database.query(
            "SELECT id, amount_cents, reason, actor, occurred_at FROM payment_refunds "
            "WHERE payment_id = ? ORDER BY id",
            (payment_id,),
        )
        return [
            {
                "id": int(row["id"]),
                "amount_cents": int(row["amount_cents"]),
                "reason": row["reason"],
                "actor": row["actor"],
                "occurred_at": row["occurred_at"],
            }
            for row in rows
        ]

    def apply(self, payment_id: int, *, actor: str, occurred_at: str, applied_on: date) -> Payment:
        """Apply the payment's unapplied remainder to open invoices, oldest first."""
        invoices = InvoiceStore(self._database, self._audit)
        with self._database.transaction():
            payment = self.get(payment_id)
            PeriodStore(self._database, self._audit).assert_open(
                applied_on, what="applying a payment"
            )
            if payment.is_reversed:
                raise RuleViolation(
                    f"payment {payment.id} is reversed and cannot be applied",
                    payment_id=payment.id,
                )
            if payment.unapplied_cents <= 0:
                raise RuleViolation(
                    f"payment {payment.id} has nothing left to apply", payment_id=payment.id
                )
            open_invoices = invoices.open_invoices(lease_id=payment.lease_id)
            plan = plan_application(open_invoices, payment.unapplied_cents)
            for invoice_id, amount in plan.applications:
                outstanding = invoices.outstanding(invoice_id)
                self._database.insert(
                    "INSERT INTO payment_applications (payment_id, invoice_id, amount_cents, "
                    "applied_on,recorded_at) VALUES (?, ?, ?, ?, ?)",
                    (payment_id, invoice_id, amount, applied_on.isoformat(), occurred_at),
                )
                remaining = outstanding - amount
                status = InvoiceStatus.PAID if remaining == 0 else InvoiceStatus.PART_PAID
                self._database.execute(
                    "UPDATE invoices SET status = ?, updated_at = ? WHERE id = ?",
                    (status.value, occurred_at, invoice_id),
                )
            self._database.execute(
                "UPDATE payments SET unapplied_cents = ? WHERE id = ?",
                (plan.unapplied_cents, payment_id),
            )
            self._audit.record(
                actor=actor,
                action="payment.apply",
                entity="payment",
                entity_id=payment_id,
                occurred_at=occurred_at,
                details={
                    "applied_on": applied_on.isoformat(),
                    "applications": [
                        {"invoice_id": invoice_id, "amount_cents": amount}
                        for invoice_id, amount in plan.applications
                    ],
                    "unapplied_cents": plan.unapplied_cents,
                },
            )
        return self.get(payment_id)
