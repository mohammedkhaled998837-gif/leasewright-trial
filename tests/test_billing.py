"""Invoice derivation, payment application and late fees."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any

import pytest

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period, ProrationBasis
from leasewright.db.connection import Database
from leasewright.domain.billing import (
    BillingLine,
    InvoiceDraft,
    assemble_invoice,
    billing_period,
    invoice_number,
    prorated_amount,
    recurring_lines,
    rent_charge_code,
    rent_lines,
)
from leasewright.domain.escalations import RentStep, build_schedule
from leasewright.domain.late_fees import LateFeePolicy, assess_late_fee, days_overdue
from leasewright.domain.payments import OpenInvoice, plan_application, status_after_payment
from leasewright.errors import Conflict, RuleViolation, UnusableInput
from leasewright.models.enums import EscalationKind, Frequency, InvoiceStatus, LeaseStatus
from leasewright.models.lease import Lease
from leasewright.models.money_docs import Invoice
from leasewright.models.portfolio import ChargeCode
from leasewright.money import RoundingMode
from leasewright.service.invoicing import InvoiceService
from leasewright.store.billing import InvoiceStore
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.lease_terms import EscalationStore, LeaseChargeStore
from leasewright.store.leases import LeaseStore
from leasewright.store.payments import PaymentStore
from leasewright.store.periods import PeriodStore

JANUARY = Period(date(2026, 1, 1), date(2026, 1, 31))
FEBRUARY = Period(date(2026, 2, 1), date(2026, 2, 28))
APRIL = Period(date(2026, 4, 1), date(2026, 4, 30))
STAMP = "2026-01-01T09:00:00+02:00"


def schedule_for(lease: Lease, escalations: EscalationStore) -> list[RentStep]:
    return build_schedule(
        lease_code=lease.code,
        start_date=lease.start_date,
        base_rent_cents=lease.base_rent_cents,
        escalations=escalations.all(lease.id),
        term_end=lease.end_date,
    )


def rent_for(
    lease: Lease, escalations: EscalationStore, period: Period, code_id: int
) -> list[BillingLine]:
    return rent_lines(
        schedule=schedule_for(lease, escalations),
        period=period,
        basis=lease.proration_basis,
        charge_code_id=code_id,
    )


def draft_for(
    lease: Lease,
    escalations: EscalationStore,
    period: Period,
    code_id: int,
    *,
    tax_rate_bp: int = 0,
    issue_date: date | None = None,
    due_date: date | None = None,
) -> InvoiceDraft:
    return assemble_invoice(
        lease=lease,
        period=period,
        issue_date=issue_date or period.start,
        due_date=due_date or period.end,
        rent=rent_for(lease, escalations, period, code_id),
        recurring=[],
        tax_rate_bp=tax_rate_bp,
    )


def test_invoice_number_is_readable_and_stable() -> None:
    assert invoice_number("L-1", JANUARY) == "L-1/2026-01"


def test_proration_of_a_half_month() -> None:
    half = Period(date(2026, 1, 16), date(2026, 1, 31))
    assert (
        prorated_amount(310_000, half, ProrationBasis.ACTUAL_ACTUAL, RoundingMode.HALF_UP)
        == 160_000
    )


def test_rent_lines_charge_one_line_for_a_plain_month(
    active_lease: Lease, escalations: EscalationStore, portfolio: dict[str, int]
) -> None:
    lines = rent_for(active_lease, escalations, JANUARY, portfolio["rent"])
    assert [(line.period, line.amount_cents) for line in lines] == [(JANUARY, 300_000)]


def test_a_mid_month_escalation_splits_rent_and_still_totals(
    make_lease: Callable[..., Lease], leases: LeaseStore, escalations: EscalationStore
) -> None:
    active = leases.set_status(
        make_lease().id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP
    )
    escalations.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active.id,
        effective_date=date(2026, 1, 16),
        kind=EscalationKind.FIXED_PERCENT,
        percent_bp=1000,
    )
    lines = rent_for(active, escalations, JANUARY, 1)
    # Actual/actual prorates each slice against the month it sits in, so the two
    # slices are 15/31 of the old rent and 16/31 of the new one. They do not add
    # up to a full month of either rent, which is the convention's real cost.
    assert [(line.period.start, line.amount_cents) for line in lines] == [
        (date(2026, 1, 1), 145_161),
        (date(2026, 1, 16), 170_323),
    ]
    assert sum(line.amount_cents for line in lines) == 315_484


def test_a_part_month_lease_prorates_its_first_invoice(
    make_lease: Callable[..., Lease], escalations: EscalationStore
) -> None:
    lease = make_lease(start_date=date(2026, 1, 16))
    period = billing_period(lease, date(2026, 1, 16))
    assert period == Period(date(2026, 1, 16), date(2026, 1, 31))
    assert sum(line.amount_cents for line in rent_for(lease, escalations, period, 1)) == 154_839


def test_billing_period_refuses_a_day_outside_the_term(make_lease: Callable[..., Lease]) -> None:
    lease = make_lease()
    with pytest.raises(RuleViolation):
        billing_period(lease, date(2025, 12, 31))
    with pytest.raises(RuleViolation):
        billing_period(lease, date(2027, 1, 1))


def test_monthly_charge_prorates_with_a_mid_month_start(
    make_lease: Callable[..., Lease],
    lease_charges: LeaseChargeStore,
    charge_codes: dict[int, ChargeCode],
    portfolio: dict[str, int],
) -> None:
    lease = make_lease(start_date=date(2026, 1, 16))
    lease_charges.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        charge_code_id=portfolio["cam"],
        amount_cents=31_000,
        frequency=Frequency.MONTHLY,
        start_date=date(2026, 1, 16),
    )
    lines = recurring_lines(
        lease=lease,
        charges=lease_charges.all(lease.id),
        codes=charge_codes,
        period=Period(date(2026, 1, 16), date(2026, 1, 31)),
    )
    assert [line.amount_cents for line in lines] == [16_000]


def test_a_quarterly_charge_bills_once_per_quarter(
    make_lease: Callable[..., Lease],
    lease_charges: LeaseChargeStore,
    charge_codes: dict[int, ChargeCode],
    portfolio: dict[str, int],
) -> Any:
    lease = make_lease()
    lease_charges.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        charge_code_id=portfolio["cam"],
        amount_cents=90_000,
        frequency=Frequency.QUARTERLY,
        start_date=date(2026, 1, 1),
    )
    charges = lease_charges.all(lease.id)

    def amounts(period: Period) -> list[int]:
        return [
            line.amount_cents
            for line in recurring_lines(
                lease=lease, charges=charges, codes=charge_codes, period=period
            )
        ]

    assert amounts(JANUARY) == [90_000]
    assert amounts(FEBRUARY) == []
    assert amounts(APRIL) == [90_000]


def test_a_one_off_charge_bills_only_in_its_period(
    make_lease: Callable[..., Lease],
    lease_charges: LeaseChargeStore,
    charge_codes: dict[int, ChargeCode],
    portfolio: dict[str, int],
) -> None:
    lease = make_lease()
    lease_charges.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        charge_code_id=portfolio["tax"],
        amount_cents=12_500,
        frequency=Frequency.ONE_OFF,
        start_date=date(2026, 2, 10),
    )
    charges = lease_charges.all(lease.id)
    assert recurring_lines(lease=lease, charges=charges, codes=charge_codes, period=JANUARY) == []
    february = recurring_lines(lease=lease, charges=charges, codes=charge_codes, period=FEBRUARY)
    assert [line.amount_cents for line in february] == [12_500]


def test_tax_applies_to_the_taxable_subtotal_once(
    active_lease: Lease, escalations: EscalationStore, portfolio: dict[str, int]
) -> None:
    draft = draft_for(active_lease, escalations, JANUARY, portfolio["rent"], tax_rate_bp=0)
    assert (draft.subtotal_cents, draft.tax_cents, draft.total_cents) == (300_000, 0, 300_000)
    taxed = assemble_invoice(
        lease=active_lease,
        period=JANUARY,
        issue_date=JANUARY.start,
        due_date=JANUARY.end,
        rent=rent_for(active_lease, escalations, JANUARY, portfolio["rent"]),
        recurring=[
            line
            for line in recurring_lines(
                lease=active_lease,
                charges=[],
                codes={},
                period=JANUARY,
            )
        ],
        tax_rate_bp=2000,
    )
    assert taxed.tax_cents == 0


def test_assemble_refuses_an_empty_invoice(active_lease: Lease) -> None:
    with pytest.raises(RuleViolation):
        assemble_invoice(
            lease=active_lease,
            period=JANUARY,
            issue_date=JANUARY.start,
            due_date=JANUARY.end,
            rent=[],
            recurring=[],
            tax_rate_bp=0,
        )


def test_assemble_refuses_a_due_date_before_the_issue_date(
    active_lease: Lease, escalations: EscalationStore, portfolio: dict[str, int]
) -> None:
    with pytest.raises(UnusableInput):
        draft_for(
            active_lease,
            escalations,
            JANUARY,
            portfolio["rent"],
            issue_date=date(2026, 2, 1),
            due_date=date(2026, 1, 1),
        )


def test_rent_charge_code_refuses_a_missing_or_ambiguous_setup(
    database: Database, audit: AuditTrail
) -> None:
    codes = ChargeCodeStore(database, audit)
    with pytest.raises(RuleViolation):
        rent_charge_code(codes.all())
    codes.create(actor="trial", occurred_at=STAMP, code="RENT", name="Base rent", kind="rent")
    assert rent_charge_code(codes.all()).code == "RENT"
    codes.create(actor="trial", occurred_at=STAMP, code="RENT2", name="Rent two", kind="rent")
    with pytest.raises(RuleViolation):
        rent_charge_code(codes.all())


def test_invoice_persists_its_lines(
    active_lease: Lease,
    escalations: EscalationStore,
    portfolio: dict[str, int],
    invoices: InvoiceStore,
) -> None:
    draft = draft_for(active_lease, escalations, JANUARY, portfolio["rent"])
    created = invoices.create_from_draft(draft, actor="trial", occurred_at=STAMP)
    assert created.status is InvoiceStatus.DRAFT
    assert [line.amount_cents for line in invoices.lines(created.id)] == [300_000]
    assert invoices.by_number("L-1/2026-01").id == created.id


def test_a_second_invoice_for_the_same_period_is_a_conflict(
    active_lease: Lease,
    escalations: EscalationStore,
    portfolio: dict[str, int],
    invoices: InvoiceStore,
) -> None:
    draft = draft_for(active_lease, escalations, JANUARY, portfolio["rent"])
    invoices.create_from_draft(draft, actor="trial", occurred_at=STAMP)
    with pytest.raises(Conflict):
        invoices.create_from_draft(draft, actor="trial", occurred_at=STAMP)


def _issued(
    active_lease: Lease,
    escalations: EscalationStore,
    portfolio: dict[str, int],
    invoices: InvoiceStore,
    period: Period = JANUARY,
) -> Invoice:
    draft = draft_for(active_lease, escalations, period, portfolio["rent"])
    created = invoices.create_from_draft(draft, actor="trial", occurred_at=STAMP)
    return invoices.issue(created.id, actor="trial", occurred_at=STAMP)


def test_issue_moves_a_draft_to_issued_once(
    active_lease: Lease,
    escalations: EscalationStore,
    portfolio: dict[str, int],
    invoices: InvoiceStore,
) -> None:
    issued = _issued(active_lease, escalations, portfolio, invoices)
    assert issued.status is InvoiceStatus.ISSUED
    with pytest.raises(RuleViolation):
        invoices.issue(issued.id, actor="trial", occurred_at=STAMP)


def test_voiding_an_invoice_with_payments_is_refused(
    active_lease: Lease,
    escalations: EscalationStore,
    portfolio: dict[str, int],
    invoices: InvoiceStore,
    payments: PaymentStore,
) -> None:
    issued = _issued(active_lease, escalations, portfolio, invoices)
    payment = payments.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 5),
        amount_cents=100_000,
    )
    payments.apply(payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 5))
    with pytest.raises(RuleViolation):
        invoices.set_status(issued.id, InvoiceStatus.VOID, actor="trial", occurred_at=STAMP)


def test_a_partial_payment_marks_the_invoice_part_paid(
    active_lease: Lease,
    escalations: EscalationStore,
    portfolio: dict[str, int],
    invoices: InvoiceStore,
    payments: PaymentStore,
) -> None:
    issued = _issued(active_lease, escalations, portfolio, invoices)
    payment = payments.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 5),
        amount_cents=100_000,
    )
    applied = payments.apply(
        payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 5)
    )
    assert applied.unapplied_cents == 0
    assert invoices.get(issued.id).status is InvoiceStatus.PART_PAID
    assert invoices.outstanding(issued.id) == 200_000


def test_an_overpayment_leaves_unapplied_credit(
    active_lease: Lease,
    escalations: EscalationStore,
    portfolio: dict[str, int],
    invoices: InvoiceStore,
    payments: PaymentStore,
) -> None:
    issued = _issued(active_lease, escalations, portfolio, invoices)
    payment = payments.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 5),
        amount_cents=350_000,
    )
    applied = payments.apply(
        payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 5)
    )
    assert applied.unapplied_cents == 50_000
    assert invoices.get(issued.id).status is InvoiceStatus.PAID
    assert invoices.open_invoices(lease_id=active_lease.id) == []


def test_payment_application_settles_the_oldest_invoice_first(
    active_lease: Lease,
    escalations: EscalationStore,
    portfolio: dict[str, int],
    invoices: InvoiceStore,
    payments: PaymentStore,
) -> None:
    first = _issued(active_lease, escalations, portfolio, invoices)
    second = _issued(active_lease, escalations, portfolio, invoices, period=FEBRUARY)
    payment = payments.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 3, 1),
        amount_cents=300_000,
    )
    payments.apply(payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 3, 1))
    assert invoices.get(first.id).status is InvoiceStatus.PAID
    assert invoices.get(second.id).status is InvoiceStatus.ISSUED


def test_applying_a_settled_payment_is_refused(
    active_lease: Lease,
    escalations: EscalationStore,
    portfolio: dict[str, int],
    invoices: InvoiceStore,
    payments: PaymentStore,
) -> None:
    _issued(active_lease, escalations, portfolio, invoices)
    payment = payments.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=date(2026, 1, 5),
        amount_cents=300_000,
    )
    payments.apply(payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 5))
    with pytest.raises(RuleViolation):
        payments.apply(payment.id, actor="trial", occurred_at=STAMP, applied_on=date(2026, 1, 5))


def test_a_zero_payment_is_refused(payments: PaymentStore, active_lease: Lease) -> None:
    with pytest.raises(UnusableInput):
        payments.record(
            actor="trial",
            occurred_at=STAMP,
            lease_id=active_lease.id,
            received_on=date(2026, 1, 5),
            amount_cents=0,
        )


def test_plan_application_skips_settled_invoices() -> None:
    plan = plan_application(
        [
            OpenInvoice(1, "A", date(2026, 1, 1), 0),
            OpenInvoice(2, "B", date(2026, 2, 1), 500),
        ],
        700,
    )
    assert plan.applications == ((2, 500),)
    assert plan.unapplied_cents == 200


def test_plan_application_refuses_a_non_positive_amount() -> None:
    with pytest.raises(UnusableInput):
        plan_application([], 0)


def test_status_after_payment_boundaries() -> None:
    assert status_after_payment(1000, 1000) == "paid"
    assert status_after_payment(1000, 400) == "part_paid"
    with pytest.raises(UnusableInput):
        status_after_payment(1000, 1001)
    with pytest.raises(UnusableInput):
        status_after_payment(1000, 0)


def test_late_fee_respects_the_grace_period(
    active_lease: Lease,
    escalations: EscalationStore,
    portfolio: dict[str, int],
    invoices: InvoiceStore,
) -> None:
    issued = _issued(active_lease, escalations, portfolio, invoices)
    policy = LateFeePolicy(grace_days=5, percent_bp=500, flat_cents=2_500, cap_cents=20_000)
    # The invoice falls due on 2026-01-31, so grace runs to 2026-02-05.
    assert assess_late_fee(issued, 300_000, date(2026, 2, 5), policy) == 0
    assert assess_late_fee(issued, 300_000, date(2026, 2, 6), policy) == 2_500 + 15_000
    assert days_overdue(issued, date(2026, 2, 10)) == 10


def test_late_fee_cap_and_disable(
    active_lease: Lease,
    escalations: EscalationStore,
    portfolio: dict[str, int],
    invoices: InvoiceStore,
) -> None:
    issued = _issued(active_lease, escalations, portfolio, invoices)
    capped = LateFeePolicy(percent_bp=1_000, flat_cents=0, cap_cents=5_000)
    assert assess_late_fee(issued, 300_000, date(2026, 6, 1), capped) == 5_000
    assert assess_late_fee(issued, 300_000, date(2026, 6, 1), LateFeePolicy()) == 0


def test_late_fee_is_not_charged_on_a_paid_invoice(
    active_lease: Lease,
    escalations: EscalationStore,
    portfolio: dict[str, int],
    invoices: InvoiceStore,
) -> None:
    issued = _issued(active_lease, escalations, portfolio, invoices)
    paid = invoices.set_status(issued.id, InvoiceStatus.PAID, actor="trial", occurred_at=STAMP)
    policy = LateFeePolicy(percent_bp=500, flat_cents=1_000)
    assert assess_late_fee(paid, 0, date(2026, 6, 1), policy) == 0


def test_the_invoice_list_narrows_by_period_and_pages(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    service = InvoiceService(database, audit)
    store = InvoiceStore(database, audit)
    for day in (date(2026, 1, 10), date(2026, 2, 10), date(2026, 3, 10)):
        invoice = service.generate_for_lease(
            lease_code=active_lease.code, day=day, actor="trial", occurred_at=STAMP
        )
        store.issue(invoice.id, actor="trial", occurred_at=STAMP)

    quarter = store.all(
        lease_id=active_lease.id,
        status=InvoiceStatus.ISSUED,
        period_from=date(2026, 1, 1),
        period_to=date(2026, 3, 31),
    )
    assert [invoice.period_start.month for invoice in quarter] == [3, 2, 1]

    first_page = store.all(lease_id=active_lease.id, limit=2, offset=0)
    second_page = store.all(lease_id=active_lease.id, limit=2, offset=2)
    assert len(first_page) == 2
    assert len(second_page) == 1
    assert {item.number for item in first_page} & {item.number for item in second_page} == set()

    february = store.all(
        lease_id=active_lease.id,
        period_from=date(2026, 2, 1),
        period_to=date(2026, 2, 28),
    )
    assert [invoice.period_start.month for invoice in february] == [2]


def test_a_late_fee_is_charged_once_per_invoice_per_day(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """A nightly run that repeats, or a retry, must not charge the tenant twice."""
    service = InvoiceService(database, audit)
    invoice = service.generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    store = InvoiceStore(database, audit)
    store.issue(invoice.id, actor="trial", occurred_at=STAMP)

    policy = LateFeePolicy(grace_days=0, percent_bp=100)
    first = store.assess_late_fees(
        policy=policy, today=date(2026, 3, 5), actor="trial", occurred_at=STAMP, apply=True
    )
    second = store.assess_late_fees(
        policy=policy, today=date(2026, 3, 5), actor="trial", occurred_at=STAMP, apply=True
    )
    assert [fee for _, fee in first] == [3_000]
    assert second == []

    # The next day is a new assessment, so the fee is charged again.
    tomorrow = store.assess_late_fees(
        policy=policy, today=date(2026, 3, 6), actor="trial", occurred_at=STAMP, apply=False
    )
    assert len(tomorrow) == 1


def test_a_negative_due_window_is_refused_before_a_draft_is_built(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """A batch run reads its due window from config, so the service refuses it too."""
    with pytest.raises(UnusableInput):
        InvoiceService(database, audit).generate_for_lease(
            lease_code=active_lease.code,
            day=date(2026, 3, 15),
            due_days=-5,
            actor="trial",
            occurred_at=STAMP,
        )


def test_a_tax_rate_above_the_whole_is_refused(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """The environment can carry a rate the command line would have refused."""
    with pytest.raises(UnusableInput):
        InvoiceService(database, audit).generate_for_lease(
            lease_code=active_lease.code,
            day=date(2026, 3, 15),
            tax_rate_bp=15_000,
            actor="trial",
            occurred_at=STAMP,
        )


def test_a_closed_month_cannot_be_billed(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """Close means the month is done, so a new bill posted into it would break the close."""
    PeriodStore(database, audit).close(
        month="2026-03", note="March closed", actor="trial", occurred_at=STAMP
    )
    with pytest.raises(RuleViolation):
        InvoiceService(database, audit).generate_for_lease(
            lease_code=active_lease.code,
            day=date(2026, 3, 15),
            actor="trial",
            occurred_at=STAMP,
        )
