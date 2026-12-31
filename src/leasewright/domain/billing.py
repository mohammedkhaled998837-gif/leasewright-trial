"""Invoice derivation: rent steps plus recurring charges, prorated exactly.

Nothing here writes to the database. The result is an :class:`InvoiceDraft` the
store persists atomically, which keeps "what should this invoice say" testable
without a database and keeps "did it land once" in the store.

Proration happens per month chunk, so a period that spans an escalation pays
the old rent for the days before it and the new rent after, with the two parts
summing to exactly the month's share.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction

from leasewright.calendar_math import (
    Period,
    ProrationBasis,
    iter_month_periods,
    month_period,
    months_between,
    period_fraction,
)
from leasewright.constants import MAX_TAX_RATE_BP
from leasewright.domain.escalations import RentStep, steps_within
from leasewright.errors import RuleViolation, UnusableInput
from leasewright.models.enums import ChargeKind, Frequency, LeaseStatus
from leasewright.models.lease import Lease, LeaseCharge
from leasewright.models.money_docs import InvoiceLine
from leasewright.models.portfolio import ChargeCode
from leasewright.money import (
    Cents,
    RoundingMode,
    _round,
    allocate_exact,
    apply_rate,
    apply_ratio,
    format_cents,
)

BASE_POINTS = Decimal(10_000)
QUARTER_MONTHS = 3
YEAR_MONTHS = 12


@dataclass(frozen=True)
class BillingLine:
    """One charge on a draft invoice, before tax."""

    charge_code_id: int
    description: str
    period: Period
    amount_cents: Cents
    taxable: bool
    source: str
    monthly_cents: int | None = None
    fixed_charge: bool = False


@dataclass(frozen=True)
class InvoiceDraft:
    lease_id: int
    number: str
    period: Period
    issue_date: date
    due_date: date
    lines: tuple[BillingLine, ...]
    subtotal_cents: Cents
    tax_cents: Cents
    total_cents: Cents
    tax_rate_bp: int | None = None
    cam_pool_id: int | None = None

    @property
    def is_percentage(self) -> bool:
        """Percentage rent covers a lease year and is dated by the day it is raised."""
        return any(line.source == PERCENTAGE_RENT_SOURCE for line in self.lines)


def percentage_rent_number(lease_code: str, year: Period) -> str:
    """A lease year's own number, apart from the rent bill of the month the year starts in."""
    return f"{invoice_number(lease_code, year)}-PR"


def invoice_number(lease_code: str, period: Period) -> str:
    """A stable, human-readable number: lease code plus the period it bills."""
    return f"{lease_code}/{period.start.year:04d}-{period.start.month:02d}"


def prorated_amount(
    amount_cents: Cents, chunk: Period, basis: ProrationBasis, mode: RoundingMode
) -> Cents:
    """Charge ``amount_cents`` for the share of a month that ``chunk`` covers."""
    fraction = period_fraction(chunk, basis)
    return apply_ratio(amount_cents, fraction.numerator, fraction.denominator, mode=mode)


def rent_lines(
    *,
    schedule: list[RentStep],
    period: Period,
    basis: ProrationBasis,
    charge_code_id: int,
    taxable: bool = False,
    mode: RoundingMode = RoundingMode.HALF_UP,
) -> list[BillingLine]:
    """Rent for a period, split at escalations and prorated per month chunk.

    The rounding belongs to the whole period, not to each chunk: a 31-day month split into
    three slices divides unevenly, and rounding every slice on its own is how a month's rent
    comes out a cent short or a cent long. Each chunk is priced as an exact fraction, the
    fractions are added up and rounded once, and the cents the division lost are handed to the
    chunks that lost the most, so the lines always add back to what the period bills.
    """
    priced: list[tuple[Period, Fraction, int]] = []
    for step in steps_within(schedule, period.start, period.end):
        step_end = step.end or period.end
        for chunk in iter_month_periods(step.start, min(step_end, period.end)):
            fraction = period_fraction(chunk, basis)
            priced.append((chunk, fraction, step.amount_cents))
    if not priced:
        return []
    ideals = [fraction * amount for _chunk, fraction, amount in priced]
    combined = sum(ideals, Fraction(0))
    total = _round(combined, mode)
    amounts = allocate_exact(total, ideals)
    return [
        BillingLine(
            charge_code_id=charge_code_id,
            description="Base rent",
            period=chunk,
            amount_cents=amount,
            taxable=taxable,
            source=RENT_SOURCE,
            monthly_cents=_step_amount,
        )
        for (chunk, _fraction, _step_amount), amount in zip(priced, amounts, strict=True)
        if amount != 0
    ]


RENT_SOURCE = "rent"
RECURRING_SOURCE = "recurring"
PERCENTAGE_RENT_SOURCE = "percentage_rent"


def recurring_lines(
    *,
    lease: Lease,
    charges: list[LeaseCharge],
    codes: dict[int, ChargeCode],
    period: Period,
    mode: RoundingMode = RoundingMode.HALF_UP,
) -> list[BillingLine]:
    """Recurring charges due in this period.

    A monthly charge prorates like rent. A quarterly or annual charge is billed
    once, in the period that starts its cycle, because charging a quarter's CAM
    every month is the classic way a rent roll stops reconciling. A one-off
    charge is billed in the period that contains its start date.
    """
    lines: list[BillingLine] = []
    for charge in charges:
        code = codes.get(charge.charge_code_id)
        if code is None:
            raise UnusableInput(
                f"charge {charge.id} references an unknown charge code",
                charge_id=charge.id,
            )
        if not _charge_runs_in(charge, period):
            continue
        if not _charge_due_in_period(charge, period):
            continue
        overlap = _clip_to_charge(charge, period)
        amount = _charge_amount(charge, overlap, lease.proration_basis, mode)
        if amount == 0:
            continue
        lines.append(
            BillingLine(
                charge_code_id=code.id,
                description=code.name,
                period=overlap,
                amount_cents=amount,
                taxable=code.taxable,
                source=RECURRING_SOURCE,
                monthly_cents=charge.amount_cents
                if charge.frequency is Frequency.MONTHLY
                else None,
                fixed_charge=charge.frequency is not Frequency.MONTHLY,
            )
        )
    return lines


def _charge_runs_in(charge: LeaseCharge, period: Period) -> bool:
    if charge.start_date > period.end:
        return False
    return charge.end_date is None or charge.end_date >= period.start


def _clip_to_charge(charge: LeaseCharge, period: Period) -> Period:
    start = max(period.start, charge.start_date)
    end = period.end if charge.end_date is None else min(period.end, charge.end_date)
    return Period(start, end)


def _charge_due_in_period(charge: LeaseCharge, period: Period) -> bool:
    if charge.frequency is Frequency.MONTHLY:
        return True
    if charge.frequency is Frequency.ONE_OFF:
        return period.contains(charge.start_date)
    cycle = QUARTER_MONTHS if charge.frequency is Frequency.QUARTERLY else YEAR_MONTHS
    offset = months_between(charge.start_date, period.start)
    return offset >= 0 and offset % cycle == 0


def _charge_amount(
    charge: LeaseCharge, overlap: Period, basis: ProrationBasis, mode: RoundingMode
) -> Cents:
    """Prorate a charge only when the charge itself is clipped by its own dates."""
    full_period = month_period(overlap.start.year, overlap.start.month)
    if charge.frequency is Frequency.MONTHLY and overlap != full_period:
        return prorated_amount(charge.amount_cents, overlap, basis, mode)
    if charge.start_date > overlap.start or (
        charge.end_date is not None and charge.end_date < overlap.end
    ):
        return prorated_amount(charge.amount_cents, overlap, basis, mode)
    return charge.amount_cents


def line_totals(lines: tuple[BillingLine, ...], tax_rate_bp: int) -> tuple[int, int, int]:
    """Price a period once, including a final period with no chargeable lines."""
    subtotal = sum(line.amount_cents for line in lines)
    taxable = sum(line.amount_cents for line in lines if line.taxable)
    return subtotal, taxable, apply_rate(taxable, Decimal(tax_rate_bp) / BASE_POINTS)


def assemble_invoice(
    *,
    lease: Lease,
    period: Period,
    issue_date: date,
    due_date: date,
    rent: list[BillingLine],
    recurring: list[BillingLine],
    tax_rate_bp: int,
) -> InvoiceDraft:
    """Combine the lines, apply tax once to the taxable subtotal, and total it.

    Tax is applied to the sum of taxable lines rather than line by line, so the
    invoice total matches the tax authority's arithmetic instead of drifting a
    cent per line.
    """
    if due_date < issue_date:
        raise UnusableInput("due date cannot be before the issue date", field="due_date")
    if tax_rate_bp < 0 or tax_rate_bp > MAX_TAX_RATE_BP:
        raise UnusableInput("tax rate must be between 0 and 10000 basis points")
    lines = tuple(line for line in (*rent, *recurring) if line.amount_cents != 0)
    if not lines:
        raise RuleViolation(
            f"lease {lease.code} has nothing to bill for {period.start} to {period.end}",
            lease_code=lease.code,
            period_start=period.start.isoformat(),
            period_end=period.end.isoformat(),
        )
    subtotal, _, tax = line_totals(lines, tax_rate_bp)
    return InvoiceDraft(
        lease_id=lease.id,
        number=invoice_number(lease.code, period),
        period=period,
        issue_date=issue_date,
        due_date=due_date,
        lines=lines,
        subtotal_cents=subtotal,
        tax_cents=tax,
        total_cents=subtotal + tax,
        tax_rate_bp=tax_rate_bp,
    )


def separate_bill_rate(lease: Lease, *, typed: int | None, default: int) -> int:
    """The rate for a bill outside the monthly run: typed, then the lease's, then the default."""
    if typed is not None:
        return typed
    return default if lease.tax_rate_bp is None else lease.tax_rate_bp


def untaxed_note(draft: InvoiceDraft) -> str:
    """What to add to a bill's note when its charge is taxable and no rate was known."""
    if draft.tax_rate_bp or not any(line.taxable for line in draft.lines):
        return ""
    return "; no tax on it, because no rate is known: void it and give --tax-rate-bp"


def billing_period(lease: Lease, day: date) -> Period:
    """The month period an invoice for ``day`` covers, clipped to the lease term."""
    month = month_period(day.year, day.month)
    if lease.status is LeaseStatus.TERMINATED and (
        lease.terminated_on is None or lease.terminated_on <= month.end
    ):
        last = lease.terminated_on
        if last is None or not month.start <= last <= month.end:
            raise RuleViolation(f"lease {lease.code} is terminated", lease_code=lease.code)
        return Period(max(month.start, lease.start_date), last)
    if day < lease.start_date:
        raise RuleViolation(
            f"lease {lease.code} starts on {lease.start_date}", lease_code=lease.code
        )
    if lease.status is LeaseStatus.HOLDOVER:
        return Period(max(month.start, lease.start_date), month.end)
    if lease.end_date is not None and day > lease.end_date:
        raise RuleViolation(f"lease {lease.code} ended on {lease.end_date}", lease_code=lease.code)
    start = max(month.start, lease.start_date)
    end = month.end if lease.end_date is None else min(month.end, lease.end_date)
    return Period(start, end)


def rent_charge_code(codes: list[ChargeCode]) -> ChargeCode:
    """The charge code rent bills against, refusing an ambiguous or missing setup."""
    matches = [code for code in codes if code.kind is ChargeKind.RENT]
    if not matches:
        raise RuleViolation("no charge code of kind 'rent' is configured")
    if len(matches) > 1:
        raise RuleViolation(
            "more than one rent charge code is configured: "
            + ", ".join(sorted(code.code for code in matches))
        )
    return matches[0]


def rent_charge_overlaps_base_rent(lease: Lease, code: ChargeCode) -> bool:
    """True when a rent charge lands on a lease that already bills base rent.

    Both being billed can be deliberate (a lease with a base rent and a separate
    rent charge happens in real portfolios), so this is a warning and never a
    refusal: what it must not do is stay invisible until the tenant complains.
    """
    return code.kind is ChargeKind.RENT and lease.base_rent_cents > 0


def double_rent_message(lease: Lease, code: ChargeCode) -> str:
    """The sentence shown when a rent charge is added to a lease that bills rent."""
    return (
        f"lease {lease.code} already bills base rent of "
        f"{format_cents(lease.base_rent_cents)}; charge code {code.code} is a rent "
        "charge too, so this lease will show rent twice on every invoice"
    )


def doubled_rent_lines(lines: list[InvoiceLine], codes: dict[int, ChargeCode]) -> list[InvoiceLine]:
    """The invoice lines that bill rent on top of a base-rent line.

    An invoice that carries no base-rent line is a lease billed only by charges,
    which is a normal arrangement and not a warning.
    """
    has_base_rent = any(line.source == RENT_SOURCE for line in lines)
    if not has_base_rent:
        return []
    return [
        line
        for line in lines
        if line.source == RECURRING_SOURCE
        and (code := codes.get(line.charge_code_id)) is not None
        and code.kind is ChargeKind.RENT
    ]
