"""CAM allocations to leases that ended in the year they were spread for."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from leasewright.db.connection import Database
from test_cli import run_cli, seed


def test_a_share_on_an_ended_lease_is_reported(tmp_path: Path) -> None:
    """The tenant is gone and the space they left still carries part of the pool."""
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
    pool_id = int(Database.open(db_path).scalar("SELECT max(id) FROM cam_pools"))
    assert (
        run_cli(runner, db_path, "cam", "allocate", str(pool_id), "--as-of", "2026-06-01").exit_code
        == 0
    )
    ended = run_cli(
        runner, db_path, "lease", "terminate", "L-1", "--on", "2026-09-30", "--reason", "left"
    )
    assert ended.exit_code == 0, ended.output
    result = run_cli(
        runner, db_path, "--json", "report", "cam-lease-cover", "--as-of", "2026-12-31"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["allocations"] == 1
    assert payload["allocations"][0]["ended_on"] == "2026-09-30"
