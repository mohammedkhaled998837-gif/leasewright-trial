"""Report commands: the answers they give and the sheets they write."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner

from leasewright.cli.context import AppContext
from test_cli import run_cli, seed


def test_the_arrears_report_takes_a_minimum_lateness(tmp_path: Path) -> None:
    """The escalation list is the late ones, not everyone who owes a penny."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    late = run_cli(
        runner, db_path, "--json", "report", "arrears", "--as-of", "2026-06-30", "--min-days", "90"
    )
    assert late.exit_code == 0, late.output
    assert len(json.loads(late.output)["rows"]) == 1
    fresh = run_cli(
        runner, db_path, "--json", "report", "arrears", "--as-of", "2026-06-30", "--min-days", "200"
    )
    assert fresh.exit_code == 0, fresh.output
    assert json.loads(fresh.output)["rows"] == []


def test_the_arrears_add_up_per_property(tmp_path: Path) -> None:
    """The portfolio arrears by building is the number a review opens with."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    result = run_cli(
        runner, db_path, "--json", "report", "arrears", "--as-of", "2026-06-30", "--by-property"
    )
    assert result.exit_code == 0, result.output
    assert [(row["key"], row["rows"]) for row in json.loads(result.output)] == [("P1", 1)]


def test_the_ledger_states_every_posting_line_and_its_account(tmp_path: Path) -> None:
    """An accountant posts lines, not report totals, so the export is one row per line."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "add",
        "L-1",
        "--charge-code",
        "CAM",
        "--amount-cents",
        "45000",
        "--frequency",
        "monthly",
        "--start",
        "2026-01-01",
    )
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-03-01")
    run_cli(runner, db_path, "invoice", "issue-all")
    result = run_cli(
        runner, db_path, "--json", "report", "ledger", "--from", "2026-01-01", "--to", "2026-12-31"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    codes = sorted(row["charge_code"] for row in payload["rows"])
    assert codes == ["CAM", "RENT"]
    rent_line = next(row for row in payload["rows"] if row["charge_code"] == "RENT")
    assert rent_line["lease_code"] == "L-1"
    assert rent_line["tenant"] == "Acme Ltd"
    assert rent_line["amount_cents"] == 300000
    totals = {total["charge_code"]: total["amount_cents"] for total in payload["totals"]}
    assert totals["RENT"] == 300000
    assert totals["CAM"] == 45000
    sheet = tmp_path / "ledger.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "ledger",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("invoice_number,issue_date,status")


def test_the_ledger_states_the_window_per_account(tmp_path: Path) -> None:
    """A ledger posts tax on the taxable lines only, so an account total keeps them apart."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "add",
        "L-1",
        "--charge-code",
        "CAM",
        "--amount-cents",
        "45000",
        "--frequency",
        "monthly",
        "--start",
        "2026-01-01",
    )
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-03-01")
    run_cli(runner, db_path, "invoice", "issue-all")
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "ledger",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-account",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    accounts = {row["charge_code"]: row for row in payload["accounts"]}
    assert accounts["RENT"]["amount_cents"] == 300000
    assert accounts["CAM"]["amount_cents"] == 45000
    assert payload["amount_cents"] == 345000
    for row in payload["accounts"]:
        assert row["taxable_cents"] + row["exempt_cents"] == row["amount_cents"]
    sheet = tmp_path / "accounts.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "ledger",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-account",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("charge_code,lines,amount_cents")


def test_a_charge_stopped_by_date_no_longer_reaches_the_next_invoice(tmp_path: Path) -> None:
    """Ending a charge is a change to the term, so what it billed before must survive it."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "add",
        "L-1",
        "--charge-code",
        "CAM",
        "--amount-cents",
        "50000",
        "--frequency",
        "monthly",
        "--start",
        "2026-01-01",
    )
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-02-10")
    run_cli(runner, db_path, "invoice", "issue-all")
    stopped = run_cli(
        runner,
        db_path,
        "--json",
        "lease",
        "charge",
        "end",
        "L-1",
        "--charge-code",
        "CAM",
        "--on",
        "2026-02-28",
    )
    assert stopped.exit_code == 0, stopped.output
    assert json.loads(stopped.output)["end_date"] == "2026-02-28"
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-04-10")
    run_cli(runner, db_path, "invoice", "issue-all")
    february = run_cli(
        runner, db_path, "--json", "report", "ledger", "--from", "2026-02-01", "--to", "2026-02-28"
    )
    codes = [row["charge_code"] for row in json.loads(february.output)["rows"]]
    assert "CAM" in codes
    april = run_cli(
        runner, db_path, "--json", "report", "ledger", "--from", "2026-04-01", "--to", "2026-04-30"
    )
    codes = [row["charge_code"] for row in json.loads(april.output)["rows"]]
    assert codes == ["RENT"]


def test_a_billing_run_can_stop_at_a_property(tmp_path: Path) -> None:
    """A property whose roll is not ready must not hold up the others, nor be billed twice."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "property",
        "create",
        "--code",
        "P2",
        "--name",
        "Annex",
        "--street",
        "2 Main",
        "--city",
        "Springfield",
        "--country-code",
        "US",
    )
    run_cli(
        runner,
        db_path,
        "unit",
        "create",
        "--property",
        "P2",
        "--code",
        "B-1",
        "--area-milli-sqm",
        "90000",
        "--market-rent-cents",
        "200000",
    )
    run_cli(runner, db_path, "party", "create", "--code", "T2", "--legal-name", "Beta Ltd")
    run_cli(
        runner,
        db_path,
        "lease",
        "create",
        "--code",
        "L-2",
        "--property",
        "P2",
        "--unit",
        "B-1",
        "--tenant",
        "T2",
        "--start",
        "2026-01-01",
        "--end",
        "2026-12-31",
        "--base-rent-cents",
        "200000",
    )
    run_cli(runner, db_path, "lease", "activate", "L-2")
    result = run_cli(
        runner,
        db_path,
        "--json",
        "invoice",
        "generate-all",
        "--day",
        "2026-02-10",
        "--property",
        "P2",
    )
    assert result.exit_code == 0, result.output
    invoices = json.loads(result.output)["invoices"]
    assert len(invoices) == 1
    run_cli(runner, db_path, "invoice", "issue-all")
    ledger = run_cli(
        runner, db_path, "--json", "report", "ledger", "--from", "2026-02-01", "--to", "2026-02-28"
    )
    leases = {row["lease_code"] for row in json.loads(ledger.output)["rows"]}
    assert leases == {"L-2"}


def test_a_charge_is_revised_from_a_date_with_no_gap_between_the_two_amounts(
    tmp_path: Path,
) -> None:
    """The old amount must run up to the day before, or the lease stops billing for a month."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "add",
        "L-1",
        "--charge-code",
        "CAM",
        "--amount-cents",
        "50000",
        "--frequency",
        "monthly",
        "--start",
        "2026-01-01",
    )
    revised = run_cli(
        runner,
        db_path,
        "--json",
        "lease",
        "charge",
        "revise",
        "L-1",
        "--charge-code",
        "CAM",
        "--amount-cents",
        "55000",
        "--on",
        "2026-07-01",
    )
    assert revised.exit_code == 0, revised.output
    payload = json.loads(revised.output)
    assert payload["previous"]["amount_cents"] == 50000
    assert payload["previous"]["end_date"] == "2026-06-30"
    assert payload["current"]["amount_cents"] == 55000
    assert payload["current"]["start_date"] == "2026-07-01"
    assert payload["current"]["end_date"] is None
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-06-10")
    run_cli(runner, db_path, "invoice", "issue-all")
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-07-10")
    run_cli(runner, db_path, "invoice", "issue-all")
    june = run_cli(
        runner, db_path, "--json", "report", "ledger", "--from", "2026-06-01", "--to", "2026-06-30"
    )
    july = run_cli(
        runner, db_path, "--json", "report", "ledger", "--from", "2026-07-01", "--to", "2026-07-31"
    )
    june_cam = [row for row in json.loads(june.output)["rows"] if row["charge_code"] == "CAM"]
    july_cam = [row for row in json.loads(july.output)["rows"] if row["charge_code"] == "CAM"]
    assert [row["amount_cents"] for row in june_cam] == [50000]
    assert [row["amount_cents"] for row in july_cam] == [55000]


def test_the_arrears_are_spread_across_the_ageing_buckets(tmp_path: Path) -> None:
    """A total hides how old the money is; the oldest bucket is what a call is about."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    issued = run_cli(runner, db_path, "--json", "invoice", "generate-all", "--day", "2026-02-10")
    for invoice in json.loads(issued.output)["invoices"]:
        run_cli(runner, db_path, "invoice", "issue", invoice["number"])
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "arrears",
        "--as-of",
        "2026-04-15",
        "--aging",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    lease = payload["leases"][0]
    assert lease["lease_code"] == "L-1"
    assert lease["buckets"]["31-60"] == 300000
    assert lease["buckets"]["current"] == 0
    assert lease["total_cents"] == 300000
    assert payload["buckets"]["31-60"] == 300000
    sheet = tmp_path / "arrears-aging.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "arrears",
        "--as-of",
        "2026-04-15",
        "--aging",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["late_60_cents"] == "300000"
    assert rows[0]["total_cents"] == "300000"


def test_the_same_invoice_moves_to_the_oldest_bucket_as_it_ages(tmp_path: Path) -> None:
    """The bucket follows the date the report is run for, not the date the invoice was raised."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    issued = run_cli(runner, db_path, "--json", "invoice", "generate-all", "--day", "2026-02-10")
    for invoice in json.loads(issued.output)["invoices"]:
        run_cli(runner, db_path, "invoice", "issue", invoice["number"])
    later = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "arrears",
        "--as-of",
        "2026-07-15",
        "--aging",
    )
    buckets = json.loads(later.output)["leases"][0]["buckets"]
    assert buckets["90+"] == 300000
    assert buckets["31-60"] == 0


def test_unapplied_cash_is_grouped_by_the_lease_it_arrived_against(tmp_path: Path) -> None:
    """One call settles every payment on a lease, so the worklist is per tenant not per payment."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    for amount in ("100000", "50000"):
        run_cli(
            runner,
            db_path,
            "payment",
            "record",
            "--lease",
            "L-1",
            "--amount-cents",
            amount,
            "--received-on",
            "2026-02-01",
            "--method",
            "bank_transfer",
            "--no-apply",
        )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "unapplied-cash",
        "--as-of",
        "2026-02-20",
        "--by-lease",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    lease = payload["leases"][0]
    assert lease["lease_code"] == "L-1"
    assert lease["payments"] == 2
    assert lease["unapplied_cents"] == 150000
    assert lease["oldest_days"] == 19
    assert lease["needs_chasing"] is False
    assert payload["unapplied_cents"] == 150000


def test_unapplied_cash_a_month_old_is_marked_for_chasing(tmp_path: Path) -> None:
    """Cash nobody has applied for a month is what turns into a refund argument."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "payment",
        "record",
        "--lease",
        "L-1",
        "--amount-cents",
        "100000",
        "--received-on",
        "2026-02-01",
        "--method",
        "bank_transfer",
        "--no-apply",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "unapplied-cash",
        "--as-of",
        "2026-03-15",
        "--by-lease",
    )
    payload = json.loads(result.output)
    assert payload["leases"][0]["oldest_days"] == 42
    assert payload["leases"][0]["needs_chasing"] is True
    sheet = tmp_path / "unapplied.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "unapplied-cash",
        "--as-of",
        "2026-03-15",
        "--by-lease",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["lease_code"] == "L-1"
    assert rows[0]["oldest_days"] == "42"


def test_the_forecast_puts_each_invoice_in_the_week_it_falls_due(tmp_path: Path) -> None:
    """What is coming and when, which the cash position cannot say because it reads today."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    issued = run_cli(runner, db_path, "--json", "invoice", "generate-all", "--day", "2026-02-10")
    for invoice in json.loads(issued.output)["invoices"]:
        run_cli(runner, db_path, "invoice", "issue", invoice["number"])
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "cash-forecast",
        "--as-of",
        "2026-02-20",
        "--weeks",
        "4",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert len(payload["weeks"]) == 4
    assert payload["expected_cents"] == 300000
    assert payload["weeks"][0]["overdue_cents"] == 0
    assert payload["weeks"][0]["due_cents"] == 0
    assert payload["weeks"][1]["due_cents"] == 300000
    assert payload["beyond_cents"] == 0


def test_money_already_past_due_sits_in_the_first_week(tmp_path: Path) -> None:
    """The first week is the money being chased now, so it carries the arrears."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    issued = run_cli(runner, db_path, "--json", "invoice", "generate-all", "--day", "2026-02-10")
    for invoice in json.loads(issued.output)["invoices"]:
        run_cli(runner, db_path, "invoice", "issue", invoice["number"])
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "cash-forecast",
        "--as-of",
        "2026-04-01",
        "--weeks",
        "4",
    )
    payload = json.loads(result.output)
    assert payload["weeks"][0]["overdue_cents"] == 300000
    assert payload["overdue_cents"] == 300000
    sheet = tmp_path / "forecast.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "cash-forecast",
        "--as-of",
        "2026-04-01",
        "--weeks",
        "4",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["overdue_cents"] == "300000"
    assert len(rows) == 4


def test_an_application_put_against_the_wrong_invoice_is_taken_back(tmp_path: Path) -> None:
    """A wrong match leaves the tenant looking settled on a bill they still owe."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    issued = run_cli(runner, db_path, "--json", "invoice", "generate-all", "--day", "2026-02-10")
    for invoice in json.loads(issued.output)["invoices"]:
        run_cli(runner, db_path, "invoice", "issue", invoice["number"])
    paid = run_cli(
        runner,
        db_path,
        "--json",
        "payment",
        "record",
        "--lease",
        "L-1",
        "--amount-cents",
        "300000",
        "--received-on",
        "2026-03-01",
        "--method",
        "bank_transfer",
    )
    payment_id = json.loads(paid.output)["payment"]["id"]
    run_cli(runner, db_path, "payment", "apply", str(payment_id))
    listed = run_cli(runner, db_path, "--json", "payment", "applications", str(payment_id))
    application_id = json.loads(listed.output)["applications"][0]["id"]
    with patch.object(AppContext, "stamp", return_value="2026-04-16T10:00:00+02:00"):
        undone = run_cli(
            runner,
            db_path,
            "--json",
            "payment",
            "unapply",
            str(application_id),
            "--reason",
            "matched to the wrong period",
        )
    assert undone.exit_code == 0, undone.output
    record = json.loads(undone.output)
    assert record["unapplied_cents"] == 300000
    after = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "arrears",
        "--as-of",
        "2026-04-15",
    )
    assert json.loads(after.output)["rows"] == []
    current = run_cli(runner, db_path, "--json", "report", "arrears", "--as-of", "2026-04-16")
    assert json.loads(current.output)["rows"][0]["outstanding_cents"] == 300000


def test_the_ledger_is_stated_per_property_too(tmp_path: Path) -> None:
    """A posting run is reconciled one property at a time, so the window needs that cut."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-02-10")
    run_cli(runner, db_path, "invoice", "issue-all")
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "ledger",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["properties"][0]["property_code"] == "P1"
    assert payload["properties"][0]["lines"] == 1
    assert payload["amount_cents"] == 300000
    sheet = tmp_path / "ledger-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "ledger",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["amount_cents"] == "300000"


def test_the_unapplied_cash_is_added_up_per_property(tmp_path: Path) -> None:
    """The chase starts where the money sits, so the property holding the most has to lead."""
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
        "75000",
        "--method",
        "bank_transfer",
        "--no-apply",
    )
    assert recorded.exit_code == 0, recorded.output
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "unapplied-cash",
        "--as-of",
        "2026-06-01",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["property_code"] == "P1"
    assert payload[0]["payments"] == 1
    assert payload[0]["unapplied_cents"] == 75000
    assert payload[0]["oldest_days"] == 120
    sheet = tmp_path / "unapplied-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "unapplied-cash",
        "--as-of",
        "2026-06-01",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["unapplied_cents"] == "75000"


def test_the_arrears_are_added_up_per_tenant(tmp_path: Path) -> None:
    """A tenant is the party the office calls, so the arrears have to be read per tenant too."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    result = run_cli(
        runner, db_path, "--json", "report", "arrears", "--as-of", "2026-06-01", "--by-tenant"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["key"] == "Acme Ltd"
    assert payload[0]["rows"] == 1
    assert payload[0]["total"] > 0
    sheet = tmp_path / "arrears-by-tenant.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "arrears",
        "--as-of",
        "2026-06-01",
        "--by-tenant",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["key"] == "Acme Ltd"


def test_the_ledger_is_stated_per_tenant_too(tmp_path: Path) -> None:
    """A tenant holding several leases is one statement, so the window needs that cut."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-02-10")
    run_cli(runner, db_path, "invoice", "issue-all")
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "ledger",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-tenant",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["tenant"] == "Acme Ltd"
    assert payload[0]["lines"] == 1
    assert payload[0]["amount_cents"] == 300000
    sheet = tmp_path / "ledger-by-tenant.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "ledger",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-tenant",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["amount_cents"] == "300000"


def test_the_unapplied_cash_is_added_up_per_method(tmp_path: Path) -> None:
    """Which method leaves cash unapplied is the first question, so the cut has to exist."""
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
        "50000",
        "--method",
        "cheque",
        "--no-apply",
    )
    assert recorded.exit_code == 0, recorded.output
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "unapplied-cash",
        "--as-of",
        "2026-06-01",
        "--by-method",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["method"] == "cheque"
    assert payload[0]["payments"] == 1
    assert payload[0]["unapplied_cents"] == 50000
    assert payload[0]["oldest_days"] == 120
    sheet = tmp_path / "unapplied-by-method.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "unapplied-cash",
        "--as-of",
        "2026-06-01",
        "--by-method",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("method,payments,unapplied_cents")


def test_the_arrears_ladder_is_stated_one_rung_per_line(tmp_path: Path) -> None:
    """The desk asks which rung the money sits on, so the ladder needs its own table."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    result = run_cli(
        runner, db_path, "--json", "report", "arrears", "--as-of", "2026-06-30", "--by-bucket"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert len(payload) == 5
    assert payload[0]["bucket"] == "current"
    oldest = payload[-1]
    assert oldest["bucket"] == "90+"
    assert oldest["leases"] == 1
    assert oldest["outstanding_cents"] > 0
    sheet = tmp_path / "arrears-by-bucket.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "arrears",
        "--as-of",
        "2026-06-30",
        "--by-bucket",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("bucket,leases,outstanding_cents")


def test_the_unapplied_cash_is_added_up_per_quarter_and_year(tmp_path: Path) -> None:
    """Cash sitting since an old quarter is the first thing to clear, so the period cut exists."""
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
        "30000",
        "--method",
        "cash",
        "--no-apply",
    )
    assert recorded.exit_code == 0, recorded.output
    quarter = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "unapplied-cash",
        "--as-of",
        "2026-06-01",
        "--by-quarter",
    )
    assert quarter.exit_code == 0, quarter.output
    quarters = json.loads(quarter.output)
    assert quarters[0]["period"] == "2026-Q1"
    assert quarters[0]["unapplied_cents"] == 30000
    assert quarters[0]["oldest_days"] == 120
    year = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "unapplied-cash",
        "--as-of",
        "2026-06-01",
        "--by-year",
    )
    assert year.exit_code == 0, year.output
    years = json.loads(year.output)
    assert years[0]["period"] == "2026"
    assert years[0]["unapplied_cents"] == quarters[0]["unapplied_cents"]
    sheet = tmp_path / "unapplied-by-quarter.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "unapplied-cash",
        "--as-of",
        "2026-06-01",
        "--by-quarter",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("period,payments,unapplied_cents")


def test_the_ledger_is_stated_per_month_and_per_status(tmp_path: Path) -> None:
    """A period is reconciled by month and by status, so both cuts come off the same window."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    month = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "ledger",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-month",
    )
    assert month.exit_code == 0, month.output
    months = json.loads(month.output)
    assert months[0]["month"] == "2026-02"
    assert months[0]["amount_cents"] == 300000
    status = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "ledger",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-status",
    )
    assert status.exit_code == 0, status.output
    statuses = json.loads(status.output)
    assert statuses[0]["status"] == "issued"
    assert statuses[0]["amount_cents"] == months[0]["amount_cents"]
    sheet = tmp_path / "ledger-by-month.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "ledger",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-month",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("month,lines,amount_cents")


def test_the_cash_forecast_is_added_up_per_month(tmp_path: Path) -> None:
    """A cash plan is written per month, so the weekly forecast has to roll up to one."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-02-10")
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "cash-forecast",
        "--as-of",
        "2026-02-10",
        "--weeks",
        "8",
        "--by-month",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["month"] == "2026-02"
    assert payload[0]["total_cents"] == payload[0]["due_cents"] + payload[0]["overdue_cents"]
    sheet = tmp_path / "forecast-by-month.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "cash-forecast",
        "--as-of",
        "2026-02-10",
        "--weeks",
        "8",
        "--by-month",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("month,invoices,due_cents")


def test_the_arrears_are_added_up_per_month(tmp_path: Path) -> None:
    """The vintage of the arrears is the month it fell due, so it is added up that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    assert generated.exit_code == 0, generated.output
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    result = run_cli(
        runner, db_path, "--json", "report", "arrears", "--by-month", "--as-of", "2026-03-15"
    )
    assert result.exit_code == 0, result.output
    months = json.loads(result.output)
    assert [item["month"] for item in months] == ["2026-03"]
    assert months[0]["leases"] == 1


def test_the_arrears_are_banded_by_how_late_the_money_is(tmp_path: Path) -> None:
    """The chase order is the age of the money, so the arrears are banded by how late it is."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    assert generated.exit_code == 0, generated.output
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    result = run_cli(
        runner, db_path, "--json", "report", "arrears", "--by-band", "--as-of", "2026-03-15"
    )
    assert result.exit_code == 0, result.output
    bands = json.loads(result.output)
    assert [item["band"] for item in bands] == ["inside 30 days"]


def test_the_unapplied_cash_is_banded_by_how_long_it_waited(tmp_path: Path) -> None:
    """Cash nobody has put against an invoice is chased by age, so it is banded that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "unapplied-cash", "--by-band")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_unapplied_cash_is_added_up_per_tenant(tmp_path: Path) -> None:
    """A tenant holding cash that was never applied is who to ring first, so it is split out."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "unapplied-cash", "--by-tenant")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)
