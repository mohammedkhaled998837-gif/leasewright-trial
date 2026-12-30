"""Report commands: the answers they give and the sheets they write."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_rent_charge_on_top_of_base_rent_is_named_as_a_finding(tmp_path: Path) -> None:
    """Both being billed shows rent twice on the invoice, and nothing else would say so."""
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
        "RENT",
        "--amount-cents",
        "300000",
        "--frequency",
        "monthly",
        "--start",
        "2026-01-01",
    )
    result = run_cli(runner, db_path, "--json", "report", "data-audit", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    codes = [finding["code"] for finding in payload["findings"]]
    assert "rent-charge-on-base-rent" in codes
    finding = next(
        item for item in payload["findings"] if item["code"] == "rent-charge-on-base-rent"
    )
    assert finding["severity"] == "high"
    assert finding["lease_code"] == "L-1"
    assert "RENT" in finding["detail"]


def test_a_step_dated_after_the_term_ends_is_named_and_a_clean_file_reads_clean(
    tmp_path: Path,
) -> None:
    """A step past the term end can never be billed, and a clean file must not invent findings."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    clean = run_cli(runner, db_path, "--json", "report", "data-audit", "--as-of", "2026-06-01")
    assert clean.exit_code == 0, clean.output
    assert "step-past-term" not in [item["code"] for item in json.loads(clean.output)["findings"]]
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
    result = run_cli(runner, db_path, "--json", "report", "data-audit", "--as-of", "2026-06-01")
    payload = json.loads(result.output)
    codes = [finding["code"] for finding in payload["findings"]]
    assert "step-past-term" in codes
    sheet = tmp_path / "findings.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "data-audit",
        "--as-of",
        "2026-06-01",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["severity"] == "high"
    assert "step-past-term" in {row["code"] for row in rows}


def test_a_cpi_step_with_no_reading_is_named_because_the_rent_cannot_be_priced(
    tmp_path: Path,
) -> None:
    """Without the index reading the schedule refuses, so the lease quietly bills base rent."""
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
        "cpi",
        "--cap-bp",
        "500",
    )
    result = run_cli(runner, db_path, "--json", "report", "step-audit", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    codes = [finding["code"] for finding in payload["findings"]]
    assert "cpi-without-reading" in codes
    assert "unbuildable-schedule" in codes
    assert payload["high"] >= 2
    sheet = tmp_path / "step-audit.csv"
    exported = run_cli(
        runner,
        db_path,
        "report",
        "step-audit",
        "--as-of",
        "2026-06-01",
        "--csv",
        str(sheet),
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert {row["code"] for row in rows} >= {"cpi-without-reading", "unbuildable-schedule"}


def test_a_clean_schedule_reports_nothing_to_fix(tmp_path: Path) -> None:
    """A step that prices cleanly must not be dressed up as a finding."""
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
    result = run_cli(runner, db_path, "report", "step-audit", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    assert "every rent step can be billed" in result.output


def test_a_tenant_with_no_contact_details_is_named_before_a_letter_is_written(
    tmp_path: Path,
) -> None:
    """A dunning letter with nowhere to go is discovered at the worst possible moment."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "data-audit", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    codes = [finding["code"] for finding in json.loads(result.output)["findings"]]
    assert "no-contact-details" in codes
    run_cli(
        runner,
        db_path,
        "party",
        "update",
        "--code",
        "T1",
        "--email",
        "accounts@acme.example",
    )
    after = run_cli(runner, db_path, "--json", "report", "data-audit", "--as-of", "2026-06-01")
    codes = [finding["code"] for finding in json.loads(after.output)["findings"]]
    assert "no-contact-details" not in codes


def test_a_charge_that_starts_after_the_term_ends_is_named(tmp_path: Path) -> None:
    """A charge dated past the term can never be billed, and nothing else would say so."""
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
        "2027-02-01",
    )
    result = run_cli(runner, db_path, "--json", "report", "data-audit", "--as-of", "2026-06-01")
    findings = json.loads(result.output)["findings"]
    late = next(item for item in findings if item["code"] == "charge-after-term")
    assert late["severity"] == "high"
    assert "CAM" in late["detail"]
    assert "2027-02-01" in late["detail"]


def test_the_step_findings_are_counted_per_property(tmp_path: Path) -> None:
    """A property manager fixes what is on their own property, so the findings count that way."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "step-audit", "--by-property")
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []


def test_the_step_findings_are_counted_by_kind(tmp_path: Path) -> None:
    """The fix order is the code order, so the findings are counted by kind as well."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "step-audit", "--by-code")
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []
