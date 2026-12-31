"""The rent a lease states against the rent its latest bill carries."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed

ISSUE = ("invoice", "issue-all")


def test_a_lease_billed_other_than_its_file_is_reported(tmp_path: Path) -> None:
    """A rent charge of 3,500.00 on a lease of 3,000.00 bills the rent twice: 6,500.00."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    added = run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "add",
        "L-1",
        "--charge-code",
        "RENT",
        "--amount-cents",
        "350000",
        "--frequency",
        "monthly",
        "--start",
        "2026-01-01",
    )
    assert added.exit_code == 0, added.output
    for step in (("invoice", "generate", "--lease", "L-1", "--day", "2026-06-01"), ISSUE):
        billed = run_cli(runner, db_path, *step)
        assert billed.exit_code == 0, billed.output
    result = run_cli(runner, db_path, "--json", "report", "rent-drift", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    row = next(item for item in payload["leases"] if item["lease_code"] == "L-1")
    assert row["drift_cents"] == 350000
    assert payload["total"]["drifted"] == 1


def test_a_correct_month_drifts_by_nothing(tmp_path: Path) -> None:
    """The rent comes from the lease itself, so a bill needs no rent charge to be right."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    for step in (("invoice", "generate", "--lease", "L-1", "--day", "2026-06-01"), ISSUE):
        billed = run_cli(runner, db_path, *step)
        assert billed.exit_code == 0, billed.output
    result = run_cli(runner, db_path, "--json", "report", "rent-drift", "--as-of", "2026-06-30")
    payload = json.loads(result.output)
    assert payload["leases"][0]["billed_cents"] == 300000
    assert payload["total"]["drifted"] == 0


def test_a_lease_nothing_has_billed_drifts_by_its_whole_rent(tmp_path: Path) -> None:
    """The file states a rent nothing bills, which is the widest gap the report can show."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "rent-drift", "--as-of", "2026-06-01")
    payload = json.loads(result.output)
    row = next(item for item in payload["leases"] if item["lease_code"] == "L-1")
    assert row["billed_cents"] == 0
    assert row["drift_cents"] == -row["stated_cents"]
