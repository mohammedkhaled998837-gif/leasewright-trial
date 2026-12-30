"""Running leases with no deposit on the file and nothing held."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_lease_with_no_deposit_is_reported(tmp_path: Path) -> None:
    """The seeded lease carries no deposit and holds nothing, so there is no security."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "no-security", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["unsecured"] == 1


def test_a_held_deposit_takes_the_lease_out_of_the_report(tmp_path: Path) -> None:
    """Once money is held the lease has security, whatever the file says."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    held = run_cli(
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
    assert held.exit_code == 0, held.output
    result = run_cli(runner, db_path, "--json", "report", "no-security", "--as-of", "2026-06-01")
    assert json.loads(result.output)["total"]["unsecured"] == 0
