"""Running leases with no end date."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from leasewright.db.connection import Database
from test_cli import run_cli, seed


def test_an_open_ended_lease_is_reported(tmp_path: Path) -> None:
    """Nothing in the expiry reports can plan around a lease with no end."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    Database.open(db_path).execute("UPDATE leases SET end_date = NULL WHERE code = 'L-1'")
    result = run_cli(runner, db_path, "--json", "report", "open-ended", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["open_ended"] == 1
    assert payload["leases"][0]["lease_code"] == "L-1"


def test_a_lease_with_an_end_is_not_reported(tmp_path: Path) -> None:
    """The seeded lease ends in 2026, so it is not open ended."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "open-ended", "--as-of", "2026-06-01")
    assert json.loads(result.output)["total"]["open_ended"] == 0
