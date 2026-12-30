"""Payment application: which invoice a payment settles, and in what order.

Oldest debt first, by due date then invoice number, which is the order a
manager would defend to a tenant. Whatever is left over stays unapplied credit
against the lease rather than being forced onto a future invoice.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.errors import UnusableInput
from leasewright.money import Cents


@dataclass(frozen=True)
class OpenInvoice:
    invoice_id: int
    number: str
    due_date: date
    outstanding_cents: Cents


@dataclass(frozen=True)
class ApplicationPlan:
    """The applications to write, and what could not be applied."""

    applications: tuple[tuple[int, Cents], ...]
    unapplied_cents: Cents

    @property
    def applied_cents(self) -> Cents:
        return sum(amount for _, amount in self.applications)


def plan_application(open_invoices: list[OpenInvoice], amount_cents: Cents) -> ApplicationPlan:
    """Spread ``amount_cents`` across open invoices, oldest due date first.

    A zero or negative outstanding is skipped rather than applied to: an
    invoice with nothing owed is not a place to park a credit.
    """
    if amount_cents <= 0:
        raise UnusableInput("a payment must be greater than zero", field="amount_cents")
    ordered = sorted(open_invoices, key=lambda item: (item.due_date, item.number))
    remaining = amount_cents
    applications: list[tuple[int, Cents]] = []
    for invoice in ordered:
        if remaining == 0:
            break
        if invoice.outstanding_cents <= 0:
            continue
        take = min(invoice.outstanding_cents, remaining)
        applications.append((invoice.invoice_id, take))
        remaining -= take
    return ApplicationPlan(tuple(applications), remaining)


def status_after_payment(outstanding_before: Cents, applied: Cents) -> str:
    """The invoice status an application leaves behind."""
    if applied <= 0:
        raise UnusableInput("an application must be greater than zero")
    if applied > outstanding_before:
        raise UnusableInput(
            "an application cannot exceed the invoice outstanding amount",
            outstanding_cents=outstanding_before,
            applied_cents=applied,
        )
    return "paid" if applied == outstanding_before else "part_paid"
