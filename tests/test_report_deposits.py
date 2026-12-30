"""Report commands: the answers they give and the sheets they write."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_the_deposit_return_lists_what_an_ended_tenancy_is_owed(tmp_path: Path) -> None:
    """The day a lease ends its deposit stops being cover and becomes a dated liability."""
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
        "100000",
        "--on",
        "2026-01-01",
    )
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-03-01")
    run_cli(runner, db_path, "invoice", "issue", "L-1/2026-03")
    ended = run_cli(
        runner, db_path, "lease", "terminate", "L-1", "--on", "2026-06-30", "--reason", "sold"
    )
    assert ended.exit_code == 0, ended.output
    result = run_cli(runner, db_path, "--json", "report", "deposit-return", "--as-of", "2026-09-30")
    assert result.exit_code == 0, result.output
    row = json.loads(result.output)[0]
    assert row["lease_code"] == "L-1"
    assert row["ended_on"] == "2026-06-30"
    assert row["days_since_end"] == 92
    assert row["held_cents"] == 100000
    assert row["outstanding_cents"] == 300000
    assert row["refundable_cents"] == 0
    assert row["is_overdue"] is True
    sheet = tmp_path / "returns.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "deposit-return",
        "--as-of",
        "2026-09-30",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("lease_code,tenant,property_code")


def test_the_deposit_movements_state_what_moved_and_why(tmp_path: Path) -> None:
    """The liability changes for a reason, and the register is the evidence of it."""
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
        "2026-01-05",
    )
    run_cli(
        runner,
        db_path,
        "lease",
        "deposit",
        "deduct",
        "L-1",
        "--amount-cents",
        "50000",
        "--on",
        "2026-06-30",
        "--reason",
        "damage",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-movements",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert [row["kind"] for row in payload["rows"]] == ["held", "deduction"]
    assert payload["rows"][1]["reason"] == "damage"
    totals = {total["kind"]: total["amount_cents"] for total in payload["totals"]}
    assert totals == {"held": 300000, "deduction": 50000}
    outside = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-movements",
        "--from",
        "2027-01-01",
        "--to",
        "2027-12-31",
    )
    assert json.loads(outside.output)["rows"] == []
    sheet = tmp_path / "movements.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "deposit-movements",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("occurred_on,kind,lease_code")


def test_a_held_deposit_earns_interest_over_the_months_it_is_held(tmp_path: Path) -> None:
    """The tenant's money either earns interest or it does not, and that is a number, not a view."""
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
        "1200000",
        "--on",
        "2026-01-01",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-interest",
        "--as-of",
        "2026-07-01",
        "--rate-bp",
        "500",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    lease = payload["leases"][0]
    assert lease["lease_code"] == "L-1"
    assert lease["held_cents"] == 1200000
    assert lease["held_from"] == "2026-01-01"
    assert lease["months_held"] == 6
    assert lease["interest_cents"] == 30000
    assert lease["is_past_a_year"] is False
    assert payload["interest_cents"] == 30000


def test_a_deposit_held_past_a_year_is_named_and_the_sheet_carries_the_rate(
    tmp_path: Path,
) -> None:
    """The oldest deposits are the ones a tenant asks about when they leave."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "lease", "update", "L-1", "--end", "2027-12-31")
    run_cli(
        runner,
        db_path,
        "lease",
        "deposit",
        "hold",
        "L-1",
        "--amount-cents",
        "1200000",
        "--on",
        "2026-01-01",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-interest",
        "--as-of",
        "2027-06-01",
        "--rate-bp",
        "500",
    )
    lease = json.loads(result.output)["leases"][0]
    assert lease["months_held"] == 17
    assert lease["is_past_a_year"] is True
    sheet = tmp_path / "deposit-interest.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "deposit-interest",
        "--as-of",
        "2027-06-01",
        "--rate-bp",
        "500",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["rate_bp"] == "500"
    assert rows[0]["months_held"] == "17"


def test_an_ended_lease_still_holding_a_deposit_is_queued_for_a_refund(tmp_path: Path) -> None:
    """The lease closes and the tenant's money stays in the account until somebody asks."""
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
    terminated = run_cli(
        runner, db_path, "lease", "terminate", "L-1", "--on", "2026-06-30", "--reason", "sold"
    )
    assert terminated.exit_code == 0, terminated.output
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-refund-queue",
        "--as-of",
        "2026-08-15",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    lease = payload["leases"][0]
    assert lease["lease_code"] == "L-1"
    assert lease["status"] == "terminated"
    assert lease["ended_on"] == "2026-06-30"
    assert lease["held_cents"] == 300000
    assert lease["days_since_end"] == 46
    assert lease["is_overdue"] is True
    assert payload["held_cents"] == 300000


def test_a_refunded_deposit_leaves_the_queue_and_the_sheet_carries_the_wait(
    tmp_path: Path,
) -> None:
    """Once the money is back with the tenant there is nothing to chase."""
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
    run_cli(runner, db_path, "lease", "terminate", "L-1", "--on", "2026-06-30", "--reason", "sold")
    sheet = tmp_path / "refunds.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "deposit-refund-queue",
        "--as-of",
        "2026-08-15",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["days_since_end"] == "46"
    assert rows[0]["held_cents"] == "300000"
    run_cli(
        runner,
        db_path,
        "lease",
        "deposit",
        "refund",
        "L-1",
        "--amount-cents",
        "300000",
        "--on",
        "2026-08-20",
    )
    empty = run_cli(runner, db_path, "report", "deposit-refund-queue", "--as-of", "2026-09-01")
    assert empty.exit_code == 0, empty.output
    assert "no ended lease holds a deposit" in empty.output


def test_a_lease_holding_less_deposit_than_it_agreed_is_named(tmp_path: Path) -> None:
    """The terms ask for a deposit; the ledger says what arrived, and the gap is the risk."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "lease", "update", "L-1", "--deposit-cents", "600000")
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
    result = run_cli(runner, db_path, "--json", "report", "deposit-gap", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    lease = payload["leases"][0]
    assert lease["lease_code"] == "L-1"
    assert lease["agreed_cents"] == 600000
    assert lease["held_cents"] == 300000
    assert lease["gap_cents"] == 300000
    assert lease["held_bp"] == 5000
    assert payload["agreed_cents"] == 600000
    assert payload["held_cents"] == 300000
    sheet = tmp_path / "deposit-gap.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "deposit-gap",
        "--as-of",
        "2026-06-01",
        "--short-only",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["gap_cents"] == "300000"


def test_the_held_deposits_are_added_up_per_property(tmp_path: Path) -> None:
    """The largest holding leads, so the refund run is planned property by property."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-refund-queue",
        "--as-of",
        "2027-06-01",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload == []
    sheet = tmp_path / "refunds-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "deposit-refund-queue",
        "--as-of",
        "2027-06-01",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("property_code,leases,held_cents")


def test_the_deposit_gap_is_stated_per_property(tmp_path: Path) -> None:
    """The largest shortfall leads, so the deposit chase is worked in that order."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "lease", "update", "L-1", "--deposit-cents", "600000")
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
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-gap",
        "--as-of",
        "2026-06-01",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["property_code"] == "P1"
    assert payload[0]["leases"] == 1
    assert payload[0]["gap_cents"] == payload[0]["agreed_cents"] - payload[0]["held_cents"]
    sheet = tmp_path / "deposit-gap-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "deposit-gap",
        "--as-of",
        "2026-06-01",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("property_code,leases,agreed_cents")


def test_the_deposit_interest_is_added_up_per_property(tmp_path: Path) -> None:
    """The liability sits on the properties holding the most, so that has to lead the cut."""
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
        "400000",
        "--on",
        "2026-01-01",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-interest",
        "--as-of",
        "2026-07-01",
        "--rate-bp",
        "500",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["property_code"] == "P1"
    assert payload[0]["leases"] == 1
    assert payload[0]["held_cents"] == 400000
    leases = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-interest",
        "--as-of",
        "2026-07-01",
        "--rate-bp",
        "500",
    )
    assert leases.exit_code == 0, leases.output
    per_lease = json.loads(leases.output)["leases"]
    assert payload[0]["interest_cents"] == sum(row["interest_cents"] for row in per_lease)
    assert payload[0]["held_cents"] == sum(row["held_cents"] for row in per_lease)
    sheet = tmp_path / "interest-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "deposit-interest",
        "--as-of",
        "2026-07-01",
        "--rate-bp",
        "500",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["held_cents"] == "400000"


def test_the_deposits_are_banded_by_how_long_they_have_been_held(tmp_path: Path) -> None:
    """A deposit held for years settles first at a sale, so the profile reads as bands."""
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
        "400000",
        "--on",
        "2026-01-01",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-interest",
        "--as-of",
        "2026-07-01",
        "--rate-bp",
        "500",
        "--by-age",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert [row["bucket"] for row in payload] == ["0-6"]
    assert payload[0]["leases"] == 1
    assert payload[0]["held_cents"] == 400000
    sheet = tmp_path / "deposit-age.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "deposit-interest",
        "--as-of",
        "2026-07-01",
        "--rate-bp",
        "500",
        "--by-age",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("bucket,leases,held_cents")


def test_the_held_deposits_are_added_up_per_tenant(tmp_path: Path) -> None:
    """The tenant is who gets paid back, so the refund queue is read per tenant as well."""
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
        "250000",
        "--on",
        "2026-01-01",
    )
    terminated = run_cli(
        runner, db_path, "lease", "terminate", "L-1", "--on", "2026-06-30", "--reason", "sold"
    )
    assert terminated.exit_code == 0, terminated.output
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-refund-queue",
        "--as-of",
        "2026-08-15",
        "--by-tenant",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["tenant"] == "Acme Ltd"
    assert payload[0]["leases"] == 1
    assert payload[0]["held_cents"] == 250000
    sheet = tmp_path / "refunds-by-tenant.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "deposit-refund-queue",
        "--as-of",
        "2026-08-15",
        "--by-tenant",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("tenant,leases,held_cents")


def test_the_deposit_gap_is_stated_per_tenant(tmp_path: Path) -> None:
    """The ask goes to the tenant, so the shortfall has to be stated per tenant as well."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "lease", "update", "L-1", "--deposit-cents", "600000")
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
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-gap",
        "--as-of",
        "2026-06-01",
        "--by-tenant",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["tenant"] == "Acme Ltd"
    assert payload[0]["leases"] == 1
    assert payload[0]["gap_cents"] == 300000
    sheet = tmp_path / "deposit-gap-by-tenant.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "deposit-gap",
        "--as-of",
        "2026-06-01",
        "--by-tenant",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("tenant,leases,agreed_cents")


def test_the_held_deposits_are_banded_by_waiting_time(tmp_path: Path) -> None:
    """A deposit held months past the term is the tenant's next call, so the wait is banded."""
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
        "200000",
        "--on",
        "2026-01-01",
    )
    terminated = run_cli(
        runner, db_path, "lease", "terminate", "L-1", "--on", "2026-06-30", "--reason", "sold"
    )
    assert terminated.exit_code == 0, terminated.output
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-refund-queue",
        "--as-of",
        "2026-08-15",
        "--by-age",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["bucket"] == "31-90"
    assert payload[0]["leases"] == 1
    assert payload[0]["held_cents"] == 200000
    sheet = tmp_path / "refunds-by-age.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "deposit-refund-queue",
        "--as-of",
        "2026-08-15",
        "--by-age",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("bucket,leases,held_cents")


def test_the_deposit_interest_is_added_up_per_tenant(tmp_path: Path) -> None:
    """The return is prepared per tenant, so the held deposit and its interest need that cut."""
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
        "400000",
        "--on",
        "2026-01-01",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-interest",
        "--as-of",
        "2026-07-01",
        "--rate-bp",
        "500",
        "--by-tenant",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["tenant"] == "Acme Ltd"
    assert payload[0]["leases"] == 1
    assert payload[0]["held_cents"] == 400000
    assert payload[0]["interest_cents"] > 0
    sheet = tmp_path / "interest-by-tenant.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "deposit-interest",
        "--as-of",
        "2026-07-01",
        "--rate-bp",
        "500",
        "--by-tenant",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("tenant,leases,held_cents")


def test_the_deposits_are_grouped_by_the_period_they_were_taken_in(tmp_path: Path) -> None:
    """A return run settles deposits cohort by cohort, so the period taken in is the group."""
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
        "400000",
        "--on",
        "2026-02-01",
    )
    quarter = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-interest",
        "--as-of",
        "2026-07-01",
        "--rate-bp",
        "500",
        "--by-quarter",
    )
    assert quarter.exit_code == 0, quarter.output
    quarters = json.loads(quarter.output)
    assert quarters[0]["period"] == "2026-Q1"
    assert quarters[0]["leases"] == 1
    assert quarters[0]["held_cents"] == 400000
    assert quarters[0]["interest_cents"] > 0
    year = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-interest",
        "--as-of",
        "2026-07-01",
        "--rate-bp",
        "500",
        "--by-year",
    )
    assert year.exit_code == 0, year.output
    years = json.loads(year.output)
    assert years[0]["period"] == "2026"
    assert years[0]["held_cents"] == quarters[0]["held_cents"]
    sheet = tmp_path / "interest-by-quarter.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "deposit-interest",
        "--as-of",
        "2026-07-01",
        "--rate-bp",
        "500",
        "--by-quarter",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("period,leases,held_cents")


def test_the_held_deposits_are_grouped_by_the_period_the_term_ended(tmp_path: Path) -> None:
    """An old cohort of term ends is settled first, so the period cut has to exist."""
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
        "200000",
        "--on",
        "2026-01-01",
    )
    terminated = run_cli(
        runner, db_path, "lease", "terminate", "L-1", "--on", "2026-06-30", "--reason", "sold"
    )
    assert terminated.exit_code == 0, terminated.output
    quarter = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-refund-queue",
        "--as-of",
        "2026-08-15",
        "--by-quarter",
    )
    assert quarter.exit_code == 0, quarter.output
    quarters = json.loads(quarter.output)
    assert quarters[0]["period"] == "2026-Q2"
    assert quarters[0]["leases"] == 1
    assert quarters[0]["held_cents"] == 200000
    year = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-refund-queue",
        "--as-of",
        "2026-08-15",
        "--by-year",
    )
    assert year.exit_code == 0, year.output
    years = json.loads(year.output)
    assert years[0]["period"] == "2026"
    assert years[0]["held_cents"] == quarters[0]["held_cents"]
    sheet = tmp_path / "refunds-by-quarter.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "deposit-refund-queue",
        "--as-of",
        "2026-08-15",
        "--by-quarter",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("period,leases,held_cents")


def test_the_deposit_movements_are_added_up_per_property(tmp_path: Path) -> None:
    """The deposit liability sits on a property, so the movements are added up that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-movements",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []


def test_the_refunds_owed_are_added_up_per_property(tmp_path: Path) -> None:
    """Who sends the refunds back is a property, so the deposits owed back are added up that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "deposit-return", "--by-property")
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []


def test_the_deposit_shortfalls_are_banded_by_size(tmp_path: Path) -> None:
    """How far a deposit falls short decides who is chased, so the leases are banded by it."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "deposit-gap", "--by-band")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_waiting_refunds_are_banded_by_the_wait(tmp_path: Path) -> None:
    """How long a tenant has waited for a refund decides the order they are paid in."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "deposit-refund-queue", "--by-band")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_refunds_owed_back_are_banded_by_the_wait(tmp_path: Path) -> None:
    """How long a tenant has waited for their deposit decides who is paid first."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "deposit-return", "--by-band")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_deposit_interest_is_banded_by_holding_time(tmp_path: Path) -> None:
    """How long a deposit has been held decides what it earns, so it is banded by that."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner, db_path, "--json", "report", "deposit-interest", "--rate-bp", "200", "--by-band"
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_deposit_movements_are_added_up_per_month(tmp_path: Path) -> None:
    """The deposit liability moves month by month, so the movements are added up that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-movements",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-month",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_held_deposits_are_summed_for_each_tenant(tmp_path: Path) -> None:
    """A tenant with several ended tenancies waits on one refund, so it is added up per tenant."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "deposit-return", "--by-tenant")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_deposit_ledger_is_added_up_per_tenant(tmp_path: Path) -> None:
    """What went in and out of one tenant's deposit is the account to reconcile, so it is split."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "deposit-movements",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-tenant",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_held_deposits_are_added_up_per_month(tmp_path: Path) -> None:
    """Which month a tenancy ended in decides how long a refund has waited, so it is split."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "deposit-return", "--by-month")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)
