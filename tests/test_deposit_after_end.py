"""Deposit movements dated after the lease ended that are not a settlement."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_movement_after_the_end_is_reported(tmp_path: Path) -> None:
    """A hold against a lease that has ended keeps a deposit alive the ledger should have closed."""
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
    ended = run_cli(
        runner, db_path, "lease", "terminate", "L-1", "--on", "2026-06-30", "--reason", "left"
    )
    assert ended.exit_code == 0, ended.output
    later = run_cli(
        runner,
        db_path,
        "lease",
        "deposit",
        "hold",
        "L-1",
        "--amount-cents",
        "50000",
        "--on",
        "2026-08-01",
    )
    assert later.exit_code != 0, later.output
    result = run_cli(
        runner, db_path, "--json", "report", "deposit-after-end", "--as-of", "2026-09-01"
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["total"]["movements"] == 0
