"""Turning a lease into an invoice, for one lease or a whole portfolio.

The service reads the lease, its escalations, its recurring charges and the
charge codes, derives the draft through the domain layer, and persists it. A
portfolio run collects per-lease failures and reports them as a partial result
instead of stopping at the first one, because a manager needs the other
nineteen invoices generated while one lease is misconfigured.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from typing import Any

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period, align_to_billing_day, month_start, period_fraction
from leasewright.constants import MAX_TAX_RATE_BP
from leasewright.db.connection import Database
from leasewright.domain.abatement import abatement_lines
from leasewright.domain.billing import (
    RECURRING_SOURCE,
    RENT_SOURCE,
    BillingLine,
    InvoiceDraft,
    assemble_invoice,
    billing_period,
    line_totals,
    recurring_lines,
    rent_charge_code,
    rent_lines,
)
from leasewright.domain.escalations import build_schedule
from leasewright.errors import (
    LeasewrightError,
    PartialResult,
    RuleViolation,
    UnusableInput,
)
from leasewright.models.enums import InvoiceStatus, LeaseStatus
from leasewright.models.lease import Lease
from leasewright.models.money_docs import Invoice, InvoiceLine
from leasewright.money import Cents, apply_ratio
from leasewright.store.billing import InvoiceStore
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.cpi import CpiStore
from leasewright.store.lease_terms import AbatementStore, EscalationStore, LeaseChargeStore
from leasewright.store.leases import LeaseStore
from leasewright.store.payments import PaymentStore
from leasewright.store.periods import PeriodStore
from leasewright.wiring import AuditedComponent


@dataclass(frozen=True)
class GenerationResult:
    """What a portfolio run produced, and what it could not."""

    invoices: tuple[Invoice, ...]
    failures: tuple[dict[str, Any], ...]

    @property
    def applied(self) -> int:
        return len(self.invoices)


@dataclass(frozen=True)
class InvoicePreview:
    """One lease's line in a preview: what it would be billed, or why it would not be."""

    lease_code: str
    period_start: date
    period_end: date
    lines: int
    subtotal_cents: Cents
    tax_cents: Cents
    total_cents: Cents
    existing_number: str | None
    refusal: str | None

    @property
    def would_issue(self) -> bool:
        return self.refusal is None and self.existing_number is None


class InvoiceService(AuditedComponent):
    def __init__(
        self, database: Database, audit: AuditTrail, *, default_tax_rate_bp: int = 0
    ) -> None:
        super().__init__(database, audit)
        self._default_tax_rate_bp = default_tax_rate_bp
        self._leases = LeaseStore(database, audit)
        self._escalations = EscalationStore(database, audit)
        self._charges = LeaseChargeStore(database, audit)
        self._abatements = AbatementStore(database, audit)
        self._codes = ChargeCodeStore(database, audit)
        self._invoices = InvoiceStore(database, audit)

    def generate_for_lease(
        self,
        *,
        lease_code: str,
        day: date,
        actor: str,
        occurred_at: str,
        tax_rate_bp: int | None = None,
        due_days: int = 30,
    ) -> Invoice:
        """Build and store the invoice that covers ``day`` for one lease."""
        return self._generate(
            lease_code, day, tax_rate_bp, due_days, actor, occurred_at, remember_rate=True
        )

    def _generate(
        self,
        lease_code: str,
        day: date,
        tax_rate_bp: int | None,
        due_days: int,
        actor: str,
        occurred_at: str,
        *,
        remember_rate: bool,
    ) -> Invoice:
        with self._database.transaction():
            lease = self._leases.by_code(lease_code)
            lease = self._billing_term(lease, day)
            period = billing_period(lease, day)
            draft = self._build_draft(lease, period, tax_rate_bp, due_days)
            invoice = self._invoices.create_from_draft(draft, actor=actor, occurred_at=occurred_at)
            # A first explicit single-lease rate establishes the term on an unpriced
            # lease. A batch override or a preview must never change lease terms.
            if (
                remember_rate
                and tax_rate_bp is not None
                and lease.tax_rate_bp is None
                and not invoice.replaces
            ):
                self._leases.update(
                    lease.id, {"tax_rate_bp": tax_rate_bp}, actor=actor, occurred_at=occurred_at
                )
            return invoice

    def _billing_term(self, lease: Lease, day: date) -> Lease:
        """Keep the original contract intact when billing a past holdover."""
        if lease.status in {LeaseStatus.ACTIVE, LeaseStatus.HOLDOVER}:
            return lease
        row = self._database.query_one(
            "SELECT last_day FROM tenancies WHERE id=? AND ? BETWEEN start_date AND through_date",
            (lease.id, day.isoformat()),
        )
        if row is not None:
            return replace(lease, end_date=date.fromisoformat(row["last_day"]))
        if self._leases.final_month(day, lease_id=lease.id):
            return replace(lease, end_date=lease.terminated_on)
        raise RuleViolation(
            f"lease {lease.code} is {lease.status.value} and cannot bill this month",
            lease_code=lease.code,
        )

    def _billing_leases(self, day: date, property_code: str | None = None) -> list[Lease]:
        running = self._leases.active_on(day, property_code)
        ending = self._leases.final_month(day, property_code=property_code)
        return sorted(
            {item.id: item for item in running + ending}.values(), key=lambda lease: lease.code
        )

    def _build_draft(
        self, lease: Lease, period: Period, tax_rate_bp: int | None, due_days: int
    ) -> InvoiceDraft:
        original = self._original(lease, period)
        if original is not None and tax_rate_bp is None:
            taxable = sum(
                line.amount_cents for line in self._invoices.lines(original.id) if line.taxable
            )
            tax_rate_bp = self._invoices.issue_rate(original, taxable)
        if tax_rate_bp is None:
            tax_rate_bp = lease.tax_rate_bp
        if tax_rate_bp is None:
            tax_rate_bp = self._default_tax_rate_bp
        if not 0 <= tax_rate_bp <= MAX_TAX_RATE_BP:
            # The flag is ranged on the command line, but a batch run takes the rate from the
            # environment, and a rate above the whole would tax more than the bill.
            raise UnusableInput(
                f"a tax rate must be between 0 and {MAX_TAX_RATE_BP} basis points, not "
                f"{tax_rate_bp}",
                field="tax_rate_bp",
            )
        if due_days < 0:
            # A negative term puts the due date before the bill was issued, so the tenant is late
            # on the day it arrives and every ageing report reads the invoice as overdue.
            raise UnusableInput(
                f"a due date cannot fall before the invoice is issued, so due days cannot be "
                f"{due_days}",
                field="due_days",
            )
        rent, recurring = self._period_lines(lease, period, original)
        issue_date = max(
            period.start, align_to_billing_day(month_start(period.start), lease.billing_day)
        )
        return assemble_invoice(
            lease=lease,
            period=period,
            issue_date=issue_date,
            due_date=date.fromordinal(issue_date.toordinal() + due_days),
            rent=rent,
            recurring=recurring,
            tax_rate_bp=tax_rate_bp,
        )

    def _period_lines(
        self, lease: Lease, period: Period, original: Invoice | None
    ) -> tuple[list[BillingLine], list[BillingLine]]:
        codes = self._codes.all()
        rent_code = rent_charge_code(codes)
        flags = (
            {}
            if original is None
            else {
                (line.source, line.charge_code_id): line.taxable
                for line in self._invoices.lines(original.id)
            }
        )
        schedule = build_schedule(
            lease_code=lease.code,
            start_date=lease.start_date,
            base_rent_cents=lease.base_rent_cents,
            escalations=self._escalations.all(lease.id),
            term_end=None if lease.status is LeaseStatus.HOLDOVER else lease.end_date,
            cpi_readings=CpiStore(self._database, self._audit).readings(),
        )
        rent = rent_lines(
            schedule=schedule,
            period=period,
            basis=lease.proration_basis,
            charge_code_id=rent_code.id,
            taxable=flags.get((RENT_SOURCE, rent_code.id), rent_code.taxable),
        )
        recurring = recurring_lines(
            lease=lease,
            charges=self._charges.all(lease.id),
            codes={
                code.id: replace(code, taxable=flags.get((RECURRING_SOURCE, code.id), code.taxable))
                for code in codes
            },
            period=period,
        )
        credits = abatement_lines(
            rent=rent,
            abatements=self._abatements.all(lease.id),
            charge_code_id=rent_code.id,
            basis=lease.proration_basis,
        )
        return [*rent, *credits], recurring

    def _original(self, lease: Lease, period: Period) -> Invoice | None:
        """The first bill in the chain gives a replacement its tax flags, and its rate too.

        A rate typed for the replacement wins, because a wrong rate has to be correctable.
        """
        row = self._database.query_one(
            "SELECT id FROM dated_invoices WHERE lease_id=? AND period_start=? AND period_end>=? "
            "AND NOT is_percentage AND cam_pool_id IS NULL AND status='void' ORDER BY id LIMIT 1",
            (lease.id, period.start.isoformat(), period.end.isoformat()),
        )
        return None if row is None else self._invoices.get(int(row["id"]))

    def correct_termination(
        self, lease: Lease, last: date, *, actor: str, occurred_at: str
    ) -> None:
        """Credit unused days on the original documents inside the termination transaction."""
        for invoice in self._invoices.billed_past_termination(lease.id, last):
            issued = self._invoices.lines(invoice.id)
            taxable = sum(line.amount_cents for line in issued if line.taxable)
            subtotal = base = tax = 0
            if invoice.period_start <= last:
                kept = tuple(
                    _retained_line(line, last, lease)
                    for line in issued
                    if line.period_start <= last
                )
                subtotal, base, tax = line_totals(kept, self._invoices.issue_rate(invoice, taxable))
            # Preserve independent adjustments. The original lines remain the as-issued record.
            delta = subtotal + tax - invoice.subtotal_cents - invoice.tax_cents
            if delta == 0:
                continue
            reason = f"lease {lease.code} terminated on {last} (invoice {invoice.number})"
            PeriodStore(self._database, self._audit).assert_open(
                date.fromisoformat(occurred_at[:10]), what=reason
            )
            PaymentStore(self._database, self._audit).release_excess(
                invoice.id,
                total_cents=invoice.total_cents + delta,
                actor=actor,
                occurred_at=occurred_at,
                reason=reason,
            )
            corrected = self._invoices.adjust(
                invoice.id,
                amount_cents=delta,
                taxable_cents=base - taxable,
                tax_cents=tax - invoice.tax_cents,
                reason=reason,
                source="termination",
                actor=actor,
                occurred_at=occurred_at,
            )
            if corrected.is_open and self._invoices.outstanding(invoice.id) == 0:
                self._invoices.set_status(
                    invoice.id, InvoiceStatus.PAID, actor=actor, occurred_at=occurred_at
                )

    def generate_portfolio(
        self,
        *,
        day: date,
        actor: str,
        occurred_at: str,
        tax_rate_bp: int | None = None,
        due_days: int = 30,
        property_code: str | None = None,
    ) -> GenerationResult:
        """Bill running leases and final months, collecting failures."""
        invoices: list[Invoice] = []
        failures: list[dict[str, Any]] = []
        for lease in self._billing_leases(day, property_code):
            try:
                invoices.append(
                    self._generate(
                        lease.code,
                        day,
                        tax_rate_bp,
                        due_days,
                        actor,
                        occurred_at,
                        remember_rate=False,
                    )
                )
            except LeasewrightError as error:
                failures.append(
                    {
                        "lease_code": lease.code,
                        "code": error.code,
                        "message": error.message,
                    }
                )
        return GenerationResult(tuple(invoices), tuple(failures))

    def preview_portfolio(
        self, *, day: date, tax_rate_bp: int | None = None, due_days: int = 30
    ) -> list[InvoicePreview]:
        """What a billing run would issue on ``day``, without issuing any of it.

        The draft is built by the same code the run uses, so the preview cannot disagree with
        the run; the only extra question is whether the period is already billed, which the run
        would refuse as a clash.
        """
        previews: list[InvoicePreview] = []
        for lease in self._billing_leases(day):
            try:
                term = self._billing_term(lease, day)
                period = billing_period(term, day)
                draft = self._build_draft(term, period, tax_rate_bp, due_days)
            except LeasewrightError as error:
                previews.append(
                    InvoicePreview(
                        lease_code=lease.code,
                        period_start=day,
                        period_end=day,
                        lines=0,
                        subtotal_cents=0,
                        tax_cents=0,
                        total_cents=0,
                        existing_number=None,
                        refusal=error.message,
                    )
                )
                continue
            previews.append(
                InvoicePreview(
                    lease_code=lease.code,
                    period_start=period.start,
                    period_end=period.end,
                    lines=len(draft.lines),
                    subtotal_cents=draft.subtotal_cents,
                    tax_cents=draft.tax_cents,
                    total_cents=draft.total_cents,
                    existing_number=self._invoices.existing_number(draft),
                    refusal=None,
                )
            )
        return previews

    def issue_portfolio(
        self,
        *,
        actor: str,
        occurred_at: str,
        property_code: str | None = None,
    ) -> GenerationResult:
        """Issue every draft invoice, collecting the ones that refuse.

        A billing run leaves drafts, and issuing them one number at a time is how a month gets half
        issued: the operator stops when a number is mistyped and the rest sit as drafts that no
        statement shows. This issues the drafts that are there and reports what refused.
        """
        store = InvoiceStore(self._database, self._audit)
        drafts = store.all(status=InvoiceStatus.DRAFT, property_code=property_code, limit=1000)
        issued: list[Invoice] = []
        failures: list[dict[str, Any]] = []
        for draft in drafts:
            try:
                issued.append(store.issue(draft.id, actor=actor, occurred_at=occurred_at))
            except LeasewrightError as error:
                failures.append(
                    {"invoice": draft.number, "code": error.code, "message": error.message}
                )
        return GenerationResult(tuple(issued), tuple(failures))

    def raise_for_failures(self, result: GenerationResult) -> None:
        """Turn collected failures into the partial result the CLI reports."""
        if not result.failures:
            return
        raise PartialResult(
            f"{result.applied} invoice(s) created, {len(result.failures)} refused",
            applied=result.applied,
            refused=len(result.failures),
            failures=list(result.failures),
        )


def _retained_line(line: InvoiceLine, last: date, lease: Lease) -> BillingLine:
    """Clip the original price to the occupied days, preserving one-off charges.

    Older books kept only the extended line amount. Use its share of the original
    interval, including any abatement, without looking up a current price.
    """
    period = Period(line.period_start, min(last, line.period_end))
    amount = line.amount_cents
    if period.end < line.period_end and not line.fixed_charge:
        fraction = period_fraction(period, lease.proration_basis)
        if line.monthly_cents is None:
            fraction /= period_fraction(
                Period(line.period_start, line.period_end), lease.proration_basis
            )
        else:
            amount = line.monthly_cents
        amount = apply_ratio(amount, fraction.numerator, fraction.denominator)
    return BillingLine(
        line.charge_code_id, line.description, period, amount, line.taxable, line.source
    )
