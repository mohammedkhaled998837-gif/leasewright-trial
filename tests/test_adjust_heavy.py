"""Invoices whose corrections are large against what they billed."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner

from leasewright.cli.context import AppContext
from test_cli import run_cli, seed


def _issued_invoice(runner: CliRunner, db_path: str) -> str:
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-03-15"
    )
    assert generated.exit_code == 0, generated.output
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
    return str(number)


def test_a_large_correction_is_reported(tmp_path: Path) -> None:
    """A correction past a fifth means the bill was wrong when the tenant read it."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    number = _issued_invoice(runner, db_path)
    with patch.object(AppContext, "stamp", return_value="2026-06-02T10:00:00+02:00"):
        adjusted = run_cli(
            runner,
            db_path,
            "invoice",
            "adjust",
            number,
            "--amount-cents",
            "-100000",
            "--reason",
            "meter reading wrong",
        )
    assert adjusted.exit_code == 0, adjusted.output
    result = run_cli(runner, db_path, "--json", "report", "adjust-heavy", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["total"]["invoices"] == 0
    posted = run_cli(runner, db_path, "--json", "report", "adjust-heavy", "--as-of", "2026-06-02")
    assert posted.exit_code == 0
    payload = json.loads(posted.output)
    assert payload["total"]["heavy"] == 1
    assert payload["invoices"][0]["share_bp"] >= 2000


def test_a_small_correction_is_not_reported_as_heavy(tmp_path: Path) -> None:
    """A correction of a few percent is the ordinary credit note."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    number = _issued_invoice(runner, db_path)
    with patch.object(AppContext, "stamp", return_value="2026-06-02T10:00:00+02:00"):
        adjusted = run_cli(
            runner,
            db_path,
            "invoice",
            "adjust",
            number,
            "--amount-cents",
            "-1000",
            "--reason",
            "rounding",
        )
    assert adjusted.exit_code == 0, adjusted.output
    result = run_cli(runner, db_path, "--json", "report", "adjust-heavy", "--as-of", "2026-06-01")
    assert json.loads(result.output)["total"]["invoices"] == 0
    posted = run_cli(runner, db_path, "--json", "report", "adjust-heavy", "--as-of", "2026-06-02")
    assert posted.exit_code == 0
    payload = json.loads(posted.output)
    assert payload["total"]["invoices"] == 1
    assert payload["total"]["heavy"] == 0
