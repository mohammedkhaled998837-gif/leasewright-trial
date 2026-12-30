"""Report commands: the answers they give and the sheets they write."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_the_expiring_list_exports_a_sheet(tmp_path: Path) -> None:
    """The notices go out from a list, and the list leaves the terminal."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "expiring.csv"
    exported = run_cli(
        runner, db_path, "report", "expiring", "--as-of", "2026-11-15", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert "notice_deadline" in text
    assert "L-1" in text


def test_the_concessions_report_exports_a_sheet(tmp_path: Path) -> None:
    """Free rent is a concession the owners ask about, and it leaves as a sheet."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "concessions.csv"
    exported = run_cli(
        runner, db_path, "report", "concessions", "--as-of", "2026-06-01", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    assert "percent_bp" in sheet.read_text(encoding="utf-8")


def test_the_expiring_options_report_exports_a_sheet(tmp_path: Path) -> None:
    """An option deadline missed is a renewal lost, so the list has to travel."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "options.csv"
    exported = run_cli(
        runner, db_path, "report", "options-expiring", "--as-of", "2026-06-01", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    assert "decide_by" in sheet.read_text(encoding="utf-8")


def test_the_renewal_gaps_report_exports_a_sheet(tmp_path: Path) -> None:
    """A gap in a renewal is a decision someone has to sign off, so the list travels."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "gaps.csv"
    exported = run_cli(runner, db_path, "report", "renewal-gaps", "--csv", str(sheet))
    assert exported.exit_code == 0, exported.output
    assert "missing_charges" in sheet.read_text(encoding="utf-8")


def test_the_forecast_report_exports_a_sheet(tmp_path: Path) -> None:
    """The rent changes coming are budgeted from a sheet, not from a terminal."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "forecast.csv"
    exported = run_cli(
        runner, db_path, "report", "forecast", "--as-of", "2026-06-01", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    assert "change_cents" in sheet.read_text(encoding="utf-8")


def test_the_renewal_pipeline_exports_a_sheet(tmp_path: Path) -> None:
    """The pipeline is reviewed in a meeting, so it has to leave the terminal."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "pipeline.csv"
    exported = run_cli(
        runner, db_path, "report", "renewal-pipeline", "--as-of", "2026-06-01", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    assert "stage" in sheet.read_text(encoding="utf-8")


def test_the_pending_renewals_export_a_sheet(tmp_path: Path) -> None:
    """A renewal exercised with no running successor is the gap that costs a tenancy."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "pending.csv"
    exported = run_cli(
        runner, db_path, "report", "renewals-pending", "--as-of", "2026-06-01", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    assert "successor_code" in sheet.read_text(encoding="utf-8")


def test_the_month_renewals_export_a_sheet(tmp_path: Path) -> None:
    """The month's renewals go into a report, and the report is a sheet."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "month.csv"
    exported = run_cli(
        runner, db_path, "report", "renewals-month", "--month", "2026-06", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    assert "outcome" in sheet.read_text(encoding="utf-8")


def test_the_renewal_forecast_exports_a_sheet(tmp_path: Path) -> None:
    """The forecast is what the budget is built from, and a budget is a sheet."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "renewal-forecast.csv"
    exported = run_cli(
        runner, db_path, "report", "renewal-forecast", "--months", "6", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    assert "total_cents" in sheet.read_text(encoding="utf-8")


def test_the_renewal_pipeline_takes_a_stage(tmp_path: Path) -> None:
    """A meeting works one stage at a time, not the whole pipeline at once."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    none = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "renewal-pipeline",
        "--as-of",
        "2026-06-01",
        "--stage",
        "no such stage",
    )
    assert none.exit_code == 0, none.output
    assert json.loads(none.output) == []


def test_the_renewal_gaps_take_one_lease(tmp_path: Path) -> None:
    """Checking one renewal means reading that renewal, not the portfolio."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    one = run_cli(runner, db_path, "--json", "report", "renewal-gaps", "--lease", "L-1")
    assert one.exit_code == 0, one.output
    assert json.loads(one.output) == []


def test_the_pending_renewals_take_a_property(tmp_path: Path) -> None:
    """A property manager chases the renewals of their own building."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    mine = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "renewals-pending",
        "--as-of",
        "2026-06-01",
        "--property",
        "P1",
    )
    assert mine.exit_code == 0, mine.output
    other = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "renewals-pending",
        "--as-of",
        "2026-06-01",
        "--property",
        "P9",
    )
    assert other.exit_code == 0, other.output
    assert json.loads(other.output) == []


def test_the_concessions_report_takes_a_property(tmp_path: Path) -> None:
    """What one building gives away is a different number from the portfolio's."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    other = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "concessions",
        "--as-of",
        "2026-06-01",
        "--property",
        "P9",
    )
    assert other.exit_code == 0, other.output
    assert json.loads(other.output)["concessions"] == []


def test_the_roll_movement_names_what_moved_the_roll(tmp_path: Path) -> None:
    """A roll read on two dates shows a difference; the movement shows the reason."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "lease",
        "escalation",
        "add",
        "L-1",
        "--effective",
        "2026-07-01",
        "--kind",
        "fixed_percent",
        "--percent-bp",
        "300",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "roll-movement",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
    )
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    kinds = [row["kind"] for row in rows]
    assert kinds == ["started", "stepped up", "ended"]
    step = rows[1]
    assert step["on_date"] == "2026-07-01"
    assert step["rent_after_cents"] > step["rent_before_cents"]
    assert step["delta_cents"] == step["rent_after_cents"] - step["rent_before_cents"]
    summary = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "roll-movement",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
    )
    assert summary.exit_code == 0, summary.output
    total = json.loads(summary.output)["totals"][0]
    assert (total["started"], total["ended"], total["stepped"]) == (1, 1, 1)
    sheet = tmp_path / "movement.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "roll-movement",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("on_date,kind,property_code")


def test_the_expiry_ladder_says_how_much_rent_rolls_off_each_year(tmp_path: Path) -> None:
    """A lender asks how much rent stops on its own each year, not which leases end soon."""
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
        "--end",
        "2028-12-31",
        "--base-rent-cents",
        "400000",
    )
    assert created.exit_code == 0, created.output
    run_cli(runner, db_path, "lease", "activate", "L-2")
    result = run_cli(runner, db_path, "--json", "report", "expiry-ladder", "--as-of", "2027-03-01")
    assert result.exit_code == 0, result.output
    ladder = json.loads(result.output)
    assert [bucket["year"] for bucket in ladder] == ["2028"]
    assert ladder[0]["leases"] == 1
    assert ladder[0]["rent_cents"] == 400000
    assert ladder[0]["share_bp"] == 10000
    leases = run_cli(
        runner, db_path, "--json", "report", "expiry-ladder", "--as-of", "2027-03-01", "--by-lease"
    )
    assert leases.exit_code == 0, leases.output
    assert json.loads(leases.output)[0]["ends_on"] == "2028-12-31"
    sheet = tmp_path / "ladder.csv"
    exported = run_cli(
        runner, db_path, "report", "expiry-ladder", "--as-of", "2027-03-01", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("year,leases,rent_cents,share_bp")


def test_the_turnover_report_states_the_rate_and_the_empty_days(tmp_path: Path) -> None:
    """Two buildings can turn over the same and lose different rent, and the days say which."""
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
        "2027-03-01",
        "--base-rent-cents",
        "200000",
    )
    assert created.exit_code == 0, created.output
    run_cli(runner, db_path, "lease", "activate", "L-2")
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "turnover",
        "--from",
        "2026-01-01",
        "--to",
        "2027-12-31",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    row = payload["properties"][0]
    assert row["units"] == 1
    assert row["ended"] == 1
    assert row["started"] == 2
    assert row["turnover_bp"] == 10000
    assert row["gaps"] == 1
    assert row["gap_days"] == 59
    assert row["average_gap_days"] == 59
    assert payload["totals"]["gap_days"] == 59
    sheet = tmp_path / "turnover.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "turnover",
        "--from",
        "2026-01-01",
        "--to",
        "2027-12-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("property_code,units,ended,started")


def test_the_contracted_income_states_what_the_coming_months_are_due(tmp_path: Path) -> None:
    """A budget is set against what the leases are already due, not against what was billed."""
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
        "120000",
        "--frequency",
        "annual",
        "--start",
        "2026-01-01",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "contracted-income",
        "--as-of",
        "2026-03-15",
        "--months",
        "3",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert [month["month"] for month in payload["months"]] == ["2026-04", "2026-05", "2026-06"]
    april = payload["months"][0]
    assert april["rent_cents"] == 300000
    assert april["charges_cents"] == 10000
    assert april["total_cents"] == 310000
    assert payload["total_cents"] == 930000
    sheet = tmp_path / "contracted.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "contracted-income",
        "--as-of",
        "2026-03-15",
        "--months",
        "3",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("month,leases,rent_cents,charges_cents")


def test_a_renewal_is_priced_either_side_of_the_date_it_was_exercised(tmp_path: Path) -> None:
    """An asset manager reports renewals by their uplift, so the two rents travel with the row."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "lease",
        "option",
        "add",
        "L-1",
        "--kind",
        "renewal",
        "--from",
        "2026-11-01",
        "--to",
        "2027-01-31",
    )
    renewed = run_cli(
        runner,
        db_path,
        "lease",
        "renew",
        "L-1",
        "--on",
        "2026-12-01",
        "--end",
        "2027-12-31",
        "--bump-bp",
        "300",
        "--option",
        "1",
    )
    assert renewed.exit_code == 0, renewed.output
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "renewal-uplift",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    renewal = payload["renewals"][0]
    assert renewal["lease_code"] == "L-1"
    assert renewal["successor_code"]
    assert renewal["rent_before_cents"] == 300000
    assert renewal["rent_after_cents"] == 309000
    assert renewal["uplift_cents"] == 9000
    assert renewal["uplift_bp"] == 300
    assert renewal["is_flat"] is False
    assert payload["yearly_uplift_cents"] == 108000


def test_a_window_with_no_renewal_says_so_and_the_sheet_carries_the_uplift(
    tmp_path: Path,
) -> None:
    """A quiet window is an answer, and the sheet has to carry the same numbers the screen shows."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    quiet = run_cli(
        runner,
        db_path,
        "report",
        "renewal-uplift",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
    )
    assert quiet.exit_code == 0, quiet.output
    assert "no renewal was exercised here" in quiet.output
    run_cli(
        runner,
        db_path,
        "lease",
        "option",
        "add",
        "L-1",
        "--kind",
        "renewal",
        "--from",
        "2026-11-01",
        "--to",
        "2027-01-31",
    )
    run_cli(
        runner,
        db_path,
        "lease",
        "renew",
        "L-1",
        "--on",
        "2026-12-01",
        "--end",
        "2027-12-31",
        "--bump-bp",
        "300",
        "--option",
        "1",
    )
    sheet = tmp_path / "uplift.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "renewal-uplift",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["uplift_cents"] == "9000"
    assert rows[0]["uplift_bp"] == "300"


def test_a_concession_states_what_it_gives_away_in_money(tmp_path: Path) -> None:
    """Two months at fifty percent on a big lease is more than a year at five on a small one."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "lease",
        "abatement",
        "add",
        "L-1",
        "--from",
        "2026-03-01",
        "--to",
        "2026-04-30",
        "--percent",
        "50",
        "--reason",
        "fitting out",
    )
    result = run_cli(runner, db_path, "--json", "report", "concessions", "--as-of", "2026-03-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    row = payload["concessions"][0]
    assert row["days"] == 61
    assert row["value_cents"] == 305000
    assert payload["given_away_cents"] == 305000
    sheet = tmp_path / "concessions.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "concessions",
        "--as-of",
        "2026-03-01",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["value_cents"] == "305000"


def test_the_renewal_uplift_is_added_up_per_property(tmp_path: Path) -> None:
    """The roll is read property by property, so the uplift needs the same cut as the money."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "renewal-uplift",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload == []
    sheet = tmp_path / "uplift-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "renewal-uplift",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("property_code,renewals,rent_before_cents")


def test_the_expiries_are_added_up_per_property_and_month(tmp_path: Path) -> None:
    """A renewal run is planned per property and per month, so both cuts come off one read."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    properties = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "expiring",
        "--as-of",
        "2026-06-01",
        "--within-days",
        "400",
        "--by-property",
    )
    assert properties.exit_code == 0, properties.output
    per_property = json.loads(properties.output)
    assert per_property[0]["property_code"] == "P1"
    assert per_property[0]["leases"] >= 1
    months = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "expiring",
        "--as-of",
        "2026-06-01",
        "--within-days",
        "400",
        "--by-month",
    )
    assert months.exit_code == 0, months.output
    per_month = json.loads(months.output)
    assert per_month[0]["month"] == "2026-12"
    assert per_month[0]["leases"] >= 1
    sheet = tmp_path / "expiring-by-month.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "expiring",
        "--as-of",
        "2026-06-01",
        "--within-days",
        "400",
        "--by-month",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("month,leases,rent_cents")


def test_the_concessions_are_added_up_per_property_and_tenant(tmp_path: Path) -> None:
    """Free rent is budgeted per property and agreed per tenant, so both cuts come off one read."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    given = run_cli(
        runner,
        db_path,
        "lease",
        "abatement",
        "add",
        "L-1",
        "--from",
        "2026-01-01",
        "--to",
        "2026-03-31",
        "--percent",
        "50",
        "--reason",
        "fit-out",
    )
    assert given.exit_code == 0, given.output
    by_property = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "concessions",
        "--as-of",
        "2026-02-01",
        "--by-property",
    )
    assert by_property.exit_code == 0, by_property.output
    properties = json.loads(by_property.output)
    assert properties[0]["property"] == "P1"
    assert properties[0]["leases"] == 1
    by_tenant = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "concessions",
        "--as-of",
        "2026-02-01",
        "--by-tenant",
    )
    assert by_tenant.exit_code == 0, by_tenant.output
    tenants = json.loads(by_tenant.output)
    assert tenants[0]["tenant"] == "Acme Ltd"
    assert tenants[0]["given_cents"] == properties[0]["given_cents"]
    sheet = tmp_path / "concessions-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "concessions",
        "--as-of",
        "2026-02-01",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("key,leases,days,given_cents")


def test_the_due_options_are_counted_per_property_and_kind(tmp_path: Path) -> None:
    """A renewal desk works property by property and kind by kind, so both cuts exist."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    made = run_cli(
        runner,
        db_path,
        "lease",
        "option",
        "add",
        "L-1",
        "--kind",
        "renewal",
        "--from",
        "2026-10-01",
        "--to",
        "2026-11-30",
        "--notice-days",
        "60",
    )
    assert made.exit_code == 0, made.output
    by_property = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "options-expiring",
        "--as-of",
        "2026-06-01",
        "--within-days",
        "400",
        "--by-property",
    )
    assert by_property.exit_code == 0, by_property.output
    properties = json.loads(by_property.output)
    assert properties[0]["property"] == "P1"
    assert properties[0]["options"] >= 1
    by_kind = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "options-expiring",
        "--as-of",
        "2026-06-01",
        "--within-days",
        "400",
        "--by-kind",
    )
    assert by_kind.exit_code == 0, by_kind.output
    kinds = json.loads(by_kind.output)
    assert kinds[0]["kind"] == "renewal"
    assert kinds[0]["options"] == properties[0]["options"]
    sheet = tmp_path / "options-by-kind.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "options-expiring",
        "--as-of",
        "2026-06-01",
        "--within-days",
        "400",
        "--by-kind",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("key,options,soonest_days_left")


def test_the_expiry_ladder_adds_the_roll_off_up_per_property(tmp_path: Path) -> None:
    """A portfolio is planned per property, so the ladder answers that way too."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "expiry-ladder",
        "--by-property",
        "--as-of",
        "2026-06-01",
    )
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    assert [row["property_code"] for row in rows] == ["P1"]
    assert rows[0]["leases"] == 1
    assert rows[0]["share_bp"] == 10000


def test_the_renewal_gaps_are_counted_per_property(tmp_path: Path) -> None:
    """A property manager works a list of properties, so the gaps are counted that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "renewal-gaps", "--by-property")
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []


def test_the_pending_renewals_are_counted_per_property(tmp_path: Path) -> None:
    """Activation is chased on a property, so the renewals waiting are counted that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "renewals-pending", "--by-property")
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []


def test_the_months_renewals_are_counted_per_property(tmp_path: Path) -> None:
    """Who chases a lapsed renewal is a property, so the month is counted that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner, db_path, "--json", "report", "renewals-month", "--month", "2026-06", "--by-property"
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []


def test_the_waiting_successors_are_added_up_per_property(tmp_path: Path) -> None:
    """The billing a successor brings lands on a property, so it is added up that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "renewal-forecast", "--by-property")
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []


def test_the_pending_renewals_are_counted_per_month(tmp_path: Path) -> None:
    """A successor that never started has a month it was due, so the wait is counted that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "renewals-pending", "--by-month")
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []


def test_the_forecast_is_added_up_per_month(tmp_path: Path) -> None:
    """A rent budget is set a month at a time, so the changes are added up by the month."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "forecast", "--by-month")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_months_renewals_are_counted_by_outcome(tmp_path: Path) -> None:
    """What lapsed by default is the line the office has to explain, so it is counted apart."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner, db_path, "--json", "report", "renewals-month", "--month", "2026-06", "--by-outcome"
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_pipeline_is_counted_per_stage(tmp_path: Path) -> None:
    """The pipeline is worked stage by stage, so the renewals in flight are counted that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "renewal-pipeline", "--by-stage")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_roll_movement_is_added_up_per_month(tmp_path: Path) -> None:
    """A month the roll moved is the story behind the rent, so the events are added up per month."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "roll-movement",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-month",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_properties_are_banded_by_how_hard_they_churn(tmp_path: Path) -> None:
    """A property churning a quarter of its units a year is the one to look at, so it is banded."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "turnover",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-band",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_contracted_income_is_added_up_per_year(tmp_path: Path) -> None:
    """A budget is set per year, so the months the leases promise are added up per calendar year."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "contracted-income", "--by-year")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_roll_off_is_added_up_per_tenant(tmp_path: Path) -> None:
    """A tenant whose leases all stop in one year is a renewal conversation, so it is split."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "expiry-ladder", "--by-tenant")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_due_options_are_counted_per_tenant(tmp_path: Path) -> None:
    """A tenant with three decisions due at once is a relationship call, so they are grouped."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "options-expiring", "--by-tenant")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_renewal_uplift_is_added_up_per_tenant(tmp_path: Path) -> None:
    """Two leases renewing at once is one negotiation, so the uplift is summed per tenant."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "renewal-uplift",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-tenant",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_roll_off_is_added_up_per_month(tmp_path: Path) -> None:
    """Which month the leases stop in is when the rent stops, so the ladder is split by month."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "expiry-ladder", "--by-month")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_renewals_in_flight_are_counted_per_tenant(tmp_path: Path) -> None:
    """A tenant with two renewals landing together is one conversation, so they are counted."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "renewal-pipeline", "--by-tenant")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)
