"""The months a lease's term covers against the months its bills cover."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_month_inside_the_term_with_no_bill_is_reported(tmp_path: Path) -> None:
    """January and March billed leaves February as rent nobody charged for."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    for day in ("2026-01-15", "2026-03-15"):
        generated = run_cli(runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", day)
        assert generated.exit_code == 0, generated.output
    result = run_cli(runner, db_path, "--json", "report", "billing-months", "--as-of", "2026-03-31")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    row = payload["leases"][0]
    assert "2026-02" in row["missing_months"]
    assert "2026-01" not in row["missing_months"]


def test_a_lease_billed_every_month_has_no_hole(tmp_path: Path) -> None:
    """Two consecutive months leave nothing between them."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    for day in ("2026-01-15", "2026-02-15"):
        generated = run_cli(runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", day)
        assert generated.exit_code == 0, generated.output
    result = run_cli(runner, db_path, "--json", "report", "billing-months", "--as-of", "2026-02-28")
    payload = json.loads(result.output)
    assert payload["total"]["missing_months"] == 0
