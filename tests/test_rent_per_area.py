"""Rent per unit of area, against the rest of the property."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from leasewright.db.connection import Database
from test_cli import run_cli, seed


def _second_unit(
    runner: CliRunner, db_path: str, code: str, lease: str, rent: int, area: int
) -> None:
    db = Database.open(db_path)
    db.execute(
        "INSERT INTO units (property_id, code, area_milli_sqm, status, market_rent_cents, "
        "created_at, updated_at) SELECT id, ?, ?, 'let', 0, '2026-01-01', '2026-01-01' "
        "FROM properties WHERE code = 'P1'",
        (code, area),
    )
    db.execute(
        "INSERT INTO leases (code, unit_id, party_id, start_date, end_date, base_rent_cents, "
        "notice_days, proration_basis, status, created_at, updated_at) "
        "SELECT ?, u.id, p.id, '2026-01-01', '2026-12-31', ?, 30, "
        "(SELECT proration_basis FROM leases WHERE code = 'L-1'), 'active', "
        "'2026-01-01', '2026-01-01' FROM units u, parties p "
        "WHERE u.code = ? AND p.code = 'T1'",
        (lease, rent, code),
    )
    db.execute("UPDATE leases SET status = 'active' WHERE code = 'L-1'")


def test_a_rent_at_ten_times_its_neighbour_is_reported(tmp_path: Path) -> None:
    """A stray zero in a rent is plausible alone and only wrong against its neighbours."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _second_unit(runner, db_path, "A-2", "L-2", 300000, 125500)
    _second_unit(runner, db_path, "A-3", "L-3", 30000000, 125500)
    result = run_cli(runner, db_path, "--json", "report", "rent-per-area")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["outliers"] >= 1
    assert "L-2" in [row["lease_code"] for row in payload["leases"]]


def test_rents_that_agree_are_not_reported(tmp_path: Path) -> None:
    """Two rents at the same rate per square metre agree with each other."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    _second_unit(runner, db_path, "A-2", "L-2", 300000, 125500)
    result = run_cli(runner, db_path, "--json", "report", "rent-per-area")
    assert json.loads(result.output)["total"]["outliers"] == 0
