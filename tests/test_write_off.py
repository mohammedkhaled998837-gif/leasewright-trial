"""Writing off a debt is not crediting it.

A credit note says the bill was wrong and gives money back; a write-off says the bill was
right and the money will not come. The two must not look the same afterwards: a write-off
clears what is owed and leaves what was billed alone, so the income report still shows the
rent that was earned and the bad-debt report shows the loss on its own line.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.errors import RuleViolation
from leasewright.models.lease import Lease
from leasewright.service.invoicing import InvoiceService
from leasewright.service.reports import ReportService
from leasewright.service.write_off import WriteOffService
from leasewright.store.billing import InvoiceStore
from test_cli import run_cli, seed  # the CLI harness the surface tests already use

STAMP = "2026-01-05T09:00:00+02:00"
WINDOW_START = date(2026, 1, 1)
WINDOW_END = date(2026, 1, 31)
TODAY = date(2026, 1, 20)


@pytest.fixture
def issued_invoice(
    make_lease: Callable[..., Lease], leases: Any, database: Database, audit: AuditTrail
) -> Any:
    lease = make_lease(code="L-WO", base_rent_cents=300_000)
    leases.set_status(lease.id, "active", actor="trial", occurred_at=STAMP)
    invoice = InvoiceService(database, audit).generate_for_lease(
        lease_code=lease.code, day=date(2026, 1, 10), actor="trial", occurred_at=STAMP
    )
    return InvoiceStore(database, audit).issue(invoice.id, actor="trial", occurred_at=STAMP)


def test_a_write_off_clears_the_debt_and_leaves_the_bill_alone(
    issued_invoice: Any, database: Database, audit: AuditTrail
) -> None:
    store = InvoiceStore(database, audit)
    assert store.outstanding(issued_invoice.id) == 300_000

    WriteOffService(database, audit).write_off(
        number=issued_invoice.number,
        amount_cents=120_000,
        reason="tenant absconded, collection closed",
        actor="trial",
        occurred_at=STAMP,
    )

    assert store.outstanding(issued_invoice.id) == 180_000
    assert store.by_number(issued_invoice.number).total_cents == 300_000
    report = ReportService(database, audit).bad_debt(start=WINDOW_START, end=WINDOW_END)
    assert [(row.invoice_number, row.amount_cents) for row in report.rows] == [
        (issued_invoice.number, 120_000)
    ]
    assert report.net_cents == 120_000


def test_a_write_off_above_what_is_owed_is_refused(
    issued_invoice: Any, database: Database, audit: AuditTrail
) -> None:
    with pytest.raises(RuleViolation) as caught:
        WriteOffService(database, audit).write_off(
            number=issued_invoice.number,
            amount_cents=300_001,
            reason="too much",
            actor="trial",
            occurred_at=STAMP,
        )
    assert caught.value.details.get("outstanding_cents") == 300_000
    assert ReportService(database, audit).bad_debt(start=WINDOW_START, end=WINDOW_END).rows == ()


def test_two_write_offs_cannot_together_exceed_the_debt(
    issued_invoice: Any, database: Database, audit: AuditTrail
) -> None:
    service = WriteOffService(database, audit)
    service.write_off(
        number=issued_invoice.number,
        amount_cents=200_000,
        reason="first half",
        actor="trial",
        occurred_at=STAMP,
    )
    with pytest.raises(RuleViolation):
        service.write_off(
            number=issued_invoice.number,
            amount_cents=150_000,
            reason="second half",
            actor="trial",
            occurred_at=STAMP,
        )
    assert InvoiceStore(database, audit).outstanding(issued_invoice.id) == 100_000


def test_aged_receivables_stop_showing_a_debt_that_was_written_off(
    issued_invoice: Any, database: Database, audit: AuditTrail
) -> None:
    WriteOffService(database, audit).write_off(
        number=issued_invoice.number,
        amount_cents=300_000,
        reason="uncollectible",
        actor="trial",
        occurred_at=STAMP,
    )
    rows = ReportService(database, audit).aging(as_of=TODAY)
    assert [row for row in rows if row.invoice_number == issued_invoice.number] == []


def test_reversing_a_write_off_puts_the_debt_back_on_the_books(
    issued_invoice: Any, database: Database, audit: AuditTrail
) -> None:
    service = WriteOffService(database, audit)
    service.write_off(
        number=issued_invoice.number,
        amount_cents=120_000,
        reason="collection closed",
        actor="trial",
        occurred_at=STAMP,
    )
    service.reverse(
        number=issued_invoice.number,
        reason="the tenant paid after all",
        actor="trial",
        occurred_at=STAMP,
    )
    assert InvoiceStore(database, audit).outstanding(issued_invoice.id) == 300_000
    # The recovery is a movement of its own: the debt is back on the books and the report says
    # the loss was taken back, rather than pretending neither ever happened.
    report = ReportService(database, audit).bad_debt(start=WINDOW_START, end=WINDOW_END)
    assert [(row.kind, row.amount_cents) for row in report.rows] == [
        ("write-off", 120_000),
        ("reversal", 120_000),
    ]
    assert report.net_cents == 0


def test_a_write_off_cannot_be_reversed_twice(
    issued_invoice: Any, database: Database, audit: AuditTrail
) -> None:
    service = WriteOffService(database, audit)
    service.write_off(
        number=issued_invoice.number,
        amount_cents=120_000,
        reason="collection closed",
        actor="trial",
        occurred_at=STAMP,
    )
    service.reverse(number=issued_invoice.number, reason="paid", actor="trial", occurred_at=STAMP)
    with pytest.raises(RuleViolation) as caught:
        service.reverse(
            number=issued_invoice.number, reason="paid again", actor="trial", occurred_at=STAMP
        )
    assert caught.value.details.get("number") == issued_invoice.number


def test_reversing_an_invoice_with_no_write_off_is_refused(
    issued_invoice: Any, database: Database, audit: AuditTrail
) -> None:
    with pytest.raises(RuleViolation):
        WriteOffService(database, audit).reverse(
            number=issued_invoice.number,
            reason="nothing to reverse",
            actor="trial",
            occurred_at=STAMP,
        )


def test_invoice_show_prints_the_write_off_and_why_it_came_back(tmp_path: Path) -> None:
    """An operator reading one invoice has to see the loss, not only a smaller balance."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-01-10"
    )
    assert generated.exit_code == 0, generated.output
    number = json.loads(generated.output)["invoice"]["number"]
    issued = run_cli(runner, db_path, "invoice", "issue", number)
    assert issued.exit_code == 0, issued.output
    written = run_cli(
        runner,
        db_path,
        "invoice",
        "write-off",
        number,
        "--amount-cents",
        "1000",
        "--reason",
        "collection closed",
    )
    assert written.exit_code == 0, written.output

    shown = run_cli(runner, db_path, "invoice", "show", number)
    assert shown.exit_code == 0, shown.output
    assert "write-off" in shown.output
    assert "collection closed" in shown.output

    reversed_ = run_cli(
        runner, db_path, "invoice", "write-off-reverse", number, "--reason", "paid in full"
    )
    assert reversed_.exit_code == 0, reversed_.output
    again = run_cli(runner, db_path, "invoice", "show", number)
    assert "paid in full" in again.output


def test_a_write_off_does_not_look_like_money_paid(
    issued_invoice: Any, database: Database, audit: AuditTrail
) -> None:
    """A credit note is refused when it would go below what was paid, not below what was lost.

    The adjustment check reads how much of the bill is settled. A written-off debt is not
    settled, so treating the written-off amount as applied would refuse a credit the tenant is
    owed.
    """
    WriteOffService(database, audit).write_off(
        number=issued_invoice.number,
        amount_cents=120_000,
        reason="collection closed",
        actor="trial",
        occurred_at=STAMP,
    )
    adjusted = InvoiceStore(database, audit).adjust(
        issued_invoice.id,
        amount_cents=-250_000,
        reason="the CAM was never billable",
        actor="trial",
        occurred_at=STAMP,
    )
    assert adjusted.total_cents == 50_000


def test_voiding_a_written_off_invoice_says_what_is_in_the_way(
    issued_invoice: Any, database: Database, audit: AuditTrail
) -> None:
    """The refusal is right; the reason it gives must be the reason that applies."""
    WriteOffService(database, audit).write_off(
        number=issued_invoice.number,
        amount_cents=120_000,
        reason="collection closed",
        actor="trial",
        occurred_at=STAMP,
    )
    with pytest.raises(RuleViolation) as caught:
        InvoiceStore(database, audit).set_status(
            issued_invoice.id, "void", actor="trial", occurred_at=STAMP
        )
    assert "written off" in str(caught.value)
    assert "payments" not in str(caught.value)


def test_the_bad_debt_report_shows_the_recovery_too(
    issued_invoice: Any, database: Database, audit: AuditTrail
) -> None:
    """A write-off reversed inside the window cannot simply vanish from the report.

    The report listed live losses only, so a debt written off and then recovered in the same
    month left no trace of either event: the loss and its recovery both disappeared.
    """
    service = WriteOffService(database, audit)
    service.write_off(
        number=issued_invoice.number,
        amount_cents=120_000,
        reason="collection closed",
        actor="trial",
        occurred_at="2026-01-10T09:00:00+02:00",
    )
    service.reverse(
        number=issued_invoice.number,
        reason="the tenant paid after all",
        actor="trial",
        occurred_at="2026-01-20T09:00:00+02:00",
    )
    report = ReportService(database, audit).bad_debt(start=WINDOW_START, end=WINDOW_END)
    kinds = [(row.kind, row.amount_cents) for row in report.rows]
    assert kinds == [("write-off", 120_000), ("reversal", 120_000)]
    assert report.written_off_cents == 120_000
    assert report.recovered_cents == 120_000
    assert report.net_cents == 0


def test_the_bad_debt_report_exports_a_sheet(tmp_path: Path) -> None:
    """The accountant gets the movements as a spreadsheet, not a screenshot of a table."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-01-10"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    written = run_cli(
        runner,
        db_path,
        "invoice",
        "write-off",
        number,
        "--amount-cents",
        "1000",
        "--reason",
        "collection closed",
    )
    assert written.exit_code == 0, written.output
    sheet = tmp_path / "bad-debt.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "bad-debt",
        "--from",
        "2026-12-01",
        "--to",
        "2026-12-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert "movement" in text
    assert "write-off" in text
    assert "collection closed" in text
