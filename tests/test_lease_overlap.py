"""Two running leases on one unit over the same days."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from leasewright.db.connection import Database
from test_cli import run_cli, seed


def test_a_unit_let_twice_is_reported(tmp_path: Path) -> None:
    """A second running lease on the same unit bills a space nobody can hand over."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    Database.open(db_path).execute(
        "INSERT INTO leases (code, unit_id, party_id, start_date, end_date, base_rent_cents, "
        "notice_days, proration_basis, status, created_at, updated_at) "
        "SELECT 'L-2', unit_id, party_id, '2026-03-01', '2026-09-30', 200000, 30, "
        "proration_basis, 'active', '2026-01-01', '2026-01-01' FROM leases WHERE code = 'L-1'"
    )
    Database.open(db_path).execute("UPDATE leases SET status = 'active' WHERE code = 'L-1'")
    result = run_cli(runner, db_path, "--json", "report", "lease-overlap")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["overlaps"] == 1
    assert payload["total"]["days"] == 214


def test_leases_that_do_not_collide_are_not_paired(tmp_path: Path) -> None:
    """A draft lease is not a tenancy, so it never pairs with a running one."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    Database.open(db_path).execute("UPDATE leases SET status = 'active' WHERE code = 'L-1'")
    result = run_cli(runner, db_path, "--json", "report", "lease-overlap")
    assert json.loads(result.output)["total"]["overlaps"] == 0
