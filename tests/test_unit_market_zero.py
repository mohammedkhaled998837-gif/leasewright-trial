"""Units with no market rent on them."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_unit_with_no_market_rent_is_reported(tmp_path: Path) -> None:
    """Nothing can be priced against a market rent of zero."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    created = run_cli(
        runner,
        db_path,
        "unit",
        "create",
        "--property",
        "P1",
        "--code",
        "A-9",
        "--area-milli-sqm",
        "80000",
        "--market-rent-cents",
        "0",
    )
    assert created.exit_code == 0, created.output
    result = run_cli(
        runner, db_path, "--json", "report", "unit-market-zero", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["units"] == 1
    assert payload["units"][0]["unit_code"] == "A-9"


def test_a_priced_unit_is_not_reported(tmp_path: Path) -> None:
    """The seeded unit carries a market rent, so it stays out."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(
        runner, db_path, "--json", "report", "unit-market-zero", "--as-of", "2026-06-01"
    )
    assert json.loads(result.output)["total"]["units"] == 0
