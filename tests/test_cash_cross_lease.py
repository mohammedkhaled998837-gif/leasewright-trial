"""Cash from one tenant applied to another tenant's bill."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_cash_on_its_own_lease_is_not_reported(tmp_path: Path) -> None:
    """A payment settles a bill on the lease it was recorded against."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "--json", "invoice", "generate", "--lease", "L-1", "--day", "2026-03-15"
    )
    assert generated.exit_code == 0, generated.output
    number = json.loads(generated.output)["invoice"]["number"]
    assert run_cli(runner, db_path, "invoice", "issue", number).exit_code == 0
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
        runner, db_path, "--json", "report", "cash-cross-lease", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["applications"] == 0
