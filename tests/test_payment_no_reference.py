"""Payments recorded without a reference."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_payment_without_a_reference_is_reported(tmp_path: Path) -> None:
    """Nothing ties the row to a line on a statement."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    paid = run_cli(
        runner,
        db_path,
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        "2026-02-01",
        "--amount-cents",
        "100000",
    )
    assert paid.exit_code == 0, paid.output
    result = run_cli(
        runner, db_path, "--json", "report", "payment-no-reference", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["payments"] == 1
    assert payload["total"]["amount_cents"] == 100000


def test_a_payment_with_a_reference_is_not_reported(tmp_path: Path) -> None:
    """A reference is what makes the row findable later."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    paid = run_cli(
        runner,
        db_path,
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        "2026-02-01",
        "--amount-cents",
        "100000",
        "--reference",
        "TRX-991",
    )
    assert paid.exit_code == 0, paid.output
    result = run_cli(
        runner, db_path, "--json", "report", "payment-no-reference", "--as-of", "2026-06-01"
    )
    assert json.loads(result.output)["total"]["payments"] == 0
