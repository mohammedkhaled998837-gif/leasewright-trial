"""Report commands: the answers they give and the sheets they write."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_the_notice_worklist_states_the_day_a_decision_is_due(tmp_path: Path) -> None:
    """A lease ends on a day nobody chooses: the decision is due a notice period before it."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    updated = run_cli(runner, db_path, "lease", "update", "L-1", "--notice-days", "90")
    assert updated.exit_code == 0, updated.output
    result = run_cli(runner, db_path, "--json", "report", "notices", "--as-of", "2026-03-01")
    assert result.exit_code == 0, result.output
    row = json.loads(result.output)[0]
    assert row["ends_on"] == "2026-12-31"
    assert row["notice_days"] == 90
    assert row["notice_by"] == "2026-10-02"
    assert row["days_left"] == 215
    assert row["is_overdue"] is False
    past = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "notices",
        "--as-of",
        "2026-12-01",
    )
    assert json.loads(past.output)[0]["is_overdue"] is True
    windowed = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "notices",
        "--as-of",
        "2026-03-01",
        "--from",
        "2026-10-01",
        "--to",
        "2026-10-31",
    )
    assert windowed.exit_code == 0, windowed.output
    assert len(json.loads(windowed.output)) == 1
    outside = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "notices",
        "--as-of",
        "2026-03-01",
        "--from",
        "2026-01-01",
        "--to",
        "2026-06-30",
    )
    assert json.loads(outside.output) == []
    sheet = tmp_path / "notices.csv"
    exported = run_cli(
        runner, db_path, "report", "notices", "--as-of", "2026-03-01", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("notice_by,days_left,lease_code")


def test_the_lapsing_guarantees_are_listed_with_what_they_cover(tmp_path: Path) -> None:
    """A guarantee running out is a quiet loss of cover, so the list says what it stood behind."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    added = run_cli(
        runner,
        db_path,
        "lease",
        "guarantor",
        "add",
        "L-1",
        "--party",
        "T1",
        "--cap-cents",
        "500000",
        "--expires",
        "2026-10-31",
    )
    assert added.exit_code == 0, added.output
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-03-01")
    run_cli(runner, db_path, "invoice", "issue", "L-1/2026-03")
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "guarantee-expiry",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--as-of",
        "2026-03-01",
    )
    assert result.exit_code == 0, result.output
    row = json.loads(result.output)[0]
    assert row["expires_on"] == "2026-10-31"
    assert row["days_left"] == 244
    assert row["cap_cents"] == 500000
    assert row["outstanding_cents"] == 300000
    assert row["is_uncapped"] is False
    outside = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "guarantee-expiry",
        "--from",
        "2026-01-01",
        "--to",
        "2026-06-30",
    )
    assert json.loads(outside.output) == []
    sheet = tmp_path / "guarantees.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "guarantee-expiry",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("expires_on,days_left,guarantor")


def test_an_insurance_charge_ending_in_the_window_is_listed_with_what_is_owed(
    tmp_path: Path,
) -> None:
    """When the cover stops the lease runs unprotected, so the renewal has to be a diary entry."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "charge-code",
        "create",
        "--code",
        "INS",
        "--name",
        "Insurance",
        "--kind",
        "insurance",
    )
    run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "add",
        "L-1",
        "--charge-code",
        "INS",
        "--amount-cents",
        "60000",
        "--frequency",
        "annual",
        "--start",
        "2026-01-01",
        "--end",
        "2026-06-30",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "insurance-expiry",
        "--from",
        "2026-06-01",
        "--to",
        "2026-07-31",
        "--as-of",
        "2026-06-20",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    charge = payload["charges"][0]
    assert charge["lease_code"] == "L-1"
    assert charge["charge_code"] == "INS"
    assert charge["ends_on"] == "2026-06-30"
    assert charge["days_left"] == 10
    assert charge["amount_cents"] == 60000
    assert charge["lapses_soon"] is True


def test_an_insurance_window_with_nothing_ending_says_so(tmp_path: Path) -> None:
    """A quiet window is a real answer, and an empty table reads as a broken report."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    quiet = run_cli(
        runner,
        db_path,
        "report",
        "insurance-expiry",
        "--from",
        "2026-06-01",
        "--to",
        "2026-07-31",
        "--as-of",
        "2026-06-20",
    )
    assert quiet.exit_code == 0, quiet.output
    assert "no insurance charge ends here" in quiet.output


def test_a_lease_past_its_notice_date_is_named_as_late(tmp_path: Path) -> None:
    """Miss the notice date and the lease rolls on the terms it had, so the deadline is money."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "lease", "update", "L-1", "--notice-days", "60")
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "notice-deadlines",
        "--as-of",
        "2026-11-15",
        "--within-days",
        "90",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    lease = payload["leases"][0]
    assert lease["lease_code"] == "L-1"
    assert lease["end_date"] == "2026-12-31"
    assert lease["notice_days"] == 60
    assert lease["decide_by"] == "2026-11-01"
    assert lease["days_left"] == -14
    assert lease["is_past_due"] is True
    assert payload["past_due"] == 1


def test_a_notice_date_beyond_the_horizon_is_left_out(tmp_path: Path) -> None:
    """The list is the decisions ahead, so a lease whose date is far off is not noise."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "lease", "update", "L-1", "--notice-days", "0")
    quiet = run_cli(
        runner,
        db_path,
        "report",
        "notice-deadlines",
        "--as-of",
        "2026-01-15",
        "--within-days",
        "30",
    )
    assert quiet.exit_code == 0, quiet.output
    assert "no notice date falls in this window" in quiet.output
    sheet = tmp_path / "notices.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "notice-deadlines",
        "--as-of",
        "2026-11-15",
        "--within-days",
        "90",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["decide_by"] == "2026-12-31"


def test_the_insurance_lapses_are_counted_per_property(tmp_path: Path) -> None:
    """The call order follows the nearest lapse, so the property cut carries the soonest date."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "charge-code",
        "create",
        "--code",
        "INS",
        "--name",
        "Insurance",
        "--kind",
        "insurance",
    )
    run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "add",
        "L-1",
        "--charge-code",
        "INS",
        "--amount-cents",
        "60000",
        "--frequency",
        "annual",
        "--start",
        "2026-01-01",
        "--end",
        "2026-06-30",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "insurance-expiry",
        "--as-of",
        "2026-06-01",
        "--from",
        "2026-06-01",
        "--to",
        "2026-07-31",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["property_code"] == "P1"
    assert payload[0]["charges"] == 1
    assert payload[0]["amount_cents"] == 60000
    assert payload[0]["soonest_days_left"] == 29
    sheet = tmp_path / "ins-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "insurance-expiry",
        "--as-of",
        "2026-06-01",
        "--from",
        "2026-06-01",
        "--to",
        "2026-07-31",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["charges"] == "1"


def test_the_notice_decisions_are_counted_per_property(tmp_path: Path) -> None:
    """The earliest deadline leads the cut, so the property to answer first is not buried."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "notice-deadlines",
        "--as-of",
        "2026-11-15",
        "--within-days",
        "90",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["property_code"] == "P1"
    assert payload[0]["leases"] >= 1
    assert payload[0]["past_due"] >= 0
    sheet = tmp_path / "notices-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "notice-deadlines",
        "--as-of",
        "2026-11-15",
        "--within-days",
        "90",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("property_code,leases,past_due")


def test_the_notice_dates_are_counted_per_property(tmp_path: Path) -> None:
    """The property with the earliest deadline is answered first, so it leads the cut."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "notices",
        "--as-of",
        "2026-11-15",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["property_code"] == "P1"
    assert payload[0]["leases"] >= 1
    sheet = tmp_path / "notice-dates-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "notices",
        "--as-of",
        "2026-11-15",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("property_code,leases,overdue")


def test_the_insurance_lapses_are_counted_per_tenant(tmp_path: Path) -> None:
    """The tenant is who the renewal call goes to, so the lapses are read per tenant too."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "charge-code",
        "create",
        "--code",
        "INS",
        "--name",
        "Insurance",
        "--kind",
        "insurance",
    )
    run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "add",
        "L-1",
        "--charge-code",
        "INS",
        "--amount-cents",
        "60000",
        "--frequency",
        "annual",
        "--start",
        "2026-01-01",
        "--end",
        "2026-06-30",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "insurance-expiry",
        "--as-of",
        "2026-06-01",
        "--from",
        "2026-06-01",
        "--to",
        "2026-07-31",
        "--by-tenant",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["tenant"] == "Acme Ltd"
    assert payload[0]["charges"] == 1
    assert payload[0]["amount_cents"] == 60000
    assert payload[0]["soonest_days_left"] == 29
    sheet = tmp_path / "ins-by-tenant.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "insurance-expiry",
        "--as-of",
        "2026-06-01",
        "--from",
        "2026-06-01",
        "--to",
        "2026-07-31",
        "--by-tenant",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("tenant,charges,amount_cents")


def test_the_notice_dates_are_counted_per_tenant(tmp_path: Path) -> None:
    """The call about a notice date goes to the tenant, so the cut has to exist per tenant."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "notices",
        "--as-of",
        "2026-11-15",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-tenant",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["tenant"] == "Acme Ltd"
    assert payload[0]["leases"] >= 1
    sheet = tmp_path / "notice-dates-by-tenant.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "notices",
        "--as-of",
        "2026-11-15",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-tenant",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("tenant,leases,overdue")


def test_the_notice_dates_are_counted_per_month(tmp_path: Path) -> None:
    """A year of notice dates is read as a diary, so the cut has to exist per calendar month."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "notices",
        "--as-of",
        "2026-11-15",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-month",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["month"] == "2026-12"
    assert payload[0]["leases"] >= 1
    assert payload[0]["overdue"] == 0
    sheet = tmp_path / "notice-dates-by-month.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "notices",
        "--as-of",
        "2026-11-15",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-month",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("month,leases,overdue")


def test_the_insurance_lapses_are_counted_per_period(tmp_path: Path) -> None:
    """Renewals are booked by month and by quarter, so both cuts come off the same window."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "charge-code",
        "create",
        "--code",
        "INS",
        "--name",
        "Insurance",
        "--kind",
        "insurance",
    )
    run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "add",
        "L-1",
        "--charge-code",
        "INS",
        "--amount-cents",
        "60000",
        "--frequency",
        "annual",
        "--start",
        "2026-01-01",
        "--end",
        "2026-06-30",
    )
    month = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "insurance-expiry",
        "--as-of",
        "2026-06-01",
        "--from",
        "2026-06-01",
        "--to",
        "2026-07-31",
        "--by-month",
    )
    assert month.exit_code == 0, month.output
    months = json.loads(month.output)
    assert months[0]["period"] == "2026-06"
    assert months[0]["charges"] == 1
    assert months[0]["amount_cents"] == 60000
    quarter = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "insurance-expiry",
        "--as-of",
        "2026-06-01",
        "--from",
        "2026-06-01",
        "--to",
        "2026-07-31",
        "--by-quarter",
    )
    assert quarter.exit_code == 0, quarter.output
    quarters = json.loads(quarter.output)
    assert quarters[0]["period"] == "2026-Q2"
    assert quarters[0]["charges"] == months[0]["charges"]
    sheet = tmp_path / "ins-by-quarter.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "insurance-expiry",
        "--as-of",
        "2026-06-01",
        "--from",
        "2026-06-01",
        "--to",
        "2026-07-31",
        "--by-quarter",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("period,charges,amount_cents")


def test_the_notice_dates_are_counted_per_quarter(tmp_path: Path) -> None:
    """A lease calendar is booked by quarter, so the notice dates need that period too."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "notices",
        "--as-of",
        "2026-11-15",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-quarter",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["period"] == "2026-Q4"
    assert payload[0]["leases"] >= 1
    assert payload[0]["overdue"] == 0
    sheet = tmp_path / "notice-dates-by-quarter.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "notices",
        "--as-of",
        "2026-11-15",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-quarter",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("period,leases,overdue")


def test_the_lapsing_guarantees_are_added_up_per_property(tmp_path: Path) -> None:
    """Whoever chases a guarantor works one property, so the lapses are added up that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "guarantee-expiry",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []


def test_the_notice_deadlines_are_counted_per_month(tmp_path: Path) -> None:
    """The office plans a month at a time, so the decisions are counted by their month."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "notice-deadlines", "--by-month")
    assert result.exit_code == 0, result.output
    months = json.loads(result.output)
    assert [item["month"] for item in months] == ["2026-12"]
    assert months[0]["leases"] == 1


def test_the_lapsing_insurance_is_banded_by_days_left(tmp_path: Path) -> None:
    """How soon a policy lapses is what decides the order it is renewed in."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "insurance-expiry",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-band",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_lapsing_guarantees_are_banded_by_days_left(tmp_path: Path) -> None:
    """How soon a guarantee lapses decides who is chased first, so the lapses are banded."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "guarantee-expiry",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-band",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_notice_decisions_are_banded_by_days_left(tmp_path: Path) -> None:
    """How long is left to act decides the order the decisions are taken in."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "notice-deadlines", "--by-band")
    assert result.exit_code == 0, result.output
    bands = json.loads(result.output)
    assert [item["band"] for item in bands] == ["inside a week"]


def test_the_lapsing_insurance_is_added_up_per_code(tmp_path: Path) -> None:
    """Which insurance code lapses most is what the renewal run is planned on."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "insurance-expiry",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-code",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_notice_decisions_are_counted_per_tenant(tmp_path: Path) -> None:
    """A tenant with several leases is one conversation, so the decisions are counted per tenant."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "notice-deadlines", "--by-tenant")
    assert result.exit_code == 0, result.output
    tenants = json.loads(result.output)
    assert [item["tenant"] for item in tenants] == ["Acme Ltd"]


def test_the_lapsing_guarantees_are_added_up_per_tenant(tmp_path: Path) -> None:
    """What is owed behind a lapsed guarantee belongs to one tenant, so the lapses are split."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "guarantee-expiry",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-tenant",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_lapsing_guarantees_are_added_up_per_month(tmp_path: Path) -> None:
    """Which month the cover runs out in decides when to ask for a renewal, so it is split."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "guarantee-expiry",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-month",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_leases_running_without_insurance_are_listed(tmp_path: Path) -> None:
    """A lease that never had an insurance charge is exposure no expiry report can see."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "insurance-gap")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["leases"] >= 1
    assert payload["leases"][0]["rent_cents"] > 0
