"""Income by charge code and the deposit liability it is not part of."""

from __future__ import annotations

from datetime import date

import pytest

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.models.lease import Lease
from leasewright.models.portfolio import ChargeCode
from leasewright.service.income import IncomeService
from leasewright.service.invoicing import InvoiceService
from leasewright.service.portfolio_reports import PortfolioReportService
from leasewright.store.billing import InvoiceStore
from leasewright.store.deposits import DepositStore
from leasewright.store.lease_terms import AbatementStore
from leasewright.store.leases import LeaseStore

STAMP = "2026-01-10T09:00:00+02:00"


@pytest.fixture
def income(database: Database, audit: AuditTrail) -> IncomeService:
    return IncomeService(database, audit)


@pytest.fixture
def billed(active_lease: Lease, database: Database, audit: AuditTrail) -> Lease:
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)
    return active_lease


def test_billed_rent_shows_up_under_its_charge_code(
    income: IncomeService, billed: Lease, charge_codes: dict[int, ChargeCode]
) -> None:
    rows = income.by_charge_code(period_start=date(2026, 1, 1), period_end=date(2026, 1, 31))
    rent_code = next(code for code in charge_codes.values() if code.kind == "rent")
    row = next(row for row in rows if row.charge_code == rent_code.code)
    assert row.line_count >= 1
    assert row.total_cents > 0
    assert row.total_cents == row.taxable_cents + row.exempt_cents


def test_a_window_before_the_lease_was_billed_is_empty(
    income: IncomeService, billed: Lease
) -> None:
    rows = income.by_charge_code(period_start=date(2025, 1, 1), period_end=date(2025, 1, 31))
    assert rows == []


def test_a_backwards_window_is_refused(income: IncomeService) -> None:
    with pytest.raises(ValueError):
        income.by_charge_code(period_start=date(2026, 2, 1), period_end=date(2026, 1, 1))


def test_the_monthly_split_adds_up_to_the_charge_code_total(
    income: IncomeService, billed: Lease
) -> None:
    rows = income.by_charge_code(period_start=date(2026, 1, 1), period_end=date(2026, 12, 31))
    months = income.monthly(period_start=date(2026, 1, 1), period_end=date(2026, 12, 31))
    assert sum(amount for _, amount in months) == sum(row.total_cents for row in rows)
    assert months[0][0] == "2026-01"


def test_a_void_invoice_never_counts_as_income(
    income: IncomeService, billed: Lease, database: Database, audit: AuditTrail
) -> None:
    store = InvoiceStore(database, audit)
    open_invoice = next(
        invoice for invoice in store.all(lease_id=billed.id) if invoice.status != "void"
    )
    store.set_status(open_invoice.id, "void", actor="trial", occurred_at=STAMP)
    rows = income.by_charge_code(period_start=date(2026, 1, 1), period_end=date(2026, 12, 31))
    assert rows == []


def test_the_deposit_liability_lists_only_what_is_still_held(
    billed: Lease, deposits: DepositStore, database: Database, audit: AuditTrail
) -> None:
    deposits.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=billed.id,
        kind="held",
        amount_cents=600_000,
        occurred_on=date(2026, 1, 1),
    )
    rows = PortfolioReportService(database, audit).deposit_liability()
    assert [row.lease_code for row in rows] == [billed.code]
    assert rows[0].balance_cents == 600_000

    leases = LeaseStore(database, audit)
    leases.terminate(
        billed.id,
        terminated_on=date(2026, 6, 30),
        reason="tenant relocated",
        actor="trial",
        occurred_at=STAMP,
    )
    deposits.record(
        actor="trial",
        occurred_at=STAMP,
        lease_id=billed.id,
        kind="refund",
        amount_cents=600_000,
        occurred_on=date(2026, 6, 30),
    )
    assert PortfolioReportService(database, audit).deposit_liability() == []


def test_concessions_list_running_windows_with_their_days(
    billed: Lease, database: Database, audit: AuditTrail
) -> None:
    AbatementStore(database, audit).create(
        actor="trial",
        occurred_at=STAMP,
        lease_id=billed.id,
        start_date=date(2026, 2, 1),
        end_date=date(2026, 2, 28),
        percent_bp=10_000,
        reason="fit-out",
    )
    rows = PortfolioReportService(database, audit).concessions(as_of=date(2026, 2, 1))
    assert [row.lease_code for row in rows] == [billed.code]
    assert rows[0].days == 28
    assert rows[0].percent_bp == 10_000

    # A window that has already run out is history, not a running concession.
    assert PortfolioReportService(database, audit).concessions(as_of=date(2026, 3, 1)) == []
