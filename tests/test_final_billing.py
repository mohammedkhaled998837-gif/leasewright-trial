"""Final rent, recurring charges and the lease's tax rate in both billing paths."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.errors import Conflict, RuleViolation
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.store.lease_terms import LeaseChargeStore
from leasewright.store.leases import LeaseStore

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
