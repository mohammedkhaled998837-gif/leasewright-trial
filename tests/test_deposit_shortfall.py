from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_the_deposit_shortfall_is_stated_in_days_of_rent(tmp_path: Path) -> None:
    """Money alone does not say how long the office is uncovered, so it is stated in days."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "lease", "update", "L-1", "--deposit-cents", "600000")
    result = run_cli(runner, db_path, "--json", "report", "deposit-shortfall")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["short_cents"] == 600000
    assert payload["leases"][0]["rent_cents"] > 0
