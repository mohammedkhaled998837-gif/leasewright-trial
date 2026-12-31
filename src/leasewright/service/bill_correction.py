"""Correcting a charge on a bill that already went out.

The amount is known before tax. Its tax follows at the rate the bill was issued with, and money
the smaller bill no longer needs returns to the payment it came from, as it does when a lease
ends early.
"""

from __future__ import annotations

from leasewright.errors import RuleViolation, UnusableInput
from leasewright.models.enums import InvoiceStatus
from leasewright.models.money_docs import Invoice
from leasewright.store.billing import InvoiceStore
from leasewright.store.payments import PaymentStore
from leasewright.wiring import AuditedComponent


class BillCorrectionService(AuditedComponent):
    """Moves a pre-tax charge on a bill together with its tax and its payments."""

    def correct(
        self,
        invoice_id: int,
        *,
        amount_cents: int,
        taxable: bool,
        reason: str,
        source: str | None,
        actor: str,
        occurred_at: str,
    ) -> Invoice:
        invoices = InvoiceStore(self._database, self._audit)
        with self._database.transaction():
            invoice = invoices.get(invoice_id)
            tax = invoices.supply_tax(invoice, amount_cents) if taxable else 0
            PaymentStore(self._database, self._audit).release_excess(
                invoice_id,
                total_cents=invoice.total_cents + amount_cents + tax,
                reason=reason,
                actor=actor,
                occurred_at=occurred_at,
            )
            corrected = invoices.adjust(
                invoice_id,
                amount_cents=amount_cents + tax,
                taxable_cents=amount_cents if taxable else 0,
                tax_cents=tax,
                reason=reason,
                source=source,
                actor=actor,
                occurred_at=occurred_at,
            )
            if corrected.is_open and invoices.outstanding(invoice_id) == 0:
                corrected = invoices.set_status(
                    invoice_id, InvoiceStatus.PAID, actor=actor, occurred_at=occurred_at
                )
        return corrected

    def add(
        self,
        number: str,
        *,
        amount_cents: int,
        taxable: bool | None,
        reason: str,
        actor: str,
        occurred_at: str,
    ) -> Invoice:
        """Bill more on an invoice. A bill that charged tax needs to know whether this does."""
        invoices = InvoiceStore(self._database, self._audit)
        invoice = invoices.by_number(number)
        rate = invoices.issue_rate(
            invoice, sum(line.amount_cents for line in invoices.lines(invoice.id) if line.taxable)
        )
        if taxable is None and invoice.tax_cents:
            raise UnusableInput(
                f"invoice {number} charged tax, so say whether the added amount does: "
                "--taxable adds its tax on top, --exempt adds none",
                field="taxable",
            )
        if taxable and not rate:
            raise RuleViolation(
                f"invoice {number} was issued without a tax rate, so there is none to add; void it "
                "and bill it again with --tax-rate-bp, or pass --exempt",
                number=number,
            )
        return self.correct(
            invoice.id,
            amount_cents=amount_cents,
            taxable=bool(taxable),
            reason=reason,
            source=None,
            actor=actor,
            occurred_at=occurred_at,
        )
