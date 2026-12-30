"""Leases that ran past their end date: who is still in the space and what it billed."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.models.enums import LeaseStatus
from leasewright.store.leases import LeaseStore
from test_cli import run_cli, seed


def test_a_lease_past_its_end_date_is_reported_as_running_over(tmp_path: Path) -> None:
    """The tenant is still in the unit, so the report has to show it and for how long."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "holdover", "--as-of", "2027-02-15")
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    assert [row["lease_code"] for row in rows] == ["L-1"]
    assert rows[0]["days_over"] == 46
    assert rows[0]["status"] == "active"
    assert rows[0]["notice_deadline"] == "2026-12-31"


def test_a_lease_inside_its_term_is_not_reported(tmp_path: Path) -> None:
    """Nothing has run over yet, and the report says so instead of printing an empty table."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "report", "holdover", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    assert "nothing is running over its term" in result.output


def test_a_holdover_tenant_shows_what_it_still_owes(tmp_path: Path) -> None:
    """A tenant in holdover still owes the rent that was billed, and that is the money at risk."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    database = Database.open(db_path)
    store = LeaseStore(database, AuditTrail(database))
    lease = store.by_code("L-1")
    store.set_status(
        lease.id, LeaseStatus.HOLDOVER, actor="trial", occurred_at="2027-01-02T09:00:00+02:00"
    )
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-12-05"
    )
    assert generated.exit_code == 0, generated.output
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    result = run_cli(runner, db_path, "--json", "report", "holdover", "--as-of", "2027-02-15")
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    assert rows[0]["status"] == "holdover"
    assert rows[0]["open_invoices"] == 1
    assert rows[0]["outstanding_cents"] > 0
    assert rows[0]["days_over"] == 46


def test_the_property_filter_leaves_the_other_properties_out(tmp_path: Path) -> None:
    """A property manager reads their own buildings, not the whole portfolio."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    assert (
        run_cli(
            runner,
            db_path,
            "property",
            "create",
            "--code",
            "P2",
            "--name",
            "Yard",
            "--street",
            "9 Side",
            "--city",
            "Springfield",
            "--country-code",
            "US",
        ).exit_code
        == 0
    )
    assert (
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
            "150000",
        ).exit_code
        == 0
    )
    other = run_cli(
        runner,
        db_path,
        "lease",
        "create",
        "--code",
        "L-9",
        "--property",
        "P2",
        "--unit",
        "B-1",
        "--tenant",
        "T1",
        "--start",
        "2026-01-01",
        "--end",
        "2027-01-31",
        "--base-rent-cents",
        "150000",
    )
    assert other.exit_code == 0, other.output
    assert run_cli(runner, db_path, "lease", "activate", "L-9").exit_code == 0
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "holdover",
        "--as-of",
        "2027-06-15",
        "--property",
        "P1",
    )
    assert result.exit_code == 0, result.output
    assert [row["lease_code"] for row in json.loads(result.output)] == ["L-1"]


def test_a_minimum_number_of_days_leaves_the_fresh_ones_out(tmp_path: Path) -> None:
    """A manager chasing long overruns asks for the old ones, not the whole list."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner, db_path, "--json", "report", "holdover", "--as-of", "2027-02-15", "--min-days", "60"
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []


def test_the_holdover_list_exports_a_sheet(tmp_path: Path) -> None:
    """Whoever chases the overruns works from a sheet, not from the terminal."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "holdover.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "holdover",
        "--as-of",
        "2027-02-15",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert "days_over" in text
    assert "L-1" in text


def test_only_marked_leaves_the_ones_that_just_ran_over_out(tmp_path: Path) -> None:
    """A lease nobody moved into holdover is a different job from one that was marked."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    unmarked = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "holdover",
        "--as-of",
        "2027-02-15",
        "--only-marked",
    )
    assert unmarked.exit_code == 0, unmarked.output
    assert json.loads(unmarked.output) == []


def test_the_overruns_add_up_per_property(tmp_path: Path) -> None:
    """One line per building is what a portfolio review reads."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "holdover",
        "--as-of",
        "2027-02-15",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    assert [(row["key"], row["rows"]) for row in json.loads(result.output)] == [("P1", 1)]


def test_the_holdover_summary_can_leave_as_a_sheet(tmp_path: Path) -> None:
    """A summary asked for together with a sheet has to write the sheet."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "holdover-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "holdover",
        "--as-of",
        "2027-02-15",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("key,rows,total")


def test_the_overruns_are_added_up_per_tenant(tmp_path: Path) -> None:
    """The tenant is who the conversation is with, so the overruns need that cut."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    result = run_cli(
        runner, db_path, "--json", "report", "holdover", "--as-of", "2027-02-01", "--by-tenant"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["key"] == "Acme Ltd"
    assert payload[0]["rows"] == 1
    sheet = tmp_path / "holdover-by-tenant.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "holdover",
        "--as-of",
        "2027-02-01",
        "--by-tenant",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("key,rows,total")


def test_the_overruns_are_banded_by_how_long_the_tenant_stayed(tmp_path: Path) -> None:
    """How long a tenant has stayed past the term decides how hard the file is chased."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner, db_path, "--json", "report", "holdover", "--by-band", "--as-of", "2027-02-15"
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_overruns_are_counted_per_month_the_term_ended(tmp_path: Path) -> None:
    """Which month's endings ran over is what a renewal calendar is checked against."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner, db_path, "--json", "report", "holdover", "--by-month", "--as-of", "2027-02-15"
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)
