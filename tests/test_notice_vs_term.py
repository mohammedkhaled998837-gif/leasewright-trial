"""The notice a lease asks for against the term it runs."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_notice_inside_the_term_is_not_impossible(tmp_path: Path) -> None:
    """Ninety days of notice on a year is the ordinary clause."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    updated = run_cli(runner, db_path, "lease", "update", "L-1", "--notice-days", "90")
    assert updated.exit_code == 0, updated.output
    result = run_cli(runner, db_path, "--json", "report", "notice-vs-term", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["leases"] == 1
    assert payload["total"]["impossible"] == 0


def test_notice_longer_than_the_term_is_reported(tmp_path: Path) -> None:
    """Notice the tenant could only have given before moving in can never be satisfied."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    listed = run_cli(runner, db_path, "--json", "lease", "list")
    assert listed.exit_code == 0, listed.output
    updated = run_cli(runner, db_path, "lease", "update", "L-1", "--notice-days", "400")
    assert updated.exit_code == 0, updated.output
    result = run_cli(runner, db_path, "--json", "report", "notice-vs-term", "--as-of", "2026-06-01")
    payload = json.loads(result.output)
    assert payload["total"]["impossible"] == 1
