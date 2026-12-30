"""The budget a CAM pool was set against the cost it ended up carrying."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def _pool(runner: CliRunner, db_path: str, total: str, budget: str) -> None:
    created = run_cli(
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
        total,
        "--budget-cents",
        budget,
    )
    assert created.exit_code == 0, created.output


def test_a_pool_over_its_budget_is_reported(tmp_path: Path) -> None:
    """The tenants are billed more than the owner told them to expect."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _pool(runner, db_path, "1200000", "1000000")
    result = run_cli(runner, db_path, "--json", "report", "cam-budget-gap", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["over"] == 1
    assert payload["pools"][0]["variance_cents"] == 200000
    assert payload["pools"][0]["over_bp"] == 2000


def test_a_pool_inside_its_budget_is_not_reported_as_over(tmp_path: Path) -> None:
    """Coming in under budget is not an overspend."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _pool(runner, db_path, "800000", "1000000")
    result = run_cli(runner, db_path, "--json", "report", "cam-budget-gap", "--as-of", "2026-06-01")
    payload = json.loads(result.output)
    assert payload["total"]["over"] == 0
    assert payload["pools"][0]["variance_cents"] == -200000
