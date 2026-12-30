"""Every counter the report claims is bumped by the work it counts.

`admin metrics` lists seven counters and the runbook tells an operator to watch them. Five
of them were declared and never bumped: the table showed zeros for letters, renewals, CAM
true-ups, percentage rent and errors no matter how much of that work the install did, which
is worse than having no counter at all.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from leasewright.audit import AuditTrail
from leasewright.calendar_math import Period
from leasewright.db.connection import Database
from leasewright.domain.dunning import DEFAULT_LADDER
from leasewright.error_journal import ErrorJournal
from leasewright.metrics import (
    CAM_TRUE_UPS,
    ERRORS_RECORDED,
    LETTERS_SENT,
    PERCENTAGE_RENT_BILLED,
    RENEWALS_EXERCISED,
    Counters,
)
from leasewright.models.enums import LeaseStatus, OptionKind
from leasewright.models.lease import Lease
from leasewright.service.cam_true_up import CamTrueUpService
from leasewright.service.invoicing import InvoiceService
from leasewright.service.letters import LetterService
from leasewright.service.percentage_rent_billing import PercentageRentBillingService
from leasewright.service.renewals import RenewalService
from leasewright.store.billing import InvoiceStore
from leasewright.store.cam import CamPoolStore
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.lease_terms import LeaseChargeStore
from leasewright.store.leases import LeaseStore
from leasewright.store.options import OptionStore
from leasewright.store.percentage_rent import PercentageRentStore

STAMP = "2026-01-01T09:00:00+02:00"
WINDOW = Period(date(2026, 7, 1), date(2026, 9, 30))


def counted(database: Database, audit: AuditTrail, name: str) -> int:
    return {item.name: item.value for item in Counters(database, audit).all()}.get(name, 0)


def test_a_dunning_letter_is_counted(
    database: Database, audit: AuditTrail, active_lease: Lease
) -> None:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    LetterService(database, audit).build(
        invoice_number=invoice.number, level=1, as_of=date(2026, 3, 20), ladder=DEFAULT_LADDER
    )
    assert counted(database, audit, LETTERS_SENT) == 1


def test_an_exercised_renewal_is_counted(
    database: Database, audit: AuditTrail, active_lease: Lease
) -> None:
    option = OptionStore(database, audit).add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        kind=OptionKind.RENEWAL,
        window=WINDOW,
        notice_days=90,
    )
    RenewalService(database, audit).renew(
        lease_code=active_lease.code,
        on=date(2026, 7, 1),
        end_date=date(2027, 12, 31),
        actor="trial",
        occurred_at=STAMP,
        option_id=option.id,
    )
    assert counted(database, audit, RENEWALS_EXERCISED) == 1


def test_an_applied_cam_true_up_is_counted(
    database: Database,
    audit: AuditTrail,
    portfolio: dict[str, int],
    make_lease: Callable[..., Lease],
    lease_charges: LeaseChargeStore,
    leases: LeaseStore,
) -> None:
    lease = make_lease()
    leases.set_status(lease.id, LeaseStatus.ACTIVE, actor="trial", occurred_at=STAMP)
    pool = CamPoolStore(database, audit).create(
        actor="trial",
        occurred_at=STAMP,
        property_id=portfolio["property"],
        fiscal_year=2026,
        name="CAM 2026",
        total_cents=700_000,
    )
    CamPoolStore(database, audit).allocate(
        pool.id, actor="trial", occurred_at=STAMP, as_of=date(2026, 6, 1)
    )
    lease_charges.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=lease.id,
        charge_code_id=portfolio["cam"],
        amount_cents=50_000,
        frequency="monthly",
        start_date=date(2026, 1, 1),
    )
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    rows = CamTrueUpService(database, audit).true_up(
        pool.id, apply=True, actor="trial", occurred_at=STAMP
    )
    assert [row.applied for row in rows] == [True]
    assert counted(database, audit, CAM_TRUE_UPS) == 1


def test_a_billed_percentage_rent_year_is_counted(
    database: Database, audit: AuditTrail, active_lease: Lease
) -> None:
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
        lease_id=active_lease.id,
        breakpoint_cents=10_000_000,
        rate_bp=600,
        lease_year_start_month=1,
    )
    store.record_sales(
        actor="trial",
        occurred_at=STAMP,
        lease_id=active_lease.id,
        period=Period(date(2026, 1, 1), date(2026, 6, 30)),
        gross_sales_cents=12_000_000,
    )
    PercentageRentBillingService(database, audit).bill(
        lease_code=active_lease.code,
        day=date(2026, 7, 1),
        apply=True,
        actor="trial",
        occurred_at=STAMP,
    )
    assert counted(database, audit, PERCENTAGE_RENT_BILLED) == 1


def test_a_journalled_crash_is_counted(database: Database, audit: AuditTrail) -> None:
    ErrorJournal(database, audit).record(
        occurred_at=STAMP,
        command="lease show",
        error_code="RuntimeError",
        message="boom",
    )
    assert counted(database, audit, ERRORS_RECORDED) == 1
