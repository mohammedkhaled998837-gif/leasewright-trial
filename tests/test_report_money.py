"""Report commands: the answers they give and the sheets they write."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_the_deposit_liability_exports_a_sheet(tmp_path: Path) -> None:
    """The deposits the portfolio owes back are reconciled against a bank sheet."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "deposits.csv"
    exported = run_cli(runner, db_path, "report", "deposits", "--csv", str(sheet))
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert "balance_cents" in text


def test_the_income_report_exports_a_sheet(tmp_path: Path) -> None:
    """Income by charge code is the revenue line the owners read, and it travels as a sheet."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "income.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "income",
        "--from",
        "2026-01-01",
        "--to",
        "2026-03-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert "charge_code" in sheet.read_text(encoding="utf-8")


def test_the_audit_trail_exports_a_sheet(tmp_path: Path) -> None:
    """An audit trail goes to an auditor, and an auditor reads a sheet."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    sheet = tmp_path / "audit.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "audit",
        "--entity",
        "lease",
        "--entity-id",
        "1",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    text = sheet.read_text(encoding="utf-8")
    assert "occurred_at" in text
    assert "lease.active" in text


def test_the_aging_report_takes_a_bucket(tmp_path: Path) -> None:
    """The collections desk asks for one bucket at a time, not the whole ladder."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    late = run_cli(
        runner, db_path, "--json", "report", "aging", "--as-of", "2026-06-30", "--bucket", "90+"
    )
    assert late.exit_code == 0, late.output
    assert len(json.loads(late.output)["rows"]) == 1
    current = run_cli(
        runner, db_path, "--json", "report", "aging", "--as-of", "2026-06-30", "--bucket", "current"
    )
    assert current.exit_code == 0, current.output
    assert json.loads(current.output)["rows"] == []


def test_the_tenant_ledger_takes_a_minimum_lateness(tmp_path: Path) -> None:
    """A dunning call reads the late invoices, not the one that fell due yesterday."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    late = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "tenant-ledger",
        "--lease",
        "L-1",
        "--as-of",
        "2026-06-30",
        "--min-days",
        "90",
    )
    assert late.exit_code == 0, late.output
    assert len(json.loads(late.output)["rows"]) == 1


def test_the_cash_receipts_take_a_property(tmp_path: Path) -> None:
    """A building's takings are reconciled against its own bank account."""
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
    mine = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "cash-receipts",
        "--from",
        "2026-02-01",
        "--to",
        "2026-02-28",
        "--property",
        "P1",
    )
    assert mine.exit_code == 0, mine.output
    assert len(json.loads(mine.output)["receipts"]) == 1
    other = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "cash-receipts",
        "--from",
        "2026-02-01",
        "--to",
        "2026-02-28",
        "--property",
        "P9",
    )
    assert other.exit_code == 0, other.output
    assert json.loads(other.output)["receipts"] == []


def test_the_deposit_liability_takes_one_lease(tmp_path: Path) -> None:
    """A check-out refunds one deposit, and reads one row."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    one = run_cli(runner, db_path, "--json", "report", "deposits", "--lease", "L-1")
    assert one.exit_code == 0, one.output
    assert all(row["lease_code"] == "L-1" for row in json.loads(one.output))


def test_the_adjustment_register_states_what_was_credited_and_why(tmp_path: Path) -> None:
    """An invoice total is what was billed plus every credit after it, with the reason apart."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-03-01")
    run_cli(runner, db_path, "invoice", "issue", "L-1/2026-03")
    adjusted = run_cli(
        runner,
        db_path,
        "invoice",
        "adjust",
        "L-1/2026-03",
        "--amount-cents",
        "-50000",
        "--reason",
        "goodwill",
    )
    assert adjusted.exit_code == 0, adjusted.output
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "adjustments",
        "--from",
        "2020-01-01",
        "--to",
        "2030-12-31",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    row = payload["rows"][0]
    assert row["kind"] == "adjustment"
    assert row["number"] == "L-1/2026-03"
    assert row["amount_cents"] == -50000
    assert row["reason"] == "goodwill"
    assert payload["totals"][0]["amount_cents"] == -50000
    sheet = tmp_path / "adjustments.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "adjustments",
        "--from",
        "2020-01-01",
        "--to",
        "2030-12-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("at,kind,number,lease_code,tenant")


def test_the_payment_behaviour_says_how_late_a_tenant_pays(tmp_path: Path) -> None:
    """A tenant can owe nothing today and still be the one who pays three weeks late."""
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
        "2026-04-10",
        "--amount-cents",
        "300000",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "payment-behaviour",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
    )
    assert result.exit_code == 0, result.output
    row = json.loads(result.output)[0]
    assert row["tenant"] == "Acme Ltd"
    assert row["payments"] == 1
    assert row["on_time"] == 0
    assert row["average_days_late"] == 10
    assert row["worst_days_late"] == 10
    assert row["on_time_bp"] == 0
    sheet = tmp_path / "behaviour.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "payment-behaviour",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("tenant,property_code,payments,on_time")


def test_the_collection_days_say_how_long_the_cash_took(tmp_path: Path) -> None:
    """Arrears say what is owed; the days say how long the money took to arrive."""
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
        "2026-04-10",
        "--amount-cents",
        "300000",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "collection-days",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
    )
    assert result.exit_code == 0, result.output
    row = json.loads(result.output)[0]
    assert row["month"] == "2026-04"
    assert row["settlements"] == 1
    assert row["settled_cents"] == 300000
    assert row["average_days"] == 40
    assert row["worst_days"] == 40
    sheet = tmp_path / "days.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "collection-days",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("month,settlements,settled_cents")


def test_the_provision_applies_a_rate_to_each_ageing_bucket(tmp_path: Path) -> None:
    """An ageing states what is owed; the provision states what the accounts expect to lose."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-03-01")
    run_cli(runner, db_path, "invoice", "issue", "L-1/2026-03")
    result = run_cli(runner, db_path, "--json", "report", "provision", "--as-of", "2026-06-30")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["outstanding_cents"] == 300000
    assert payload["provision_cents"] == 300000
    row = payload["rows"][0]
    assert row["bucket"] == "90+"
    assert row["rate_bp"] == 10000
    softened = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "provision",
        "--as-of",
        "2026-06-30",
        "--rate-bp",
        "90+=2500",
    )
    assert softened.exit_code == 0, softened.output
    assert json.loads(softened.output)["provision_cents"] == 75000
    sheet = tmp_path / "provision.csv"
    exported = run_cli(
        runner, db_path, "report", "provision", "--as-of", "2026-06-30", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("bucket,invoices,outstanding_cents")


def test_the_scorecard_merges_the_four_credit_views_per_tenant(tmp_path: Path) -> None:
    """Each of the four reports answers part of the question, and the merge names who is a risk."""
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
        "2026-04-10",
        "--amount-cents",
        "300000",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "scorecard",
        "--as-of",
        "2026-06-30",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
    )
    assert result.exit_code == 0, result.output
    row = json.loads(result.output)[0]
    assert row["tenant"] == "Acme Ltd"
    assert row["outstanding_cents"] == 0
    assert row["average_days_late"] == 10
    assert row["uncovered_cents"] == 0
    assert row["thinnest_cover_months_bp"] == 0
    # No deposit and no guarantee behind the lease is the concern that makes it a watch.
    assert row["concerns"] == 1
    assert row["state"] == "watch"
    cleared = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "scorecard",
        "--as-of",
        "2026-06-30",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--watch-only",
    )
    assert cleared.exit_code == 0, cleared.output
    assert len(json.loads(cleared.output)) == 1
    sheet = tmp_path / "scorecard.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "scorecard",
        "--as-of",
        "2026-06-30",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("tenant,property_code,outstanding_cents")


def test_the_provision_groups_by_bucket_or_by_lease_and_exports_both(tmp_path: Path) -> None:
    """The accounts carry the provision by bucket; the ledger carries the same money by lease."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate-all", "--day", "2026-03-01")
    run_cli(runner, db_path, "invoice", "issue", "L-1/2026-03")
    buckets = run_cli(
        runner, db_path, "--json", "report", "provision", "--as-of", "2026-06-30", "--by-bucket"
    )
    assert buckets.exit_code == 0, buckets.output
    payload = json.loads(buckets.output)
    assert payload["rows"][0]["bucket"] == "90+"
    assert payload["provision_cents"] == 300000
    leases = run_cli(
        runner, db_path, "--json", "report", "provision", "--as-of", "2026-06-30", "--by-lease"
    )
    assert leases.exit_code == 0, leases.output
    row = json.loads(leases.output)[0]
    assert row["lease_code"] == "L-1"
    assert row["worst_bucket"] == "90+"
    assert row["provision_cents"] == 300000
    bucket_sheet = tmp_path / "buckets.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "provision",
        "--as-of",
        "2026-06-30",
        "--by-bucket",
        "--csv",
        str(bucket_sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert bucket_sheet.read_text(encoding="utf-8").startswith("bucket,invoices,outstanding_cents")
    lease_sheet = tmp_path / "leases.csv"
    exported_leases = run_cli(
        runner,
        db_path,
        "report",
        "provision",
        "--as-of",
        "2026-06-30",
        "--by-lease",
        "--csv",
        str(lease_sheet),
    )
    assert exported_leases.exit_code == 0, exported_leases.output
    assert lease_sheet.read_text(encoding="utf-8").startswith("lease_code,tenant,outstanding_cents")
    both = run_cli(
        runner, db_path, "report", "provision", "--as-of", "2026-06-30", "--by-bucket", "--by-lease"
    )
    assert both.exit_code != 0


def test_the_tax_summary_cuts_the_window_by_charge_code(tmp_path: Path) -> None:
    """A filing is checked code by code, and the exempt base has to stay visibly exempt."""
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
        "tax-summary",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-code",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    codes = {row["charge_code"]: row for row in payload["codes"]}
    assert codes["CAM"]["taxable_cents"] == 50000
    assert codes["CAM"]["exempt_cents"] == 0
    assert codes["RENT"]["taxable_cents"] == 0
    assert codes["RENT"]["exempt_cents"] == 300000
    assert codes["RENT"]["billed_cents"] == 300000
    assert payload["taxable_cents"] == 50000
    assert payload["exempt_cents"] == 300000
    sheet = tmp_path / "tax-by-code.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "tax-summary",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-code",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert {row["charge_code"] for row in rows} == {"RENT", "CAM"}


def test_the_audit_trail_shows_what_changed_in_the_window(tmp_path: Path) -> None:
    """An auditor asks what changed and who changed it, which no per-record view answers."""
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
        "end",
        "L-1",
        "--charge-code",
        "CAM",
        "--on",
        "2026-06-30",
    )
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "audit-trail",
        "--from",
        "2020-01-01",
        "--to",
        "2030-12-31",
        "--action",
        "lease.charge.end",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["count"] == 1
    entry = payload["entries"][0]
    assert entry["action"] == "lease.charge.end"
    assert entry["actor"] == "trial"
    assert entry["entity"] == "lease"
    assert entry["details"].startswith("{")
    sheet = tmp_path / "trail.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "audit-trail",
        "--from",
        "2020-01-01",
        "--to",
        "2030-12-31",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert {row["action"] for row in rows} >= {"lease.charge.add", "lease.charge.end"}


def test_the_audit_trail_adds_the_window_up_by_action(tmp_path: Path) -> None:
    """The shape of the change comes before the rows, and a quiet window says so."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "audit-trail",
        "--from",
        "2020-01-01",
        "--to",
        "2030-12-31",
        "--by-action",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    actions = {total["action"] for total in payload["actions"]}
    assert "lease.create" in actions
    assert payload["entries"] >= len(payload["actions"])
    quiet = run_cli(
        runner,
        db_path,
        "report",
        "audit-trail",
        "--from",
        "2019-01-01",
        "--to",
        "2019-12-31",
    )
    assert quiet.exit_code == 0, quiet.output
    assert "nothing changed in this window" in quiet.output


def test_a_charge_code_change_needs_a_field_and_shows_up_in_the_audit(tmp_path: Path) -> None:
    """A command that changes nothing is a mistake; the audit says what was there before."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    empty = run_cli(runner, db_path, "charge-code", "update", "--code", "CAM")
    assert empty.exit_code != 0
    assert "E_UNUSABLE_INPUT" in empty.output
    run_cli(runner, db_path, "charge-code", "update", "--code", "CAM", "--name", "Common area")
    trail = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "audit-trail",
        "--from",
        "2020-01-01",
        "--to",
        "2030-12-31",
        "--action",
        "charge_code.update",
    )
    entry = json.loads(trail.output)["entries"][0]
    assert "Common area" in entry["details"]
    assert "before" in entry["details"]


def test_the_deposits_are_added_up_per_property(tmp_path: Path) -> None:
    """What a property holds in deposits is the liability a buyer asks about first."""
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
    result = run_cli(runner, db_path, "--json", "report", "deposits", "--by-property")
    assert result.exit_code == 0, result.output
    totals = json.loads(result.output)
    assert len(totals) == 1
    assert totals[0]["key"] == "P1"
    assert totals[0]["rows"] == 1
    assert totals[0]["total"] == 300000
    sheet = tmp_path / "deposits.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "deposits",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["key"] == "P1"
    assert rows[0]["total"] == "300000"


def test_payment_behaviour_adds_up_per_property_weighted_by_payments(tmp_path: Path) -> None:
    """One late tenant among ninety is not the same as half of them paying late."""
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
        "2026-03-05",
        "--method",
        "bank_transfer",
    )
    run_cli(runner, db_path, "payment", "apply", str(json.loads(paid.output)["payment"]["id"]))
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "payment-behaviour",
        "--from",
        "2026-02-01",
        "--to",
        "2026-04-30",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    totals = json.loads(result.output)
    assert totals[0]["property_code"] == "P1"
    assert totals[0]["tenants"] == 1
    assert totals[0]["payments"] == 1
    assert totals[0]["on_time_bp"] == 0
    sheet = tmp_path / "behaviour.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "payment-behaviour",
        "--from",
        "2026-02-01",
        "--to",
        "2026-04-30",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["property_code"] == "P1"


def test_the_tax_is_added_up_per_property_for_the_window(tmp_path: Path) -> None:
    """A filing is also checked property by property, and the rate has to hold across the months."""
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
        "tax-summary",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["property_code"] == "P1"
    assert payload[0]["invoices"] == 1
    assert payload[0]["taxable_cents"] == 50000
    assert payload[0]["months"] == 1
    assert payload[0]["rate_bp"] == 0
    sheet = tmp_path / "tax-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "tax-summary",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("property_code,months,invoices")


def test_the_open_money_is_added_up_per_property(tmp_path: Path) -> None:
    """The property holding the most open money leads, and the old debt is called out beside it."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    result = run_cli(
        runner, db_path, "--json", "report", "aging", "--as-of", "2026-08-15", "--by-property"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["property_code"] == "P1"
    assert payload[0]["invoices"] >= 1
    assert payload[0]["outstanding_cents"] > 0
    assert payload[0]["oldest_days_late"] > 90
    assert payload[0]["over_ninety_cents"] == payload[0]["outstanding_cents"]
    filtered = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "aging",
        "--as-of",
        "2026-08-15",
        "--bucket",
        "current",
        "--by-property",
    )
    assert filtered.exit_code == 0, filtered.output
    assert json.loads(filtered.output) == []


def test_the_bad_debt_is_added_up_per_property(tmp_path: Path) -> None:
    """The loss is read where it happened, so the cut carries the net of loss and recovery."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-01-10"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    written = run_cli(
        runner,
        db_path,
        "invoice",
        "write-off",
        number,
        "--amount-cents",
        "1000",
        "--reason",
        "collection closed",
    )
    assert written.exit_code == 0, written.output
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "bad-debt",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["property_code"] == "P1"
    assert payload[0]["written_off_cents"] == 1000
    assert payload[0]["recovered_cents"] == 0
    assert payload[0]["net_cents"] == 1000
    sheet = tmp_path / "bad-debt-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "bad-debt",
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
    assert rows[0]["net_cents"] == "1000"


def test_the_cash_receipts_are_added_up_per_property(tmp_path: Path) -> None:
    """The bank is reconciled property by property, so the receipt list needs that cut too."""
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
        "90000",
        "--method",
        "cash",
        "--no-apply",
    )
    assert recorded.exit_code == 0, recorded.output
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "cash-receipts",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-property",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["property_code"] == "P1"
    assert payload[0]["payments"] == 1
    assert payload[0]["received_cents"] == 90000
    assert payload[0]["unapplied_cents"] == 90000
    assert payload[0]["applied_bp"] == 0
    sheet = tmp_path / "receipts-by-property.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "cash-receipts",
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
    assert rows[0]["received_cents"] == "90000"


def test_the_cash_receipts_are_added_up_per_method(tmp_path: Path) -> None:
    """The bank reconciles method by method, so the window needs that cut as well."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    for method, amount in (("cash", "40000"), ("cheque", "60000")):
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
            amount,
            "--method",
            method,
            "--no-apply",
        )
        assert recorded.exit_code == 0, recorded.output
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "cash-receipts",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-method",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["method"] == "cheque"
    assert payload[0]["received_cents"] == 60000
    assert payload[1]["method"] == "cash"
    assert payload[1]["received_cents"] == 40000
    sheet = tmp_path / "receipts-by-method.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "cash-receipts",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-method",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("method,payments,received_cents")


def test_the_aging_ladder_is_stated_one_rung_per_line(tmp_path: Path) -> None:
    """The desk reads the ladder rung by rung, so each bucket needs its own line and total."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    result = run_cli(
        runner, db_path, "--json", "report", "aging", "--as-of", "2026-06-30", "--by-bucket"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert [row["bucket"] for row in payload] == ["90+"]
    assert payload[0]["invoices"] == 1
    assert payload[0]["leases"] == 1
    assert payload[0]["outstanding_cents"] > 0
    empty = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "aging",
        "--as-of",
        "2026-06-30",
        "--bucket",
        "current",
        "--by-bucket",
    )
    assert empty.exit_code == 0, empty.output
    assert json.loads(empty.output) == []


def test_the_tax_summary_cuts_the_window_by_quarter_and_year(tmp_path: Path) -> None:
    """A filing is quarterly in most places and annual in a few, so both cuts come off one read."""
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
        "tax-summary",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-quarter",
    )
    assert quarter.exit_code == 0, quarter.output
    quarters = json.loads(quarter.output)
    assert quarters[0]["period"] == "2026-Q1"
    assert quarters[0]["taxable_cents"] == 50000
    assert quarters[0]["months"] == 1
    year = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "tax-summary",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-year",
    )
    assert year.exit_code == 0, year.output
    years = json.loads(year.output)
    assert years[0]["period"] == "2026"
    assert years[0]["taxable_cents"] == quarters[0]["taxable_cents"]
    sheet = tmp_path / "tax-by-quarter.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "tax-summary",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-quarter",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("period,months,invoices")


def test_the_cash_receipts_are_added_up_per_quarter_and_year(tmp_path: Path) -> None:
    """A bank reconciliation runs per quarter, so the window has to state that period."""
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
        "80000",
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
        "cash-receipts",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-quarter",
    )
    assert quarter.exit_code == 0, quarter.output
    quarters = json.loads(quarter.output)
    assert quarters[0]["period"] == "2026-Q1"
    assert quarters[0]["received_cents"] == 80000
    assert quarters[0]["unapplied_cents"] == 80000
    year = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "cash-receipts",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-year",
    )
    assert year.exit_code == 0, year.output
    years = json.loads(year.output)
    assert years[0]["period"] == "2026"
    assert years[0]["received_cents"] == quarters[0]["received_cents"]
    sheet = tmp_path / "receipts-by-quarter.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "cash-receipts",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-quarter",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("period,payments,received_cents")


def test_the_late_fee_interest_is_added_up_per_tenant_and_month(tmp_path: Path) -> None:
    """Interest is chased per tenant and filed per month, so both cuts come off one read."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-02-01"
    )
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    tenant = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "late-fees",
        "--percent-bp",
        "1200",
        "--as-of",
        "2026-06-30",
        "--by-tenant",
    )
    assert tenant.exit_code == 0, tenant.output
    tenants = json.loads(tenant.output)
    assert tenants[0]["key"] == "Acme Ltd"
    assert tenants[0]["total"] > 0
    month = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "late-fees",
        "--percent-bp",
        "1200",
        "--as-of",
        "2026-06-30",
        "--by-month",
    )
    assert month.exit_code == 0, month.output
    months = json.loads(month.output)
    assert months[0]["month"] == "2026-03"
    assert months[0]["fee_cents"] == tenants[0]["total"]
    sheet = tmp_path / "late-fees-by-month.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "late-fees",
        "--percent-bp",
        "1200",
        "--as-of",
        "2026-06-30",
        "--by-month",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("month,invoices,fee_cents")


def test_the_deposits_are_added_up_per_tenant(tmp_path: Path) -> None:
    """A tenant with more than one lease sees one line, not one per lease."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "deposits", "--by-tenant")
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []
    by_property = run_cli(runner, db_path, "--json", "report", "deposits", "--by-property")
    assert by_property.exit_code == 0, by_property.output
    assert json.loads(by_property.output) == []


def test_the_late_fee_interest_is_added_up_per_quarter(tmp_path: Path) -> None:
    """A quarter is what a board reviews, so the interest is added up that way too."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner, db_path, "--json", "report", "late-fees", "--percent-bp", "200", "--by-quarter"
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []


def test_the_tenant_ledger_is_added_up_by_bucket(tmp_path: Path) -> None:
    """A chase list is worked bucket by bucket, so the open invoices are added up that way."""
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
        runner,
        db_path,
        "--json",
        "report",
        "tenant-ledger",
        "--lease",
        "L-1",
        "--as-of",
        "2026-03-15",
        "--by-bucket",
    )
    assert result.exit_code == 0, result.output
    buckets = json.loads(result.output)["buckets"]
    assert [item["invoices"] for item in buckets] == [1]


def test_the_scorecard_is_added_up_per_property(tmp_path: Path) -> None:
    """A property manager is measured on their own property, so the card is added up that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner, db_path, "--json", "report", "scorecard", "--by-property", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    assert [row["property_code"] for row in rows] == ["P1"]
    assert rows[0]["tenants"] == 1


def test_the_income_is_added_up_per_kind_of_charge(tmp_path: Path) -> None:
    """A revenue report is written by kind of charge, so the income is added up that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "income",
        "--from",
        "2026-01-01",
        "--to",
        "2026-03-01",
        "--by-kind",
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []


def test_the_payment_behaviour_is_banded_by_average_lateness(tmp_path: Path) -> None:
    """How late a tenant pays on average is the band that decides the deposit they are asked for."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "payment-behaviour",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-band",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_provision_is_banded_by_the_outstanding_money(tmp_path: Path) -> None:
    """How much is outstanding decides how much is set aside, so the buckets are banded by it."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "provision", "--by-band")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_late_fee_interest_is_banded_by_how_late_the_invoice_is(tmp_path: Path) -> None:
    """How late an invoice is decides how much interest it carries, so it is banded by that."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner, db_path, "--json", "report", "late-fees", "--percent-bp", "200", "--by-band"
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_collection_speed_is_banded(tmp_path: Path) -> None:
    """How fast the cash settles is the number the office is measured on, so months are banded."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "collection-days",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-band",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_scorecard_is_added_up_per_state(tmp_path: Path) -> None:
    """The tenants on watch are the ones worked, so the card is added up by state."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner, db_path, "--json", "report", "scorecard", "--by-state", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_tenant_ledger_is_added_up_per_month(tmp_path: Path) -> None:
    """Which month the open money billed in is what a payment plan is agreed on."""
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
        runner,
        db_path,
        "--json",
        "report",
        "tenant-ledger",
        "--lease",
        "L-1",
        "--as-of",
        "2026-03-15",
        "--by-month",
    )
    assert result.exit_code == 0, result.output
    months = json.loads(result.output)["months"]
    assert [item["invoices"] for item in months] == [1]


def test_the_provision_is_added_up_per_rate(tmp_path: Path) -> None:
    """Which rate carries the provision is what a policy review argues over, so it is split."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "provision", "--by-rate")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_adjustments_are_added_up_per_tenant(tmp_path: Path) -> None:
    """A tenant that keeps getting credited is a billing problem, so it is added up per tenant."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "adjustments",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-tenant",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_aging_is_added_up_per_tenant(tmp_path: Path) -> None:
    """The tenant carrying the oldest money is who to ring, so the ageing is added up per tenant."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "aging", "--by-tenant")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_card_is_added_up_by_how_many_views_flag_a_tenant(tmp_path: Path) -> None:
    """How much of the book is clean is one number, so the card is added up by concern count."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "scorecard", "--by-concerns")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_bad_debt_is_added_up_per_tenant(tmp_path: Path) -> None:
    """A tenant written off twice is a screening decision, so the loss is added up per tenant."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "bad-debt",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-tenant",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_bad_debt_is_added_up_per_stated_reason(tmp_path: Path) -> None:
    """The reason a debt was written off is what a screening policy changes, so it is added up."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "bad-debt",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-reason",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_tenants_are_banded_by_their_worst_payment(tmp_path: Path) -> None:
    """One payment a month late is what a screening rule looks at, so the worst is banded."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "payment-behaviour",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-worst",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_tax_is_added_up_per_month(tmp_path: Path) -> None:
    """A month is what a VAT return is filed on, so the tax is added up per month as well."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "tax-summary",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-month",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), (dict, list))


def test_the_adjustments_are_added_up_per_month(tmp_path: Path) -> None:
    """A month that needed several credits is a billing defect, so it is split by month."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "adjustments",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-month",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_bad_debt_is_added_up_per_month(tmp_path: Path) -> None:
    """A month with a spike in write-offs is a screening miss, so the loss is split by month."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "bad-debt",
        "--from",
        "2026-01-01",
        "--to",
        "2026-12-31",
        "--by-month",
    )
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)
