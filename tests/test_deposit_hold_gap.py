"""The deposit a lease promises against the deposit the ledger holds."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_lease_with_no_hold_is_short_by_the_whole_deposit(tmp_path: Path) -> None:
    """The file asks for security the ledger never took, and nothing else reports the gap."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    stated = run_cli(runner, db_path, "lease", "update", "L-1", "--deposit-cents", "300000")
    assert stated.exit_code == 0, stated.output
    result = run_cli(
        runner, db_path, "--json", "report", "deposit-hold-gap", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    row = next(item for item in payload["leases"] if item["lease_code"] == "L-1")
    assert row["held_cents"] == 0
    assert row["gap_cents"] == row["stated_cents"]


def test_a_hold_closes_the_gap(tmp_path: Path) -> None:
    """Once the money is in the ledger the file and the ledger agree."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    stated = run_cli(runner, db_path, "lease", "update", "L-1", "--deposit-cents", "300000")
    assert stated.exit_code == 0, stated.output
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
    result = run_cli(
        runner, db_path, "--json", "report", "deposit-hold-gap", "--as-of", "2026-06-01"
    )
    payload = json.loads(result.output)
    row = next(item for item in payload["leases"] if item["lease_code"] == "L-1")
    assert row["gap_cents"] == 0
    assert payload["total"]["short"] == 0
