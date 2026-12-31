"""The status a unit carries against the leases that run on it."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_unit_marked_vacant_with_a_running_lease_is_reported(tmp_path: Path) -> None:
    """The rent roll would count the space as empty while the tenant is being billed."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    unit_id = json.loads(run_cli(runner, db_path, "--json", "unit", "list").output)[0]["id"]
    marked = run_cli(runner, db_path, "unit", "update", str(unit_id), "--status", "vacant")
    assert marked.exit_code == 0, marked.output
    result = run_cli(runner, db_path, "--json", "report", "unit-occupancy", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    row = payload["units"][0]
    assert row["unit_status"] == "vacant"
    assert row["running_leases"] == 1
    assert row["disagrees"]
    assert payload["total"]["marked_vacant"] == 1


def test_a_unit_marked_let_with_nobody_in_it_is_reported(tmp_path: Path) -> None:
    """The other direction: a let unit with no lease is rent nobody is billing."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    listed = run_cli(runner, db_path, "--json", "unit", "list", "--property", "P1")
    assert listed.exit_code == 0, listed.output
    unit_id = json.loads(listed.output)[0]["id"]
    ended = run_cli(
        runner, db_path, "lease", "terminate", "L-1", "--on", "2026-05-31", "--reason", "left"
    )
    assert ended.exit_code == 0, ended.output
    # Termination now releases the unit. Plant the disagreement after handback.
    marked = run_cli(runner, db_path, "unit", "update", str(unit_id), "--status", "occupied")
    assert marked.exit_code == 0, marked.output
    result = run_cli(runner, db_path, "--json", "report", "unit-occupancy", "--as-of", "2026-06-01")
    payload = json.loads(result.output)
    row = payload["units"][0]
    assert row["running_leases"] == 0
    assert row["disagrees"]
    assert payload["total"]["marked_let"] == 1
