"""The concession a lease grants against the credit its bills carry."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_concession_no_bill_credited_is_reported(tmp_path: Path) -> None:
    """The tenant is paying rent the agreement says they do not owe."""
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
        "2026-03-31",
        "--percent",
        "50",
        "--reason",
        "fit-out",
    )
    assert granted.exit_code == 0, granted.output
    result = run_cli(
        runner, db_path, "--json", "report", "abatement-billed", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["unbilled"] == 1


def test_a_concession_a_bill_credited_is_not_reported(tmp_path: Path) -> None:
    """Once the credit is on the invoice the file and the bill agree."""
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
        "2026-03-31",
        "--percent",
        "50",
        "--reason",
        "fit-out",
    )
    assert granted.exit_code == 0, granted.output
    generated = run_cli(
        runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-02-15"
    )
    assert generated.exit_code == 0, generated.output
    result = run_cli(
        runner, db_path, "--json", "report", "abatement-billed", "--as-of", "2026-06-01"
    )
    payload = json.loads(result.output)
    assert payload["total"]["unbilled"] == 0
