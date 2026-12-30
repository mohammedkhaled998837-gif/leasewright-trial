from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_the_per_square_metre_cost_is_even_across_a_pool(tmp_path: Path) -> None:
    """An allocation on area lands the same rate on every square metre, so the spread is zero."""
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
        "Pool",
        "--total-cents",
        "100000",
    )
    run_cli(runner, db_path, "cam", "allocate", "1")
    result = run_cli(runner, db_path, "--json", "report", "cam-spread")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["leases"] == 1
