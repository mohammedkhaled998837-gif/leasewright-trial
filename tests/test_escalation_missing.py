"""Running leases with no rent step on them at all."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_year_long_lease_with_no_step_is_reported(tmp_path: Path) -> None:
    """A missing step is an absence, so nothing in the roll shows the rent standing still."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner, db_path, "--json", "report", "escalation-missing", "--as-of", "2026-12-31"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["missing"] == 1


def test_a_lease_with_a_step_is_not_reported(tmp_path: Path) -> None:
    """One step on the ladder is the lease doing what a term expects."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    added = run_cli(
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
    assert added.exit_code == 0, added.output
    result = run_cli(
        runner, db_path, "--json", "report", "escalation-missing", "--as-of", "2026-06-01"
    )
    payload = json.loads(result.output)
    assert payload["total"]["missing"] == 0
