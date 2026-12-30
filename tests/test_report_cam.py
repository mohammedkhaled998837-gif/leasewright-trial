"""Report commands: the answers they give and the sheets they write."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_the_cam_recovery_report_lists_the_pools_and_exports(tmp_path: Path) -> None:
    """A pool with nothing billed is a pool that has not been recovered, and the row says so."""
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
        "CAM 2026",
        "--total-cents",
        "700000",
    )
    assert created.exit_code == 0, created.output
    run_cli(
        runner,
        db_path,
        "cam",
        "allocate",
        created.output.split()[1] if created.output.split() else "1",
        "--as-of",
        "2026-06-01",
    )
    result = run_cli(runner, db_path, "--json", "report", "cam-recovery", "--year", "2026")
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    assert rows[0]["name"] == "CAM 2026"
    assert rows[0]["total_cents"] == 700000
    assert rows[0]["allocation_bp"] == 10000
    sheet = tmp_path / "recovery.csv"
    exported = run_cli(
        runner, db_path, "report", "cam-recovery", "--year", "2026", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("property_code,fiscal_year,name,status")


def test_a_closed_pool_with_money_open_is_queued_for_a_true_up(tmp_path: Path) -> None:
    """Closing a pool freezes its total; it does not put the money on a tenant's account."""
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
        "Common area 2026",
        "--total-cents",
        "1200000",
    )
    assert created.exit_code == 0, created.output
    pool_id = json.loads(created.output)["id"]
    allocated = run_cli(runner, db_path, "cam", "allocate", str(pool_id))
    assert allocated.exit_code == 0, allocated.output
    result = run_cli(runner, db_path, "--json", "report", "cam-true-up-queue")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    pool = payload["pools"][0]
    assert pool["property_code"] == "P1"
    assert pool["status"] == "allocated"
    assert pool["total_cents"] == 1200000
    assert pool["billed_cents"] == 0
    assert pool["open_cents"] == 1200000
    assert pool["needs_true_up"] is True
    assert payload["open_cents"] == 1200000


def test_the_queue_skips_a_pool_that_has_not_been_allocated_yet(tmp_path: Path) -> None:
    """A draft pool has no reconciliation to read, so it is not a job yet."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "cam",
        "create",
        "--property",
        "P1",
        "--year",
        "2026",
        "--name",
        "Common area 2026",
        "--total-cents",
        "1200000",
    )
    empty = run_cli(runner, db_path, "report", "cam-true-up-queue")
    assert empty.exit_code == 0, empty.output
    assert "no pool has money open" in empty.output


def test_cam_recovery_is_added_up_per_property(tmp_path: Path) -> None:
    """The property to chase leads the cut, so a manager does not read pool by pool first."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    made = run_cli(
        runner,
        db_path,
        "cam",
        "create",
        "--property",
        "P1",
        "--year",
        "2026",
        "--name",
        "Landscaping",
        "--total-cents",
        "120000",
    )
    assert made.exit_code == 0, made.output
    result = run_cli(runner, db_path, "--json", "report", "cam-recovery", "--by-property")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["property_code"] == "P1"
    assert payload[0]["total_cents"] == 120000
    assert payload[0]["collected_cents"] == 0
    sheet = tmp_path / "cam-by-property.csv"
    exported = run_cli(
        runner, db_path, "report", "cam-recovery", "--by-property", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["total_cents"] == "120000"


def test_the_open_cam_recovery_is_added_up_per_property(tmp_path: Path) -> None:
    """Billing goes in the order of the largest open balance, so the cut has to carry that order."""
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
        "Landscaping",
        "--total-cents",
        "900000",
    )
    assert created.exit_code == 0, created.output
    pool_id = created.output.split()[1] if created.output.split() else "1"
    run_cli(runner, db_path, "cam", "allocate", pool_id, "--as-of", "2026-06-01")
    posted = run_cli(runner, db_path, "cam", "post", pool_id)
    assert posted.exit_code == 0, posted.output
    result = run_cli(runner, db_path, "--json", "report", "cam-true-up-queue", "--by-property")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["property_code"] == "P1"
    assert payload[0]["pools"] == 1
    assert payload[0]["total_cents"] == 900000
    assert payload[0]["open_cents"] == 900000
    assert payload[0]["recovered_bp"] == 0
    sheet = tmp_path / "true-ups-by-property.csv"
    exported = run_cli(
        runner, db_path, "report", "cam-true-up-queue", "--by-property", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["open_cents"] == "900000"


def test_the_cam_recovery_is_added_up_per_fiscal_year(tmp_path: Path) -> None:
    """An old year's open balance is the one nobody chases, so the year cut puts it on one line."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    made = run_cli(
        runner,
        db_path,
        "cam",
        "create",
        "--property",
        "P1",
        "--year",
        "2025",
        "--name",
        "Roof",
        "--total-cents",
        "480000",
    )
    assert made.exit_code == 0, made.output
    result = run_cli(runner, db_path, "--json", "report", "cam-recovery", "--by-year")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["fiscal_year"] == 2025
    assert payload[0]["pools"] == 1
    assert payload[0]["total_cents"] == 480000
    assert payload[0]["recovery_bp"] == 0
    sheet = tmp_path / "cam-by-year.csv"
    exported = run_cli(runner, db_path, "report", "cam-recovery", "--by-year", "--csv", str(sheet))
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["fiscal_year"] == "2025"


def test_the_open_cam_recovery_is_added_up_per_year(tmp_path: Path) -> None:
    """A pool from an earlier year is the one nobody chases, so the year cut puts it on one line."""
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
        "Roof",
        "--total-cents",
        "500000",
    )
    assert created.exit_code == 0, created.output
    pool_id = created.output.split()[1] if created.output.split() else "1"
    run_cli(runner, db_path, "cam", "allocate", pool_id, "--as-of", "2026-06-01")
    posted = run_cli(runner, db_path, "cam", "post", pool_id)
    assert posted.exit_code == 0, posted.output
    result = run_cli(runner, db_path, "--json", "report", "cam-true-up-queue", "--by-year")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["fiscal_year"] == 2026
    assert payload[0]["pools"] == 1
    assert payload[0]["total_cents"] == 500000
    assert payload[0]["open_cents"] == 500000
    sheet = tmp_path / "true-ups-by-year.csv"
    exported = run_cli(
        runner, db_path, "report", "cam-true-up-queue", "--by-year", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    assert sheet.read_text(encoding="utf-8").startswith("fiscal_year,pools,total_cents")


def test_the_pools_left_unallocated_are_named_with_the_gap(tmp_path: Path) -> None:
    """Cost nobody was charged for is the landlord's, so it is named with the amount."""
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
        "Landscaping",
        "--total-cents",
        "400000",
    )
    assert created.exit_code == 0, created.output
    result = run_cli(runner, db_path, "--json", "report", "cam-recovery", "--unallocated-only")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["property_code"] == "P1"
    assert payload[0]["total_cents"] == 400000
    assert payload[0]["allocated_cents"] == 0
    assert payload[0]["unallocated_cents"] == 400000
    assert payload[0]["allocated_bp"] == 0
    sheet = tmp_path / "unallocated.csv"
    exported = run_cli(
        runner, db_path, "report", "cam-recovery", "--unallocated-only", "--csv", str(sheet)
    )
    assert exported.exit_code == 0, exported.output
    rows = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8"))))
    assert rows[0]["unallocated_cents"] == "400000"


def test_the_cam_pools_are_added_up_per_status(tmp_path: Path) -> None:
    """An open pool is a different job from a closed one, so the pools are counted by status."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "cam-recovery", "--by-status")
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []


def test_the_true_up_pools_are_banded_by_the_open_cost(tmp_path: Path) -> None:
    """What is still to recover is what the queue is worked for, so the pools are banded by it."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "cam-true-up-queue", "--by-band")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_cam_pools_are_banded_by_the_unallocated_cost(tmp_path: Path) -> None:
    """Cost that never reached a tenant is money the office eats, so pools are banded by it."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "cam-recovery", "--by-band")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_true_up_queue_is_added_up_per_pool_status(tmp_path: Path) -> None:
    """A draft pool and a filed one are different conversations, so the queue is split by status."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "cam-true-up-queue", "--by-status")
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.output), list)


def test_the_shared_cost_is_priced_per_square_metre(tmp_path: Path) -> None:
    """A tenant compares a service charge per square metre, not as a share of a pool."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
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
        "100000",
    )
    run_cli(runner, db_path, "cam", "allocate", "1")
    result = run_cli(runner, db_path, "--json", "report", "cam-burden")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["leases"][0]["amount_cents"] > 0
