"""Cash received in a window: the rows, the method filter and the totals that tie."""

from __future__ import annotations

import csv
import io
import json
from datetime import date
from pathlib import Path

import pytest
from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.errors import UnusableInput
from leasewright.io.exports import MOVEMENT_COLUMNS, cash_receipts_csv
from leasewright.models.lease import Lease
from leasewright.service.cash_receipts import CashReceiptsService, totals_by_method
from leasewright.store.payments import PaymentStore
from test_cli import run_cli, seed

STAMP = "2026-01-05T09:00:00+02:00"
ACTOR = "trial"


def _pay(
    active_lease: Lease,
    database: Database,
    audit: AuditTrail,
    *,
    received_on: date,
    amount: int,
    method: str = "bank_transfer",
) -> None:
    PaymentStore(database, audit).record(
        actor=ACTOR,
        occurred_at=STAMP,
        lease_id=active_lease.id,
        received_on=received_on,
        amount_cents=amount,
        method=method,
    )


def test_a_payment_that_was_not_applied_shows_its_remainder(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    """Nothing to apply it to, so the whole payment is still unapplied."""
    _pay(active_lease, database, audit, received_on=date(2026, 1, 10), amount=100_000)
    rows = CashReceiptsService(database, audit).receipts(
        period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    assert len(rows) == 1
    assert rows[0].amount_cents == 100_000
    assert rows[0].unapplied_cents == 100_000
    assert rows[0].lease_code == active_lease.code
    assert rows[0].method == "bank_transfer"


def test_the_window_excludes_what_falls_outside_it(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _pay(active_lease, database, audit, received_on=date(2026, 1, 10), amount=50_000)
    _pay(active_lease, database, audit, received_on=date(2026, 2, 10), amount=70_000)
    rows = CashReceiptsService(database, audit).receipts(
        period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    assert [row.amount_cents for row in rows] == [50_000]


def test_the_method_filter_narrows_the_rows(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _pay(active_lease, database, audit, received_on=date(2026, 1, 10), amount=50_000)
    _pay(
        active_lease,
        database,
        audit,
        received_on=date(2026, 1, 11),
        amount=70_000,
        method="cash",
    )
    cash_only = CashReceiptsService(database, audit).receipts(
        period_start=date(2026, 1, 1), period_end=date(2026, 1, 31), method="cash"
    )
    assert [row.amount_cents for row in cash_only] == [70_000]


def test_an_unknown_method_is_refused(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    with pytest.raises(UnusableInput):
        CashReceiptsService(database, audit).receipts(
            period_start=date(2026, 1, 1), period_end=date(2026, 1, 31), method="barter"
        )


def test_the_totals_are_the_sum_of_the_rows(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _pay(active_lease, database, audit, received_on=date(2026, 1, 10), amount=50_000)
    _pay(active_lease, database, audit, received_on=date(2026, 1, 11), amount=20_000, method="cash")
    rows = CashReceiptsService(database, audit).receipts(
        period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    totals = totals_by_method(rows)
    assert sum(received for _, received, _ in totals) == sum(row.amount_cents for row in rows)
    assert sum(unapplied for _, _, unapplied in totals) == sum(row.unapplied_cents for row in rows)


def test_the_spreadsheet_has_one_row_per_movement(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _pay(active_lease, database, audit, received_on=date(2026, 1, 10), amount=50_000)
    text = cash_receipts_csv(
        database, audit, period_start=date(2026, 1, 1), period_end=date(2026, 1, 31)
    )
    rows = list(csv.DictReader(io.StringIO(text)))
    assert list(rows[0]) == list(MOVEMENT_COLUMNS)
    assert rows[0]["movement"] == "received"
    assert rows[0]["amount_cents"] == "50000"
    assert rows[0]["reference"] == ""


def test_the_cli_prints_rows_and_totals(
    active_lease: Lease, database: Database, audit: AuditTrail
) -> None:
    _pay(active_lease, database, audit, received_on=date(2026, 1, 10), amount=50_000)
    result = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "--actor",
            ACTOR,
            "report",
            "cash-receipts",
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "bank_transfer" in result.output
    assert "500.00" in result.output


def test_the_cli_says_so_when_nothing_came_in(database: Database) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            database.path,
            "report",
            "cash-receipts",
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "nothing received" in result.output


def test_the_unapplied_cash_report_exports_a_sheet(tmp_path: Path) -> None:
    """The cash worklist is the report a person works from, so it has to leave the terminal."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    recorded = run_cli(
        runner,
        db_path,
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        "2026-02-01",
        "--amount-cents",
        "100000",
        "--method",
        "cash",
    )
    assert recorded.exit_code == 0, recorded.output
    sheet = tmp_path / "unapplied.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "unapplied-cash",
        "--as-of",
        "2026-02-01",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert "unapplied_cents" in text
    assert "100000" in text


def test_the_tenant_ledger_exports_a_sheet(tmp_path: Path) -> None:
    """The collections list goes to whoever chases the money, and they do not read terminals."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-10"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    sheet = tmp_path / "ledger.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "tenant-ledger",
        "--lease",
        "L-1",
        "--as-of",
        "2026-03-01",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert "outstanding_cents" in text
    assert number in text


def test_a_minimum_age_leaves_the_fresh_cash_out(tmp_path: Path) -> None:
    """Old cash nobody applied is the problem; yesterday's is just the day's work."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    recorded = run_cli(
        runner,
        db_path,
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        "2026-02-01",
        "--amount-cents",
        "100000",
        "--method",
        "cash",
    )
    assert recorded.exit_code == 0, recorded.output
    fresh = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "unapplied-cash",
        "--as-of",
        "2026-02-03",
        "--min-age",
        "7",
    )
    assert fresh.exit_code == 0, fresh.output
    assert json.loads(fresh.output)["rows"] == []
    old = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "unapplied-cash",
        "--as-of",
        "2026-02-20",
        "--min-age",
        "7",
    )
    assert old.exit_code == 0, old.output
    assert len(json.loads(old.output)["rows"]) == 1


def test_the_payment_list_exports_a_sheet(tmp_path: Path) -> None:
    """Reconciling a bank statement is a spreadsheet job."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    recorded = run_cli(
        runner,
        db_path,
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        "2026-02-01",
        "--amount-cents",
        "100000",
        "--method",
        "cash",
    )
    assert recorded.exit_code == 0, recorded.output
    sheet = tmp_path / "payments.csv"
    exported = run_cli(runner, db_path, "payment", "list", "--csv", str(sheet))
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert text.startswith("id,lease_code,received_on")
    assert "100000" in text
