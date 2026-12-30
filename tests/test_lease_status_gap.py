"""The status a lease carries against the dates it states."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_draft_lease_whose_start_has_passed_is_reported(tmp_path: Path) -> None:
    """The roll bills a tenancy the file never started."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    unit = run_cli(
        runner,
        db_path,
        "unit",
        "create",
        "--property",
        "P1",
        "--code",
        "A-2",
        "--area-milli-sqm",
        "100000",
        "--market-rent-cents",
        "200000",
    )
    assert unit.exit_code == 0, unit.output
    drafted = run_cli(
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
        "2025-01-01",
        "--end",
        "2025-12-31",
        "--base-rent-cents",
        "200000",
    )
    assert drafted.exit_code == 0, drafted.output
    result = run_cli(
        runner, db_path, "--json", "report", "lease-status-gap", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    row = next(item for item in payload["leases"] if item["lease_code"] == "L-2")
    assert "never activated" in row["disagrees"]
    assert payload["total"]["disagreeing"] == 1


def test_a_running_lease_inside_its_term_is_not_reported(tmp_path: Path) -> None:
    """A lease running inside its own term is the case the tool expects."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner, db_path, "--json", "report", "lease-status-gap", "--as-of", "2026-06-01"
    )
    payload = json.loads(result.output)
    assert payload["total"]["disagreeing"] == 0
