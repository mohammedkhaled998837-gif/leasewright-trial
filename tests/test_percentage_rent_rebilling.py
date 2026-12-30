"""A lease year's percentage rent is billed once, however often the command runs.

The assessment nets what the year already carries against what its sales imply. A
reassessment lands as an adjustment on the year's invoice, so the assessment has to count
that adjustment: counting only the invoice lines makes every repeat of the command charge
the same money again, and the tenant pays the overage twice.
"""

from __future__ import annotations

from datetime import date

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.db.connection import Database
from leasewright.models.lease import Lease
from leasewright.service.percentage_rent_billing import PercentageRentBillingService
from leasewright.store.billing import InvoiceStore
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.percentage_rent import PercentageRentStore

STAMP = "2026-01-01T09:00:00+02:00"


def _store_with_term(database: Database, audit: AuditTrail, lease: Lease) -> PercentageRentStore:
    ChargeCodeStore(database, audit).create(
        actor="trial",
        occurred_at=STAMP,
        code="PCT",
        name="Percentage rent",
        kind="percentage_rent",
    )
    store = PercentageRentStore(database, audit)
    store.set_term(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        breakpoint_cents=10_000_000,
        rate_bp=600,
        lease_year_start_month=1,
    )
    return store


def test_a_reassessment_is_counted_so_repeating_the_bill_charges_nothing(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    store = _store_with_term(database, audit, active_lease)
    store.record_sales(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        period=Period(date(2026, 1, 1), date(2026, 6, 30)),
        gross_sales_cents=12_000_000,
    )
    service = PercentageRentBillingService(database, audit)
    first = service.bill(
        lease_code=active_lease.code,
        day=date(2026, 7, 1),
        apply=True,
        actor="trial",
        occurred_at=STAMP,
    )
    assert first.adjustment_cents == 120_000

    store.record_sales(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        period=Period(date(2026, 7, 1), date(2026, 12, 31)),
        gross_sales_cents=1_000_000,
    )
    second = service.bill(
        lease_code=active_lease.code,
        day=date(2026, 7, 1),
        apply=True,
        actor="trial",
        occurred_at=STAMP,
    )
    assert second.adjustment_cents == 60_000
    assert second.invoice_number == first.invoice_number

    third = service.bill(
        lease_code=active_lease.code,
        day=date(2026, 7, 1),
        apply=True,
        actor="trial",
        occurred_at=STAMP,
    )
    assert third.adjustment_cents == 0
    assert third.applied is False

    invoices = InvoiceStore(database, audit)
    invoice = invoices.by_number(str(second.invoice_number))
    assert invoice.total_cents == 180_000
    assert invoices.outstanding(invoice.id) == 180_000


def test_the_assessment_reports_what_the_year_carries_after_a_reassessment(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    store = _store_with_term(database, audit, active_lease)
    store.record_sales(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        period=Period(date(2026, 1, 1), date(2026, 6, 30)),
        gross_sales_cents=12_000_000,
    )
    service = PercentageRentBillingService(database, audit)
    service.bill(
        lease_code=active_lease.code,
        day=date(2026, 7, 1),
        apply=True,
        actor="trial",
        occurred_at=STAMP,
    )
    store.record_sales(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        period=Period(date(2026, 7, 1), date(2026, 12, 31)),
        gross_sales_cents=14_000_000,
    )
    service.bill(
        lease_code=active_lease.code,
        day=date(2026, 7, 1),
        apply=True,
        actor="trial",
        occurred_at=STAMP,
    )
    assessment = store.assess(active_lease.id, day=date(2026, 7, 1))
    assert assessment.already_billed_cents == 960_000
    assert assessment.adjustment_cents == 0
