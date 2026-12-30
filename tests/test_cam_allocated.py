"""The cost a CAM pool states against the cost it put on the tenants."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from leasewright.db.connection import Database
from test_cli import run_cli, seed


def test_a_pool_that_was_never_spread_is_reported(tmp_path: Path) -> None:
    """A cost on the books with no allocation is money the owner is carrying by accident."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    created = run_cli(
        runner,
        db_path,
        "cam",
        "create",
        "--property",
        "P1",
        "--year",
        "2026",
        "--name",
        "Pool",
        "--total-cents",
        "1200000",
    )
    assert created.exit_code == 0, created.output
    result = run_cli(runner, db_path, "--json", "report", "cam-allocated", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["unallocated"] == 1
    assert payload["total"]["owner_cents"] == 1200000


def test_an_allocated_pool_puts_its_cost_on_the_tenant(tmp_path: Path) -> None:
    """Once allocated, the tenant carries the pool and the owner carries nothing."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    created = run_cli(
        runner,
        db_path,
        "--json",
        "cam",
        "create",
        "--property",
        "P1",
        "--year",
        "2026",
        "--name",
        "Pool",
        "--total-cents",
        "1200000",
    )
    assert created.exit_code == 0, created.output
    pool_id = int(Database.open(db_path).scalar("SELECT max(id) FROM cam_pools"))
    allocated = run_cli(runner, db_path, "cam", "allocate", str(pool_id), "--as-of", "2026-06-01")
    assert allocated.exit_code == 0, allocated.output
    result = run_cli(runner, db_path, "--json", "report", "cam-allocated", "--as-of", "2026-06-01")
    payload = json.loads(result.output)
    assert payload["total"]["unallocated"] == 0
    assert payload["pools"][0]["allocated_cents"] == 1200000
    assert payload["pools"][0]["owner_cents"] == 0
