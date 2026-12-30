"""The amount a charge states against the amount the last bill charged for it."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def _cam(runner: CliRunner, db_path: str, amount: str) -> None:
    added = run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "add",
        "L-1",
        "--charge-code",
        "CAM",
        "--amount-cents",
        amount,
        "--frequency",
        "monthly",
        "--start",
        "2026-01-01",
    )
    assert added.exit_code == 0, added.output


def test_a_charge_a_bill_already_carried_is_not_behind(tmp_path: Path) -> None:
    """The bill carried the figure the charge states, so nothing is waiting to reach the tenant."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _cam(runner, db_path, "50000")
    generated = run_cli(
        runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-01-15"
    )
    assert generated.exit_code == 0, generated.output
    result = run_cli(runner, db_path, "--json", "report", "charge-vs-line", "--as-of", "2026-02-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["behind"] == 0


def test_a_revised_charge_the_last_bill_missed_is_behind(tmp_path: Path) -> None:
    """The revision never reached the tenant, and the difference repeats every month."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _cam(runner, db_path, "50000")
    generated = run_cli(
        runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-01-15"
    )
    assert generated.exit_code == 0, generated.output
    revised = run_cli(
        runner,
        db_path,
        "lease",
        "charge",
        "revise",
        "L-1",
        "--charge-code",
        "CAM",
        "--amount-cents",
        "70000",
        "--on",
        "2026-02-01",
    )
    assert revised.exit_code == 0, revised.output
    result = run_cli(runner, db_path, "--json", "report", "charge-vs-line", "--as-of", "2026-02-05")
    payload = json.loads(result.output)
    assert payload["total"]["behind"] == 1
    assert payload["total"]["gap_cents"] == 20000
