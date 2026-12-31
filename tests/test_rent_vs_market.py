"""The rent a running lease pays against the rent the unit could get."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_lease_under_the_market_is_reported(tmp_path: Path) -> None:
    """The office is leaving money on the table at renewal."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "rent-vs-market", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    row = payload["leases"][0]
    assert row["market_cents"] > 0
    assert row["gap_cents"] == row["market_cents"] - row["rent_cents"]


def test_a_lease_above_the_market_counts_as_over(tmp_path: Path) -> None:
    """A tenant above the market is the other side of the same number."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    listed = run_cli(runner, db_path, "--json", "unit", "list", "--property", "P1")
    unit_id = json.loads(listed.output)[0]["id"]
    raised = run_cli(
        runner,
        db_path,
        "unit",
        "update",
        str(unit_id),
        "--market-rent-cents",
        "100000",
    )
    assert raised.exit_code == 0, raised.output
    result = run_cli(runner, db_path, "--json", "report", "rent-vs-market", "--as-of", "2026-06-01")
    payload = json.loads(result.output)
    assert payload["total"]["under"] == 0
    assert payload["total"]["over_cents"] > 0


def test_a_step_already_in_force_is_the_rent_compared(tmp_path: Path) -> None:
    """3,000.00 stepped by 100.00 in May is 3,100.00 in June and still 3,000.00 in April."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    step = ("--effective", "2026-05-01", "--kind", "fixed_amount", "--amount-cents", "10000")
    added = run_cli(runner, db_path, "lease", "escalation", "add", "L-1", *step)
    assert added.exit_code == 0, added.output
    rents = []
    for day in ("2026-04-30", "2026-06-01"):
        result = run_cli(runner, db_path, "--json", "report", "rent-vs-market", "--as-of", day)
        rents.append(json.loads(result.output)["leases"][0]["rent_cents"])
    assert rents == [300000, 310000]
