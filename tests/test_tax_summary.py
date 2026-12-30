"""Tax charged per month and property, read from the invoices that charged it."""

from __future__ import annotations

import csv
import io
from datetime import date

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.errors import UnusableInput
from leasewright.io.exports import TAX_COLUMNS, tax_summary_csv
from leasewright.models.lease import Lease
from leasewright.models.portfolio import ChargeCode
from leasewright.service.invoicing import InvoiceService
from leasewright.service.tax_summary import TaxSummaryService
from leasewright.store.billing import InvoiceStore
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.lease_terms import LeaseChargeStore

STAMP = "2026-01-05T09:00:00+02:00"
ACTOR = "trial"


def _taxed_invoice(
    active_lease: Lease,
    database: Database,
    audit: AuditTrail,
    codes: dict[str, ChargeCode],
    *,
    day: date,
    tax_rate_bp: int,
) -> str:
    """An invoice with one taxable CAM charge on top of its base rent."""
    charges = LeaseChargeStore(database, audit)
    if not charges.all(active_lease.id):
        charges.add(
            actor=ACTOR,
            occurred_at=STAMP,
            lease_id=active_lease.id,
            charge_code_id=codes["CAM"].id,
            amount_cents=100_000,
            frequency="monthly",
            start_date=date(2026, 1, 1),
        )
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=active_lease.code,
        day=day,
        actor=ACTOR,
        occurred_at=STAMP,
        tax_rate_bp=tax_rate_bp,
    )
    InvoiceStore(database, audit).issue(invoice.id, actor=ACTOR, occurred_at=STAMP)
    return invoice.number


def _codes(database: Database, audit: AuditTrail) -> dict[str, ChargeCode]:
    return {code.code: code for code in ChargeCodeStore(database, audit).all()}


def test_the_summary_reports_tax_the_invoice_charged(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _taxed_invoice(
        active_lease,
        database,
        audit,
        _codes(database, audit),
        day=date(2026, 1, 15),
        tax_rate_bp=1400,
    )
    rows = TaxSummaryService(database, audit).summary(
        period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    assert len(rows) == 1
    row = rows[0]
    assert row.month == "2026-01"
    assert row.invoices == 1
    assert row.taxable_cents == 100_000
    assert row.tax_cents == 14_000
    assert row.rate_bp == 1400
    assert row.total_cents == 300_000 + 100_000 + 14_000


def test_a_later_rate_change_does_not_rewrite_an_earlier_month(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    codes = _codes(database, audit)
    _taxed_invoice(active_lease, database, audit, codes, day=date(2026, 1, 15), tax_rate_bp=1400)
    _taxed_invoice(active_lease, database, audit, codes, day=date(2026, 2, 15), tax_rate_bp=2000)
    rows = TaxSummaryService(database, audit).summary(
        period_start=date(2026, 1, 1), period_end=date(2026, 2, 28)
    )
    by_month = {row.month: row for row in rows}
    assert by_month["2026-01"].tax_cents == 14_000
    assert by_month["2026-02"].tax_cents == 20_000


def test_a_void_invoice_never_counts(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    number = _taxed_invoice(
        active_lease,
        database,
        audit,
        _codes(database, audit),
        day=date(2026, 1, 15),
        tax_rate_bp=1400,
    )
    store = InvoiceStore(database, audit)
    store.set_status(store.by_number(number).id, "void", actor=ACTOR, occurred_at=STAMP)
    rows = TaxSummaryService(database, audit).summary(
        period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    assert rows == []


def test_the_window_is_refused_when_it_runs_backwards(
    database: Database, audit: AuditTrail
) -> None:
    with pytest.raises(UnusableInput):
        TaxSummaryService(database, audit).summary(
            period_start=date(2026, 2, 1), period_end=date(2026, 1, 1)
        )


def test_the_spreadsheet_has_one_row_per_month_and_property(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _taxed_invoice(
        active_lease,
        database,
        audit,
        _codes(database, audit),
        day=date(2026, 1, 15),
        tax_rate_bp=1400,
    )
    text = tax_summary_csv(
        database, audit, period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    rows = list(csv.DictReader(io.StringIO(text)))
    assert list(rows[0]) == list(TAX_COLUMNS)
    assert rows[0]["month"] == "2026-01"
    assert rows[0]["tax_cents"] == "14000"
    assert rows[0]["rate_bp"] == "1400"


def test_the_cli_prints_the_summary(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _taxed_invoice(
        active_lease,
        database,
        audit,
        _codes(database, audit),
        day=date(2026, 1, 15),
        tax_rate_bp=1400,
    )
    result = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "--actor",
            ACTOR,
            "report",
            "tax-summary",
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "2026-01" in result.output
    assert "14.00%" in result.output


def test_the_cli_says_so_when_nothing_was_billed(database: Database) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "report",
            "tax-summary",
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "nothing billed" in result.output
