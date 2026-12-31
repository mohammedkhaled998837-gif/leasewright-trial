"""Units whose recorded status disagrees with the leases on them."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from leasewright.db.connection import Database
from test_cli import run_cli, seed


def test_a_vacant_unit_with_a_running_lease_is_reported(tmp_path: Path) -> None:
    """A unit marked vacant while a tenant pays for it is a disagreement in the other direction."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    Database.open(db_path).execute("UPDATE leases SET status = 'active' WHERE code = 'L-1'")
    Database.open(db_path).execute("UPDATE units SET status = 'vacant'")
    result = run_cli(runner, db_path, "--json", "report", "unit-status-drift")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["drifted"] == 1
    assert payload["units"][0]["running_lease"] == "L-1"
    assert payload["units"][0]["direction"] == "marked vacant, a running lease sits on it"


def test_a_unit_that_agrees_is_not_reported(tmp_path: Path) -> None:
    """An occupied unit with a running lease says the same thing twice."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    Database.open(db_path).execute("UPDATE leases SET status = 'active' WHERE code = 'L-1'")
    Database.open(db_path).execute("UPDATE units SET status = 'occupied'")
    result = run_cli(runner, db_path, "--json", "report", "unit-status-drift")
    assert json.loads(result.output)["total"]["drifted"] == 0


def test_an_activated_lease_marks_its_unit_let(tmp_path: Path) -> None:
    """Letting a unit through the commands leaves nothing for the report to complain about."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    units = json.loads(run_cli(runner, db_path, "--json", "unit", "list").output)
    assert [unit["status"] for unit in units] == ["occupied"]
    result = run_cli(runner, db_path, "--json", "report", "unit-status-drift")
    assert json.loads(result.output)["total"]["drifted"] == 0


def test_a_unit_is_held_through_the_last_day_of_a_terminated_lease(tmp_path: Path) -> None:
    """The desk stands on 30 December: a lease ending on the 31st still holds, the 29th does not."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    drifted = []
    for last in ("2026-12-31", "2026-12-29"):
        Database.open(db_path).execute(
            "UPDATE leases SET status = 'terminated', terminated_on = ?", (last,)
        )
        result = run_cli(runner, db_path, "--json", "report", "unit-status-drift")
        drifted.append(json.loads(result.output)["total"]["drifted"])
    assert drifted == [0, 1]
