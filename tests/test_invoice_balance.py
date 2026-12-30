"""The total a bill states against the lines it carries."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from leasewright.db.connection import Database
from test_cli import run_cli, seed


def test_a_generated_invoice_adds_up(tmp_path: Path) -> None:
    """The tool builds both records together, so a fresh bill balances."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-03-15"
    )
    assert generated.exit_code == 0, generated.output
    result = run_cli(
        runner, db_path, "--json", "report", "invoice-balance", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["invoices"] >= 1
    assert payload["total"]["unbalanced"] == 0


def test_a_bill_whose_lines_do_not_add_up_is_reported(tmp_path: Path) -> None:
    """A header that does not follow from its lines is a bill nobody can explain."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-03-15"
    )
    assert generated.exit_code == 0, generated.output
    number = json.loads(generated.output)["invoice"]["number"]
    database = Database.open(db_path)
    database.execute(
        "UPDATE invoices SET subtotal_cents = subtotal_cents + 5000 WHERE number = ?", (number,)
    )
    result = run_cli(
        runner, db_path, "--json", "report", "invoice-balance", "--as-of", "2026-06-01"
    )
    payload = json.loads(result.output)
    row = next(item for item in payload["invoices"] if item["number"] == number)
    assert row["lines_gap_cents"] == 5000
    assert payload["total"]["unbalanced"] == 1
