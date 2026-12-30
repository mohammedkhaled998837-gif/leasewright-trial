"""Units nobody holds, and how long they have been empty."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from leasewright.db.connection import Database
from test_cli import run_cli, seed


def test_an_empty_unit_is_reported_with_its_days(tmp_path: Path) -> None:
    """A unit with no running lease stands empty from the day its last lease ended."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    Database.open(db_path).execute(
        "INSERT INTO units (property_id, code, area_milli_sqm, status, market_rent_cents, "
        "created_at, updated_at) SELECT id, 'A-2', 900000, 'vacant', 0, '2026-01-01', "
        "'2026-01-01' FROM properties WHERE code = 'P1'"
    )
    result = run_cli(runner, db_path, "--json", "report", "vacant-since", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["vacant"] == 1
    assert payload["units"][0]["unit_code"] == "A-2"
    assert payload["units"][0]["days_vacant"] is None


def test_a_let_unit_is_not_reported(tmp_path: Path) -> None:
    """The seeded unit carries a running lease once the draft is moved on."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    Database.open(db_path).execute("UPDATE leases SET status = 'active' WHERE code = 'L-1'")
    result = run_cli(runner, db_path, "--json", "report", "vacant-since", "--as-of", "2026-06-01")
    assert json.loads(result.output)["total"]["vacant"] == 0
