"""Money applied to a bill that had not been issued when it arrived."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_cash_matched_to_a_bill_issued_later_is_reported(tmp_path: Path) -> None:
    """The application was made against a record that did not exist when the money arrived."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-03-15"
    )
    assert generated.exit_code == 0, generated.output
    number = json.loads(generated.output)["invoice"]["number"]
    issued = run_cli(runner, db_path, "invoice", "issue", number)
    assert issued.exit_code == 0, issued.output
    paid = run_cli(
        runner,
        db_path,
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        "2026-02-20",
        "--amount-cents",
        "100000",
    )
    assert paid.exit_code == 0, paid.output
    result = run_cli(
        runner, db_path, "--json", "report", "cash-before-bill", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["early"] == 1
    assert payload["total"]["early_cents"] == 100000


def test_cash_after_the_bill_is_not_reported(tmp_path: Path) -> None:
    """Money that arrived after the bill is the ordinary case and stays out of the report."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-03-15"
    )
    assert generated.exit_code == 0, generated.output
    paid = run_cli(
        runner,
        db_path,
        "payment",
        "record",
        "--lease",
        "L-1",
        "--received-on",
        "2026-03-20",
        "--amount-cents",
        "100000",
    )
    assert paid.exit_code == 0, paid.output
    result = run_cli(
        runner, db_path, "--json", "report", "cash-before-bill", "--as-of", "2026-06-01"
    )
    payload = json.loads(result.output)
    assert payload["total"]["early"] == 0
