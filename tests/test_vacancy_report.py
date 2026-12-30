"""The days a unit stood empty between tenancies, and the leases either side of them."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def _lease(
    runner: CliRunner,
    db_path: str,
    *,
    code: str,
    unit: str,
    start: str,
    end: str | None,
    property_code: str = "P1",
) -> None:
    """A second tenancy on a unit, so a gap can exist between two leases."""
    created = run_cli(
        runner,
        db_path,
        "lease",
        "create",
        "--code",
        code,
        "--property",
        property_code,
        "--unit",
        unit,
        "--tenant",
        "T1",
        "--start",
        start,
        "--base-rent-cents",
        "200000",
        *([] if end is None else ["--end", end]),
    )
    assert created.exit_code == 0, created.output
    activated = run_cli(runner, db_path, "lease", "activate", code)
    assert activated.exit_code == 0, activated.output


def test_a_gap_between_two_leases_is_reported_with_its_days(tmp_path: Path) -> None:
    """The weeks between one tenant leaving and the next arriving are the lost rent."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _lease(runner, db_path, code="L-2", unit="A-1", start="2027-03-01", end="2027-12-31")
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "vacancy",
        "--from",
        "2026-01-01",
        "--to",
        "2027-12-31",
    )
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    assert [(row["gap_start"], row["gap_end"], row["days"]) for row in rows] == [
        ("2027-01-01", "2027-02-28", 59)
    ]
    assert rows[0]["after_lease"] == "L-1"
    assert rows[0]["before_lease"] == "L-2"


def test_a_gap_is_clipped_to_the_window_asked_about(tmp_path: Path) -> None:
    """A window that starts inside a gap reports the part inside it, not the whole gap."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _lease(runner, db_path, code="L-2", unit="A-1", start="2027-03-01", end="2027-12-31")
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "vacancy",
        "--from",
        "2027-02-01",
        "--to",
        "2027-12-31",
    )
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    assert rows[0]["gap_start"] == "2027-02-01"
    assert rows[0]["days"] == 28


def test_a_unit_that_was_never_empty_reports_nothing(tmp_path: Path) -> None:
    """Back-to-back tenancies leave no gap, and the report says so instead of a zero row."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _lease(runner, db_path, code="L-2", unit="A-1", start="2027-01-01", end="2027-12-31")
    result = run_cli(
        runner,
        db_path,
        "report",
        "vacancy",
        "--from",
        "2026-01-01",
        "--to",
        "2027-12-31",
    )
    assert result.exit_code == 0, result.output
    assert "no unit stood empty" in result.output


def test_a_unit_still_empty_after_its_last_lease_is_reported(tmp_path: Path) -> None:
    """Nothing has been signed to close it, which is the gap that costs the most."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "vacancy",
        "--from",
        "2026-01-01",
        "--to",
        "2027-03-31",
    )
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    assert [(row["gap_start"], row["gap_end"], row["before_lease"]) for row in rows] == [
        ("2027-01-01", "2027-03-31", None)
    ]


def test_the_vacancy_report_exports_a_sheet(tmp_path: Path) -> None:
    """Whoever explains a fall in income works from a sheet."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "vacancy.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "vacancy",
        "--from",
        "2026-01-01",
        "--to",
        "2027-03-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert "gap_start" in text
    assert "A-1" in text


def test_a_minimum_length_leaves_the_short_gaps_out(tmp_path: Path) -> None:
    """A week between tenancies is a turnaround; a month is a problem."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    long_gaps = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "vacancy",
        "--from",
        "2026-01-01",
        "--to",
        "2027-03-31",
        "--min-days",
        "120",
    )
    assert long_gaps.exit_code == 0, long_gaps.output
    assert json.loads(long_gaps.output) == []


def test_the_gaps_add_up_per_property_when_asked(tmp_path: Path) -> None:
    """The number a report quotes is per building, not per unit."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _lease(runner, db_path, code="L-2", unit="A-1", start="2027-03-01", end="2027-12-31")
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "vacancy",
        "--from",
        "2026-01-01",
        "--to",
        "2027-12-31",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    total = json.loads(result.output)[0]
    assert total["property_code"] == "P1"
    assert total["gaps"] == 1
    assert total["days"] == 59
    # 59 days at the seeded market rent of 320,000 cents a month, priced at thirty days a month.
    assert total["lost_rent_cents"] == 629_333


def test_only_the_gaps_nothing_closed_are_listed_when_asked(tmp_path: Path) -> None:
    """The worklist is the units empty right now, not the ones that were empty last year."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _lease(runner, db_path, code="L-2", unit="A-1", start="2027-03-01", end="2027-12-31")
    closed = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "vacancy",
        "--from",
        "2026-01-01",
        "--to",
        "2027-12-31",
        "--open-only",
    )
    assert closed.exit_code == 0, closed.output
    assert json.loads(closed.output) == []


def test_a_summary_can_leave_as_a_sheet_too(tmp_path: Path) -> None:
    """Asking for both used to ignore the sheet: the summary returned before the write."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "vacancy-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "vacancy",
        "--from",
        "2026-01-01",
        "--to",
        "2027-03-31",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    lines = sheet.read_text(encoding="utf-8").strip().splitlines()
    assert lines[0] == "property_code,gaps,days,lost_rent_cents"
    assert lines[1].startswith("P1,")


def test_a_unit_with_nothing_let_in_it_today_is_listed(tmp_path: Path) -> None:
    """The worklist a letting agent starts from: what is empty right now."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "vacant-units", "--as-of", "2027-02-15")
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    assert [(row["unit_code"], row["last_lease"], row["days_vacant"]) for row in rows] == [
        ("A-1", "L-1", 46)
    ]


def test_a_let_unit_is_not_listed_as_vacant(tmp_path: Path) -> None:
    """A running lease is what makes a unit let, and the report has to agree."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "report", "vacant-units", "--as-of", "2026-06-15")
    assert result.exit_code == 0, result.output
    assert "every unit is let" in result.output


def test_a_vacant_unit_carries_its_area_and_the_rent_the_market_asks(tmp_path: Path) -> None:
    """An empty unit is a cost only if you know what it would earn, so the row carries both."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    created = run_cli(
        runner,
        db_path,
        "unit",
        "create",
        "--property",
        "P1",
        "--code",
        "A-2",
        "--area-milli-sqm",
        "90000",
        "--market-rent-cents",
        "250000",
    )
    assert created.exit_code == 0, created.output
    result = run_cli(runner, db_path, "--json", "report", "vacant-units", "--as-of", "2026-03-01")
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    row = next(item for item in rows if item["unit_code"] == "A-2")
    assert row["area_milli_sqm"] == 90000
    assert row["market_rent_cents"] == 250000


def test_a_gap_carries_what_the_unit_would_have_earned(tmp_path: Path) -> None:
    """The days are only an argument once they are priced at the rent the market asks."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _lease(runner, db_path, code="L-2", unit="A-1", start="2027-03-01", end="2027-12-31")
    result = run_cli(
        runner, db_path, "--json", "report", "vacancy", "--from", "2026-01-01", "--to", "2027-12-31"
    )
    assert result.exit_code == 0, result.output
    gap = json.loads(result.output)[0]
    assert gap["days"] == 59
    assert gap["market_rent_cents"] == 320000
    assert gap["lost_rent_cents"] == 629_333


def test_the_gap_table_prints_the_rent_the_gap_cost(tmp_path: Path) -> None:
    """The printed report carries the same money the payload does."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _lease(runner, db_path, code="L-2", unit="A-1", start="2027-03-01", end="2027-12-31")
    printed = run_cli(
        runner, db_path, "report", "vacancy", "--from", "2026-01-01", "--to", "2027-12-31"
    )
    assert printed.exit_code == 0, printed.output
    assert "lost rent" in printed.output
    assert "6293.33" in printed.output


def test_the_vacant_units_list_says_what_each_one_asks(tmp_path: Path) -> None:
    """A letting agent works from the rent the empty unit asks, not from its code."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "unit",
        "create",
        "--property",
        "P1",
        "--code",
        "A-2",
        "--area-milli-sqm",
        "90000",
        "--market-rent-cents",
        "250000",
    )
    printed = run_cli(runner, db_path, "report", "vacant-units", "--as-of", "2026-03-01")
    assert printed.exit_code == 0, printed.output
    assert "rent asked" in printed.output
    assert "2500.00" in printed.output
    sheet = tmp_path / "vacant.csv"
    exported = run_cli(
        runner, db_path, "report", "vacant-units", "--as-of", "2026-03-01", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    header = "property_code,unit_code,last_lease,last_end,days_vacant,area_sqm,market_rent_cents"
    assert text.startswith(header)
    assert "90.000,250000" in text
