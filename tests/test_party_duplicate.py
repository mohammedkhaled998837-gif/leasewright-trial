"""Parties entered twice under the same legal name."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from leasewright.db.connection import Database
from test_cli import run_cli, seed


def test_a_second_code_on_the_same_name_is_reported(tmp_path: Path) -> None:
    """Two codes for one tenant split its rent and its debt across two rows."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    Database.open(db_path).execute(
        "INSERT INTO parties (code, legal_name, created_at, updated_at) "
        "VALUES ('T2', '  acme ltd ', '2026-01-01', '2026-01-01')"
    )
    result = run_cli(runner, db_path, "--json", "report", "party-duplicate")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["repeated_names"] == 1
    assert payload["rows"][0]["codes"] == 2


def test_distinct_names_are_not_reported(tmp_path: Path) -> None:
    """The seeded roll has one party code per name."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "party-duplicate")
    assert json.loads(result.output)["total"]["repeated_names"] == 0
