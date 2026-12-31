"""CAM reconciliation: allocation against billed, and the true-up it produces."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.errors import Conflict, NotFound, RuleViolation, UnusableInput
from leasewright.models.enums import LeaseStatus
from leasewright.models.lease import Lease
from leasewright.service.cam_reconciliation import CamReconciliationService
from leasewright.service.cam_recovery import CamRecoveryService
from leasewright.service.cam_true_up import CamTrueUpService
from leasewright.service.cam_year import CamYearService
from leasewright.service.invoicing import InvoiceService
from leasewright.store.billing import InvoiceStore
from leasewright.store.cam import CamPoolStore
from leasewright.store.lease_terms import LeaseChargeStore
from leasewright.store.leases import LeaseStore

STAMP = "2026-01-01T09:00:00+02:00"


@pytest.fixture
def service(database: Database, audit: AuditTrail) -> CamReconciliationService:
    return CamReconciliationService(database, audit)


@pytest.fixture
def pool(
    database: Database,
    audit: AuditTrail,
    portfolio: dict[str, int],
    make_lease: Callable[..., Lease],
    leases: LeaseStore,
) -> tuple[int, Lease]:
    first = make_lease()
    leases.set_status(first.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP)
    created = CamPoolStore(database, audit).create(
        actor="trial",
        occurred_at=STAMP,
        property_id=portfolio["property"],
        fiscal_year=2026,
        name="CAM 2026",
        total_cents=700_000,
    )
    CamPoolStore(database, audit).allocate(
        created.id, actor="trial", occurred_at=STAMP, as_of=date(2026, 6, 1)
    )
    return created.id, first


def test_a_pool_without_an_allocation_cannot_be_reconciled(
    service: CamReconciliationService,
    database: Database,
    audit: AuditTrail,
    portfolio: dict[str, int],
) -> None:
    draft = CamPoolStore(database, audit).create(
        actor="trial",
        occurred_at=STAMP,
        property_id=portfolio["property"],
        fiscal_year=2026,
        name="CAM draft",
        total_cents=1_000,
    )
    with pytest.raises(RuleViolation):
        service.reconcile(draft.id)


def test_reconciliation_reports_the_unbilled_allocation(
    service: CamReconciliationService, pool: tuple[int, Lease]
) -> None:
    result = service.reconcile(pool[0])
    assert result.total_cents == 700_000
    assert [row.billed_cents for row in result.rows] == [0]
    assert result.rows[0].difference_cents == 700_000


def test_reconciliation_nets_billed_cam_against_the_allocation(
    service: CamReconciliationService,
    pool: tuple[int, Lease],
    database: Database,
    audit: AuditTrail,
    portfolio: dict[str, int],
    lease_charges: LeaseChargeStore,
) -> None:
    _, active_lease = pool
    lease_charges.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        charge_code_id=portfolio["cam"],
        amount_cents=50_000,
        frequency="monthly",
        start_date=date(2026, 1, 1),
    )
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    result = service.reconcile(pool[0])
    row = next(item for item in result.rows if item.lease_id == active_lease.id)
    assert row.billed_cents == 50_000
    assert row.difference_cents == row.allocated_cents - 50_000


def test_a_voided_invoice_does_not_count_as_billed(
    service: CamReconciliationService,
    pool: tuple[int, Lease],
    database: Database,
    audit: AuditTrail,
    portfolio: dict[str, int],
    lease_charges: LeaseChargeStore,
) -> None:
    _, active_lease = pool
    lease_charges.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        charge_code_id=portfolio["cam"],
        amount_cents=50_000,
        frequency="monthly",
        start_date=date(2026, 1, 1),
    )
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    store = InvoiceStore(database, audit)
    issued = store.issue(invoice.id, actor="trial", occurred_at=STAMP)
    store.set_status(issued.id, "void", actor="trial", occurred_at=STAMP)
    result = service.reconcile(pool[0])
    assert result.billed_cents == 0


def test_the_true_up_is_only_reported_until_it_is_applied(
    pool: tuple[int, Lease],
    database: Database,
    audit: AuditTrail,
    portfolio: dict[str, int],
    lease_charges: LeaseChargeStore,
) -> None:
    """The reconciliation found the difference; the true-up is what bills it."""
    _, active_lease = pool
    lease_charges.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        charge_code_id=portfolio["cam"],
        amount_cents=50_000,
        frequency="monthly",
        start_date=date(2026, 1, 1),
    )
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    invoices = InvoiceStore(database, audit)
    invoices.issue(invoice.id, actor="trial", occurred_at=STAMP)
    service = CamTrueUpService(database, audit)

    preview = service.true_up(pool[0], apply=False, actor="trial", occurred_at=STAMP)
    assert [row.applied for row in preview] == [False]
    assert preview[0].invoice_number == invoice.number
    assert invoices.get(invoice.id).total_cents == invoice.total_cents

    applied = service.true_up(pool[0], apply=True, actor="trial", occurred_at=STAMP)
    assert applied[0].applied
    difference = applied[0].difference_cents
    assert invoices.get(invoice.id).total_cents == invoice.total_cents + difference
    reasons = [item["reason"] for item in invoices.adjustments(invoice.id)]
    assert any("CAM true-up" in reason for reason in reasons)


def test_a_lease_with_no_cam_invoice_gets_a_separate_bill(
    pool: tuple[int, Lease], database: Database, audit: AuditTrail
) -> None:
    rows = CamTrueUpService(database, audit).true_up(
        pool[0], apply=True, tax_rate_bp=0, actor="trial", occurred_at=STAMP
    )
    assert rows[0].applied
    assert rows[0].difference_cents == 700_000
    assert CamReconciliationService(database, audit).reconcile(pool[0]).difference_cents == 0


def test_an_applied_true_up_clears_the_difference(
    pool: tuple[int, Lease],
    database: Database,
    audit: AuditTrail,
    portfolio: dict[str, int],
    lease_charges: LeaseChargeStore,
    service: CamReconciliationService,
) -> None:
    """After the true-up the reconciliation must read zero, not the same difference again."""
    _, active_lease = pool
    lease_charges.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        charge_code_id=portfolio["cam"],
        amount_cents=50_000,
        frequency="monthly",
        start_date=date(2026, 1, 1),
    )
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    CamTrueUpService(database, audit).true_up(pool[0], apply=True, actor="trial", occurred_at=STAMP)
    after = service.reconcile(pool[0])
    assert after.difference_cents == 0
    assert after.rows[0].true_up_cents == after.rows[0].allocated_cents - after.rows[0].billed_cents


def test_a_pool_closes_only_after_every_difference_is_settled(
    pool: tuple[int, Lease],
    database: Database,
    audit: AuditTrail,
    portfolio: dict[str, int],
    lease_charges: LeaseChargeStore,
) -> None:
    """Closing says the year is done; an unbilled difference means it is not."""
    pool_id, active_lease = pool
    lease_charges.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        charge_code_id=portfolio["cam"],
        amount_cents=50_000,
        frequency="monthly",
        start_date=date(2026, 1, 1),
    )
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    CamTrueUpService(database, audit).true_up(pool_id, apply=True, actor="trial", occurred_at=STAMP)
    store = CamPoolStore(database, audit)
    closed = store.close(pool_id, note="year done", actor="trial", occurred_at=STAMP)
    assert closed.status.value == "closed"
    assert closed.status.value == "closed"
    with pytest.raises(Conflict):
        store.close(pool_id, note="again", actor="trial", occurred_at=STAMP)
    with pytest.raises(RuleViolation):
        store.allocate(pool_id, actor="trial", occurred_at=STAMP, as_of=date(2026, 6, 1))


def test_closing_is_refused_while_a_lease_still_owes_a_difference(
    pool: tuple[int, Lease], database: Database, audit: AuditTrail
) -> None:
    """Nothing has been billed for the pool yet, so the difference is still open."""
    result = CliRunner().invoke(
        main, ["--db", database.path, "--actor", "trial", "cam", "close", str(pool[0])]
    )
    assert result.exit_code != 0
    assert "still have a CAM difference" in result.output


def test_the_property_year_adds_the_pools_together(
    pool: tuple[int, Lease], database: Database, audit: AuditTrail
) -> None:
    """The manager asks about the property, so the pools have to answer as one."""
    pool_id, _ = pool
    summary = CamYearService(database, audit).summary(property_code="P1", fiscal_year=2026)
    assert [row.pool_id for row in summary.pools] == [pool_id]
    assert summary.pools[0].total_cents == 700_000
    assert summary.pools[0].billed_cents == 0
    assert summary.pools[0].open_cents == 700_000
    assert summary.total_cents == 700_000
    assert CamYearService(database, audit).summary(property_code="P1", fiscal_year=2025).pools == ()


def test_the_property_year_names_an_unknown_property(database: Database, audit: AuditTrail) -> None:
    with pytest.raises(NotFound):
        CamYearService(database, audit).summary(property_code="NOPE", fiscal_year=2026)


def test_the_true_up_history_reads_back_by_pool_and_by_lease(
    pool: tuple[int, Lease],
    database: Database,
    audit: AuditTrail,
    portfolio: dict[str, int],
    lease_charges: LeaseChargeStore,
) -> None:
    """A true-up is a fact about a lease and a year; both ways of asking must work."""
    pool_id, active_lease = pool
    lease_charges.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        charge_code_id=portfolio["cam"],
        amount_cents=50_000,
        frequency="monthly",
        start_date=date(2026, 1, 1),
    )
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    service = CamTrueUpService(database, audit)
    service.true_up(pool_id, apply=True, actor="trial", occurred_at=STAMP)
    by_pool = service.history(pool_id=pool_id)
    by_lease = service.history(lease_code=active_lease.code)
    assert len(by_pool) == 1
    assert by_pool == by_lease
    assert by_pool[0].invoice_number == invoice.number
    assert by_pool[0].fiscal_year == 2026
    with pytest.raises(UnusableInput):
        service.history()


def test_the_recovery_report_goes_from_the_pool_cost_to_the_cash(
    database: Database, audit: AuditTrail, pool: tuple[int, Lease]
) -> None:
    """The pool is reconciled lease by lease; the manager asks how much of it came back."""
    _ = pool
    rows = CamRecoveryService(database, audit).recovery()
    assert len(rows) == 1
    row = rows[0]
    assert row.name == "CAM 2026"
    assert row.total_cents == 700_000
    assert row.allocated_cents == 700_000
    assert row.allocation_bp == 10_000
    assert row.billed_cents == 0
    assert row.billing_bp == 0
    assert row.collection_bp == 0
