"""Tax on a credit note: the invoice's own rate, taken back.

A credit note reverses part of what an invoice billed, so it gives tax back at the rate that
invoice charged the day it was issued. The report is then one subtraction - the tax the
invoices charged plus the (negative) tax the credits gave back - and a rate that changed in
July cannot rewrite what January credited.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any, cast

import pytest

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.db.migration_sql import ADJUSTMENT_TAX_COLUMN
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.service.tax_summary import TaxSummaryService
from leasewright.store.billing import InvoiceStore
from leasewright.store.lease_terms import LeaseChargeStore

STAMP = "2026-01-05T09:00:00+02:00"


@pytest.fixture
def taxable_lease(make_lease: Callable[..., Lease], leases: Any) -> Lease:
    """A lease billed on one taxable charge only, so a percentage credit is a percentage."""
    created = make_lease(code="L-TAX", base_rent_cents=0)
    return cast(Lease, leases.set_status(created.id, "active", actor="trial", occurred_at=STAMP))


@pytest.fixture
def taxable_invoice(
    taxable_lease: Lease,
    database: Database,
    audit: AuditTrail,
    portfolio: dict[str, int],
    lease_charges: LeaseChargeStore,
) -> Any:
    """January: 50,000 of taxable CAM, taxed at 10%, so 5,000 tax and 55,000 total."""
    lease_charges.add(
        actor="trial",
        occurred_at=STAMP,
        lease_id=taxable_lease.id,
        charge_code_id=portfolio["cam"],
        amount_cents=50_000,
        frequency="monthly",
        start_date=date(2026, 1, 1),
    )
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=taxable_lease.code,
        day=date(2026, 1, 10),
        actor="trial",
        occurred_at=STAMP,
        tax_rate_bp=1_000,
    )
    return InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)


def summary_row(database: Database, audit: AuditTrail, month: str) -> Any:
    rows = TaxSummaryService(database, audit).summary(
        period_start=date(2026, 1, 1), period_end=date(2026, 12, 31)
    )
    return next(row for row in rows if row.month == month)


def test_crediting_the_whole_invoice_leaves_no_tax_and_no_net(
    taxable_invoice: Any, database: Database, audit: AuditTrail
) -> None:
    InvoiceStore(database, audit).adjust(
        taxable_invoice.id,
        amount_cents=-55_000,
        reason="billed twice; credited in full",
        actor="trial",
        occurred_at=STAMP,
    )
    row = summary_row(database, audit, "2026-01")
    assert row.tax_cents == 0
    assert row.taxable_cents == 0
    assert row.total_cents == 0


def test_a_gross_credit_reduces_the_base_and_tax(
    taxable_invoice: Any, database: Database, audit: AuditTrail
) -> None:
    InvoiceStore(database, audit).adjust(
        taxable_invoice.id,
        amount_cents=-15_000,
        reason="150.00 including tax was overbilled",
        actor="trial",
        occurred_at=STAMP,
    )
    row = summary_row(database, audit, "2026-01")
    assert row.tax_cents == 3_636
    assert row.taxable_cents == 36_364
    assert row.total_cents == 40_000


def test_a_credit_keeps_the_rate_the_invoice_charged_not_todays(
    taxable_invoice: Any,
    taxable_lease: Lease,
    database: Database,
    audit: AuditTrail,
) -> None:
    """The rate is 20% by the time the credit is raised; January's credit stays at 10%."""
    february = InvoiceService(database, audit).generate_for_lease(
        lease_code=taxable_lease.code,
        day=date(2026, 2, 10),
        actor="trial",
        occurred_at=STAMP,
        tax_rate_bp=2_000,
    )
    assert february.tax_cents == 10_000
    InvoiceStore(database, audit).issue(february.id, actor="trial", occurred_at=STAMP)

    InvoiceStore(database, audit).adjust(
        taxable_invoice.id,
        amount_cents=-15_000,
        reason="150.00 including tax was overbilled",
        actor="trial",
        occurred_at=STAMP,
    )
    january = summary_row(database, audit, "2026-01")
    assert january.tax_cents == 3_636
    assert summary_row(database, audit, "2026-02").tax_cents == 10_000


def test_the_backfill_gives_an_existing_credit_the_tax_its_invoice_charged(
    taxable_invoice: Any, database: Database, audit: AuditTrail
) -> None:
    """The column arrives with a backfill, because credits already on the books have no tax."""
    store = InvoiceStore(database, audit)
    store.adjust(
        taxable_invoice.id,
        amount_cents=-15_000,
        reason="credit raised before the column existed",
        actor="trial",
        occurred_at=STAMP,
        tax_cents=0,
    )
    database.execute("ALTER TABLE invoice_adjustments DROP COLUMN tax_cents")
    database.execute("ALTER TABLE invoice_adjustments DROP COLUMN taxable_cents")
    for statement in ADJUSTMENT_TAX_COLUMN:
        database.execute(statement)
    row = database.query_one("SELECT tax_cents FROM invoice_adjustments")
    assert row is not None
    assert row["tax_cents"] == -1_500


def test_the_backfill_never_credits_more_tax_than_the_invoice_charged(
    taxable_invoice: Any, database: Database, audit: AuditTrail
) -> None:
    store = InvoiceStore(database, audit)
    store.adjust(
        taxable_invoice.id,
        amount_cents=-40_000,
        reason="first credit",
        actor="trial",
        occurred_at=STAMP,
        tax_cents=0,
    )
    store.adjust(
        taxable_invoice.id,
        amount_cents=-15_000,
        reason="second credit",
        actor="trial",
        occurred_at=STAMP,
        tax_cents=0,
    )
    database.execute("ALTER TABLE invoice_adjustments DROP COLUMN tax_cents")
    database.execute("ALTER TABLE invoice_adjustments DROP COLUMN taxable_cents")
    for statement in ADJUSTMENT_TAX_COLUMN:
        database.execute(statement)
    credited = database.scalar("SELECT sum(tax_cents) FROM invoice_adjustments")
    assert credited == -5_000
