"""Final rent, recurring charges and the lease's tax rate in both billing paths."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.db.connection import Database
from leasewright.errors import Conflict, RuleViolation
from leasewright.models.enums import InvoiceStatus, LeaseStatus
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.service.percentage_rent_billing import PercentageRentBillingService
from leasewright.service.statements import StatementService
from leasewright.store.billing import InvoiceStore
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.lease_terms import LeaseChargeStore
from leasewright.store.leases import LeaseStore
from leasewright.store.payments import PaymentStore
from leasewright.store.percentage_rent import PercentageRentStore
from leasewright.store.periods import PeriodStore

STAMP = "2026-04-14T09:00:00+02:00"
LAST_DAY = date(2026, 4, 14)
MONTH_END = date(2026, 4, 30)


def _taxable_charge(
    lease_charges: LeaseChargeStore, lease: Lease, portfolio: dict[str, int]
) -> None:
    lease_charges.add(
        lease_id=lease.id,
        charge_code_id=portfolio["cam"],
        amount_cents=30_000,
        frequency="monthly",
        start_date=lease.start_date,
        actor="office",
        occurred_at=STAMP,
    )


def _terminate(leases: LeaseStore, lease: Lease) -> None:
    leases.terminate(
        lease.id, terminated_on=LAST_DAY, reason="moved out", actor="office", occurred_at=STAMP
    )


def test_final_month_bills_used_rent_and_charges_once(
    active_lease: Lease,
    database: Database,
    audit: AuditTrail,
    leases: LeaseStore,
    lease_charges: LeaseChargeStore,
    portfolio: dict[str, int],
) -> None:
    _taxable_charge(lease_charges, active_lease, portfolio)
    _terminate(leases, active_lease)
    service = InvoiceService(database, audit)
    assert leases.active_on(MONTH_END) == []
    (preview,) = service.preview_portfolio(day=MONTH_END, tax_rate_bp=1000)
    assert preview.total_cents == 155_400
    batch = service.generate_portfolio(
        day=MONTH_END, actor="office", occurred_at=STAMP, property_code="P1", tax_rate_bp=1000
    )
    assert not batch.failures
    (invoice,) = batch.invoices
    assert (invoice.period_start, invoice.period_end) == (date(2026, 4, 1), LAST_DAY)
    assert (invoice.subtotal_cents, invoice.tax_cents, invoice.total_cents) == (
        154_000,
        1_400,
        155_400,
    )
    with pytest.raises(Conflict):
        service.generate_for_lease(
            lease_code=active_lease.code, day=LAST_DAY, actor="office", occurred_at=STAMP
        )
    assert database.scalar("SELECT count(*) FROM invoices") == 1
    assert service.preview_portfolio(day=date(2026, 5, 1)) == []
    with pytest.raises(RuleViolation):
        service.generate_for_lease(
            lease_code=active_lease.code, day=date(2026, 5, 1), actor="office", occurred_at=STAMP
        )


def test_single_invoice_uses_one_day_of_the_final_month(
    make_lease: Callable[..., Lease], leases: LeaseStore, database: Database, audit: AuditTrail
) -> None:
    lease = make_lease(start_date=LAST_DAY)
    leases.set_status(lease.id, "active", actor="office", occurred_at=STAMP)
    _terminate(leases, lease)
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=lease.code, day=MONTH_END, actor="office", occurred_at=STAMP
    )
    assert invoice.total_cents == 10_000
    assert invoice.period_start == invoice.period_end == LAST_DAY


def test_cancelled_draft_has_no_final_rent(
    make_lease: Callable[..., Lease], leases: LeaseStore, database: Database, audit: AuditTrail
) -> None:
    lease = make_lease(start_date=LAST_DAY)
    leases.cancel_draft(lease.id, reason="never occupied", actor="office", occurred_at=STAMP)
    service = InvoiceService(database, audit)
    assert service.preview_portfolio(day=MONTH_END) == []
    with pytest.raises(RuleViolation):
        service.generate_for_lease(
            lease_code=lease.code, day=LAST_DAY, actor="office", occurred_at=STAMP
        )


def test_a_full_month_already_billed_is_not_billed_again_after_termination(
    active_lease: Lease, leases: LeaseStore, database: Database, audit: AuditTrail
) -> None:
    service = InvoiceService(database, audit)
    first = service.generate_for_lease(
        lease_code=active_lease.code, day=LAST_DAY, actor="office", occurred_at=STAMP
    )
    assert first.total_cents == 300_000
    _terminate(leases, active_lease)
    (preview,) = service.preview_portfolio(day=MONTH_END)
    assert preview.existing_number == first.number
    with pytest.raises(Conflict):
        service.generate_for_lease(
            lease_code=active_lease.code, day=MONTH_END, actor="office", occurred_at=STAMP
        )
    assert database.scalar("SELECT count(*) FROM invoices") == 1


def test_single_rate_reaches_batch_and_preview_for_the_same_lease(
    active_lease: Lease,
    database: Database,
    audit: AuditTrail,
    lease_charges: LeaseChargeStore,
    portfolio: dict[str, int],
) -> None:
    _taxable_charge(lease_charges, active_lease, portfolio)
    first = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code,
        day=date(2026, 3, 15),
        actor="office",
        occurred_at=STAMP,
        tax_rate_bp=1000,
    )
    assert first.tax_cents == 3000
    service = InvoiceService(database, audit)
    (preview,) = service.preview_portfolio(day=MONTH_END)
    batch = service.generate_portfolio(day=MONTH_END, actor="office", occurred_at=STAMP)
    (second,) = batch.invoices
    assert first.total_cents == preview.total_cents == second.total_cents == 333_000
    assert second.tax_cents == 3000
    zero = service.preview_portfolio(day=date(2026, 5, 1), tax_rate_bp=0)
    assert zero[0].total_cents == 330_000
    assert service.preview_portfolio(day=date(2026, 5, 1))[0].total_cents == 333_000


def test_no_tax_rate_keeps_a_taxable_charge_at_its_face_value(
    active_lease: Lease,
    database: Database,
    audit: AuditTrail,
    lease_charges: LeaseChargeStore,
    portfolio: dict[str, int],
) -> None:
    _taxable_charge(lease_charges, active_lease, portfolio)
    service = InvoiceService(database, audit)
    (invoice,) = service.generate_portfolio(
        day=MONTH_END, actor="office", occurred_at=STAMP
    ).invoices
    assert (invoice.tax_cents, invoice.total_cents) == (0, 330_000)
    with pytest.raises(Conflict):
        service.generate_for_lease(
            lease_code=active_lease.code,
            day=MONTH_END,
            actor="office",
            occurred_at=STAMP,
            tax_rate_bp=1000,
        )
    assert LeaseStore(database, audit).get(active_lease.id).tax_rate_bp is None


JAN_10 = date(2026, 1, 10)
JAN_31 = date(2026, 1, 31)
END_STAMP = "2026-01-10T12:00:00+02:00"


def _end_january(leases: LeaseStore, lease: Lease, on: date = JAN_10) -> None:
    leases.terminate(
        lease.id, terminated_on=on, reason="moved out", actor="office", occurred_at=END_STAMP
    )


def test_termination_corrects_a_billed_month_once(
    make_lease: Callable[..., Lease],
    leases: LeaseStore,
    database: Database,
    audit: AuditTrail,
    invoices: InvoiceStore,
) -> None:
    lease = make_lease(base_rent_cents=310_000)
    leases.set_status(lease.id, "active", actor="office", occurred_at=END_STAMP)
    original = InvoiceService(database, audit).generate_for_lease(
        lease_code=lease.code, day=JAN_10, actor="office", occurred_at=END_STAMP
    )
    invoices.issue(original.id, actor="office", occurred_at=END_STAMP)
    _end_january(leases, lease)
    # 3,100.00 x 10/31 = 1,000.00. Credit 1,000.00 - 3,100.00 = -2,100.00.
    assert original.total_cents == 310_000
    assert invoices.outstanding(original.id) == 100_000
    assert invoices.get(original.id).total_cents == 100_000
    with pytest.raises(RuleViolation, match="already terminated"):
        _end_january(leases, lease)
    assert [a["amount_cents"] for a in invoices.adjustments(original.id)] == [-210_000]
    assert invoices.lines(original.id)[0].amount_cents == 310_000


def test_paid_termination_returns_excess_including_tax(
    make_lease: Callable[..., Lease],
    leases: LeaseStore,
    database: Database,
    audit: AuditTrail,
    invoices: InvoiceStore,
    lease_charges: LeaseChargeStore,
    portfolio: dict[str, int],
    payments: PaymentStore,
) -> None:
    lease = make_lease(base_rent_cents=310_000)
    leases.set_status(lease.id, "active", actor="office", occurred_at=END_STAMP)
    lease_charges.add(
        lease_id=lease.id,
        charge_code_id=portfolio["cam"],
        amount_cents=31_000,
        frequency="monthly",
        start_date=lease.start_date,
        actor="office",
        occurred_at=END_STAMP,
    )
    original = InvoiceService(database, audit).generate_for_lease(
        lease_code=lease.code, day=JAN_10, actor="office", occurred_at=END_STAMP, tax_rate_bp=1000
    )
    invoices.issue(original.id, actor="office", occurred_at=END_STAMP)
    # 3,100.00 + 310.00 + 10% x 310.00 = 3,441.00.
    assert original.total_cents == 344_100
    payment = payments.record(
        lease_id=lease.id,
        received_on=JAN_10,
        amount_cents=344_100,
        actor="office",
        occurred_at=END_STAMP,
    )
    payments.apply(payment.id, actor="office", occurred_at=END_STAMP, applied_on=JAN_10)
    _end_january(leases, lease)
    # 10/31 of rent and CAM = 1,000.00 + 100.00. Tax 10% x 100.00 = 10.00.
    # Total 1,110.00. Paid 3,441.00 - 1,110.00 = 2,331.00 owed to the tenant.
    corrected = invoices.get(original.id)
    assert corrected.total_cents == invoices.applied(original.id) == 111_000
    assert corrected.status is InvoiceStatus.PAID
    assert invoices.outstanding(original.id) == 0
    assert payments.get(payment.id).unapplied_cents == 233_100
    statement = StatementService(database, audit).build(
        lease_code=lease.code, period=Period(lease.start_date, JAN_31)
    )
    assert statement.closing_balance_cents == -233_100
    # CAM 100.00 - 310.00 = -210.00 and tax 10.00 - 31.00 = -21.00.
    (credit,) = database.query(
        "SELECT taxable_cents, tax_cents FROM invoice_adjustments WHERE invoice_id = ?",
        (original.id,),
    )
    assert tuple(credit) == (-21_000, -2_100)


def test_closed_month_refuses_termination_and_credit_together(
    active_lease: Lease,
    leases: LeaseStore,
    database: Database,
    audit: AuditTrail,
    invoices: InvoiceStore,
    periods: PeriodStore,
) -> None:
    original = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=JAN_10, actor="office", occurred_at=END_STAMP
    )
    periods.close(month="2026-01", actor="office", occurred_at=END_STAMP)
    with pytest.raises(RuleViolation, match="closed"):
        _end_january(leases, active_lease)
    assert leases.get(active_lease.id).status is LeaseStatus.ACTIVE
    assert invoices.get(original.id) == original
    assert invoices.adjustments(original.id) == []


def test_termination_on_last_billed_day_leaves_bill_alone(
    active_lease: Lease,
    leases: LeaseStore,
    database: Database,
    audit: AuditTrail,
    invoices: InvoiceStore,
) -> None:
    original = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=JAN_10, actor="office", occurred_at=END_STAMP
    )
    _end_january(leases, active_lease, JAN_31)
    # 3,000.00 x 31/31 = 3,000.00. No adjustment.
    assert invoices.get(original.id).total_cents == 300_000
    assert invoices.adjustments(original.id) == []


def test_termination_preserves_separate_credit_and_returns_only_excess(
    make_lease: Callable[..., Lease],
    leases: LeaseStore,
    database: Database,
    audit: AuditTrail,
    invoices: InvoiceStore,
    payments: PaymentStore,
) -> None:
    lease = make_lease(base_rent_cents=310_000)
    leases.set_status(lease.id, "active", actor="office", occurred_at=END_STAMP)
    original = InvoiceService(database, audit).generate_for_lease(
        lease_code=lease.code, day=JAN_10, actor="office", occurred_at=END_STAMP
    )
    invoices.issue(original.id, actor="office", occurred_at=END_STAMP)
    # 3,100.00 less a separate 100.00 credit = 3,000.00 before termination.
    invoices.adjust(
        original.id,
        amount_cents=-10_000,
        reason="service credit",
        actor="office",
        occurred_at=END_STAMP,
    )
    received = []
    for amount in (80_000, 120_000):
        payment = payments.record(
            lease_id=lease.id,
            received_on=JAN_10,
            amount_cents=amount,
            actor="office",
            occurred_at=END_STAMP,
        )
        payments.apply(payment.id, actor="office", occurred_at=END_STAMP, applied_on=JAN_10)
        received.append(payment.id)
    _end_january(leases, lease)
    # 3,100.00 x 10/31 - 100.00 = 900.00 due. 800.00 + 1,200.00 - 900.00 = 1,100.00 back.
    assert invoices.get(original.id).total_cents == invoices.applied(original.id) == 90_000
    assert [payments.get(p).unapplied_cents for p in received] == [0, 110_000]
    assert len(invoices.adjustments(original.id)) == 2


def test_termination_uses_batch_rate_before_rounding(
    make_lease: Callable[..., Lease],
    leases: LeaseStore,
    database: Database,
    audit: AuditTrail,
    invoices: InvoiceStore,
    lease_charges: LeaseChargeStore,
    portfolio: dict[str, int],
) -> None:
    lease = make_lease(base_rent_cents=310_000)
    leases.set_status(lease.id, "active", actor="office", occurred_at=END_STAMP)
    lease_charges.add(
        lease_id=lease.id,
        charge_code_id=portfolio["cam"],
        amount_cents=14,
        frequency="monthly",
        start_date=lease.start_date,
        actor="office",
        occurred_at=END_STAMP,
    )
    (original,) = (
        InvoiceService(database, audit)
        .generate_portfolio(day=JAN_10, actor="office", occurred_at=END_STAMP, tax_rate_bp=1000)
        .invoices
    )
    # 3,100.00 + 0.14 + round(0.014) = 3,100.15. The batch does not change lease terms.
    assert original.total_cents == 310_015
    assert leases.get(lease.id).tax_rate_bp is None
    _end_january(leases, lease)
    # 3,100.00 x 10/31 = 1,000.00. 0.14 x 10/31 rounds to 0.05.
    # 10% x 0.05 = 0.005, rounded up to 0.01. 1,000.00 + 0.05 + 0.01 = 1,000.06.
    assert invoices.get(original.id).total_cents == 100_006


def test_termination_does_not_reprice_a_sales_assessment_as_monthly_rent(
    active_lease: Lease,
    leases: LeaseStore,
    database: Database,
    audit: AuditTrail,
    invoices: InvoiceStore,
) -> None:
    ChargeCodeStore(database, audit).create(
        code="PCT",
        name="Percentage rent",
        kind="percentage_rent",
        actor="office",
        occurred_at=STAMP,
    )
    sales = PercentageRentStore(database, audit)
    sales.set_term(
        lease_id=active_lease.id,
        breakpoint_cents=10_000_000,
        rate_bp=600,
        lease_year_start_month=1,
        actor="office",
        occurred_at=STAMP,
    )
    sales.record_sales(
        lease_id=active_lease.id,
        period=Period(date(2026, 1, 1), date(2026, 6, 30)),
        gross_sales_cents=12_000_000,
        actor="office",
        occurred_at=STAMP,
    )
    billed = PercentageRentBillingService(database, audit).bill(
        lease_code=active_lease.code,
        day=date(2026, 7, 1),
        apply=True,
        actor="office",
        occurred_at=STAMP,
    )
    original = invoices.by_number(str(billed.invoice_number))
    leases.terminate(
        active_lease.id,
        terminated_on=date(2026, 7, 10),
        reason="moved out",
        actor="office",
        occurred_at="2026-07-10T09:00:00+02:00",
    )
    # The annual assessment stays at 6% x (120,000.00 - 100,000.00) = 1,200.00.
    assert invoices.get(original.id).total_cents == 120_000
    assert invoices.adjustments(original.id) == []
