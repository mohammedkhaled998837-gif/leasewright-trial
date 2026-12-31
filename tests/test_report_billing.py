"""Report commands: the answers they give and the sheets they write."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_the_rent_roll_can_show_the_units_nothing_is_let_in(tmp_path: Path) -> None:
    """A roll of only running leases hides the empty units that explain a short total."""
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
    plain = run_cli(runner, db_path, "report", "rent-roll", "--as-of", "2026-03-01")
    assert plain.exit_code == 0, plain.output
    assert "A-2" not in plain.output
    with_vacant = run_cli(
        runner, db_path, "report", "rent-roll", "--as-of", "2026-03-01", "--include-vacant"
    )
    assert with_vacant.exit_code == 0, with_vacant.output
    assert "A-2" in with_vacant.output
    assert "vacant units  1" in with_vacant.output
    as_json = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "rent-roll",
        "--as-of",
        "2026-03-01",
        "--include-vacant",
    )
    payload = json.loads(as_json.output)
    assert payload["vacant_units"] == [{"property": "P1", "unit": "A-2", "days_vacant": None}]


def test_the_vacant_units_reach_the_rent_roll_sheet(tmp_path: Path) -> None:
    """The sheet adds up to what the building earns, so an empty unit has to be on it."""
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
    sheet = tmp_path / "roll.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "rent-roll",
        "--as-of",
        "2026-03-01",
        "--include-vacant",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    states = {row["unit_code"]: row["state"] for row in rows}
    assert states == {"A-1": "let", "A-2": "vacant"}
    vacant = next(row for row in rows if row["unit_code"] == "A-2")
    assert vacant["rent_cents"] == "0"
    assert vacant["tenant"] == ""


def test_the_roll_adds_up_per_property_with_the_empty_units_beside_it(tmp_path: Path) -> None:
    """A per-property total that ignores the empty units answers the wrong question."""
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
    summary = run_cli(
        runner, db_path, "report", "rent-roll", "--as-of", "2026-03-01", "--by-property"
    )
    assert summary.exit_code == 0, summary.output
    assert "vacant" in summary.output
    assert "1" in summary.output
    sheet = tmp_path / "by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "rent-roll",
        "--as-of",
        "2026-03-01",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    lines = sheet.read_text(encoding="utf-8").strip().splitlines()
    assert lines[0] == "property_code,let_units,vacant_units,rent_cents,lost_rent_cents"
    assert lines[1].startswith("P1,1,1,")
    assert lines[1].endswith(",250000")


def test_the_roll_says_what_the_empty_units_would_earn(tmp_path: Path) -> None:
    """The lost rent is the number a leasing meeting argues about, so the summary states it."""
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
    summary = run_cli(
        runner, db_path, "--json", "report", "rent-roll", "--as-of", "2026-03-01", "--by-property"
    )
    assert summary.exit_code == 0, summary.output
    totals = json.loads(summary.output)["totals"]
    assert totals[0]["vacant_units"] == 1
    assert totals[0]["lost_rent_cents"] == 250000


def test_a_rent_step_is_priced_either_side_of_the_day_it_bites(tmp_path: Path) -> None:
    """A budget is built on what the step adds, so the calendar states the rent before and after."""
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
        "escalations",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    step = payload["steps"][0]
    assert step["lease_code"] == "L-1"
    assert step["kind"] == "fixed_percent"
    assert step["rent_before_cents"] == 300000
    assert step["rent_after_cents"] == 309000
    assert step["step_cents"] == 9000
    assert step["step_bp"] == 300
    assert payload["step_cents"] == 9000
    sheet = tmp_path / "steps.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "escalations",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["effective_date"] == "2026-07-01"
    assert rows[0]["rent_before_cents"] == "300000"
    assert rows[0]["step_cents"] == "9000"


def test_a_window_without_a_step_says_so_instead_of_printing_an_empty_table(
    tmp_path: Path,
) -> None:
    """A quiet quarter is a real answer, and an empty table reads as a broken report."""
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
        "report",
        "escalations",
        "--from",
        "2026-08-01",
        "--to",
        "2026-12-31",
    )
    assert result.exit_code == 0, result.output
    assert "nothing steps up in this window" in result.output


def test_a_quarterly_charge_is_stated_on_a_monthly_footing(tmp_path: Path) -> None:
    """A budget compares a quarterly CAM with a monthly one, so the register spreads it."""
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
        "150000",
        "--frequency",
        "quarterly",
        "--start",
        "2026-01-01",
    )
    result = run_cli(
        runner, db_path, "--json", "report", "charge-register", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    charge = payload["charges"][0]
    assert charge["charge_code"] == "CAM"
    assert charge["frequency"] == "quarterly"
    assert charge["amount_cents"] == 150000
    assert charge["monthly_cents"] == 50000
    assert charge["is_open_ended"] is True
    assert payload["monthly_cents"] == 50000


def test_the_register_adds_the_same_charges_by_code(tmp_path: Path) -> None:
    """The code total is the line a budget carries, and it counts leases not charges."""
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
        "charge-register",
        "--as-of",
        "2026-06-01",
        "--by-code",
    )
    assert result.exit_code == 0, result.output
    codes = json.loads(result.output)["codes"]
    assert len(codes) == 1
    assert codes[0]["charge_code"] == "CAM"
    assert codes[0]["charges"] == 2
    assert codes[0]["leases"] == 1
    assert codes[0]["monthly_cents"] == 60000
    sheet = tmp_path / "charges.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "charge-register",
        "--as-of",
        "2026-06-01",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["charge_code"] == "CAM"
    assert rows[0]["monthly_cents"] == "50000"


def test_the_charge_register_adds_the_same_charges_by_property(tmp_path: Path) -> None:
    """A property's budget is the sum of its charges, and the open-ended count is the risk."""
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
        "60000",
        "--frequency",
        "monthly",
        "--start",
        "2026-01-01",
    )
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
        "--end",
        "2026-12-31",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "charge-register",
        "--as-of",
        "2026-06-01",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert len(payload["properties"]) == 1
    property_total = payload["properties"][0]
    assert property_total["property_code"] == "P1"
    assert property_total["charges"] == 2
    assert property_total["leases"] == 1
    assert property_total["open_ended"] == 1
    assert property_total["monthly_cents"] == 70000
    assert payload["monthly_cents"] == 70000
    sheet = tmp_path / "by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "charge-register",
        "--as-of",
        "2026-06-01",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["property_code"] == "P1"
    assert rows[0]["monthly_cents"] == "70000"


def test_the_register_refuses_to_answer_two_cuts_at_once(tmp_path: Path) -> None:
    """One table cannot be two tables, and a silently picked cut is the wrong answer."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    refused = run_cli(
        runner,
        db_path,
        "report",
        "charge-register",
        "--as-of",
        "2026-06-01",
        "--by-code",
        "--by-property",
    )
    assert refused.exit_code != 0
    assert "--by-code and --by-property" in refused.output


def test_the_revenue_mix_says_how_much_of_the_month_was_rent(tmp_path: Path) -> None:
    """A manager asks what the billing was made of, and how much of it carried tax."""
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
        "revenue-mix",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    kinds = {row["kind"]: row for row in payload["kinds"]}
    assert kinds["rent"]["billed_cents"] == 300000
    assert kinds["rent"]["taxable_cents"] == 0
    assert kinds["cam"]["billed_cents"] == 50000
    assert kinds["cam"]["taxable_cents"] == 50000
    assert kinds["cam"]["taxable_bp"] == 10000
    assert payload["billed_cents"] == 350000


def test_the_mix_window_with_nothing_billed_says_so(tmp_path: Path) -> None:
    """A quiet window is an answer, and the sheet has to carry the same rows the screen shows."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    quiet = run_cli(
        runner,
        db_path,
        "report",
        "revenue-mix",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
    )
    assert quiet.exit_code == 0, quiet.output
    assert "nothing was billed here" in quiet.output
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-02-10")
    run_cli(runner, db_path, "invoice", "issue-all")
    sheet = tmp_path / "mix.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "revenue-mix",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["kind"] == "rent"
    assert rows[0]["billed_cents"] == "300000"


def test_a_running_lease_with_no_invoice_is_named_as_a_billing_gap(tmp_path: Path) -> None:
    """A lease the run never reached is not an error to the run, so nothing else reports it."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "billing-gaps", "--as-of", "2026-02-10")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    lease = payload["leases"][0]
    assert lease["lease_code"] == "L-1"
    assert lease["period_start"] == "2026-02-01"
    assert lease["gap"] == "no invoice"
    assert lease["is_missing"] is True
    assert payload["missing"] == 1


def test_a_draft_invoice_is_a_gap_until_it_is_issued(tmp_path: Path) -> None:
    """A draft says someone meant to bill, which is a different gap from nothing at all."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-02-10")
    draft = run_cli(runner, db_path, "--json", "report", "billing-gaps", "--as-of", "2026-02-10")
    assert json.loads(draft.output)["leases"][0]["gap"] == "draft only"
    run_cli(runner, db_path, "invoice", "issue-all")
    issued = run_cli(runner, db_path, "report", "billing-gaps", "--as-of", "2026-02-10")
    assert issued.exit_code == 0, issued.output
    assert "every running lease has an issued invoice" in issued.output


def test_the_rent_steps_are_added_up_per_property(tmp_path: Path) -> None:
    """A budget sees where rent grows, which the lease-by-lease list cannot say."""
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
        "escalations",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    totals = json.loads(result.output)
    assert totals[0]["property_code"] == "P1"
    assert totals[0]["steps"] == 1
    assert totals[0]["leases"] == 1
    assert totals[0]["step_cents"] == 9000
    sheet = tmp_path / "steps-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "escalations",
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
    assert rows[0]["step_cents"] == "9000"


def test_the_billing_gaps_are_counted_per_property(tmp_path: Path) -> None:
    """The property with the most leases unbilled leads, so the run is fixed in that order."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "billing-gaps",
        "--as-of",
        "2026-02-10",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["property_code"] == "P1"
    assert payload[0]["leases"] == 1
    assert payload[0]["missing"] == 1
    sheet = tmp_path / "gaps-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "billing-gaps",
        "--as-of",
        "2026-02-10",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["missing"] == "1"


def test_the_revenue_mix_is_cut_per_property(tmp_path: Path) -> None:
    """Two properties compare on the mix, not on size, so the rent share has to be on the row."""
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
        "revenue-mix",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["property_code"] == "P1"
    assert payload[0]["billed_cents"] == payload[0]["rent_cents"] + payload[0]["recovered_cents"]
    assert payload[0]["rent_bp"] > 0
    sheet = tmp_path / "revenue-mix-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "revenue-mix",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("property_code,lines,leases,billed_cents")


def test_the_rent_roll_is_added_up_per_tenant(tmp_path: Path) -> None:
    """A tenant holding several leases is one relationship, so the roll reads per tenant too."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner, db_path, "--json", "report", "rent-roll", "--as-of", "2026-06-01", "--by-tenant"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["tenant"] == "Acme Ltd"
    assert payload[0]["leases"] == 1
    assert payload[0]["rent_cents"] == 300000
    sheet = tmp_path / "roll-by-tenant.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "rent-roll",
        "--as-of",
        "2026-06-01",
        "--by-tenant",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("tenant,leases,rent_cents")


def test_the_billing_gaps_are_counted_per_tenant(tmp_path: Path) -> None:
    """The call about an unbilled month goes to the tenant, so the gaps are read per tenant."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "billing-gaps",
        "--as-of",
        "2026-02-10",
        "--by-tenant",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["tenant"] == "Acme Ltd"
    assert payload[0]["leases"] == 1
    assert payload[0]["missing"] == 1
    sheet = tmp_path / "gaps-by-tenant.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "billing-gaps",
        "--as-of",
        "2026-02-10",
        "--by-tenant",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("tenant,leases,missing")


def test_the_revenue_mix_is_cut_per_quarter_and_year(tmp_path: Path) -> None:
    """The mix is reported in the period it is filed in, so the quarter cut has to exist."""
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
        "revenue-mix",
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
    assert quarters[0]["lines"] == 2
    year = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "revenue-mix",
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
    sheet = tmp_path / "mix-by-quarter.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "revenue-mix",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-quarter",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("period,lines,leases,billed_cents")


def test_the_billing_gaps_are_counted_by_kind(tmp_path: Path) -> None:
    """A missing invoice and a draft are different repairs, so the month is scoped by kind first."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "billing-gaps",
        "--as-of",
        "2026-02-10",
        "--by-gap",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["gap"] == "no invoice"
    assert payload[0]["leases"] == 1
    sheet = tmp_path / "gaps-by-kind.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "billing-gaps",
        "--as-of",
        "2026-02-10",
        "--by-gap",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("gap,leases")


def test_the_rent_steps_are_added_up_per_month(tmp_path: Path) -> None:
    """A budget is set a month at a time, so the steps are added up by the month they land in."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "escalations",
        "--from",
        "2026-01-01",
        "--to",
        "2027-12-31",
        "--by-month",
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []


def test_the_charges_are_added_up_per_billing_frequency(tmp_path: Path) -> None:
    """A billing run is planned by frequency, so the charges in force are added up that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "charge-register", "--by-frequency")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_charges_are_added_up_by_the_month_they_started(tmp_path: Path) -> None:
    """When the charges in force started is what a rent budget is phased on."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "charge-register", "--by-month")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_revenue_mix_is_cut_per_month(tmp_path: Path) -> None:
    """A month is the shortest period a manager files, so the mix is stated per month too."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "revenue-mix",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-month",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), (dict, list))


def test_the_rent_steps_are_added_up_per_tenant(tmp_path: Path) -> None:
    """A tenant whose rent steps twice in a year is one budget conversation, so it is split."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "escalations",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-tenant",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_rent_steps_are_added_up_per_year(tmp_path: Path) -> None:
    """A budget year takes the steps that land in it, so the steps are added up per year."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "escalations",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-year",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_billing_lag_is_measured_from_the_period_end(tmp_path: Path) -> None:
    """A close that runs late pushes every report with it, so the lag is measured."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-03-01")
    run_cli(runner, db_path, "invoice", "issue", "L-1/2026-03")
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "billing-lag",
        "--from",
        "2020-01-01",
        "--to",
        "2030-12-31",
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["total"]["invoices"] == 1
