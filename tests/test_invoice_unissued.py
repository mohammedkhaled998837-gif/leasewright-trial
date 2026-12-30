"""Drafts that were built and never issued."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_draft_past_its_period_is_reported(tmp_path: Path) -> None:
    """The tenant was never asked for the money, and ageing does not see an unissued bill."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-03-15"
    )
    assert generated.exit_code == 0, generated.output
    result = run_cli(
        runner, db_path, "--json", "report", "invoice-unissued", "--as-of", "2026-05-01"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["drafts"] == 1
    assert payload["invoices"][0]["days_waiting"] == 31


def test_an_issued_bill_is_not_reported(tmp_path: Path) -> None:
    """Once it is issued the bill is in the ageing, which is where it belongs."""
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
    result = run_cli(
        runner, db_path, "--json", "report", "invoice-unissued", "--as-of", "2026-05-01"
    )
    payload = json.loads(result.output)
    assert payload["total"]["drafts"] == 0
