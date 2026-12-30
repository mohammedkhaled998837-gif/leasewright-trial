from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_running_lease_with_no_invoice_is_reported_unbilled(tmp_path: Path) -> None:
    """A lease that was never billed is cash the office is waiting for, so it is counted."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "first-bill")
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["total"]["unbilled"] == 1
