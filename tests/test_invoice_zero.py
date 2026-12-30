"""Bills that were issued asking for nothing."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_fully_abated_month_goes_out_at_zero(tmp_path: Path) -> None:
    """A month granted free is a real bill at zero, and the report names it."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    granted = run_cli(
        runner,
        db_path,
        "lease",
        "abatement",
        "add",
        "L-1",
        "--from",
        "2026-01-01",
        "--to",
        "2026-01-31",
        "--percent",
        "100",
        "--reason",
        "free month",
    )
    assert granted.exit_code == 0, granted.output
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-01-15"
    )
    assert generated.exit_code == 0, generated.output
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    result = run_cli(runner, db_path, "--json", "report", "invoice-zero", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["invoices"] == 1
    assert payload["invoices"][0]["lines"] > 0
