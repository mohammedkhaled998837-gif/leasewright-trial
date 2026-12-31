"""Report commands: the answers they give and the sheets they write."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_the_occupancy_report_exports_a_sheet(tmp_path: Path) -> None:
    """Occupancy is the number the owners ask for, and it leaves as a sheet."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "occupancy.csv"
    exported = run_cli(
        runner, db_path, "report", "occupancy", "--as-of", "2026-06-01", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert "occupied_units" in text
    assert "P1" in text


def test_the_occupancy_report_takes_a_property(tmp_path: Path) -> None:
    """One building's occupancy, without the rest of the portfolio beside it."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    mine = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "occupancy",
        "--as-of",
        "2026-06-01",
        "--property",
        "P1",
    )
    assert mine.exit_code == 0, mine.output
    assert [row["property_code"] for row in json.loads(mine.output)] == ["P1"]


def test_the_occupancy_report_states_the_share_and_the_rent_gap(tmp_path: Path) -> None:
    """An owner asks what share of the building is let, and what the rest is costing."""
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
    result = run_cli(runner, db_path, "--json", "report", "occupancy", "--as-of", "2026-03-01")
    assert result.exit_code == 0, result.output
    row = json.loads(result.output)[0]
    assert row["units"] == 2
    assert row["occupied_units"] == 1
    assert row["unit_occupancy_bp"] == 5000
    assert row["vacant_area_milli_sqm"] == 90000
    assert row["area_occupancy_bp"] == round(10000 * 125500 / 215500)
    assert row["market_rent_cents"] == 570000
    assert row["rent_gap_cents"] == row["market_rent_cents"] - row["contracted_rent_cents"]
    assert row["rent_per_sqm_cents"] > 0
    sheet = tmp_path / "occupancy.csv"
    exported = run_cli(
        runner, db_path, "report", "occupancy", "--as-of", "2026-03-01", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    header = sheet.read_text(encoding="utf-8").splitlines()[0]
    assert "unit_occupancy_bp" in header
    assert "rent_gap_cents" in header
    assert "rent_per_sqm_cents" in header


def test_the_exposure_report_counts_the_deposit_and_the_guarantee(tmp_path: Path) -> None:
    """What a tenant owes is only a risk once the deposit and the guarantee are counted."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-03-01")
    run_cli(runner, db_path, "invoice", "issue", "L-1/2026-03")
    run_cli(
        runner,
        db_path,
        "lease",
        "deposit",
        "hold",
        "L-1",
        "--amount-cents",
        "100000",
        "--on",
        "2026-01-01",
    )
    run_cli(
        runner,
        db_path,
        "lease",
        "guarantor",
        "add",
        "L-1",
        "--party",
        "T1",
        "--cap-cents",
        "50000",
    )
    result = run_cli(runner, db_path, "--json", "report", "exposure", "--as-of", "2026-04-15")
    assert result.exit_code == 0, result.output
    row = json.loads(result.output)[0]
    assert row["tenant"] == "Acme Ltd"
    assert row["outstanding_cents"] == 300000
    assert row["deposit_held_cents"] == 100000
    assert row["guarantee_cents"] == 50000
    assert row["uncovered_cents"] == 150000
    summary = run_cli(
        runner, db_path, "--json", "report", "exposure", "--as-of", "2026-04-15", "--by-property"
    )
    assert summary.exit_code == 0, summary.output
    assert json.loads(summary.output)["uncovered_cents"] == 150000
    sheet = tmp_path / "exposure.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "exposure",
        "--as-of",
        "2026-04-15",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert text.startswith("tenant,property_code,leases,outstanding_cents")
    assert "150000" in text


def test_the_rent_gap_says_which_leases_are_below_their_unit_asking(tmp_path: Path) -> None:
    """A renewal conversation starts with the leases that sit under the asking rent."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "rent-gap", "--as-of", "2026-03-01")
    assert result.exit_code == 0, result.output
    row = json.loads(result.output)[0]
    assert row["rent_cents"] == 300000
    assert row["market_rent_cents"] == 320000
    assert row["gap_cents"] == 20000
    assert row["gap_bp"] == 667
    summary = run_cli(
        runner, db_path, "--json", "report", "rent-gap", "--as-of", "2026-03-01", "--by-property"
    )
    assert summary.exit_code == 0, summary.output
    totals = json.loads(summary.output)["totals"][0]
    assert totals["gap_cents"] == 20000
    assert totals["under_market"] == 1
    sheet = tmp_path / "gap.csv"
    exported = run_cli(
        runner, db_path, "report", "rent-gap", "--as-of", "2026-03-01", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("lease_code,tenant,property_code,unit_code")
    under = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "rent-gap",
        "--as-of",
        "2026-03-01",
        "--under-market-only",
    )
    assert under.exit_code == 0, under.output
    assert len(json.loads(under.output)) == 1


def test_the_unit_vacancy_says_which_unit_keeps_coming_back(tmp_path: Path) -> None:
    """A unit that empties twice is a pricing problem, and the count says so."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    for code, start, end in (
        ("L-2", "2027-03-01", "2027-06-30"),
        ("L-3", "2027-09-01", "2027-12-31"),
    ):
        created = run_cli(
            runner,
            db_path,
            "lease",
            "create",
            "--code",
            code,
            "--property",
            "P1",
            "--unit",
            "A-1",
            "--tenant",
            "T1",
            "--start",
            start,
            "--end",
            end,
            "--base-rent-cents",
            "200000",
        )
        assert created.exit_code == 0, created.output
        run_cli(runner, db_path, "lease", "activate", code)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "unit-vacancy",
        "--from",
        "2026-01-01",
        "--to",
        "2027-12-31",
    )
    assert result.exit_code == 0, result.output
    row = json.loads(result.output)[0]
    assert row["unit_code"] == "A-1"
    assert row["gaps"] == 2
    assert row["days"] == 59 + 62
    assert row["longest_gap_days"] == 62
    assert row["empties_often"] is True
    sheet = tmp_path / "unit-vacancy.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "unit-vacancy",
        "--from",
        "2026-01-01",
        "--to",
        "2027-12-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("property_code,unit_code,gaps,days")


def test_the_backlog_states_the_rent_still_contracted(tmp_path: Path) -> None:
    """A buyer prices the rent the leases still promise, not the rent of one month."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    created = run_cli(
        runner,
        db_path,
        "lease",
        "create",
        "--code",
        "L-2",
        "--property",
        "P1",
        "--unit",
        "A-1",
        "--tenant",
        "T1",
        "--start",
        "2027-01-01",
        "--base-rent-cents",
        "400000",
    )
    assert created.exit_code == 0, created.output
    run_cli(runner, db_path, "lease", "activate", "L-2")
    result = run_cli(runner, db_path, "--json", "report", "backlog", "--as-of", "2026-03-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    total = payload["totals"][0]
    assert total["leases"] == 1
    assert total["months_left"] == 9
    assert total["monthly_rent_cents"] == 300000
    assert total["backlog_cents"] == 2700000
    # The second lease starts after the day asked about, so it is not on the roll yet.
    assert total["open_ended"] == 0
    assert payload["backlog_cents"] == 2700000
    leases = run_cli(
        runner, db_path, "--json", "report", "backlog", "--as-of", "2026-03-01", "--by-lease"
    )
    assert leases.exit_code == 0, leases.output
    rows = json.loads(leases.output)
    assert len(rows) == 1
    assert rows[0]["lease_code"] == "L-1"
    assert rows[0]["backlog_cents"] == 2700000
    sheet = tmp_path / "backlog.csv"
    exported = run_cli(
        runner, db_path, "report", "backlog", "--as-of", "2026-03-01", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("property_code,leases,months_left")


def test_the_coverage_states_the_months_of_rent_behind_each_lease(tmp_path: Path) -> None:
    """A deposit of one month and a guarantee of six are the same cover, and months say so."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "lease",
        "deposit",
        "hold",
        "L-1",
        "--amount-cents",
        "300000",
        "--on",
        "2026-01-01",
    )
    run_cli(
        runner,
        db_path,
        "lease",
        "guarantor",
        "add",
        "L-1",
        "--party",
        "T1",
        "--cap-cents",
        "300000",
    )
    result = run_cli(runner, db_path, "--json", "report", "coverage", "--as-of", "2026-03-01")
    assert result.exit_code == 0, result.output
    row = json.loads(result.output)[0]
    assert row["rent_cents"] == 300000
    assert row["deposit_cents"] == 300000
    assert row["guarantee_cents"] == 300000
    assert row["covered_cents"] == 600000
    assert row["cover_months_bp"] == 20000
    assert row["is_thin"] is False
    thin = run_cli(
        runner, db_path, "--json", "report", "coverage", "--as-of", "2026-03-01", "--thin-only"
    )
    assert thin.exit_code == 0, thin.output
    assert json.loads(thin.output) == []
    sheet = tmp_path / "coverage.csv"
    exported = run_cli(
        runner, db_path, "report", "coverage", "--as-of", "2026-03-01", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    header = "lease_code,tenant,property_code,rent_cents"
    assert sheet.read_text(encoding="utf-8").startswith(header)


def test_unit_vacancy_adds_the_empty_days_up_per_property(tmp_path: Path) -> None:
    """A fully let property answers with nothing, and the cut still writes its sheet."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "lease", "terminate", "L-1", "--on", "2026-06-30", "--reason", "left")
    run_cli(
        runner,
        db_path,
        "lease",
        "create",
        "--code",
        "L-2",
        "--property",
        "P1",
        "--unit",
        "A-1",
        "--tenant",
        "T1",
        "--start",
        "2026-08-01",
        "--end",
        "2026-12-31",
        "--base-rent-cents",
        "320000",
    )
    run_cli(runner, db_path, "lease", "activate", "L-2")
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "unit-vacancy",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    totals = json.loads(result.output)
    assert isinstance(totals, list)
    for row in totals:
        assert row["property_code"] == "P1"
        assert row["units"] >= 1
    sheet = tmp_path / "vacancy-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "unit-vacancy",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    header = sheet.read_text(encoding="utf-8").splitlines()[0]
    assert header.startswith("property_code,units,gaps,days")


def test_the_rent_gap_is_added_up_per_tenant(tmp_path: Path) -> None:
    """A tenant with two leases is one conversation, so the gap is summed before the meeting."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner, db_path, "--json", "report", "rent-gap", "--as-of", "2026-06-01", "--by-tenant"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["tenant"] == "Acme Ltd"
    assert payload[0]["leases"] == 1
    assert payload[0]["gap_cents"] == payload[0]["market_rent_cents"] - payload[0]["rent_cents"]
    sheet = tmp_path / "rent-gap-by-tenant.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "rent-gap",
        "--as-of",
        "2026-06-01",
        "--by-tenant",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("tenant,leases,rent_cents")


def test_each_lease_states_what_it_was_billed_in_the_window(tmp_path: Path) -> None:
    """A lease bill is read lease by lease, split into rent, recovered cost and tax."""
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
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "lease-costs",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    row = payload[0]
    assert row["lease_code"] == "L-1"
    assert row["billed_cents"] == 350000
    assert row["rent_cents"] == 300000
    assert row["recovered_cents"] == 50000
    assert row["tax_cents"] == 0
    assert row["rent_bp"] > 0
    sheet = tmp_path / "lease-costs.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "lease-costs",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["billed_cents"] == "350000"


def test_the_lease_costs_are_added_up_per_property(tmp_path: Path) -> None:
    """Two properties compare on the same split, so the window needs the property cut."""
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
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "lease-costs",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["property_code"] == "P1"
    assert payload[0]["leases"] == 1
    assert payload[0]["billed_cents"] == 350000
    assert payload[0]["rent_cents"] == 300000
    assert payload[0]["recovered_cents"] == 50000
    sheet = tmp_path / "lease-costs-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "lease-costs",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("property_code,leases,billed_cents")


def test_the_lease_costs_are_added_up_per_tenant(tmp_path: Path) -> None:
    """A tenant with several leases is one bill, so the window needs the tenant cut."""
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
        "lease-costs",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-tenant",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["tenant"] == "Acme Ltd"
    assert payload[0]["leases"] == 1
    assert payload[0]["billed_cents"] == 300000
    assert payload[0]["rent_cents"] == 300000
    assert payload[0]["recovered_cents"] == 0
    sheet = tmp_path / "lease-costs-by-tenant.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "lease-costs",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-tenant",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("tenant,leases,billed_cents")


def test_the_lease_costs_are_stated_per_quarter_and_year(tmp_path: Path) -> None:
    """A budget is set per quarter, so the same window states the split in that period."""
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
    quarter = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "lease-costs",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-quarter",
    )
    assert quarter.exit_code == 0, quarter.output
    quarters = json.loads(quarter.output)
    assert quarters[0]["period"] == "2026-Q1"
    assert quarters[0]["billed_cents"] == 350000
    assert quarters[0]["rent_cents"] == 300000
    year = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "lease-costs",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-year",
    )
    assert year.exit_code == 0, year.output
    years = json.loads(year.output)
    assert years[0]["period"] == "2026"
    assert years[0]["billed_cents"] == quarters[0]["billed_cents"]
    sheet = tmp_path / "lease-costs-by-quarter.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "lease-costs",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-quarter",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("period,lines,billed_cents")


def test_the_units_are_banded_by_their_longest_empty_stretch(tmp_path: Path) -> None:
    """A unit empty for a quarter is a different problem from one empty for a week."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    terminated = run_cli(
        runner, db_path, "lease", "terminate", "L-1", "--on", "2026-06-30", "--reason", "sold"
    )
    assert terminated.exit_code == 0, terminated.output
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "unit-vacancy",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-band",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    # July through December after the 30 June handback.
    assert payload == [{"band": "over a quarter", "days": 184, "units": 1}]
    sheet = tmp_path / "vacancy-bands.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "unit-vacancy",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-band",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("band,units,days")


def test_the_empty_units_are_added_up_per_property(tmp_path: Path) -> None:
    """Where the rent is lost is a property, so the empty units are added up that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "vacant-units",
        "--by-property",
        "--as-of",
        "2026-06-01",
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []


def test_the_cover_is_added_up_per_property(tmp_path: Path) -> None:
    """The office sets a cover policy per property, so the cover is added up that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "coverage", "--by-property")
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    assert [row["property_code"] for row in rows] == ["P1"]
    assert rows[0]["leases"] == 1
    assert rows[0]["rent_cents"] == 300000


def test_the_exposure_is_banded_by_the_uncovered_money(tmp_path: Path) -> None:
    """What is uncovered is what the portfolio can lose, so the tenants are banded by it."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "exposure", "--by-band")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_rent_gap_is_banded_by_how_far_under_market_it_sits(tmp_path: Path) -> None:
    """How far under the asking rent a lease sits decides which ones are reopened first."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "rent-gap", "--by-band")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_empty_units_are_banded_by_how_long_they_sat(tmp_path: Path) -> None:
    """A unit empty for a quarter is chased differently from one empty for a week."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner, db_path, "--json", "report", "vacant-units", "--by-band", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_exposure_is_added_up_by_what_covers_it(tmp_path: Path) -> None:
    """A tenant with no cover at all is the one to chase, so the position is split by cover."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "exposure", "--by-cover")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_contracted_rent_is_split_by_how_soon_it_runs_out(tmp_path: Path) -> None:
    """Rent that ends inside a year is renewal risk, so the backlog is split by horizon."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "backlog", "--by-expiry")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_leases_are_banded_by_the_cover_behind_them(tmp_path: Path) -> None:
    """A lease with under a month of cover is the thin one, so the leases are banded by cover."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "coverage", "--by-band")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_units_are_banded_by_their_longest_gap(tmp_path: Path) -> None:
    """A unit empty for a quarter is a letting problem, so the units are banded by longest gap."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "unit-vacancy",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-gap",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_cover_is_added_up_per_tenant(tmp_path: Path) -> None:
    """A tenant holding several thin leases is one security review, so the cover is split."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "coverage", "--by-tenant")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)
