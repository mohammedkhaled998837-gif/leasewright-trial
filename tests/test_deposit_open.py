"""Deposits still held on leases that have ended."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_an_ended_lease_holding_its_deposit_is_reported(tmp_path: Path) -> None:
    """The tenancy is over and the money is still in the ledger, which the tenant is waiting for."""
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
        runner, db_path, "lease", "terminate", "L-1", "--on", "2026-06-30", "--reason", "moved out"
    )
    assert ended.exit_code == 0, ended.output
    result = run_cli(runner, db_path, "--json", "report", "deposit-open", "--as-of", "2026-09-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["open"] == 1
    assert payload["total"]["held_cents"] == 300000
    assert payload["leases"][0]["days_waiting"] == 63


def test_a_refunded_deposit_is_not_reported(tmp_path: Path) -> None:
    """Once the money goes back the office owes the tenant nothing."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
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
    run_cli(
        runner, db_path, "lease", "terminate", "L-1", "--on", "2026-06-30", "--reason", "moved out"
    )
    refunded = run_cli(
        runner,
        db_path,
        "lease",
        "deposit",
        "refund",
        "L-1",
        "--amount-cents",
        "300000",
        "--on",
        "2026-07-15",
    )
    assert refunded.exit_code == 0, refunded.output
    result = run_cli(runner, db_path, "--json", "report", "deposit-open", "--as-of", "2026-09-01")
    payload = json.loads(result.output)
    assert payload["total"]["open"] == 0
