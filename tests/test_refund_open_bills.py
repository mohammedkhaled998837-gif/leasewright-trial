"""Deposits returned while the lease still owed money."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_refund_leaving_a_bill_open_is_reported(tmp_path: Path) -> None:
    """The security went back before the debt did, and nothing else says so."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-03-15"
    )
    assert generated.exit_code == 0, generated.output
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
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
        runner, db_path, "lease", "terminate", "L-1", "--on", "2026-06-30", "--reason", "left"
    )
    assert ended.exit_code == 0, ended.output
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
    result = run_cli(
        runner, db_path, "--json", "report", "refund-open-bills", "--as-of", "2026-09-01"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["open"] == 1
    assert payload["total"]["outstanding_cents"] > 0
