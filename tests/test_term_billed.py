"""The term a lease states against the periods its bills cover."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_lease_billed_for_january_stops_where_its_bill_stops(tmp_path: Path) -> None:
    """One month billed, eleven left: the report says how many days are still unbilled."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    generated = run_cli(
        runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-01-15"
    )
    assert generated.exit_code == 0, generated.output
    result = run_cli(runner, db_path, "--json", "report", "term-billed", "--as-of", "2026-01-20")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    row = payload["leases"][0]
    assert row["first_billed"] == "2026-01-01"
    assert row["days_unbilled"] > 300
    assert payload["total"]["never_billed"] == 0


def test_a_lease_nothing_was_billed_for_is_counted(tmp_path: Path) -> None:
    """A running lease with no bill at all is the widest version of the same gap."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "term-billed", "--as-of", "2026-03-01")
    payload = json.loads(result.output)
    assert payload["total"]["never_billed"] == 1
    assert payload["leases"][0]["days_unbilled"] == 0
