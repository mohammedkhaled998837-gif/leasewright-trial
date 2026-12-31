"""Billing the percentage rent an assessment says is owed.

`lease percentage-rent assess` computes what the year's reported sales imply and what has
been billed so far, and prints the adjustment. Then nothing happens: the number sits in a
report until someone raises an invoice by hand, which is how a year's overage is lost or
billed twice. This takes the assessment and puts it on the tenant's account - a new
invoice for the lease year the first time, and an adjustment to that same invoice when
later sales move the number.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date

from leasewright.calendar_math import Period
from leasewright.domain.billing import (
    PERCENTAGE_RENT_SOURCE,
    RATE_NEEDED,
    BillingLine,
    InvoiceDraft,
    assemble_invoice,
    percentage_rent_number,
    separate_bill_rate,
)
from leasewright.errors import RuleViolation
from leasewright.metrics import PERCENTAGE_RENT_BILLED, Counters
from leasewright.models.enums import ChargeKind
from leasewright.models.lease import Lease
from leasewright.models.portfolio import ChargeCode
from leasewright.service.bill_correction import BillCorrectionService
from leasewright.store.billing import InvoiceStore
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.leases import LeaseStore
from leasewright.store.percentage_rent import PercentageRentStore
from leasewright.wiring import AuditedComponent

EXISTING_SQL = (
    "SELECT id FROM dated_invoices WHERE lease_id = ? AND period_start = ? AND period_end = ? "
    "AND is_percentage AND status != 'void' ORDER BY id DESC LIMIT 1"
)


@dataclass(frozen=True)
class PercentageRentBill:
    lease_code: str
    lease_year_start: date
    lease_year_end: date
    adjustment_cents: int
    invoice_number: str | None
    applied: bool
    note: str


class PercentageRentBillingService(AuditedComponent):
    """Bills, or credits, the percentage rent a lease year's sales imply."""

    def _answer(
        self,
        *,
        lease_code: str,
        year: Period,
        adjustment: int,
        invoice_number: str | None,
        applied: bool,
        note: str,
    ) -> PercentageRentBill:
        return PercentageRentBill(
            lease_code=lease_code,
            lease_year_start=year.start,
            lease_year_end=year.end,
            adjustment_cents=adjustment,
            invoice_number=invoice_number,
            applied=applied,
            note=note,
        )

    def bill(
        self,
        *,
        lease_code: str,
        day: date,
        apply: bool,
        tax_rate_bp: int | None = None,
        default_tax_rate_bp: int = 0,
        actor: str,
        occurred_at: str,
    ) -> PercentageRentBill:
        lease = LeaseStore(self._database, self._audit).by_code(lease_code)
        assessment = PercentageRentStore(self._database, self._audit).assess(lease.id, day=day)
        year = assessment.lease_year
        adjustment = assessment.adjustment_cents
        invoice_number: str | None = None
        applied = False
        note = "the year is already billed to what its sales imply"
        if adjustment:
            existing = self._database.query_one(
                EXISTING_SQL, (lease.id, year.start.isoformat(), year.end.isoformat())
            )
            if existing is not None:
                invoice_number = self._number(int(existing["id"]))
            rate = separate_bill_rate(lease, typed=tax_rate_bp, default=default_tax_rate_bp)
            note = "not applied"
            if existing is None and rate is None and self._taxable():
                if apply:
                    raise RuleViolation(f"{lease.code}: {RATE_NEEDED}", lease_code=lease.code)
                note = RATE_NEEDED
            if apply:
                invoice_number, note = self._apply(
                    lease_id=lease.id,
                    lease_code=lease.code,
                    year=year,
                    adjustment=adjustment,
                    tax_rate_bp=rate or 0,
                    existing=None if existing is None else int(existing["id"]),
                    actor=actor,
                    occurred_at=occurred_at,
                )
                applied = True
        return self._answer(
            lease_code=lease.code,
            year=year,
            adjustment=adjustment,
            invoice_number=invoice_number,
            applied=applied,
            note=note,
        )

    def _apply(
        self,
        *,
        lease_id: int,
        lease_code: str,
        year: Period,
        adjustment: int,
        existing: int | None,
        tax_rate_bp: int,
        actor: str,
        occurred_at: str,
    ) -> tuple[str, str]:
        """Put the adjustment on the account and say which invoice took it."""
        invoices = InvoiceStore(self._database, self._audit)
        with self._database.transaction():
            Counters(self._database, self._audit).bump(
                PERCENTAGE_RENT_BILLED, occurred_at=occurred_at
            )
            if existing is not None:
                adjusted = BillCorrectionService(self._database, self._audit).correct(
                    existing,
                    amount_cents=adjustment,
                    taxable=any(line.taxable for line in invoices.lines(existing)),
                    reason=f"percentage rent reassessed for the lease year from {year.start}",
                    actor=actor,
                    occurred_at=occurred_at,
                    source=PERCENTAGE_RENT_SOURCE,
                )
                return adjusted.number, f"adjusted invoice {adjusted.number} for the year's rent"
            lease = LeaseStore(self._database, self._audit).get(lease_id)
            draft = self._draft(
                lease, year, adjustment, date.fromisoformat(occurred_at[:10]), tax_rate_bp
            )
            raised = invoices.create_from_draft(draft, actor=actor, occurred_at=occurred_at)
            return (
                raised.number,
                f"raised invoice {raised.number} for the year's rent",
            )

    def _draft(
        self, lease: Lease, year: Period, adjustment: int, raised_on: date, tax_rate_bp: int
    ) -> InvoiceDraft:
        """The year's bill, dated by the day it is raised."""
        code = self._code()
        if code is None:
            raise RuleViolation(
                "no charge code of kind 'percentage_rent' is configured",
                lease_code=lease.code,
            )
        line = BillingLine(
            charge_code_id=code.id,
            description=f"Percentage rent for the lease year from {year.start}",
            period=year,
            amount_cents=adjustment,
            taxable=code.taxable,
            source=PERCENTAGE_RENT_SOURCE,
        )
        draft = assemble_invoice(
            lease=lease,
            period=year,
            issue_date=raised_on,
            due_date=raised_on,
            rent=[line],
            recurring=[],
            tax_rate_bp=tax_rate_bp,
        )
        return replace(draft, number=percentage_rent_number(lease.code, year))

    def _code(self) -> ChargeCode | None:
        codes = ChargeCodeStore(self._database, self._audit).all()
        return next((item for item in codes if item.kind is ChargeKind.PERCENTAGE_RENT), None)

    def _taxable(self) -> bool:
        code = self._code()
        return code is not None and code.taxable

    def _number(self, invoice_id: int) -> str:
        row = self._database.query_one("SELECT number FROM invoices WHERE id = ?", (invoice_id,))
        return "" if row is None else str(row["number"])
