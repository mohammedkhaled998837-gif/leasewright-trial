"""Report commands: the answers they give and the sheets they write."""

from __future__ import annotations

import csv
import io
import json
from datetime import date
from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner

from leasewright.cli.context import AppContext
from leasewright.config import AppConfig
from test_cli import run_cli, seed


def test_the_cash_position_exports_a_single_row_sheet(tmp_path: Path) -> None:
    """The monthly report pack takes one row per property, not a screenshot."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "cash.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "cash",
        "--property",
        "P1",
        "--from",
        "2026-01-01",
        "--to",
        "2026-03-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    lines = sheet.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    assert "arrears_cents" in lines[0]


def test_the_lease_list_takes_a_property(tmp_path: Path) -> None:
    """A manager reads their own building, and the list answers for one property."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    mine = run_cli(runner, db_path, "--json", "lease", "list", "--property", "P1")
    assert mine.exit_code == 0, mine.output
    assert [item["code"] for item in json.loads(mine.output)] == ["L-1"]
    other = run_cli(runner, db_path, "--json", "lease", "list", "--property", "P9")
    assert other.exit_code == 0, other.output
    assert json.loads(other.output) == []


def test_the_payment_list_takes_a_method(tmp_path: Path) -> None:
    """Reconciling a bank account means reading one method at a time."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    for method in ("cash", "bank_transfer"):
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
            method,
        )
        assert recorded.exit_code == 0, recorded.output
    cash = run_cli(runner, db_path, "--json", "payment", "list", "--method", "cash")
    assert cash.exit_code == 0, cash.output
    rows = json.loads(cash.output)
    assert [row["method"] for row in rows] == ["cash"]


def test_the_invoice_list_takes_a_property(tmp_path: Path) -> None:
    """A property's billing is read on its own, without the rest of the portfolio."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    assert generated.exit_code == 0, generated.output
    mine = run_cli(runner, db_path, "--json", "invoice", "list", "--property", "P1")
    assert mine.exit_code == 0, mine.output
    assert len(json.loads(mine.output)) == 1
    other = run_cli(runner, db_path, "--json", "invoice", "list", "--property", "P9")
    assert other.exit_code == 0, other.output
    assert json.loads(other.output) == []


def test_the_lease_list_exports_a_sheet(tmp_path: Path) -> None:
    """The lease list is the portfolio in one page, and it leaves as a sheet."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "leases.csv"
    exported = run_cli(runner, db_path, "lease", "list", "--csv", str(sheet))
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert text.startswith("code,status,start_date")
    assert "L-1" in text


def test_the_invoice_list_exports_a_sheet(tmp_path: Path) -> None:
    """A month's billing is reconciled from a sheet."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    assert generated.exit_code == 0, generated.output
    sheet = tmp_path / "invoices.csv"
    exported = run_cli(runner, db_path, "invoice", "list", "--csv", str(sheet))
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert text.startswith("number,period_start,status")
    assert "L-1/2026-02" in text


def test_the_unit_list_exports_a_sheet(tmp_path: Path) -> None:
    """A unit schedule is a sheet, and the list could only be printed."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "units.csv"
    exported = run_cli(runner, db_path, "unit", "list", "--csv", str(sheet))
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert text.startswith("code,area_sqm,status")
    assert "A-1" in text


def test_the_tenant_list_prints_and_exports(tmp_path: Path) -> None:
    """Tenants could be created but never listed, so nobody could check who is on file."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    listed = run_cli(runner, db_path, "party", "list")
    assert listed.exit_code == 0, listed.output
    assert "Acme Ltd" in listed.output
    sheet = tmp_path / "parties.csv"
    exported = run_cli(runner, db_path, "party", "list", "--csv", str(sheet))
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert text.startswith("code,legal_name,contact_name,email,phone,tax_id")
    assert "Acme Ltd" in text


def test_the_property_list_exports_a_sheet(tmp_path: Path) -> None:
    """The property list is the portfolio, and the portfolio lives in a spreadsheet."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "properties.csv"
    exported = run_cli(runner, db_path, "property", "list", "--csv", str(sheet))
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert text.startswith("code,name,street,city")
    assert "P1" in text


def test_the_charge_code_list_exports_a_sheet(tmp_path: Path) -> None:
    """A new property copies its codes from a sheet, not from a terminal."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "codes.csv"
    exported = run_cli(runner, db_path, "charge-code", "list", "--csv", str(sheet))
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert text.startswith("code,name,kind,allocation_basis,taxable")


def test_the_cam_pool_list_exports_a_sheet(tmp_path: Path) -> None:
    """The CAM pools are reconciled in a spreadsheet at year end."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "pools.csv"
    exported = run_cli(runner, db_path, "cam", "list", "--csv", str(sheet))
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("id,fiscal_year,name,total_cents,status")


def test_the_cpi_readings_and_the_closed_months_export_as_sheets(tmp_path: Path) -> None:
    """Both lists are what a rent review and an audit work from, and both were terminal-only."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    added = run_cli(
        runner,
        db_path,
        "admin",
        "cpi",
        "record",
        "--effective",
        "2026-01-01",
        "--change-bp",
        "450",
        "--source",
        "CAPMAS",
    )
    assert added.exit_code == 0, added.output
    cpi_sheet = tmp_path / "cpi.csv"
    exported = run_cli(runner, db_path, "admin", "cpi", "list", "--csv", str(cpi_sheet))
    assert exported.exit_code == 0, exported.output
    text = cpi_sheet.read_text(encoding="utf-8")
    assert text.startswith("effective,change_bp,source")
    assert "450" in text
    period_sheet = tmp_path / "periods.csv"
    periods = run_cli(runner, db_path, "period", "list", "--csv", str(period_sheet))
    assert periods.exit_code == 0, periods.output
    assert period_sheet.read_text(encoding="utf-8").startswith(
        "month,action,actor,occurred_at,reason"
    )


def test_a_lease_charges_and_escalations_export_as_sheets(tmp_path: Path) -> None:
    """What a lease charges and when the rent steps up are the two sheets a billing run needs."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    charge = run_cli(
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
    assert charge.exit_code == 0, charge.output
    charge_sheet = tmp_path / "charges.csv"
    exported = run_cli(
        runner, db_path, "lease", "charge", "list", "L-1", "--csv", str(charge_sheet)
    )
    assert exported.exit_code == 0, exported.output
    text = charge_sheet.read_text(encoding="utf-8")
    assert text.startswith("charge_code,amount_cents,frequency,start_date,end_date")
    assert "CAM,45000,monthly,2026-01-01," in text
    step = run_cli(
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
    assert step.exit_code == 0, step.output
    step_sheet = tmp_path / "steps.csv"
    exported_steps = run_cli(
        runner, db_path, "lease", "escalation", "list", "L-1", "--csv", str(step_sheet)
    )
    assert exported_steps.exit_code == 0, exported_steps.output
    steps_text = step_sheet.read_text(encoding="utf-8")
    assert steps_text.startswith("effective_date,kind,percent_bp,amount_cents,floor_bp,cap_bp")
    assert "2026-07-01,fixed_percent,300,," in steps_text


def test_the_guarantors_export_as_a_sheet(tmp_path: Path) -> None:
    """A credit file holds the guarantee on paper, so the list has to leave the terminal."""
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
        "2027-12-31",
    )
    assert added.exit_code == 0, added.output
    sheet = tmp_path / "guarantors.csv"
    exported = run_cli(runner, db_path, "lease", "guarantor", "list", "L-1", "--csv", str(sheet))
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert text.startswith("guarantor,cap_cents,expires")
    assert "Acme Ltd,500000,2027-12-31" in text


def test_the_option_windows_export_as_a_sheet(tmp_path: Path) -> None:
    """Renewal windows are worked from a sheet, one line per option and the day to decide."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    added = run_cli(
        runner,
        db_path,
        "lease",
        "option",
        "add",
        "L-1",
        "--kind",
        "renewal",
        "--from",
        "2026-09-01",
        "--to",
        "2026-10-31",
        "--notice-days",
        "60",
    )
    assert added.exit_code == 0, added.output
    sheet = tmp_path / "options.csv"
    exported = run_cli(runner, db_path, "lease", "option", "list", "L-1", "--csv", str(sheet))
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert text.startswith("id,kind,window_start,window_end,decide_by,state_today")
    assert "renewal,2026-09-01,2026-10-31," in text


def test_the_collection_ladder_exports_as_a_sheet(tmp_path: Path) -> None:
    """A manager signs off the ladder, and a signature wants a sheet."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "ladder.csv"
    exported = run_cli(runner, db_path, "dunning", "ladder", "--csv", str(sheet))
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert text.startswith("level,days_past_due,label")
    assert "1,1,reminder" in text


def test_a_lease_abstract_states_the_terms_on_one_page(tmp_path: Path) -> None:
    """Handing a lease to a buyer means handing over its terms, not its file."""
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
        "500000",
    )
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
    printed = run_cli(runner, db_path, "lease", "abstract", "L-1")
    assert printed.exit_code == 0, printed.output
    for heading in (
        "# Lease L-1",
        "## Terms",
        "## Rent schedule",
        "## Other charges",
        "## Options",
        "## Guarantors",
        "## Deposit",
    ):
        assert heading in printed.output
    assert "Acme Ltd" in printed.output
    assert "CAM" in printed.output
    assert "renewal" in printed.output
    out = tmp_path / "abstract.md"
    written = run_cli(runner, db_path, "lease", "abstract", "L-1", "--out", str(out))
    assert written.exit_code == 0, written.output
    assert out.read_text(encoding="utf-8").startswith("# Lease L-1")


def test_a_billing_run_can_be_previewed_without_issuing_anything(tmp_path: Path) -> None:
    """A month is billed once, so the run has to be visible before it happens."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    preview = run_cli(runner, db_path, "--json", "invoice", "preview", "--day", "2026-03-01")
    assert preview.exit_code == 0, preview.output
    payload = json.loads(preview.output)
    assert payload["would_issue"] == 1
    row = payload["rows"][0]
    assert row["lease_code"] == "L-1"
    assert row["period_start"] == "2026-03-01"
    assert row["would_issue"] is True
    assert row["total_cents"] > 0
    # Nothing was written: the invoice list is still empty.
    listed = run_cli(runner, db_path, "--json", "invoice", "list")
    assert json.loads(listed.output) == []
    issued = run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-03-01")
    assert issued.exit_code == 0, issued.output
    after = run_cli(runner, db_path, "--json", "invoice", "preview", "--day", "2026-03-01")
    assert json.loads(after.output)["would_issue"] == 0
    assert json.loads(after.output)["rows"][0]["existing_number"] == "L-1/2026-03"
    sheet = tmp_path / "preview.csv"
    exported = run_cli(
        runner,
        db_path,
        "invoice",
        "preview",
        "--day",
        "2026-04-01",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert text.startswith("lease_code,period_start,period_end,lines,subtotal_cents")
    assert "would issue" in text


def test_a_distribution_can_be_previewed_without_paying_anything(tmp_path: Path) -> None:
    """The owner's money leaves once a period, so the run has to be visible before it pays."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-03-01")
    run_cli(runner, db_path, "invoice", "issue", "L-1/2026-03")
    run_cli(
        runner,
        db_path,
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        "2026-03-05",
        "--amount-cents",
        "300000",
    )
    preview = run_cli(
        runner,
        db_path,
        "--json",
        "owner",
        "preview",
        "--start",
        "2026-03-01",
        "--end",
        "2026-03-31",
        "--management-fee-bp",
        "500",
    )
    assert preview.exit_code == 0, preview.output
    payload = json.loads(preview.output)
    assert payload["would_pay"] == 1
    row = payload["rows"][0]
    assert row["collected_cents"] == 300000
    assert row["management_fee_cents"] == 15000
    assert row["distributable_cents"] == 285000
    assert row["would_pay"] is True
    # Nothing was written: the distribution list is still empty.
    assert json.loads(run_cli(runner, db_path, "--json", "owner", "list").output) == []
    posted = run_cli(
        runner,
        db_path,
        "owner",
        "distribute",
        "--property",
        "P1",
        "--start",
        "2026-03-01",
        "--end",
        "2026-03-31",
        "--management-fee-bp",
        "500",
    )
    assert posted.exit_code == 0, posted.output
    after = run_cli(
        runner,
        db_path,
        "--json",
        "owner",
        "preview",
        "--start",
        "2026-03-01",
        "--end",
        "2026-03-31",
        "--management-fee-bp",
        "500",
    )
    assert json.loads(after.output)["would_pay"] == 0
    assert json.loads(after.output)["rows"][0]["existing_id"] is not None
    sheet = tmp_path / "preview.csv"
    exported = run_cli(
        runner,
        db_path,
        "owner",
        "preview",
        "--start",
        "2026-04-01",
        "--end",
        "2026-04-30",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("property_code,collected_cents")


def test_the_register_adds_a_window_of_billing_up_by_month(tmp_path: Path) -> None:
    """A quarter is closed from the register, not by re-adding the invoice list."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-03-01")
    run_cli(runner, db_path, "invoice", "issue", "L-1/2026-03")
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-04-01")
    run_cli(runner, db_path, "invoice", "issue", "L-1/2026-04")
    run_cli(
        runner,
        db_path,
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        "2026-03-05",
        "--amount-cents",
        "300000",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "register",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert [month["month"] for month in payload["months"]] == ["2026-03", "2026-04"]
    march, april = payload["months"]
    assert march["total_cents"] == 300000
    assert march["outstanding_cents"] == 0
    assert april["outstanding_cents"] == 300000
    assert payload["totals"]["invoices"] == 2
    assert payload["totals"]["outstanding_cents"] == 300000
    sheet = tmp_path / "register.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "register",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("month,invoices,subtotal_cents,tax_cents")


def test_the_close_check_names_what_stands_before_a_month_is_closed(tmp_path: Path) -> None:
    """Closing a month reads five reports; the check reads them once and states the verdict."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-03-01")
    run_cli(runner, db_path, "invoice", "issue", "L-1/2026-03")
    open_month = run_cli(runner, db_path, "--json", "report", "close-check", "--month", "2026-03")
    assert open_month.exit_code == 0, open_month.output
    payload = json.loads(open_month.output)
    states = {row["check"]: row["state"] for row in payload["checks"]}
    assert states["billing"] == "ready"
    assert states["open money"] == "attention"
    assert "open money" in payload["verdict"]
    run_cli(
        runner,
        db_path,
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        "2026-03-05",
        "--amount-cents",
        "300000",
    )
    settled = run_cli(runner, db_path, "--json", "report", "close-check", "--month", "2026-03")
    assert settled.exit_code == 0, settled.output
    assert json.loads(settled.output)["verdict"] == "the month is ready to close"
    sheet = tmp_path / "close.csv"
    exported = run_cli(
        runner, db_path, "report", "close-check", "--month", "2026-03", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("check,state,detail")


def test_the_occupancy_trend_states_the_share_at_each_month_end(tmp_path: Path) -> None:
    """One day cannot say whether occupancy is getting better, and a run of months can."""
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
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "occupancy-trend",
        "--as-of",
        "2026-06-15",
        "--months",
        "3",
    )
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    assert [row["month"] for row in rows] == ["2026-04", "2026-05", "2026-06"]
    assert rows[0]["units"] == 2
    assert rows[0]["let_units"] == 1
    assert rows[0]["unit_occupancy_bp"] == 5000
    assert rows[0]["area_occupancy_bp"] == round(10000 * 125500 / 215500)
    sheet = tmp_path / "trend.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "occupancy-trend",
        "--as-of",
        "2026-06-15",
        "--months",
        "3",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("month,units,let_units")


def test_a_cam_year_is_filed_as_a_sheet_with_its_open_money(tmp_path: Path) -> None:
    """A fiscal-year close is filed with the pools, and a pool nobody billed is still open."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "cam",
        "create",
        "--property",
        "P1",
        "--year",
        "2026",
        "--name",
        "Common area 2026",
        "--total-cents",
        "1200000",
    )
    sheet = tmp_path / "cam-year.csv"
    exported = run_cli(
        runner,
        db_path,
        "cam",
        "year",
        "--property",
        "P1",
        "--year",
        "2026",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert list(rows[0]) == [
        "pool",
        "status",
        "total_cents",
        "billed_cents",
        "true_up_cents",
        "open_cents",
    ]
    assert rows[0]["pool"] == "Common area 2026"
    assert rows[0]["total_cents"] == "1200000"
    assert rows[0]["billed_cents"] == "0"
    assert rows[0]["open_cents"] == "1200000"
    assert "pools" in exported.output


def test_the_percentage_rent_portfolio_is_filed_as_a_sheet(tmp_path: Path) -> None:
    """The landlord's share of turnover is worked out off the sheet, so it carries both sides."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "lease",
        "percentage-rent",
        "set",
        "L-1",
        "--breakpoint-cents",
        "10000000",
        "--rate-bp",
        "600",
    )
    run_cli(
        runner,
        db_path,
        "lease",
        "percentage-rent",
        "report",
        "L-1",
        "--from",
        "2026-01-01",
        "--to",
        "2026-06-30",
        "--sales-cents",
        "12000000",
    )
    sheet = tmp_path / "portfolio.csv"
    exported = run_cli(
        runner,
        db_path,
        "lease",
        "percentage-rent",
        "portfolio",
        "--as-of",
        "2026-07-01",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert list(rows[0]) == [
        "lease_code",
        "tenant",
        "property_code",
        "lease_year",
        "sales_cents",
        "computed_cents",
        "billed_cents",
        "owed_cents",
    ]
    assert rows[0]["lease_code"] == "L-1"
    assert rows[0]["sales_cents"] == "12000000"
    assert rows[0]["computed_cents"] == "120000"
    assert rows[0]["owed_cents"] == "120000"
    assert "leases" in exported.output


def test_stopping_a_charge_that_already_ended_is_refused_rather_than_silently_ignored(
    tmp_path: Path,
) -> None:
    """A second stop would rewrite an end date the office already told the tenant about."""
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
        "--end",
        "2026-03-31",
    )
    late = run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "end",
        "L-1",
        "--charge-code",
        "CAM",
        "--on",
        "2026-06-30",
    )
    assert late.exit_code != 0
    assert "E_CONFLICT" in late.output
    missing = run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "end",
        "L-1",
        "--charge-code",
        "RENT",
        "--on",
        "2026-06-30",
    )
    assert missing.exit_code != 0
    assert "E_NOT_FOUND" in missing.output


def test_a_step_that_has_not_bitten_can_be_taken_back(tmp_path: Path) -> None:
    """A step on the wrong date is a typo until it takes effect, and nothing billed it."""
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
        "2027-06-01",
        "--kind",
        "fixed_percent",
        "--percent-bp",
        "300",
    )
    listed = run_cli(runner, db_path, "--json", "lease", "escalation", "list", "L-1")
    escalation_id = json.loads(listed.output)[0]["id"]
    removed = run_cli(runner, db_path, "lease", "escalation", "remove", str(escalation_id))
    assert removed.exit_code == 0, removed.output
    after = run_cli(runner, db_path, "--json", "lease", "escalation", "list", "L-1")
    assert json.loads(after.output) == []


def test_a_step_that_has_already_taken_effect_is_not_removed(tmp_path: Path) -> None:
    """Its rent is on invoices the tenant holds, so the fix is a step forward, not a delete."""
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
        "2026-06-01",
        "--kind",
        "fixed_percent",
        "--percent-bp",
        "300",
    )
    listed = run_cli(runner, db_path, "--json", "lease", "escalation", "list", "L-1")
    escalation_id = json.loads(listed.output)[0]["id"]
    refused = run_cli(runner, db_path, "lease", "escalation", "remove", str(escalation_id))
    assert refused.exit_code != 0
    assert "E_CONFLICT" in refused.output
    after = run_cli(runner, db_path, "--json", "lease", "escalation", "list", "L-1")
    assert len(json.loads(after.output)) == 1


def test_a_billing_run_refuses_a_property_code_it_does_not_know(tmp_path: Path) -> None:
    """A typo that bills nothing reads exactly like a month already billed."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    refused = run_cli(
        runner, db_path, "invoice", "generate-all", "--day", "2026-02-10", "--property", "P9"
    )
    assert refused.exit_code != 0
    assert "E_NOT_FOUND" in refused.output


def test_a_revision_that_changes_nothing_is_refused(tmp_path: Path) -> None:
    """A revision to the same amount would end the charge and re-add it for no reason."""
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
    same = run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "revise",
        "L-1",
        "--charge-code",
        "CAM",
        "--amount-cents",
        "50000",
        "--on",
        "2026-07-01",
    )
    assert same.exit_code != 0
    assert "E_CONFLICT" in same.output
    too_early = run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "revise",
        "L-1",
        "--charge-code",
        "CAM",
        "--amount-cents",
        "60000",
        "--on",
        "2026-01-01",
    )
    assert too_early.exit_code != 0
    assert "E_UNUSABLE_INPUT" in too_early.output


def test_a_charge_code_can_be_changed_without_changing_its_code(tmp_path: Path) -> None:
    """Sheets are written against the code, so the name and tax flag change and the code stays."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    updated = run_cli(
        runner,
        db_path,
        "--json",
        "charge-code",
        "update",
        "--code",
        "CAM",
        "--name",
        "Common area maintenance",
        "--exempt",
        "--allocation",
        "equal",
    )
    assert updated.exit_code == 0, updated.output
    record = json.loads(updated.output)
    assert record["code"] == "CAM"
    assert record["name"] == "Common area maintenance"
    assert record["taxable"] is False
    assert record["allocation_basis"] == "equal"
    listed = run_cli(runner, db_path, "--json", "charge-code", "list")
    codes = {row["code"]: row for row in json.loads(listed.output)}
    assert codes["CAM"]["name"] == "Common area maintenance"
    assert codes["RENT"]["name"] == "Base rent"


def test_every_draft_invoice_is_issued_in_one_run(tmp_path: Path) -> None:
    """A month gets half issued when numbers are typed one at a time; drafts show nowhere."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-02-10")
    issued = run_cli(runner, db_path, "--json", "invoice", "issue-all")
    assert issued.exit_code == 0, issued.output
    invoices = json.loads(issued.output)["invoices"]
    assert len(invoices) == 1
    assert invoices[0]["status"] == "issued"
    again = run_cli(runner, db_path, "invoice", "issue-all")
    assert again.exit_code == 0, again.output
    assert "no draft invoice is waiting" in again.output


def test_issuing_stops_at_a_property_boundary(tmp_path: Path) -> None:
    """Issuing one property's drafts must not touch another property's."""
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
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-02-10")
    issued = run_cli(runner, db_path, "--json", "invoice", "issue-all", "--property", "P2")
    assert issued.exit_code == 0, issued.output
    assert len(json.loads(issued.output)["invoices"]) == 1
    drafts = run_cli(runner, db_path, "--json", "invoice", "list", "--status", "draft")
    assert len(json.loads(drafts.output)) == 1


def test_taking_an_application_back_needs_a_reason_and_a_real_application(
    tmp_path: Path,
) -> None:
    """The audit has to say why the ledger moved, and a missing row is not a silent success."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    missing = run_cli(runner, db_path, "payment", "unapply", "999", "--reason", "wrong period")
    assert missing.exit_code != 0
    assert "E_NOT_FOUND" in missing.output


def test_the_empty_stretches_are_banded_by_how_long_they_ran(tmp_path: Path) -> None:
    """A unit empty for a quarter is a different problem from one empty for a week."""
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
        "2026-12-31",
        "--by-band",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_a_payment_dated_before_the_lease_starts_is_refused(tmp_path: Path) -> None:
    """Cash cannot arrive on a lease that was not running yet, so the date is refused."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        "2025-12-01",
        "--amount-cents",
        "1000",
        "--method",
        "cash",
    )
    assert result.exit_code == 1
    assert "E_RULE_VIOLATION" in result.output


def test_a_lease_cannot_be_updated_to_end_before_it_starts(tmp_path: Path) -> None:
    """An end before the start is a term that cannot run, so the update is refused."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "lease", "update", "L-1", "--end", "2025-12-01")
    assert result.exit_code == 1
    assert "E_RULE_VIOLATION" in result.output


def test_a_deposit_movement_before_the_lease_starts_is_refused(tmp_path: Path) -> None:
    """Money cannot be held on a tenancy before it runs, so the movement date is refused."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "lease",
        "deposit",
        "hold",
        "L-1",
        "--amount-cents",
        "5000",
        "--on",
        "2025-11-01",
    )
    assert result.exit_code == 1
    assert "E_RULE_VIOLATION" in result.output


def test_a_deposit_hold_after_the_tenancy_ends_is_refused(tmp_path: Path) -> None:
    """Only a refund moves after a termination, so holding more money then is refused."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "lease", "terminate", "L-1", "--on", "2026-06-30", "--reason", "left")
    result = run_cli(
        runner,
        db_path,
        "lease",
        "deposit",
        "hold",
        "L-1",
        "--amount-cents",
        "1000",
        "--on",
        "2026-12-01",
    )
    assert result.exit_code == 1
    assert "E_RULE_VIOLATION" in result.output


def test_a_charge_cannot_start_before_the_lease_does(tmp_path: Path) -> None:
    """A recurring charge that starts before the term bills a period nobody rented."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "add",
        "L-1",
        "--charge-code",
        "CAM",
        "--amount-cents",
        "1000",
        "--frequency",
        "monthly",
        "--start",
        "2025-06-01",
    )
    assert result.exit_code == 1
    assert "E_RULE_VIOLATION" in result.output


def test_a_charge_cannot_run_past_the_end_of_the_term(tmp_path: Path) -> None:
    """A charge dated past the term bills months the lease does not cover, so it is refused."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "lease", "update", "L-1", "--end", "2026-12-31")
    result = run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "add",
        "L-1",
        "--charge-code",
        "CAM",
        "--amount-cents",
        "1000",
        "--frequency",
        "monthly",
        "--start",
        "2026-03-01",
        "--end",
        "2030-01-01",
    )
    assert result.exit_code == 1
    assert "E_RULE_VIOLATION" in result.output


def test_the_rent_yield_is_priced_per_square_metre(tmp_path: Path) -> None:
    """Two units of different size only compare per square metre, so the roll is priced that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "rent-yield")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    row = payload["leases"][0]
    assert row["area_milli_sqm"] > 0
    assert row["rent_cents"] > 0


def test_the_notice_exposure_prices_each_decision(tmp_path: Path) -> None:
    """A decision is only worth chasing when the rent behind it is, so each one is priced."""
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
        "2026-01-01",
        "--to",
        "2026-02-01",
    )
    result = run_cli(
        runner, db_path, "--json", "report", "notice-exposure", "--as-of", "2026-01-15"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["decisions"][0]["rent_cents"] > 0
    assert payload["horizons"]


def test_the_arrears_velocity_weighs_the_age_by_the_money(tmp_path: Path) -> None:
    """One number that moves as the book ages, so the arrears are weighted not bucketed."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "arrears-velocity")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert "weighted_days" in payload["total"]
    assert isinstance(payload["tenants"], list)


def test_a_payment_on_a_draft_lease_is_refused(tmp_path: Path) -> None:
    """A draft lease is not running yet, so cash recorded against it has no tenancy behind it."""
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
        "50000",
        "--market-rent-cents",
        "200000",
    )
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
        "A-2",
        "--tenant",
        "T1",
        "--start",
        "2026-01-01",
        "--base-rent-cents",
        "200000",
    )
    result = run_cli(
        runner,
        db_path,
        "payment",
        "record",
        "--lease",
        "L-2",
        "--received-on",
        "2026-02-01",
        "--amount-cents",
        "1000",
        "--method",
        "cash",
    )
    assert result.exit_code == 1
    assert "E_RULE_VIOLATION" in result.output


def test_the_tenancy_length_measures_how_long_tenancies_ran(tmp_path: Path) -> None:
    """Turnover counts tenancies; the length is what a letting budget is built on."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "lease", "terminate", "L-1", "--on", "2026-07-01", "--reason", "left")
    result = run_cli(runner, db_path, "--json", "report", "tenancy-length")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["tenancies"] == 1
    assert payload["properties"][0]["shortest_months"] >= 5


def test_the_empty_days_are_priced_at_the_unit_rent(tmp_path: Path) -> None:
    """A gap costs what the unit asks, so the days are turned into money."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "vacancy-cost",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert "lost_cents" in payload


def test_the_bad_debt_is_stated_as_a_share_of_what_was_billed(tmp_path: Path) -> None:
    """Money alone cannot compare two properties, so the loss is stated as a rate."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "bad-debt-rate",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
    )
    assert result.exit_code == 0, result.output
    assert "billed_cents" in json.loads(result.output)["total"]


def test_the_renewals_are_weighed_against_the_rent_that_ended(tmp_path: Path) -> None:
    """A count of renewals says nothing about the rent, so the rent kept is weighed."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "lease", "update", "L-1", "--end", "2026-06-30")
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "renewal-capture",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
    )
    assert result.exit_code == 0, result.output
    assert "expiring_cents" in json.loads(result.output)["total"]


def test_the_roll_is_read_by_how_much_one_tenant_carries(tmp_path: Path) -> None:
    """One tenant carrying a third of the rent is the risk a single departure creates."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "tenant-concentration")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["top1_bp"] > 0
    assert payload["tenants"][0]["share_bp"] > 0


def test_the_deposits_are_read_as_months_of_rent(tmp_path: Path) -> None:
    """A million held against a small roll is a different position, so the cover is a ratio."""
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
        "600000",
        "--on",
        "2026-02-01",
    )
    result = run_cli(runner, db_path, "--json", "report", "deposit-runway")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["held_cents"] == 600000
    assert payload["rent_cents"] > 0


def test_the_flagged_tenants_carry_a_share_of_the_roll(tmp_path: Path) -> None:
    """A fifth of the rent held by tenants in arrears is a position, so it is weighed."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "rent-at-risk")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert "flagged_rent_cents" in payload["total"]
    assert isinstance(payload["tenants"], list)


def test_a_write_off_dated_before_the_invoice_was_issued_is_refused(tmp_path: Path) -> None:
    """A debt cannot be given up before it was billed, so the date is refused."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "lease", "update", "L-1", "--end", "2028-12-31")
    generate = ("invoice", "generate", "--lease", "L-1", "--day", "2027-06-01")
    with patch.object(AppConfig, "now_date", return_value=date(2027, 5, 31)):
        future = run_cli(runner, db_path, *generate)
        assert future.exit_code == 1 and "future" in future.output
    with (
        patch.object(AppConfig, "now_date", return_value=date(2027, 6, 1)),
        patch.object(AppContext, "stamp", return_value="2027-06-01T10:00:00+02:00"),
    ):
        assert run_cli(runner, db_path, *generate).exit_code == 0
        assert run_cli(runner, db_path, "invoice", "issue", "L-1/2027-06").exit_code == 0
    with patch.object(AppContext, "stamp", return_value="2027-05-31T10:00:00+02:00"):
        result = run_cli(
            runner,
            db_path,
            "invoice",
            "write-off",
            "L-1/2027-06",
            "--amount-cents",
            "100",
            "--reason",
            "gone",
        )
    assert result.exit_code == 1
    assert "E_RULE_VIOLATION" in result.output


def test_the_cost_is_stated_against_the_rent_it_rides_on(tmp_path: Path) -> None:
    """Two leases on the same rent can carry different cost, so the share is stated."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-03-01")
    run_cli(runner, db_path, "invoice", "issue-all")
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "cost-ratio",
        "--from",
        "2026-03-01",
        "--to",
        "2026-03-01",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["leases"][0]["rent_cents"] > 0


def test_the_decided_options_are_measured_against_their_deadline(tmp_path: Path) -> None:
    """A renewal decided after its notice date started from behind, so it is counted."""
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
        "2026-01-01",
        "--to",
        "2026-02-01",
    )
    run_cli(runner, db_path, "lease", "option", "exercise", "1", "--on", "2026-01-20")
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "notice-compliance",
        "--from",
        "2026-01-01",
        "--to",
        "2026-03-01",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["decisions"] == 1


def test_the_leases_with_no_step_ahead_are_listed(tmp_path: Path) -> None:
    """A lease with nothing scheduled holds its rent until it ends, so it is listed."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "escalation-gap")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["flat_leases"] >= 1


def test_the_arrears_are_read_per_let_unit(tmp_path: Path) -> None:
    """Total arrears cannot compare two properties, so the open money is read per unit."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "arrears-intensity")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["units"] >= 1
    assert "per_unit_cents" in payload["properties"][0] or payload["properties"][0]["units"] >= 1


def test_the_share_of_a_write_off_that_came_back_is_stated(tmp_path: Path) -> None:
    """A debt sometimes pays after it was given up on, so the share that returned is stated."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-03-01")
    run_cli(runner, db_path, "invoice", "issue", "L-1/2026-03")
    run_cli(
        runner,
        db_path,
        "invoice",
        "write-off",
        "L-1/2026-03",
        "--amount-cents",
        "1000",
        "--reason",
        "gone",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "write-off-recovery",
        "--from",
        "2020-01-01",
        "--to",
        "2030-12-31",
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["total"]["written_off_cents"] == 1000


def test_the_share_of_the_fees_collected_is_stated(tmp_path: Path) -> None:
    """A fee billed and left on the account is not money, so the share collected is stated."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-03-01")
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "fee-yield",
        "--from",
        "2026-03-01",
        "--to",
        "2026-03-01",
    )
    assert result.exit_code == 0, result.output
    assert "billed_cents" in json.loads(result.output)["total"]


def test_the_refund_lag_is_measured_from_the_tenancy_end(tmp_path: Path) -> None:
    """A tenant complains about how long the deposit took, so the wait is measured."""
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
        "500000",
        "--on",
        "2026-02-01",
    )
    run_cli(runner, db_path, "lease", "terminate", "L-1", "--on", "2026-06-30", "--reason", "left")
    run_cli(
        runner,
        db_path,
        "lease",
        "deposit",
        "refund",
        "L-1",
        "--amount-cents",
        "500000",
        "--on",
        "2026-07-20",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "refund-lag",
        "--from",
        "2026-07-01",
        "--to",
        "2026-07-31",
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["total"]["refunds"] == 1


def test_the_corrections_are_counted_against_the_invoices_issued(tmp_path: Path) -> None:
    """A property correcting one invoice in five is billing from bad data, so it is counted."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-03-01")
    run_cli(runner, db_path, "invoice", "issue", "L-1/2026-03")
    run_cli(
        runner,
        db_path,
        "invoice",
        "adjust",
        "L-1/2026-03",
        "--amount-cents",
        "-100",
        "--reason",
        "wrong rent",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "correction-rate",
        "--from",
        "2020-01-01",
        "--to",
        "2030-12-31",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["invoices"] >= 1
    assert payload["corrections"] >= 1


def test_the_agreed_steps_are_added_up_as_growth(tmp_path: Path) -> None:
    """The first line of a budget is what the agreed steps add, so they are added up."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "scheduled-growth")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert "step_cents" in payload["total"]
    assert isinstance(payload["steps"], list)
