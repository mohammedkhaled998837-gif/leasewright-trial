"""The tax flag on an invoice line against the tax flag on its charge code."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_line_that_agrees_with_its_code_is_not_reported(tmp_path: Path) -> None:
    """The tool writes both from one code, so a fresh bill agrees with itself."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-03-15"
    )
    assert generated.exit_code == 0, generated.output
    result = run_cli(runner, db_path, "--json", "report", "tax-flag-gap", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["lines"] > 0
    assert payload["total"]["disagreeing"] == 0


def test_a_code_that_changed_its_tax_flag_leaves_old_lines_behind(tmp_path: Path) -> None:
    """The code moved to taxable; the lines already billed still say exempt."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-03-15"
    )
    assert generated.exit_code == 0, generated.output
    changed = run_cli(
        runner,
        db_path,
        "charge-code",
        "update",
        "--code",
        "RENT",
        "--name",
        "Base rent",
        "--taxable",
    )
    assert changed.exit_code == 0, changed.output
    result = run_cli(runner, db_path, "--json", "report", "tax-flag-gap", "--as-of", "2026-06-01")
    payload = json.loads(result.output)
    assert payload["total"]["disagreeing"] >= 1
